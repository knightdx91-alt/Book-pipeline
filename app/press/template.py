"""Read IngramSpark's cover template PDF and hold the build to it.

IngramSpark's Cover Template Generator emails a one-page PDF (15" x 12" for a 6x9
paperback) made in InDesign. Its labels are outlined, so there is no text to read, but
the geometry is clean vector data:

  * three light-BLUE filled boxes, left to right: back panel + bleed, spine, front
    panel + bleed. Their union is the exact art box IngramSpark expects; the middle
    one's width is the authoritative spine.
  * PINK boxes inside them: the safe areas.
  * a WHITE box on the back panel holding IngramSpark's barcode as vector art.

The generator also names the file
    <ISBN>-IngramSpark-PerfectBound-cover-template-<trim>-<pages>pp-<paper>.pdf
which, when the author has not renamed it, says which ISBN, trim, page count and paper
it was made for — the strongest check there is that the template matches this book.

Measured from two real templates used for accepted uploads (6x9, 294 and 306 pp, creme).
"""
import os
import re

BLUE = (0.67, 0.88, 0.98)
PINK = (0.99, 0.91, 0.95)
NAME_RE = re.compile(r"(97[89]\d{10})-IngramSpark-([A-Za-z]+)-cover-template-([\d.]+x[\d.]+)-(\d+)pp-([A-Za-z]+)",
                     re.I)


class TemplateError(Exception):
    pass


def _near(c, ref, tol=0.06):
    return c is not None and len(c) == 3 and all(abs(a - b) <= tol for a, b in zip(c, ref))


def read(path, original_name=None):
    """→ dict with inches throughout (origin top-left, as the template is drawn)."""
    try:
        import pymupdf
    except ImportError:
        raise TemplateError("pymupdf is not installed on this server (pip install pymupdf)")
    try:
        doc = pymupdf.open(path)
    except Exception:
        raise TemplateError("That file is not a readable PDF.")
    if doc.page_count != 1:
        raise TemplateError("An IngramSpark cover template is a single page; this PDF has "
                            f"{doc.page_count}.")
    page = doc[0]
    rects = {"blue": [], "pink": [], "white": []}
    seen = set()
    for d in page.get_drawings():
        r, fill = d["rect"], d.get("fill")
        if r.width < 7 or r.height < 7 or fill is None:
            continue
        key = (round(r.x0), round(r.y0), round(r.x1), round(r.y1), tuple(round(c, 2) for c in fill))
        if key in seen:
            continue
        seen.add(key)
        box = tuple(v / 72 for v in (r.x0, r.y0, r.x1, r.y1))
        if _near(fill, BLUE):
            rects["blue"].append(box)
        elif _near(fill, PINK):
            rects["pink"].append(box)
        elif _near(fill, (1.0, 1.0, 1.0), 0.02):
            rects["white"].append(box)
    blue = sorted(b for b in rects["blue"] if b[3] - b[1] > 4)
    if len(blue) != 3:
        raise TemplateError("This does not look like an IngramSpark paperback cover template "
                            "(expected the three blue back / spine / front panels). Upload the PDF "
                            "exactly as IngramSpark emailed it — not an EPS, InDesign file, or a "
                            "cover that was already designed on top of it.")
    back, spine, front = blue
    bleed = 0.125
    t = {
        "path": path,
        "page_w": page.rect.width / 72, "page_h": page.rect.height / 72,
        "back": back, "spine_box": spine, "front": front,
        "art_box": (back[0], min(b[1] for b in blue), front[2], max(b[3] for b in blue)),
        "spine": round(spine[2] - spine[0], 4),
        "trim_w": round(front[2] - front[0] - bleed, 2),
        "trim_h": round(max(b[3] for b in blue) - min(b[1] for b in blue) - 2 * bleed, 2),
        "bleed": bleed,
        "barcode": None,
        "safe": sorted(p for p in rects["pink"] if p[3] - p[1] > 4),
        "name": {},
    }
    # IngramSpark's barcode box: a white box sitting on the back panel, barcode-sized
    for w in rects["white"]:
        bw, bh = w[2] - w[0], w[3] - w[1]
        if back[0] <= w[0] and w[2] <= back[2] and 1.2 <= bw <= 2.6 and 0.6 <= bh <= 1.6:
            t["barcode"] = w
            break
    m = NAME_RE.search(os.path.basename(original_name or path))
    if m:
        t["name"] = {"isbn": m.group(1), "binding": m.group(2), "trim": m.group(3).lower(),
                     "pages": int(m.group(4)), "paper": m.group(5).lower()}
    return t


def trim_key(t):
    """Template trim as one of interior.TRIMS keys' spelling, e.g. '6x9', '5.5x8.5'."""
    fmt = lambda v: ("%.3f" % v).rstrip("0").rstrip(".")
    return f"{fmt(t['trim_w'])}x{fmt(t['trim_h'])}"


