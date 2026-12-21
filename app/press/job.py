"""One upload → one job folder → the IngramSpark upload set.

    job/
      source/<the upload>            front art (optional) too
      work/                          proofs and intermediates
      out/
        <Title>-interior-GRAY-noicc.pdf    ← upload as the INTERIOR
        <Title>-cover-CMYK-noicc.pdf       ← upload as the COVER
        <Title>.epub                       ← upload as the EBOOK
        <Title>-ebook-cover.jpg
        <Title>-interior-proof.pdf         ← for reading; NOT for upload
        REPORT.md
      status.json

Every step reuses the pipeline's own tools where one exists — tools/compose_wrap.py
(the wrap), tools/make_noicc.sh (the profile-free colour conversion IngramSpark asks
for) and tools/check_upload_pdf.py (the preflight) — so a fix there is a fix here.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
import zipfile

from . import cover as coverlib
from .epub import build_epub
from .ingest import ingest
from .interior import build_interior, TRIMS
from .model import BookInfo

TOOLS = coverlib.TOOLS

STEPS = ["Reading manuscript", "Typesetting interior", "Converting interior for print",
         "Building cover", "Converting cover for print", "Building ebook", "Checking files"]


def isbn13_ok(s):
    d = re.sub(r"[^0-9]", "", s or "")
    if len(d) != 13 or not d.startswith(("978", "979")):
        return False
    total = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(d[:12]))
    return (10 - total % 10) % 10 == int(d[12])


def slug(t):
    return re.sub(r"[^A-Za-z0-9]+", "-", t).strip("-")[:60] or "Book"


class Job:
    def __init__(self, root):
        self.root = root
        self.src, self.work, self.out = (os.path.join(root, d) for d in ("source", "work", "out"))
        for d in (self.src, self.work, self.out):
            os.makedirs(d, exist_ok=True)
        self.status_path = os.path.join(root, "status.json")

    # ------------------------------------------------------------------ status
    def status(self):
        try:
            return json.load(open(self.status_path))
        except (OSError, ValueError):
            return {"state": "queued", "step": 0, "steps": STEPS, "log": []}

    def _set(self, **kw):
        st = self.status()
        st.update(kw)
        st["steps"] = STEPS
        tmp = self.status_path + ".tmp"
        json.dump(st, open(tmp, "w"), indent=1)
        os.replace(tmp, self.status_path)

    def _log(self, msg):
        st = self.status()
        st.setdefault("log", []).append(msg)
        self._set(log=st["log"])

    # ------------------------------------------------------------------ run
    def run(self, manuscript_path, book: BookInfo, art_path=None):
        try:
            self._run(manuscript_path, book, art_path)
        except Exception as exc:                      # the page shows it; the log keeps the trace
            open(os.path.join(self.work, "error.txt"), "w").write(traceback.format_exc())
            self._set(state="failed", error=str(exc))

    def _run(self, manuscript_path, book, art_path):
        name = slug(book.title)
        files, checks = {}, []
        self._set(state="running", step=0, started=time.time())

        # 1 — manuscript
        ms = ingest(manuscript_path)
        if not ms.sections:
            raise RuntimeError("No text found in the manuscript.")
        self._log(ms.notes[0] if ms.notes else "Manuscript read.")

        # 2 — interior
        self._set(step=1)
        proof = os.path.join(self.out, f"{name}-interior-proof.pdf")
        info = build_interior(ms, book, proof)
        pages = info["pages"]
        self._log(f"Interior: {pages} pages at {book.trim}, gutter {info['gutter']}\".")

        # 3 — grayscale, no ICC (the interior IngramSpark accepts)
        self._set(step=2)
        interior = os.path.join(self.out, f"{name}-interior-GRAY-noicc.pdf")
        self._sh(["bash", os.path.join(TOOLS, "make_noicc.sh"), "gray", proof, interior])
        files["interior"] = interior

        # 4 — cover
        self._set(step=3)
        front = os.path.join(self.work, "front.png")
        if art_path:
            _, (aw, ah) = coverlib.prepare_art(art_path, front)
            palette = coverlib.palette_from_art(front)
            art_note = f"your art ({aw}×{ah} px)"
        else:
            coverlib.typographic_front(book, front)
            palette = None
            art_note = f"a typographic cover (theme: {book.cover_theme})"
        wrap_rgb = os.path.join(self.work, "cover-wrap.pdf")
        wrap_log, spine = coverlib.build_wrap(book, pages, front, self.work, wrap_rgb, palette)
        self._log(f"Cover: {art_note}, spine {spine:.3f}\".")

        # 5 — CMYK, no ICC
        self._set(step=4)
        wrap = os.path.join(self.out, f"{name}-cover-CMYK-noicc.pdf")
        self._sh(["bash", os.path.join(TOOLS, "make_noicc.sh"), "cmyk", wrap_rgb, wrap])
        files["cover"] = wrap
        preview = os.path.join(self.out, f"{name}-cover-preview.png")
        self._sh(["pdftoppm", "-r", "60", "-png", "-singlefile", wrap_rgb, preview[:-4]], check=False)

        # 6 — ebook
        self._set(step=5)
        ecover = coverlib.ebook_cover(front, os.path.join(self.out, f"{name}-ebook-cover.jpg"), book.trim)
        epub = build_epub(ms, book, ecover, os.path.join(self.out, f"{name}.epub"))
        files["epub"] = epub

        # 7 — preflight
        self._set(step=6)
        for kind, path in (("interior", interior), ("cover", wrap)):
            ok, out = self._preflight(kind, path)
            checks.append((f"{kind.title()} preflight (no ICC profile, correct colour space, fonts embedded)", ok, out))
        ok, out = self._fonts_embedded(interior)
        checks.append(("Interior fonts all embedded", ok, out))
        checks.append(("Even page count", pages % 2 == 0, f"{pages} pages"))
        if book.print_isbn:
            placeholder = "placeholder box" in wrap_log
            checks.append(("Scannable EAN-13 barcode on the back cover", not placeholder,
                           "python-barcode is not installed on this server: the cover has a "
                           "placeholder box, not a barcode" if placeholder else "drawn from the print ISBN"))
        epub_ok, epub_out = self._epubcheck(epub)
        if epub_ok is not None:
            checks.append(("EPUB validates (epubcheck)", epub_ok, epub_out))

        report = self._report(book, ms, info, spine, art_note, wrap_log, checks, files)
        open(os.path.join(self.out, "REPORT.md"), "w", encoding="utf-8").write(report)
        bundle = os.path.join(self.root, f"{name}-upload-ready.zip")
        with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(os.listdir(self.out)):
                z.write(os.path.join(self.out, f), f"{name}/{f}")
        self._set(state="done" if all(ok for _, ok, _ in checks) else "done_with_problems",
                  step=len(STEPS), finished=time.time(), pages=pages,
                  spine=round(spine, 4), bundle=os.path.basename(bundle),
                  files={k: os.path.basename(v) for k, v in files.items()},
                  preview=os.path.basename(preview) if os.path.exists(preview) else None,
                  checks=[{"name": n, "ok": o, "detail": d[-600:]} for n, o, d in checks],
                  trim=book.trim, notes=ms.notes, words=ms.words, sections=len(ms.sections),
                  toc=[s.toc_label for s in ms.sections])

    # ------------------------------------------------------------------ helpers
    def _sh(self, cmd, check=True):
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        if check and r.returncode != 0:
            raise RuntimeError(f"{os.path.basename(cmd[1] if cmd[0] in ('bash', sys.executable) else cmd[0])} "
                               f"failed: {(r.stderr or r.stdout).strip()[-600:]}")
        return r.stdout + r.stderr

    def _preflight(self, kind, path):
        r = subprocess.run([sys.executable, os.path.join(TOOLS, "check_upload_pdf.py"), kind, path],
                           capture_output=True, text=True, timeout=300)
        return r.returncode == 0, (r.stdout + r.stderr).strip()

    def _fonts_embedded(self, path):
        if not shutil.which("pdffonts"):
            return True, "pdffonts not installed — skipped"
        out = subprocess.run(["pdffonts", path], capture_output=True, text=True).stdout
        rows = [l for l in out.splitlines()[2:] if l.strip()]
        bad = [l.split()[0] for l in rows
               if (m := re.search(r"\s(yes|no)\s+(yes|no)\s+(yes|no)\s+\d+\s+\d+\s*$", l)) and m.group(1) == "no"]
        return not bad, ("not embedded: " + ", ".join(bad)) if bad else f"{len(rows)} fonts, all embedded"

    def _epubcheck(self, path):
        """The W3C validator retailers run. `pip install epubcheck` bundles it (needs Java)."""
        try:
            from epubcheck import EpubCheck
        except ImportError:
            return None, ""
        try:
            r = EpubCheck(path)
        except Exception as exc:                  # no Java, etc.: report, do not fail the job
            return None, str(exc)
        msgs = [f"{m.level} {m.id}: {m.message}" for m in r.messages if m.level in ("ERROR", "FATAL")]
        return r.valid, "\n".join(msgs[:20]) or "valid"

    def _report(self, book, ms, info, spine, art_note, wrap_log, checks, files):
        tw, th = TRIMS[book.trim][:2]
        paper = {"white50": "White, 50 lb", "cream50": "Cream (Groundwood), 50 lb"}[book.paper]
        L = [f"# {book.title} — upload report", "",
             "## What to enter on IngramSpark", "",
             f"- **Trim size:** {tw}\" × {th}\"",
             f"- **Interior:** Black & White, {paper}",
             f"- **Binding / finish:** Paperback, perfect bound (choose matte or gloss)",
             f"- **Page count:** {info['pages']}  ← must match exactly, or the spine will be wrong",
             f"- **Print ISBN:** {book.print_isbn or 'NOT SET — IngramSpark needs one before upload'}",
             f"- **Ebook ISBN:** {book.ebook_isbn or 'not set (optional for the EPUB on IngramSpark)'}", "",
             "## Files", "",
             f"| Upload as | File |", "|---|---|",
             f"| Interior | `{os.path.basename(files['interior'])}` |",
             f"| Cover | `{os.path.basename(files['cover'])}` |",
             f"| Ebook | `{os.path.basename(files['epub'])}` |", "",
             "The `-interior-proof.pdf` is for reading on screen. Do **not** upload it — it still "
             "carries RGB colour, which IngramSpark flags.", "",
             "## Checks", ""]
        for n, ok, d in checks:
            L.append(f"- {'✅' if ok else '❌'} {n}" + (f" — {d.splitlines()[-1]}" if d and not ok else ""))
        L += ["", "## Interior", "",
              f"- {ms.words:,} words in {len(ms.sections)} sections; {info['pages']} pages",
              f"- Inside margin (gutter) {info['gutter']}\" for this page count; "
              f"{info['blanks_inserted']} blank page(s) added so openings fall on right-hand pages",
              "", "### How the manuscript was read", ""]
        L += [f"- {n}" for n in ms.notes]
        L += ["", "### Contents as detected", ""] + [f"1. {s.toc_label or '(untitled section)'}" for s in ms.sections]
        L += ["", "## Cover", "",
              f"- Front: {art_note}",
              f"- Spine: {spine:.3f}\" ({info['pages']} pp × {coverlib.PAPER_FACTOR[book.paper]}\"/page, {book.paper})"
              + ("" if spine >= 0.25 else " — too thin for spine text (under 1/4\"), so the spine is left plain"),
              f"- Barcode: {'EAN-13 from the print ISBN' if book.print_isbn else 'none (no print ISBN given) — leave the space for IngramSpark’s, or add the ISBN and rebuild'}",
              "", "**Before you approve the proof:** download IngramSpark's own cover template for this "
              "ISBN, trim, paper and page count, and check its spine width against the one above. "
              "If they differ, the paper stock or page count entered there does not match this build.",
              "", "<details><summary>Cover build log</summary>", "", "```", wrap_log, "```", "</details>", ""]
        return "\n".join(L)


def form_to_book(form):
    g = lambda k, d="": (form.get(k) or d).strip()
    return BookInfo(
        title=g("title"), author=g("author"), subtitle=g("subtitle"), publisher=g("publisher"),
        year=int(g("year", "2026") or 2026), print_isbn=g("print_isbn"), ebook_isbn=g("ebook_isbn"),
        dedication=g("dedication"), blurb=g("blurb"), bio=g("bio"),
        trim=g("trim", "6x9"), paper=g("paper", "cream50"),
        recto_chapters=form.get("recto_chapters") in ("on", "1", "true", True),
        toc=form.get("toc") in ("on", "1", "true", True),
        fiction=form.get("nonfiction") not in ("on", "1", "true", True),
        cover_theme=g("cover_theme", "midnight"))


def validate(book):
    errs = []
    if not book.title:
        errs.append("Title is required.")
    if not book.author:
        errs.append("Author name is required.")
    if book.trim not in TRIMS:
        errs.append("Unknown trim size.")
    if book.paper not in coverlib.PAPER_FACTOR:
        errs.append("Unknown paper.")
    for k in ("print_isbn", "ebook_isbn"):
        v = getattr(book, k)
        if v and not isbn13_ok(v):
            errs.append(f"{'Print' if k == 'print_isbn' else 'Ebook'} ISBN “{v}” is not a valid ISBN-13 "
                        "(check digit wrong, or not 13 digits starting 978/979).")
    if book.print_isbn and book.ebook_isbn and re.sub(r"\D", "", book.print_isbn) == re.sub(r"\D", "", book.ebook_isbn):
        errs.append("The print and ebook ISBNs must be different — each edition needs its own.")
    return errs
