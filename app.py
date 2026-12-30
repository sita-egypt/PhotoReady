"""
PhotoReady web app.

Local Flask server that wraps image_crop_optimize.py with a browser UI:
choose the source folder (native OS dialog), set the output name/size/
quality, and watch progress stream in live while it crops and optimizes.

Usage:
    python app.py
Then open http://127.0.0.1:5000 (opens automatically).

Server mode (a phone or a small server on your network): set PR_DIR and the
page lets you upload photos instead of picking a folder, then download the
results as a zip. See "Run it on a phone or a server" in the README.

    PR_HOST   address to listen on (default 127.0.0.1; use 0.0.0.0 for the network)
    PR_PORT   port (default 5000; hosting tools that set PORT are honoured)
    PR_DIR    folder where uploads and results are kept (required with PR_HOST)
    PR_ALLOW  who may connect, comma-separated CIDRs
              (default: private networks only, 10/8, 172.16/12, 192.168/16)
    PR_MAX_MB biggest upload per conversion in MB (default 500)
    PR_KEEP_HOURS  how long finished jobs are kept (default 24)
"""

import io
import ipaddress
import json
import os
import re
import shutil
import sys
import time
import uuid
import webbrowser
import zipfile
from pathlib import Path
from threading import Timer

from flask import Flask, Response, abort, jsonify, render_template, request, send_file
from PIL import Image

import image_crop_optimize as core

# ---------- configuration ----------
HOST = os.environ.get("PR_HOST", "127.0.0.1")
PORT = int(os.environ.get("PR_PORT") or os.environ.get("PORT") or 5000)
LAN_MODE = HOST not in ("127.0.0.1", "localhost", "::1")
ROOT = Path(os.environ["PR_DIR"]).resolve() if os.environ.get("PR_DIR") else None
SERVER_MODE = ROOT is not None
MAX_MB = int(os.environ.get("PR_MAX_MB", "500"))
KEEP_SECONDS = int(os.environ.get("PR_KEEP_HOURS", "24")) * 3600
ALLOW = os.environ.get("PR_ALLOW", "10.0.0.0/8,172.16.0.0/12,192.168.0.0/16")


def _parse_nets(text):
    nets = []
    for part in text.split(","):
        part = part.strip()
        if part:
            nets.append(ipaddress.ip_network(part, strict=False))
    return nets


try:
    ALLOW_NETS = _parse_nets(ALLOW)
except ValueError as e:
    sys.exit(f"PR_ALLOW is not a valid list of networks: {e}")

if LAN_MODE and not SERVER_MODE:
    sys.exit("PR_HOST is set to a network address but PR_DIR is not. "
             "Set PR_DIR to the folder where uploads should be kept.")
if SERVER_MODE:
    if ROOT.parent == ROOT:
        sys.exit("PR_DIR must be a folder, not a drive root.")
    (ROOT / "jobs").mkdir(parents=True, exist_ok=True)

# A photo is at most this many pixels (a 100-megapixel camera is 11600x8700).
Image.MAX_IMAGE_PIXELS = 150_000_000

app = Flask(__name__)
if SERVER_MODE:
    app.config["MAX_CONTENT_LENGTH"] = MAX_MB * 1024 * 1024

JOB_RE = re.compile(r"^[0-9a-f]{32}$")


@app.before_request
def _guard():
    """In network mode only allow listed networks and plain IP/localhost Host headers."""
    if not LAN_MODE:
        return None
    try:
        ip = ipaddress.ip_address(request.remote_addr)
        if getattr(ip, "ipv4_mapped", None):
            ip = ip.ipv4_mapped
    except ValueError:
        abort(403)
    if not ip.is_loopback and not any(ip in n for n in ALLOW_NETS):
        abort(403)
    # Stops DNS-rebinding: the Host must be an IP address or localhost.
    host = request.host.rsplit(":", 1)[0].strip("[]")
    if host != "localhost":
        try:
            ipaddress.ip_address(host)
        except ValueError:
            abort(403)
    if request.method == "POST":
        origin = request.headers.get("Origin")
        if origin and origin.split("://", 1)[-1] != request.host:
            abort(403)
    return None


def _job_dir(job_id):
    if not SERVER_MODE or not JOB_RE.match(job_id or ""):
        abort(404)
    d = ROOT / "jobs" / job_id
    if not d.is_dir():
        abort(404)
    return d


def _cleanup_old_jobs():
    if not SERVER_MODE:
        return
    cutoff = time.time() - KEEP_SECONDS
    for d in (ROOT / "jobs").iterdir():
        try:
            if d.is_dir() and JOB_RE.match(d.name) and d.stat().st_mtime < cutoff:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass


@app.route("/")
def index():
    return render_template(
        "index.html",
        default_width=core.TARGET_WIDTH,
        default_height=core.TARGET_HEIGHT,
        default_quality=core.QUALITY,
        server_mode=SERVER_MODE,
        max_mb=MAX_MB,
        keep_hours=KEEP_SECONDS // 3600,
    )


@app.route("/api/browse-folder", methods=["POST"])
def browse_folder():
    """Opens a native folder-picker dialog on the machine running this server."""
    if SERVER_MODE:
        abort(404)
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    folder = filedialog.askdirectory(title="Select folder with original images")
    root.destroy()

    return jsonify({"folder": folder or None})