def check(t, book, pages):
    """→ list of (ok, message). A failed item means the template and the build disagree:
    the cover must not be uploaded until one of them is regenerated."""
    out = []
    isbn = re.sub(r"\D", "", book.print_isbn or "")
    want_trim = book.trim
    got_trim = trim_key(t)
    out.append((got_trim == want_trim,
                f"Trim size: template {got_trim.replace('x', '″ × ')}″, book {want_trim.replace('x', '″ × ')}″"))
    n = t["name"]
    if n:
        out.append((n["pages"] == pages,
                    f"Page count: template made for {n['pages']} pages, interior has {pages}"
                    + ("" if n["pages"] == pages else " — generate a new template with "
                       f"{pages} pages (the spine depends on it)")))
        if isbn:
            out.append((n["isbn"] == isbn, f"ISBN: template {n['isbn']}, book {isbn}"))
        paper = "cream50" if n["paper"].startswith(("cre", "crm")) else "white50" if n["paper"].startswith("wh") else None
        if paper:
            out.append((paper == book.paper,
                        f"Paper: template {n['paper']}, book {'cream' if book.paper == 'cream50' else 'white'}"
                        + ("" if paper == book.paper else " — the paper changes the spine; make them match")))
        if n["binding"].lower() != "perfectbound":
            out.append((False, f"Binding: template is {n['binding']}; this app builds perfect-bound paperbacks"))
    else:
        # renamed file: judge the page count from the spine instead
        per_page = t["spine"] / pages if pages else 0
        plausible = 0.00205 <= per_page <= 0.00265
        implied = round(t["spine"] / 0.00225)
        out.append((plausible,
                    f"Spine {t['spine']:.3f}″ for {pages} pages"
                    + ("" if plausible else f" — that spine fits about {implied} pages, so the template "
                       "was probably made for a different page count")))
    if abs(t["spine"] - (t["spine_box"][2] - t["spine_box"][0])) > 0.002:
        out.append((False, "Spine box measurement is inconsistent"))
    return out


def overlay_barcode(wrap_pdf, t, barcode_cfg, out_pdf):
    """Copy IngramSpark's own barcode (vector) out of the template onto the wrap, into the
    box compose_wrap.py reserved for a barcode of the same size."""
    import pymupdf
    if not t["barcode"]:
        raise TemplateError("The template has no barcode box to copy.")
    wrap = pymupdf.open(wrap_pdf)
    page = wrap[0]
    H = page.rect.height
    bx0, by0, bx1, by1 = t["barcode"]
    bw, bh = bx1 - bx0, by1 - by0
    trim_w, bleed, safe = t["trim_w"], t["bleed"], barcode_cfg["safe"]
    # compose_wrap: bx = spine_x0 - SAFE - w (spine_x0 = BLEED + TRIM_W), by = BLEED + SAFE from the bottom
    x0 = (bleed + trim_w - safe - bw) * 72
    y_top = H - (bleed + safe + bh) * 72
    tpl = pymupdf.open(t["path"])
    page.show_pdf_page(pymupdf.Rect(x0, y_top, x0 + bw * 72, y_top + bh * 72), tpl, 0,
                       clip=pymupdf.Rect(bx0 * 72, by0 * 72, bx1 * 72, by1 * 72))
    wrap.save(out_pdf, garbage=3, deflate=True)
    return out_pdf


def alignment_proof(wrap_pdf, t, out_png, dpi=60):
    """The wrap with the template's lines drawn on it: the trim edge and spine folds in
    blue, the safe areas in pink. What an author checks before uploading: background
    out to every edge, and title, text and barcode inside the pink."""
    import pymupdf
    from PIL import Image, ImageDraw
    pix = pymupdf.open(wrap_pdf)[0].get_pixmap(dpi=dpi, alpha=False)
    im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    d = ImageDraw.Draw(im, "RGBA")
    ax, ay = t["art_box"][0], t["art_box"][1]
    px = lambda x, y: ((x - ax) * dpi, (y - ay) * dpi)
    w = max(2, dpi // 30)
    # safe areas
    for x0, y0, x1, y1 in t["safe"]:
        d.rectangle([*px(x0, y0), *px(x1, y1)], outline=(236, 72, 153, 255), width=w)
    # trim edge (the art box less the bleed) and the two spine folds
    b = t["bleed"]
    x0, y0, x1, y1 = t["art_box"]
    d.rectangle([*px(x0 + b, y0 + b), *px(x1 - b, y1 - b)], outline=(14, 165, 233, 255), width=w)
    for x in (t["spine_box"][0], t["spine_box"][2]):
        d.line([px(x, y0), px(x, y1)], fill=(14, 165, 233, 255), width=w)
    im.save(out_png)
    return out_png
