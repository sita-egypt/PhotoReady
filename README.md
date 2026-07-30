# PhotoReady

A small Python tool that batch **crops**, **compresses**, and **renames** photos so they're ready to publish on a website — in one pass.

Point it at a folder of full-resolution photos (DSLR/phone exports, etc.) and it will:

1. **Crop** every image to an exact target size (default `2288x1950`) by scaling the image to cover the target dimensions and center-cropping the overhang — no stretching or distortion, and it works regardless of the source image's resolution or orientation (portrait or landscape).
2. **Optimize** the result as a progressive, quality-tuned JPEG and strip EXIF metadata (camera/GPS info a website doesn't need), while keeping the ICC color profile so colors stay accurate. This typically shrinks file size by 95%+ on top of the crop.
3. **Rename** the output files sequentially using a name you choose, e.g. `executive_lounge_1.jpg`, `executive_lounge_2.jpg`, ...

Original files are **never modified** — results are written to an `optimized` subfolder next to the source images.

## Example

| | Before | After |
|---|---|---|
| Size | 8256x5504 (DSLR original) | 2288x1950 (exact crop) |
| File size | ~30-44 MB | ~500-700 KB |
| Filename | `DSC_6890xxxxxxx.jpg` | `executive_lounge_1.jpg` |

Running against 7 sample images: **227 MB → 4.1 MB (98% smaller)**.

## Requirements

- Python 3.9+
- [Pillow](https://pypi.org/project/pillow/)
- [Flask](https://pypi.org/project/Flask/) (only needed for the web app)

```bash
pip install Pillow Flask
```

## Usage

### Web app (recommended)

Double-click `run_web.bat`, or run:

```bash
python app.py
```

This starts a local server and opens `http://127.0.0.1:5000` in your browser. From there you can:

1. Click **Browse…** to pick the folder of original images (opens a native folder picker).
2. Enter a name for the output images (optional — leave blank to keep original filenames).
3. Set width, height, and JPEG quality.
4. Click **Start conversion** and watch live progress until it's done.

The server and browser both run on your own machine — no images leave your computer.

### Windows — double-click (CLI)

Double-click `image_crop_optimize.bat`. It will prompt for:

1. A name for the images (e.g. `executive lounge`) — leave blank to keep original filenames
2. Target width — leave blank for default (`2288`)
3. Target height — leave blank for default (`1950`)
4. JPEG quality 1-95 — leave blank for default (`80`)

It processes every image in the same folder as the `.bat` file.

### Command line

```bash
# Process this script's folder, using all defaults (2288x1950, quality 80, keep original filenames)
python image_crop_optimize.py

# Process a specific folder
python image_crop_optimize.py "C:\path\to\folder"

# Rename outputs sequentially
python image_crop_optimize.py "C:\path\to\folder" --name "executive lounge"
# -> executive_lounge_1.jpg, executive_lounge_2.jpg, ...

# Custom size and quality (long or short flags both work)
python image_crop_optimize.py "C:\path\to\folder" --width 1920 --height 1080 --quality 75 --name "pool area"
python image_crop_optimize.py "C:\path\to\folder" --w 1920 --h 1080 --q 75 --name "pool area"
```

### Options

| Flag | Short | Default | Description |
|---|---|---|---|
| `folder` (positional) | | script's own folder | Folder containing the source images |
| `--width` | `--w` | `2288` | Target output width in pixels |
| `--height` | `--h` | `1950` | Target output height in pixels |
| `--quality` | `--q` | `80` | JPEG quality, 1-95 (lower = smaller file, more compression artifacts) |
| `--name` | | *(none)* | Base name for output files, e.g. `"executive lounge"` → `executive_lounge_1.jpg`, `executive_lounge_2.jpg`, ... Auto-sanitized to lowercase with underscores. If omitted, original filenames are kept (converted to `.jpg`). |

## How the crop works

Because source photos can be portrait or landscape and rarely match the target aspect ratio exactly, the tool:

1. Reads the image and corrects orientation using its EXIF data (so photos from phones/cameras aren't cropped sideways).
2. Scales the image up or down so it **fully covers** the target width and height (whichever dimension needs the least stretch to cover determines the scale).
3. Crops the centered `width x height` region out of the scaled image.

This keeps the main subject centered and in-frame rather than stretching the image or cropping a tiny, tightly-zoomed region out of the original.

## Supported input formats

`.jpg`, `.jpeg`, `.png`, `.bmp`, `.tif`, `.tiff`, `.webp`

All outputs are saved as `.jpg` (best size/compatibility tradeoff for photographic website images).

## Output

Results are saved to an `optimized` subfolder inside the source folder:

```
your-folder/
├── photo1.jpg
├── photo2.jpg
└── optimized/
    ├── executive_lounge_1.jpg
    └── executive_lounge_2.jpg
```

## License

MIT
