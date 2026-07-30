"""
PhotoReady web app.

Local Flask server that wraps image_crop_optimize.py with a browser UI:
choose the source folder (native OS dialog), set the output name/size/
quality, and watch progress stream in live while it crops and optimizes.

Usage:
    python app.py
Then open http://127.0.0.1:5000 (opens automatically).
"""

import json
import webbrowser
from pathlib import Path
from threading import Timer

from flask import Flask, Response, jsonify, render_template, request

import image_crop_optimize as core

app = Flask(__name__)


@app.route("/")
def index():
    return render_template(
        "index.html",
        default_width=core.TARGET_WIDTH,
        default_height=core.TARGET_HEIGHT,
        default_quality=core.QUALITY,
    )


@app.route("/api/browse-folder", methods=["POST"])
def browse_folder():
    """Opens a native folder-picker dialog on the machine running this server."""
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    folder = filedialog.askdirectory(title="Select folder with original images")
    root.destroy()

    return jsonify({"folder": folder or None})


@app.route("/api/convert")
def convert():
    """Server-Sent Events stream of crop/optimize progress for one folder."""
    folder_raw = request.args.get("folder", "").strip()
    name = request.args.get("name", "").strip() or None

    def error_stream(message):
        def gen():
            yield f"data: {json.dumps({'type': 'fatal', 'error': message})}\n\n"
        return Response(gen(), mimetype="text/event-stream")

    if not folder_raw:
        return error_stream("No folder selected.")

    try:
        width = int(request.args.get("width", core.TARGET_WIDTH))
        height = int(request.args.get("height", core.TARGET_HEIGHT))
        quality = int(request.args.get("quality", core.QUALITY))
    except ValueError:
        return error_stream("Width, height, and quality must be numbers.")

    if width <= 0 or height <= 0:
        return error_stream("Width and height must be positive.")
    if not (1 <= quality <= 95):
        return error_stream("Quality must be between 1 and 95.")

    folder = Path(folder_raw).expanduser()
    if not folder.is_dir():
        return error_stream(f"Not a folder: {folder}")

    def generate():
        for event in core.process_folder_iter(folder, width, height, quality, name):
            yield f"data: {json.dumps(event)}\n\n"

    return Response(generate(), mimetype="text/event-stream")


if __name__ == "__main__":
    Timer(1.0, lambda: webbrowser.open("http://127.0.0.1:5000")).start()
    app.run(host="127.0.0.1", port=5000, debug=False)
