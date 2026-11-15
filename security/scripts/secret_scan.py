#!/usr/bin/env python3
"""Secret scan for the Hajiri repository. Standard library only, so it runs before Gitleaks is installed.

  secret_scan.py --staged     lines added in the staged changes, plus staged files whose names mark them as secrets
                              (the pre-commit hook, security/git-hooks/pre-commit)
  secret_scan.py --all        every tracked file in the working tree (CI and security/scripts/security-checks.sh)
  secret_scan.py FILE...      the named files

The patterns are the harness's own (security/ai-harness/hooks/guard_policy.json, secret_patterns), so the commit gate,
the tool-output redaction and the audit log agree on what a secret looks like. Gitleaks runs as a second, independent
scanner where it is installed (.gitleaks.toml).

Findings name the file, line and rule; the value itself is never printed. To accept a documented test fixture, put
"secret-scan:allow" (or "gitleaks:allow") on the same line. Exit code 1 means findings.
"""

import fnmatch
import json
import math
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.realpath(os.path.join(HERE, "..", ".."))
POLICY = os.path.join(REPO, "security", "ai-harness", "hooks", "guard_policy.json")
ALLOW_MARKERS = ("secret-scan:allow", "gitleaks:allow")
SECRET_FILE_NAMES = (".env", ".env.*", "*.env", ".envrc", ".admin-credentials", "*.pem", "*.key", "*.p12", "*.pfx",
                     "*.jks", "id_rsa*", "id_ed25519*", "id_ecdsa*", "*.sql.gz", "*.dump", "credentials.json",
                     "service-account*.json")
SKIP_PATHS = ("server/frontend_build/", "frontend/package-lock.json", "node_modules/")
# Values that only ever appear as placeholders in documentation and local defaults.
PLACEHOLDERS = re.compile(r"^(<[^>]*>|\$\{?[A-Za-z_][A-Za-z0-9_]*\}?|x+|\*+|\.+|change-?me|changeit|password|passw0rd|"
                          r"secret|s3cr3t|s3cret|example|hajiri|postgres|admin|test|dummy|placeholder|redacted)$", re.I)
FIXTURE_PREFIX = re.compile(r"^(test|dummy|fake|example|sample|dev|insecure|not-?a-?real|changeme|correct-horse)[-_]", re.I)
IDENTIFIER = re.compile(r"^[A-Z][A-Z0-9_]+$")  # the name of another setting, not a value
ASSIGNMENT_RULES = ("url_password", "secret_assignment", "hajiri_env_secret", "bearer")
EXTRA = [  # Hajiri-specific shapes the generic patterns would miss
    {"id": "hajiri_env_secret", "group": 2, "min_entropy": 3.0,
     "regex": r"\b(DATA_ENCRYPTION_KEY|PASSWORD_PEPPER|DJANGO_SECRET_KEY|SECRET_KEY|[A-Z_]*COMM_KEY|[A-Z_]*PAIRING_"
              r"(?:CODE|SECRET))\s*[=:]\s*[\"']?([A-Za-z0-9+/=_.~-]{16,})"},
]


def entropy(value):
    if not value:
        return 0.0
    counts = {}
    for ch in value:
        counts[ch] = counts.get(ch, 0) + 1
    return -sum(c / len(value) * math.log2(c / len(value)) for c in counts.values())


def load_patterns():
    with open(POLICY, encoding="utf-8") as fh:
        patterns = json.load(fh)["secret_patterns"] + EXTRA
    for pat in patterns:
        pat["_re"] = re.compile(pat["regex"])
    return patterns


def scan_line(line, patterns):
    if any(marker in line for marker in ALLOW_MARKERS):
        return []
    hits = []
    for pat in patterns:
        for m in pat["_re"].finditer(line):
            value = m.group(pat.get("group", 0)) or ""
            if pat.get("min_entropy") and entropy(value) < pat["min_entropy"]:
                continue
            if pat["id"] in ASSIGNMENT_RULES and placeholder(value, line[m.end(pat.get("group", 0)):][:1]):
                continue
            hits.append(pat["id"])
    return hits


