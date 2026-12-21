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

DUST JACKET templates are read from the same colour code, following the layout in
IngramSpark's File Creation Guide: back flap | wrap | back panel | spine | front panel |
wrap | front flap, flaps 3.25", wraps 0.25", bleed 0.125". The blue boxes' union is the
art box; the two big pink safe boxes sit a fixed inset inside the back and front panels,
which gives the panel width and the spine. Every number is then cross-checked against the
art box's total width; a template that does not add up is refused rather than guessed at.
"""
import os
import re

from . import specs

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
    m = NAME_RE.search(os.path.basename(original_name or path))
    name = {}
    if m:
        name = {"isbn": m.group(1), "binding": m.group(2), "trim": m.group(3).lower(),
                "pages": int(m.group(4)), "paper": m.group(5).lower()}
    jacket_named = bool(name) and _binding_of(name["binding"]) == "jacket"
    if blue and (len(blue) != 3 or jacket_named):
        return _read_jacket(path, page, blue, rects, name)
    if len(blue) != 3:
        raise TemplateError("This does not look like an IngramSpark paperback cover template "
                            "(expected the three blue back / spine / front panels). Upload the PDF "
                            "exactly as IngramSpark emailed it — not an EPS, InDesign file, or a "
                            "cover that was already designed on top of it.")
    back, spine, front = blue
    bleed = 0.125
    t = {
        "kind": "paperback",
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
        "name": name,
    }
    # IngramSpark's barcode box: a white box sitting on the back panel, barcode-sized
    for w in rects["white"]:
        bw, bh = w[2] - w[0], w[3] - w[1]
        if back[0] <= w[0] and w[2] <= back[2] and 1.2 <= bw <= 2.6 and 0.6 <= bh <= 1.6:
            t["barcode"] = w
            break
    return t


FLAP, WRAP, BLEED = 3.25, 0.25, 0.125      # IngramSpark File Creation Guide, dust jackets


def _read_jacket(path, page, blue, rects, name):
    x0, y0 = min(b[0] for b in blue), min(b[1] for b in blue)
    x1, y1 = max(b[2] for b in blue), max(b[3] for b in blue)
    panels = sorted(p for p in rects["pink"] if p[2] - p[0] > 4.0 and p[3] - p[1] > 4)
    refuse = ("This template could not be read as an IngramSpark dust jacket ({why}). Upload the PDF "
              "exactly as IngramSpark emailed it. If it is a paperback template, set the binding to "
              "Paperback.")
    if len(panels) < 2:
        raise TemplateError(refuse.format(why="no back and front safe areas found"))
    back_p, front_p = panels[0], panels[-1]
    x_back = x0 + BLEED + FLAP + WRAP
    inset = back_p[0] - x_back
    if not 0 <= inset <= 0.5:
        raise TemplateError(refuse.format(why="the flaps are not the standard 3.25\""))
    x_spine = back_p[2] + inset
    x_front = front_p[0] - inset
    pw, sp = x_spine - x_back, x_front - x_spine
    total = 2 * (BLEED + FLAP + WRAP + pw) + sp
    if sp <= 0 or abs(total - (x1 - x0)) > 0.03 or abs((front_p[2] + inset) - (x_front + pw)) > 0.03:
        raise TemplateError(refuse.format(why="its panels do not add up to its art box"))
    t = {
        "kind": "jacket", "path": path,
        "page_w": page.rect.width / 72, "page_h": page.rect.height / 72,
        "art_box": (x0, y0, x1, y1),
        "spine_box": (x_spine, y0, x_front, y1),
        "back": (x_back, y0, x_spine, y1), "front": (x_front, y0, x_front + pw, y1),
        "folds": [x0 + BLEED + FLAP, x_back, x_spine, x_front, x_front + pw, x_front + pw + WRAP],
        "spine": round(sp, 4),
        "panel_width": round(pw, 4), "panel_height": round(y1 - y0 - 2 * BLEED, 4),
        "trim_w": None, "trim_h": None,
        "bleed": BLEED, "barcode": None,
        "safe": sorted(p for p in rects["pink"] if p[3] - p[1] > 4),
        "name": name,
    }
    t["jacket"] = {"panel_width": t["panel_width"], "panel_height": t["panel_height"],
                   "spine": t["spine"], "flap": FLAP, "wrap": WRAP, "bleed": BLEED}
    for w in rects["white"]:
        bw, bh = w[2] - w[0], w[3] - w[1]
        if x_back <= w[0] and w[2] <= x_spine and 1.2 <= bw <= 2.6 and 0.6 <= bh <= 1.6:
            t["barcode"] = w
            break
    return t


def _binding_of(word):
    w = word.lower()
    if "perfect" in w:
        return "paperback"
    if "jacket" in w or "dust" in w:
        return "jacket"
    return w


def _papers_for(word):
    """The papers a template file name's paper word can stand for."""
    w = word.lower()
    if w.startswith(("cre", "crm", "cream")):
        return {"cream50"}
    if w.startswith(("gro", "gw")):
        return {"gw38"}
    if w.startswith("prem"):
        return {"premium70"}
    if w.startswith(("col", "std")):
        return {"color50", "color70"}
    if w.startswith("wh"):
        return {"white50", "white70", "color50", "color70", "premium70"}
    return set()