@app.route("/api/upload", methods=["POST"])
def upload():
    """Server mode: save the uploaded photos into a new private job folder."""
    if not SERVER_MODE:
        abort(404)
    _cleanup_old_jobs()
    files = request.files.getlist("files")
    if not files:
        return jsonify({"error": "No photos were sent."}), 400
    job_id = uuid.uuid4().hex
    src = ROOT / "jobs" / job_id / "source"
    src.mkdir(parents=True)
    saved, skipped, used = 0, 0, set()
    for f in files:
        base = Path((f.filename or "").replace("\\", "/")).name
        stem = re.sub(r"[^A-Za-z0-9._ -]+", "_", Path(base).stem).strip(" .") or "photo"
        ext = Path(base).suffix.lower()
        if ext not in core.SUPPORTED_EXTENSIONS:
            skipped += 1
            continue
        name, n = stem + ext, 1
        while name.lower() in used:  # two photos with the same name
            n += 1
            name = f"{stem}_{n}{ext}"
        used.add(name.lower())
        f.save(src / name)
        saved += 1
    if not saved:
        shutil.rmtree(ROOT / "jobs" / job_id, ignore_errors=True)
        return jsonify({"error": "None of those files are photos this tool can read "
                                 "(JPG, PNG, BMP, TIFF, WebP)."}), 400
    return jsonify({"job": job_id, "saved": saved, "skipped": skipped})


@app.route("/api/convert")
def convert():
    """Server-Sent Events stream of crop/optimize progress for one folder (or job)."""
    name = request.args.get("name", "").strip() or None

    def error_stream(message):
        def gen():
            yield f"data: {json.dumps({'type': 'fatal', 'error': message})}\n\n"
        return Response(gen(), mimetype="text/event-stream")

    if SERVER_MODE:
        job_id = request.args.get("job", "")
        if not JOB_RE.match(job_id) or not (ROOT / "jobs" / job_id / "source").is_dir():
            return error_stream("That upload is no longer on the server. Please upload the photos again.")
        folder = ROOT / "jobs" / job_id / "source"
    else:
        folder_raw = request.args.get("folder", "").strip()
        if not folder_raw:
            return error_stream("No folder selected.")
        folder = Path(folder_raw).expanduser()

    try:
        width = int(request.args.get("width", core.TARGET_WIDTH))
        height = int(request.args.get("height", core.TARGET_HEIGHT))
        quality = int(request.args.get("quality", core.QUALITY))
    except ValueError:
        return error_stream("Width, height, and quality must be numbers.")

    if width <= 0 or height <= 0:
        return error_stream("Width and height must be positive.")
    if SERVER_MODE and (width > 10000 or height > 10000):
        return error_stream("Width and height can be at most 10000 on this server.")
    if not (1 <= quality <= 95):
        return error_stream("Quality must be between 1 and 95.")

    if not folder.is_dir():
        return error_stream(f"Not a folder: {folder}")

    def generate():
        if SERVER_MODE:  # a second run on the same upload starts from clean results
            shutil.rmtree(folder / "optimized", ignore_errors=True)
        for event in core.process_folder_iter(folder, width, height, quality, name):
            if SERVER_MODE:  # never reveal server paths to the browser
                for key in ("output_dir", "folder"):
                    if key in event:
                        event[key] = "the results below"
            yield f"data: {json.dumps(event)}\n\n"

    return Response(generate(), mimetype="text/event-stream")


@app.route("/api/job/<job_id>/results")
def job_results(job_id):
    d = _job_dir(job_id) / "source" / "optimized"
    files = sorted(p.name for p in d.glob("*.jpg")) if d.is_dir() else []
    return jsonify({"files": files})


@app.route("/api/job/<job_id>/zip")
def job_zip(job_id):
    out = _job_dir(job_id) / "source" / "optimized"
    files = sorted(out.glob("*.jpg")) if out.is_dir() else []
    if not files:
        abort(404)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:  # JPEGs don't compress further
        for p in files:
            z.write(p, p.name)
    buf.seek(0)
    return send_file(buf, mimetype="application/zip", as_attachment=True,
                     download_name="photoready.zip")


@app.route("/files/<job_id>/<filename>")
def job_file(job_id, filename):
    out = _job_dir(job_id) / "source" / "optimized"
    p = (out / filename).resolve()
    if p.parent != out.resolve() or p.suffix.lower() != ".jpg" or not p.is_file():
        abort(404)
    return send_file(p, mimetype="image/jpeg")


@app.route("/api/job/<job_id>/delete", methods=["POST"])
def job_delete(job_id):
    shutil.rmtree(_job_dir(job_id), ignore_errors=True)
    return jsonify({"ok": True})


if __name__ == "__main__":
    _cleanup_old_jobs()
    if not LAN_MODE:
        Timer(1.0, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}")).start()
    else:
        print(f"PhotoReady server mode: listening on {HOST}:{PORT}, files in {ROOT}, "
              f"allowed networks: {ALLOW}")
    app.run(host=HOST, port=PORT, debug=False, threaded=True)
