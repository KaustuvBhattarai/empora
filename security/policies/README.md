# Scanner policies

Reserved for vendored scanner rule sets, so that scans never fetch rules from the network at run time.

- `semgrep/`: a reviewed copy of the Semgrep CE rules used by `security/scripts/security-checks.sh` and CI. It is not added yet; until it is, the Semgrep step reports NOT RUN.

Rules are updated by a person after review, like any other harness file. See `docs/security/AI_ENGINEERING_HARNESS.md`, section 6.