def trim_key(t):
    """Template trim spelled like the specs keys, e.g. '6x9', '5.5x8.5'."""
    fmt = lambda v: ("%.3f" % v).rstrip("0").rstrip(".")
    return f"{fmt(t['trim_w'])}x{fmt(t['trim_h'])}"


def _same_trim(a, b):
    try:
        (aw, ah), (bw, bh) = specs.trim_size(a), specs.trim_size(b)
    except ValueError:
        return False
    return abs(aw - bw) <= 0.02 and abs(ah - bh) <= 0.02


def _show(key):
    return key.replace("x", "″ × ") + "″"


def check(t, book, pages):
    """→ list of (ok, message). A failed item means the template and the build disagree:
    the cover must not be uploaded until one of them is regenerated."""
    out = []
    isbn = re.sub(r"\D", "", book.print_isbn or "")
    n = t["name"]
    if t["kind"] != book.binding:
        out.append((False, f"Binding: this is a {specs.BINDINGS[t['kind']]} template, but the book is set "
                           f"to {specs.BINDINGS[book.binding]} — change one of them"))
    if t["kind"] == "paperback":
        got = trim_key(t)
        out.append((_same_trim(got, book.trim), f"Trim size: template {_show(got)}, book {_show(book.trim)}"))
    elif n:
        out.append((_same_trim(n["trim"], book.trim), f"Trim size: template {_show(n['trim'])}, book {_show(book.trim)}"))
    else:   # jacket panels run a little bigger than the trim (the boards' overhang)
        tw, th = specs.trim_size(book.trim)
        ok = 0.1 <= t["panel_width"] - tw <= 0.6 and 0.1 <= t["panel_height"] - th <= 0.5
        out.append((ok, f"Trim size: jacket panels {t['panel_width']:.3f}″ × {t['panel_height']:.3f}″ "
                        f"for a {_show(book.trim)} book" + ("" if ok else " — made for a different trim")))
    if n:
        out.append((n["pages"] == pages,
                    f"Page count: template made for {n['pages']} pages, interior has {pages}"
                    + ("" if n["pages"] == pages else " — generate a new template with "
                       f"{pages} pages (the spine depends on it)")))
        if isbn:
            out.append((n["isbn"] == isbn, f"ISBN: template {n['isbn']}, book {isbn}"))
        papers = _papers_for(n["paper"])
        if papers:
            out.append((book.paper in papers,
                        f"Paper: template {n['paper']}, book {specs.PAPERS[book.paper][0]}"
                        + ("" if book.paper in papers else " — the paper changes the spine; make them match")))
        if _binding_of(n["binding"]) not in specs.BINDINGS:
            out.append((False, f"Binding: template is {n['binding']}; this app builds "
                               + " and ".join(specs.BINDINGS.values())))
    elif specs.verified(book.paper, book.binding):
        # renamed file: judge the page count from the spine instead
        per_page = t["spine"] / pages if pages else 0
        plausible = 0.00205 <= per_page <= 0.00265
        implied = round(t["spine"] / 0.00225)
        out.append((plausible,
                    f"Spine {t['spine']:.3f}″ for {pages} pages"
                    + ("" if plausible else f" — that spine fits about {implied} pages, so the template "
                       "was probably made for a different page count")))
    else:
        est = specs.spine_estimate(pages, book.paper, book.binding)
        plausible = abs(t["spine"] - est) <= max(0.12, 0.3 * est)
        out.append((plausible, f"Spine {t['spine']:.3f}″ for {pages} pages on {specs.PAPERS[book.paper][0]}"
                               + ("" if plausible else f" — about {est:.2f}″ was expected; was the template "
                                  "made for this page count and paper?")))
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
    bleed, safe = t["bleed"], barcode_cfg["safe"]
    if t["kind"] == "jacket":
        # compose_jacket, at the template's own page size: bx = x_spine - SAFE - w, by = trim bottom + SAFE
        x0 = (t["spine_box"][0] - safe - bw) * 72
        y_top = (t["art_box"][3] - bleed - safe - bh) * 72
    else:
        # compose_wrap: bx = spine_x0 - SAFE - w (spine_x0 = BLEED + TRIM_W), by = BLEED + SAFE from the bottom
        x0 = (bleed + t["trim_w"] - safe - bw) * 72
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
    # a paperback wrap is cut to the art box; a jacket is made at the template's page size
    ax, ay = (0, 0) if t["kind"] == "jacket" else (t["art_box"][0], t["art_box"][1])
    px = lambda x, y: ((x - ax) * dpi, (y - ay) * dpi)
    w = max(2, dpi // 30)
    # safe areas
    for x0, y0, x1, y1 in t["safe"]:
        d.rectangle([*px(x0, y0), *px(x1, y1)], outline=(236, 72, 153, 255), width=w)
    # trim edge (the art box less the bleed) and the two spine folds
    b = t["bleed"]
    x0, y0, x1, y1 = t["art_box"]
    d.rectangle([*px(x0 + b, y0 + b), *px(x1 - b, y1 - b)], outline=(14, 165, 233, 255), width=w)
    for x in t.get("folds") or (t["spine_box"][0], t["spine_box"][2]):
        d.line([px(x, y0), px(x, y1)], fill=(14, 165, 233, 255), width=w)
    im.save(out_png)
    return out_png
