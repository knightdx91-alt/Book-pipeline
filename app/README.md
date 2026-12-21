# Press — manuscript in, IngramSpark upload set out

A small web app on top of the book pipeline. An author uploads a manuscript in whatever
format they have, fills in one form (title, author, ISBNs, trim, paper, back-cover copy,
optional front art), and gets back:

| File | Upload to IngramSpark as |
|---|---|
| `<Title>-interior-GRAY-noicc.pdf` | the **interior** — grayscale, no ICC profile, fonts embedded |
| `<Title>-cover-CMYK-noicc.pdf` | the **cover** — full wrap (back + spine + front), CMYK, no ICC, EAN-13 barcode |
| `<Title>.epub` | the **ebook** — EPUB 3, validated with epubcheck |
| `<Title>-ebook-cover.jpg` | ebook cover image for retailers that ask separately |
| `<Title>-interior-proof.pdf` | for reading on screen — **not** for upload |
| `REPORT.md` | what to type into IngramSpark, every check, and how the manuscript was read |

## Run it

```bash
pip install -r requirements.txt -r app/requirements.txt
sudo apt-get install pandoc ghostscript poppler-utils libreoffice-writer default-jre-headless
python3 app/server.py                     # → http://127.0.0.1:8080
python3 app/tests/smoke_test.py           # end-to-end check across five input formats
```

Settings (environment variables): `PORT`, `HOST` (`0.0.0.0` to serve beyond localhost),
`PRESS_DATA` (where job folders go; default `app/jobs/`), `PRESS_WORKERS` (parallel builds; default 2).

## What it reads

`.docx .doc .odt .rtf .pdf .epub .md .txt .html .pages .wpd .fb2 .rst .org .tex …` —
pandoc does most formats; LibreOffice converts the legacy word-processor ones (and RTF)
to .docx first; PDF goes through `pdftotext` with paragraph reconstruction (italics are
lost — the report tells the author to upload the Word file if they have it).

Chapters are found, in order of trust, from headings that say what they are ("Chapter 7",
"CHAPTER SEVEN: The Well", "Prologue", "Part Two"), then from Word's Heading styles,
then from bare numbers on their own line. The source's own title page, copyright page and
table of contents are recognised and dropped — the app builds correct ones. **Every guess
is listed in the report**, with the contents as detected, so the author can see what
happened before uploading anything.

## What the interior does

Trim 5×8, 5.25×8, 5.5×8.5 or 6×9; mirrored margins with a gutter that grows with page
count; half title, title page, copyright page, dedication, optional contents with real page
numbers; chapters open on a fresh page (optionally always a right-hand page); parts on a
right-hand page; running heads (author left, title right) and folios, none on front matter,
openers or blanks; widow/orphan control; smart quotes, em dashes, ellipses; an even page
count. Two passes, so blank-page insertion and contents page numbers are exact.

## What the cover does

With front art: the art fills the front panel, and the back and spine are colour-matched
to the art's spine-side edge. Without art: a typographic front cover in one of six themes.
Either way the wrap is built by the pipeline's own `tools/compose_wrap.py` (spine width
= pages × paper factor, EAN-13 from the print ISBN, back-cover copy and author block),
converted by `tools/make_noicc.sh` and preflighted by `tools/check_upload_pdf.py` — the
same tools the pipeline's own books ship with, so a fix there is a fix here. Spine text is
left off spines under ¼″, where IngramSpark's fold clearance leaves no room for it. With
IngramSpark's cover template uploaded (below), its measured spine replaces the estimate.

## IngramSpark's cover template

The spine on the first build is an estimate (page count × paper caliper). The authoritative
number is in the cover template IngramSpark generates for the exact book, and that needs the
final page count, so it is a second step. The job page lists the exact values to enter in
IngramSpark's Cover Template Generator (ISBN, Paperback / Perfect Bound, trim, Black & White
on the chosen paper, page count, PDF). It arrives by email. The author uploads it on the job
page, or on the first form if they already have it, and the whole set is rebuilt against it
in seconds.

`press/template.py` reads it from its vector geometry. Its labels are outlined, so there is no
text, but the three blue bleed panels (back / spine / front), the pink safe areas and the white
barcode box are clean shapes. The generator's file name
(`<ISBN>-IngramSpark-PerfectBound-cover-template-<trim>-<pages>pp-<paper>.pdf`) adds ISBN,
page count and paper.

- **Checked:** trim, page count, ISBN and paper must match the build. If any differs, the
  template is not used, a check fails, and the page says to make a new one (usually the page
  count changed). A renamed file falls back to judging the page count from the spine.
- **Used:** the wrap is built to the template's art box and its measured spine. That matches
  the tight full-bleed size IngramSpark accepts, not the 15″×12″ template page.
- **Barcode:** IngramSpark's own vector barcode is copied out of the template into a box that
  `compose_wrap.py` reserves (`barcode.reserve_only`). Or the author can choose to have one
  generated from the ISBN, with no price add-on.
- **Proof:** `-cover-on-template.png` draws the template's trim, folds and safe areas over
  the finished cover.

Geometry measured from two real templates used for accepted uploads. `tests/fake_template.py`
reproduces it for the tests, so no real ISBN ships in the repo.

## How it decides "ready"

A job is **done** only if every check passes: interior and cover preflight (no ICC profile,
right colour space), all fonts embedded, even page count, a scannable barcode (not the
placeholder box `compose_wrap.py` draws when `python-barcode` is missing) and epubcheck.
Anything else is **done with problems**, and the page says which.

## Not in this version

- **Images inside the manuscript** (maps, photos, illustrations) are left out — text-only interiors.
- **Hardcover** (case laminate / dust jacket): the pipeline has `tools/compose_jacket.py`; not wired in yet.
- **Colour interiors**, footnotes as footnotes (they are dropped, with a note), poetry layout.
- **Cover art generation.** It places art you supply or sets a typographic cover; it does not paint one.
- **Accounts, payment, storage limits.** It is a single-tenant tool: run it for yourself or
  behind your own login. Job folders are not cleaned up automatically.
- Paper stocks are the two the pipeline has verified against printed books (white 50#,
  cream 50#). Always compare the spine with IngramSpark's own cover template before approving.
