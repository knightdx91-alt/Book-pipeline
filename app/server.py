#!/usr/bin/env python3
"""Press — upload a manuscript, get the IngramSpark upload set back.

    python3 app/server.py                  # http://127.0.0.1:8080
    PORT=9000 PRESS_DATA=/srv/press python3 app/server.py

Each upload becomes a job folder under PRESS_DATA (default app/jobs/). The work runs
in a small background pool; the job page polls for progress.
"""
import os
import re
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor

from flask import (Flask, abort, jsonify, redirect, render_template, request,
                   send_from_directory, url_for)
from werkzeug.utils import secure_filename

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from press.cover import THEMES                                  # noqa: E402
from press.ingest import SUPPORTED                              # noqa: E402
from press import specs                                         # noqa: E402
from press.job import Job, form_to_book, validate               # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("PRESS_DATA", os.path.join(HERE, "jobs"))
ART_TYPES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"}
JOB_ID = re.compile(r"^[0-9a-f]{32}$")

FORM_OPTS = {
    "trims": [(k, specs.trim_label(k)) for k in specs.TRIM_ORDER],
    "papers": [(k, specs.PAPERS[k][0]) for k in specs.PAPER_ORDER],
    "bindings": list(specs.BINDINGS.items()),
    "avail": specs.availability(),
}

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 250 * 1024 * 1024
pool = ThreadPoolExecutor(max_workers=int(os.environ.get("PRESS_WORKERS", "2")))


def job_or_404(job_id):
    if not JOB_ID.match(job_id):
        abort(404)
    root = os.path.join(DATA, job_id)
    if not os.path.isdir(root):
        abort(404)
    return Job(root)


@app.get("/")
def index():
    return render_template("index.html", **FORM_OPTS, themes=THEMES,
                           accept=",".join(SUPPORTED), errors=[], form={})


@app.post("/build")
def build():
    form = request.form.to_dict()
    book = form_to_book(form)
    errors = validate(book)
    ms = request.files.get("manuscript")
    if not ms or not ms.filename:
        errors.append("Choose a manuscript file to upload.")
    elif os.path.splitext(ms.filename)[1].lower() not in SUPPORTED:
        errors.append(f"“{ms.filename}” is not a format this can read. Try: {', '.join(SUPPORTED)}")
    art = request.files.get("art")
    if art and art.filename and os.path.splitext(art.filename)[1].lower() not in ART_TYPES:
        errors.append("Cover art must be a JPG, PNG, TIFF or WebP image.")
    tfile = request.files.get("template")
    if tfile and tfile.filename and not tfile.filename.lower().endswith(".pdf"):
        errors.append("The IngramSpark cover template must be the PDF they emailed you.")
    if errors:
        return render_template("index.html", **FORM_OPTS, themes=THEMES,
                               accept=",".join(SUPPORTED), errors=errors, form=form), 400

    job_id = uuid.uuid4().hex
    job = Job(os.path.join(DATA, job_id))
    ms_path = os.path.join(job.src, secure_filename(ms.filename) or "manuscript" + os.path.splitext(ms.filename)[1])
    ms.save(ms_path)
    art_path = None
    if art and art.filename:
        art_path = os.path.join(job.src, "art-" + (secure_filename(art.filename) or "front.png"))
        art.save(art_path)
    t_path = t_name = None
    if tfile and tfile.filename:
        t_path, t_name = _save_template(job, tfile)
    job.save_inputs(ms_path, book, art_path, t_path, t_name,
                    form.get("template_barcode", "template") == "template")
    job._set(state="queued", step=0, title=book.title, log=[])
    pool.submit(job.run_saved)
    return redirect(url_for("job_page", job_id=job_id))


def _save_template(job, f):
    path = os.path.join(job.src, "ingramspark-cover-template.pdf")
    f.save(path)
    return path, f.filename        # the original name carries ISBN / trim / pages / paper


@app.post("/job/<job_id>/template")
def job_template(job_id):
    """Rebuild the whole set against IngramSpark's cover template (a few seconds)."""
    job = job_or_404(job_id)
    st = job.status()
    if st.get("state") in ("queued", "running"):
        return redirect(url_for("job_page", job_id=job_id))
    f = request.files.get("template")
    if not f or not f.filename.lower().endswith(".pdf"):
        abort(400, "Upload the cover template PDF IngramSpark emailed you.")
    m = job.inputs()
    t_path, t_name = _save_template(job, f)
    job.save_inputs(m["manuscript"], m["book"], m["art"], t_path, t_name,
                    request.form.get("template_barcode", "template") == "template")
    job._set(state="queued", step=0, log=[], checks=[], bundle=None)
    pool.submit(job.run_saved)
    return redirect(url_for("job_page", job_id=job_id))


@app.get("/job/<job_id>")
def job_page(job_id):
    job = job_or_404(job_id)
    return render_template("job.html", job_id=job_id, st=job.status())


@app.get("/job/<job_id>/status")
def job_status(job_id):
    return jsonify(job_or_404(job_id).status())


@app.get("/job/<job_id>/file/<path:name>")
def job_file(job_id, name):
    job = job_or_404(job_id)
    return send_from_directory(job.out, name, as_attachment=not name.endswith(".png"))


@app.get("/job/<job_id>/download")
def job_download(job_id):
    job = job_or_404(job_id)
    bundle = job.status().get("bundle")
    if not bundle:
        abort(404)
    return send_from_directory(job.root, bundle, as_attachment=True)


@app.errorhandler(413)
def too_big(_):
    return render_template("index.html", **FORM_OPTS, themes=THEMES, accept=",".join(SUPPORTED),
                           errors=["That upload is over 250 MB. Compress the cover art and try again."],
                           form={}), 413


if __name__ == "__main__":
    os.makedirs(DATA, exist_ok=True)
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8080")),
            debug=bool(os.environ.get("DEBUG")))
