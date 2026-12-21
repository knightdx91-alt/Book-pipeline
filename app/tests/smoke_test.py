#!/usr/bin/env python3
"""End-to-end check of Press: generate a manuscript in several formats, run the full
job on each, and assert the upload set is complete and passes preflight.

    python3 app/tests/smoke_test.py            # exit 0 = every format produced a clean set
"""
import os
import random
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from press.ingest import ingest                      # noqa: E402
from press.job import Job, form_to_book, validate, isbn13_ok   # noqa: E402

WORDS = ("the a river light she he said nothing door old window cold morning held looked across "
         "into quiet again because never tomorrow house small hand voice dark").split()


def para(rng):
    s = []
    for _ in range(rng.randint(2, 6)):
        w = [rng.choice(WORDS) for _ in range(rng.randint(6, 18))]
        s.append(" ".join(w).capitalize() + rng.choice(".?!."))
    t = " ".join(s)
    if rng.random() < .3:
        t = f'"{t}" she said.'
    if rng.random() < .2:
        t = t.replace(" river ", " *river* ", 1)
    return t


def sample_markdown(chapters=14):
    rng = random.Random(7)
    out = ["The Test Book", "", "Copyright 2026. All rights reserved.", "",
           "Contents", "", "Prologue", "", *[f"Chapter {n}" for n in range(1, chapters + 1)], "",
           "Prologue", ""]
    out += [para(rng) + "\n" for _ in range(8)]
    for n in range(1, chapters + 1):
        if n == 1:
            out += ["Part One: Before", ""]
        out += [f"Chapter {n}", ""] + ([f"The {rng.choice(WORDS).title()}", ""] if n % 2 else [])
        for k in range(rng.randint(30, 45)):
            out.append(para(rng) + "\n")
            if k == 15:
                out.append("* * *\n")
    out += ["Epilogue", ""] + [para(rng) + "\n" for _ in range(5)]
    return "\n".join(out)


def template_cases(job, ms_path, book, st, td):
    """Rebuild against IngramSpark-style cover templates: matching, stale, renamed."""
    import fake_template
    import pymupdf
    from press.template import read
    bad = []
    pages, trim = st["pages"], tuple(float(v) for v in book.trim.split("x"))
    spine = round(pages * 0.00225, 3)
    isbn = "9781234567897"
    cases = [("matching", fake_template.make(td, isbn, pages, spine, trim), True),
             ("stale page count", fake_template.make(td, isbn, pages + 24, round((pages + 24) * 0.00225, 3), trim), False),
             ("renamed", fake_template.make(td, isbn, pages, spine, trim, name="my-template.pdf"), True)]
    for label, tpath, should_match in cases:
        job.save_inputs(ms_path, book, None, tpath, os.path.basename(tpath), True)
        job.run_saved()
        s2 = job.status()
        t = s2.get("template") or {}
        if bool(t.get("used")) != should_match:
            bad.append(f"template {label}: used={t.get('used')} state={s2['state']} {s2.get('error', '')}")
            continue
        if should_match:
            if s2["state"] != "done" or t.get("barcode") != "template" or not t.get("proof"):
                bad.append(f"template {label}: {s2['state']} {t}")
                continue
            w = pymupdf.open(os.path.join(job.out, s2["files"]["cover"]))[0].rect.width / 72
            want = read(tpath)["art_box"]
            if abs(w - (want[2] - want[0])) > 0.002:
                bad.append(f"template {label}: wrap {w:.4f}\" wide, template art box {want[2] - want[0]:.4f}\"")
                continue
        elif s2["state"] != "done_with_problems":
            bad.append(f"template {label}: a mismatched template must fail a check, got {s2['state']}")
            continue
        print(f"ok  template: {label:17} → {'built to it' if should_match else 'refused, check failed'}")
    return bad


def main():
    failures = []
    assert isbn13_ok("978-1-23456-789-7") and not isbn13_ok("978-1-23456-789-0")
    with tempfile.TemporaryDirectory() as td:
        md = os.path.join(td, "book.md")
        open(md, "w").write(sample_markdown())
        inputs = [md]
        for ext in ("docx", "odt", "epub"):
            out = os.path.join(td, f"book.{ext}")
            subprocess.run(["pandoc", md, "-o", out, "--metadata", "title=x"], check=True)
            inputs.append(out)
        txt = os.path.join(td, "book.txt")
        open(txt, "w").write(open(md).read().replace("\n\n", "\n"))
        inputs.append(txt)

        for i, path in enumerate(inputs):
            ext = os.path.splitext(path)[1]
            ms = ingest(path)
            labels = [s.label for s in ms.sections]
            want = ["Prologue", "Part One"] + [f"Chapter {n}" for n in range(1, 15)] + ["Epilogue"]
            if labels != want:
                failures.append(f"{ext}: structure {labels}")
                continue
            book = form_to_book({"title": "The Test Book", "author": "A. Tester",
                                 "print_isbn": "978-1-23456-789-7", "toc": "on",
                                 "trim": ["6x9", "5.5x8.5", "5x8"][i % 3],
                                 "paper": ["cream50", "white50"][i % 2],
                                 "recto_chapters": "on" if i % 2 else "",
                                 "blurb": "One line.\n\nA paragraph of *copy*.",
                                 "cover_theme": "ember"})
            assert not validate(book), validate(book)
            job = Job(os.path.join(td, f"job{i}"))
            job.run(path, book)
            st = job.status()
            if st["state"] != "done":
                bad = [c["name"] + ": " + c["detail"] for c in st.get("checks", []) if not c["ok"]]
                failures.append(f"{ext}: {st['state']} {st.get('error', '')} {bad}")
                continue
            for k in ("interior", "cover", "epub"):
                if not os.path.exists(os.path.join(job.out, st["files"][k])):
                    failures.append(f"{ext}: missing {k}")
            print(f"ok  {ext:6} {st['pages']:4} pp  spine {st['spine']:.3f}\"  {book.trim}  "
                  f"{len(st['checks'])} checks")
            if i == 0:
                failures += template_cases(job, path, book, st, td)
    if failures:
        print("\nFAILED:\n  " + "\n  ".join(failures))
        sys.exit(1)
    print("\nall formats produced a clean upload set")


if __name__ == "__main__":
    main()
