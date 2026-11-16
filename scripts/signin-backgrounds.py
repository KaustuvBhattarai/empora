#!/usr/bin/env python3
"""Prepares the pictures behind the sign-in screens.

  server/.venv/bin/python scripts/signin-backgrounds.py FOLDER

FOLDER holds three pictures named light, dark and black (.jpg, .png, .webp or .avif): one for each look of the app.
Each is written to frontend/src/assets/signin/ in three widths, as AVIF and as WebP for browsers without AVIF, in sRGB
and without metadata (no camera, author or location tags). index.json beside them records the widths, the shape and
the average colour of each picture; components/AuthLayout.jsx reads it, so new pictures need no code change. Rebuild
the frontend afterwards (scripts/build-frontend.sh).

Only use pictures the company may distribute: they ship with the app and are shown to everyone who opens it.
"""

import io
import json
import sys
from pathlib import Path

from PIL import Image, ImageCms, ImageOps

LOOKS = ("light", "dark", "black")
WIDTHS = (1280, 1920, 2400)
SOURCES = (".jpg", ".jpeg", ".png", ".webp", ".avif")
OUT = Path(__file__).resolve().parent.parent / "frontend" / "src" / "assets" / "signin"
# Fine detail survives at these settings and smooth gradients do not band; raise them only with a reason.
AVIF_QUALITY = 58
WEBP_QUALITY = 80


def find(folder: Path, look: str) -> Path:
    hits = [p for p in sorted(folder.iterdir()) if p.stem.lower() == look and p.suffix.lower() in SOURCES]
    if len(hits) != 1:
        sys.exit(f"{folder}: expected one picture named {look} ({', '.join(SOURCES)}), found {len(hits)}")
    return hits[0]


def load(path: Path) -> Image.Image:
    """The picture upright, in sRGB, as plain RGB pixels."""
    im = ImageOps.exif_transpose(Image.open(path))
    icc = im.info.get("icc_profile")
    im = im.convert("RGB")
    if icc:
        profile = ImageCms.ImageCmsProfile(io.BytesIO(icc))
        if "srgb" not in ImageCms.getProfileDescription(profile).lower():
            im = ImageCms.profileToProfile(im, profile, ImageCms.createProfile("sRGB"), outputMode="RGB")
    # A new image from the pixels alone: nothing of the file's metadata is carried over.
    clean = Image.new("RGB", im.size)
    clean.paste(im)
    return clean


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    folder = Path(sys.argv[1]).expanduser()
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*"):
        if old.suffix in (".avif", ".webp"):
            old.unlink()
    index = {}
    for look in LOOKS:
        im = load(find(folder, look))
        widths = sorted({min(w, im.width) for w in WIDTHS})
        for w in widths:
            sized = im if w == im.width else im.resize((w, round(im.height * w / im.width)), Image.Resampling.LANCZOS)
            sized.save(OUT / f"{look}-{w}.avif", quality=AVIF_QUALITY, speed=4)
            sized.save(OUT / f"{look}-{w}.webp", quality=WEBP_QUALITY, method=6)
        r, g, b = im.resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
        index[look] = {"widths": widths, "aspect": round(im.width / im.height, 4), "color": f"#{r:02X}{g:02X}{b:02X}"}
        sizes = ", ".join(f"{w}: {(OUT / f'{look}-{w}.avif').stat().st_size // 1024} KB" for w in widths)
        print(f"{look}: {im.width}x{im.height}, average {index[look]['color']}, AVIF {sizes}")
    (OUT / "index.json").write_text(json.dumps(index, indent=2) + "\n")


if __name__ == "__main__":
    main()
