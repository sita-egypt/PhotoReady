"""
image_crop_optimize

Crops every image in a folder to an exact target size, compresses it for
fast website loading, and optionally renames the results - in one pass.

For each image:
1. Resize so it fully covers the target size, then center-crop the
   overhang, producing an exact WIDTHxHEIGHT output (no distortion).
2. Re-encode as a progressive, quality-tuned JPEG and strip EXIF
   metadata (camera/GPS info websites don't need), keeping the ICC
   color profile so colors still look correct.
3. If a name is given, output files are renamed to
   name_1.jpg, name_2.jpg, ... in the same order they were found.

Originals are never modified - results are written to an "optimized"
subfolder next to the source images.

Usage:
    python image_crop_optimize.py
    python image_crop_optimize.py "C:\\path\\to\\folder"
    python image_crop_optimize.py "C:\\path\\to\\folder" --name "executive lounge"
    python image_crop_optimize.py "C:\\path\\to\\folder" --width 1920 --height 1080 --quality 75 --name "pool area"
"""

import argparse
import re
from pathlib import Path

from PIL import Image, ImageOps

TARGET_WIDTH = 2288
TARGET_HEIGHT = 1950
QUALITY = 80

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}


def slugify(name: str) -> str:
    slug = name.strip().lower()
    slug = re.sub(r"[^a-z0-9]+", "_", slug)
    return slug.strip("_")


def crop_to_size(image: Image.Image, target_w: int, target_h: int) -> Image.Image:
    # Correct orientation from EXIF before measuring, so rotated phone/camera
    # photos crop relative to how they actually look, not raw sensor pixels.
    image = ImageOps.exif_transpose(image)
    src_w, src_h = image.size

    scale = max(target_w / src_w, target_h / src_h)
    new_w = max(target_w, round(src_w * scale))
    new_h = max(target_h, round(src_h * scale))
    resized = image.resize((new_w, new_h), Image.LANCZOS)

    left = (new_w - target_w) // 2
    top = (new_h - target_h) // 2
    return resized.crop((left, top, left + target_w, top + target_h))


def crop_and_optimize(src_path: Path, dest_path: Path, target_w: int, target_h: int, quality: int) -> None:
    with Image.open(src_path) as img:
        icc = img.info.get("icc_profile")
        cropped = crop_to_size(img, target_w, target_h)

        if cropped.mode not in ("RGB", "L"):
            cropped = cropped.convert("RGB")

        save_kwargs = {"quality": quality, "optimize": True, "progressive": True}
        if icc:
            save_kwargs["icc_profile"] = icc

        # Always write JPEG regardless of source format - smallest, most
        # broadly supported option for photographic website images.
        cropped.save(dest_path.with_suffix(".jpg"), "JPEG", **save_kwargs)


def process_folder(folder: Path, target_w: int, target_h: int, quality: int, name: str | None) -> None:
    output_dir = folder / "optimized"
    output_dir.mkdir(exist_ok=True)

    files = [
        f for f in sorted(folder.iterdir())
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
    ]

    if not files:
        print(f"No supported images found in {folder}")
        return

    slug = slugify(name) if name else None
    label = f'"{slug}_#"' if slug else "original filenames"
    print(f"Found {len(files)} image(s). Cropping to {target_w}x{target_h}, "
          f"optimizing at quality {quality}, naming as {label}...")

    total_before = 0
    total_after = 0

    for i, src_path in enumerate(files, 1):
        out_name = f"{slug}_{i}.jpg" if slug else src_path.with_suffix(".jpg").name
        dest_path = output_dir / out_name
        try:
            before = src_path.stat().st_size
            crop_and_optimize(src_path, dest_path, target_w, target_h, quality)
            after = dest_path.stat().st_size
            total_before += before
            total_after += after
            saved_pct = (1 - after / before) * 100 if before else 0
            print(f"[{i}/{len(files)}] {src_path.name} -> {out_name}: "
                  f"{before/1024:.0f}KB -> {after/1024:.0f}KB ({saved_pct:.0f}% smaller)")
        except Exception as e:
            print(f"[{i}/{len(files)}] FAILED: {src_path.name} ({e})")

    if total_before:
        overall_pct = (1 - total_after / total_before) * 100
        print(f"\nTotal: {total_before/1024/1024:.1f}MB -> {total_after/1024/1024:.1f}MB "
              f"({overall_pct:.0f}% smaller)")
    print(f"Output saved in: {output_dir}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Crop, optimize, and optionally rename images for the web.")
    parser.add_argument("folder", nargs="?", default=None,
                         help="Folder containing source images (default: this script's folder)")
    parser.add_argument("--width", "--w", type=int, default=TARGET_WIDTH, help=f"Target width (default {TARGET_WIDTH})")
    parser.add_argument("--height", "--h", type=int, default=TARGET_HEIGHT, help=f"Target height (default {TARGET_HEIGHT})")
    parser.add_argument("--quality", "--q", type=int, default=QUALITY, help=f"JPEG quality 1-95 (default {QUALITY})")
    parser.add_argument("--name", type=str, default=None,
                         help='Base name for output files, e.g. "executive lounge" -> executive_lounge_1.jpg')
    args = parser.parse_args()

    folder = Path(args.folder).expanduser().resolve() if args.folder else Path(__file__).resolve().parent

    if not folder.is_dir():
        print(f"Not a folder: {folder}")
        raise SystemExit(1)

    process_folder(folder, args.width, args.height, args.quality, args.name)


if __name__ == "__main__":
    main()