def placeholder(value, next_char):
    """Assignment-style matches that are documentation placeholders, identifiers, code or fixed test values."""
    bare = value.strip("\"'")
    return bool(PLACEHOLDERS.match(bare) or FIXTURE_PREFIX.match(bare) or IDENTIFIER.match(bare) or
                any(c in bare for c in "[]<>{}") or next_char in ("(", "[", ".") or entropy(bare) < 2.5)


def secret_named(path):
    name = os.path.basename(path)
    if name in ("env.example", ".env.example", ".env.sample", ".env.template"):
        return False
    return any(fnmatch.fnmatch(name, pattern) for pattern in SECRET_FILE_NAMES)


def skipped(path):
    return any(path.startswith(p) or ("/" + p) in path for p in SKIP_PATHS)


def git(*args):
    return subprocess.run(["git", "-C", REPO, "-c", "core.quotePath=false"] + list(args), capture_output=True,
                          text=True, check=True).stdout


# The user's diff settings must not change what the parser sees: diff.mnemonicPrefix writes "+++ i/path",
# diff.noprefix drops the prefix, diff.relative shortens paths, rename detection hides the new name's content.
DIFF = ("diff", "--cached", "--diff-filter=ACMR", "--no-renames", "--no-relative", "--no-color", "--no-ext-diff",
        "--no-textconv")


def staged_findings(patterns):
    """Scan the added lines of every staged file. A staged text file the parser did not see is itself a finding, so
    a parsing failure blocks the commit instead of letting it through unscanned."""
    findings = []
    names = git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "--no-renames", "-z").split("\0")
    for path in filter(None, names):
        if secret_named(path):
            findings.append((path, 0, "secret_file_name"))
    expected = set()
    for record in filter(None, git(*DIFF, "--numstat", "-z").split("\0")):
        added, _deleted, path = record.split("\t", 2)
        if added != "-" and int(added) > 0 and not skipped(path):  # "-": binary file
            expected.add(path)
    seen, current, lineno, in_header = set(), None, 0, False
    for line in git(*DIFF, "-U0", "--src-prefix=a/", "--dst-prefix=b/").splitlines():
        if line.startswith("diff --git "):
            in_header, current = True, None
        elif in_header and line.startswith("+++ "):
            current = line[6:] if line.startswith("+++ b/") else None
            if current:
                seen.add(current)
        elif line.startswith("@@"):
            in_header = False
            m = re.search(r"\+(\d+)", line)
            lineno = int(m.group(1)) if m else 0
        elif not in_header and line.startswith("+") and current and not skipped(current):
            for rule in scan_line(line[1:], patterns):
                findings.append((current, lineno, rule))
            lineno += 1
    findings += [(path, 0, "unscanned") for path in sorted(expected - seen)]
    return findings


def file_findings(paths, patterns):
    findings = []
    for path in paths:
        rel = os.path.relpath(os.path.join(REPO, path), REPO) if not os.path.isabs(path) else path
        if skipped(rel):
            continue
        if secret_named(rel):
            findings.append((rel, 0, "secret_file_name"))
            continue
        try:
            with open(os.path.join(REPO, rel), encoding="utf-8", errors="strict") as fh:
                for n, line in enumerate(fh, 1):
                    for rule in scan_line(line, patterns):
                        findings.append((rel, n, rule))
        except (UnicodeDecodeError, IsADirectoryError, FileNotFoundError):
            continue  # binary files, submodules, files deleted in the working tree
    return findings


def main(argv):
    patterns = load_patterns()
    if "--staged" in argv:
        findings = staged_findings(patterns)
    elif "--all" in argv:
        findings = file_findings([p for p in git("ls-files", "-z").split("\0") if p], patterns)
    elif argv:
        findings = file_findings(argv, patterns)
    else:
        print(__doc__)
        return 2
    for path, line, rule in findings:
        where = f"{path}:{line}" if line else path
        note = {"secret_file_name": " (file name marks it as a secret)",
                "unscanned": " (its staged changes could not be read, so the commit is refused to be safe)"}
        print(f"secret-scan: {where}: {rule}" + note.get(rule, ""))
    if findings:
        print(f"secret-scan: {len(findings)} finding(s). Remove the secret (and rotate it if it was ever real), or mark a "
              "documented test fixture with 'secret-scan:allow' on the same line.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
