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

TARGET_WIDTH = 1011
TARGET_HEIGHT = 1138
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


def process_folder_iter(folder: Path, target_w: int, target_h: int, quality: int, name: str | None):
    """Crop/optimize every supported image in `folder`, yielding progress events.

    Shared by both the CLI (process_folder) and the web app, so both stay
    behaviorally identical. Yields dicts:
      {"type": "empty", "folder": str}
      {"type": "start", "output_dir": str, "count": int, "label": str, "width": int, "height": int, "quality": int}
      {"type": "progress", "index": int, "total": int, "src": str, "dest": str, "before": int, "after": int, "saved_pct": float}
      {"type": "error", "index": int, "total": int, "src": str, "error": str}
      {"type": "done", "output_dir": str, "total_before": int, "total_after": int}
    """
    output_dir = folder / "optimized"
    output_dir.mkdir(exist_ok=True)

    files = [
        f for f in sorted(folder.iterdir())
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
    ]

    if not files:
        yield {"type": "empty", "folder": str(folder)}
        return

    slug = slugify(name) if name else None
    label = f'"{slug}_#"' if slug else "original filenames"
    yield {
        "type": "start", "output_dir": str(output_dir), "count": len(files),
        "label": label, "width": target_w, "height": target_h, "quality": quality,
    }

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
            yield {
                "type": "progress", "index": i, "total": len(files), "src": src_path.name,
                "dest": out_name, "before": before, "after": after, "saved_pct": saved_pct,
            }
        except Exception as e:
            yield {"type": "error", "index": i, "total": len(files), "src": src_path.name, "error": str(e)}

    yield {"type": "done", "output_dir": str(output_dir), "total_before": total_before, "total_after": total_after}


def process_folder(folder: Path, target_w: int, target_h: int, quality: int, name: str | None) -> None:
    for event in process_folder_iter(folder, target_w, target_h, quality, name):
        t = event["type"]
        if t == "empty":
            print(f"No supported images found in {event['folder']}")
        elif t == "start":
            print(f"Found {event['count']} image(s). Cropping to {event['width']}x{event['height']}, "
                  f"optimizing at quality {event['quality']}, naming as {event['label']}...")
        elif t == "progress":
            print(f"[{event['index']}/{event['total']}] {event['src']} -> {event['dest']}: "
                  f"{event['before']/1024:.0f}KB -> {event['after']/1024:.0f}KB ({event['saved_pct']:.0f}% smaller)")
        elif t == "error":
            print(f"[{event['index']}/{event['total']}] FAILED: {event['src']} ({event['error']})")
        elif t == "done":
            if event["total_before"]:
                overall_pct = (1 - event["total_after"] / event["total_before"]) * 100
                print(f"\nTotal: {event['total_before']/1024/1024:.1f}MB -> {event['total_after']/1024/1024:.1f}MB "
                      f"({overall_pct:.0f}% smaller)")
            print(f"Output saved in: {event['output_dir']}")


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
