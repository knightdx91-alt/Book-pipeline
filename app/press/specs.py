"""IngramSpark's print options: every standard trim, every paper/ink, and which
combinations each binding can actually be printed in.

Sources (both IngramSpark's own downloads):
  * Trim sizes matrix  — https://www.ingramspark.com/hubfs/downloads/trim-sizes.pdf
  * File Creation Guide — https://www.ingramspark.com/hubfs/downloads/file-creation-guide.pdf

IngramSpark changes these from time to time; if an author picks a combination that
IngramSpark then refuses, this table is what to update. The cover template IngramSpark
emails is the final word on geometry either way.

Spine thickness per page is only *known* for the two 50 lb papers (measured from
templates that were accepted for print). For every other paper, and for every hardcover,
the spine here is an estimate: the build is a proof until IngramSpark's own cover
template is uploaded and supplies the real numbers.
"""

# column order of every availability string below
PAPER_ORDER = ("gw38", "cream50", "white50", "white70", "color50", "color70", "premium70")

# key: (label, ink, per-page spine estimate, verified?, (min, max) pages paperback, (min, max) hardcover,
#       the paper's word in IngramSpark's template file name)
PAPERS = {
    "cream50":   ("Black & White — Creme 50 lb", "bw", 0.0025, True, (18, 1050), (18, 840), "creme"),
    "white50":   ("Black & White — White 50 lb", "bw", 0.002252, True, (18, 1200), (18, 840), "white"),
    "gw38":      ("Black & White — Groundwood 38 lb", "bw", 0.0022, False, (18, 900), (18, 840), "groundwood"),
    "white70":   ("Black & White — White 70 lb", "bw", 0.0032, False, (18, 900), (18, 840), "white"),
    "color50":   ("Standard Color — White 50 lb", "color", 0.002252, False, (18, 1200), (18, 840), "white"),
    "color70":   ("Standard Color — White 70 lb", "color", 0.0032, False, (18, 900), (18, 840), "white"),
    "premium70": ("Premium Color — White 70 lb", "color", 0.0032, False, (18, 900), (18, 840), "white"),
}

BINDINGS = {
    "paperback": "Paperback — Perfect Bound",
    "jacket": "Hardcover — Cloth with Dust Jacket",
}

# trim → (name, {binding: availability string over PAPER_ORDER})
_Y = "YYYYYYY"
TRIM_TABLE = [
    ("4x6", "", {"paperback": _Y}),
    ("4x7", "", {"paperback": ".YYYYYY"}),
    ("4.25x7", "", {"paperback": ".YYYYYY"}),
    ("4.37x7", "", {"paperback": "Y.YYYY."}),
    ("4.72x7.48", "", {"paperback": ".YYYYY."}),
    ("5x7", "", {"paperback": "YYYYYY."}),
    ("5x8", "", {"paperback": _Y, "jacket": "..YYYYY"}),
    ("5.06x7.81", "", {"paperback": "YYYYYY."}),
    ("5.25x8", "", {"paperback": "YYYYYY."}),
    ("5.5x7.5", "", {"paperback": "Y.YYYY."}),
    ("5.5x8.25", "", {"paperback": _Y}),
    ("5.5x8.38", "", {"paperback": "YY....."}),
    ("5.5x8.5", "Demy 8vo", {"paperback": _Y, "jacket": _Y}),
    ("5.83x8.27", "A5", {"paperback": "YYYYYY."}),
    ("6x9", "US Trade", {"paperback": _Y, "jacket": _Y}),
    ("6.14x9.21", "Royal 8vo", {"paperback": _Y, "jacket": _Y}),
    ("6.5x6.5", "", {"paperback": "..YYYYY"}),
    ("6.625x10.25", "", {"paperback": "..YYYYY"}),
    ("6.69x9.61", "Pinched Crown", {"paperback": "..YYYYY"}),
    ("7x10", "", {"paperback": "..YYYYY"}),
    ("7.44x9.69", "Crown 4vo", {"paperback": "..YYYY."}),
    ("7.5x9.25", "", {"paperback": "..YYYYY"}),
    ("8x8", "", {"paperback": "..YYYYY"}),
    ("8x10", "", {"paperback": "..YYYYY"}),
    ("8x10.88", "", {"paperback": "..YYYYY"}),
    ("8.25x10.75", "", {"paperback": "..YYYYY"}),
    ("8.25x11", "", {"paperback": "..YYYYY"}),
    ("8.268x11.693", "A4", {"paperback": "..YYYY."}),
    ("8.5x8.5", "", {"paperback": "..YYYYY"}),
    ("8.5x9", "", {"paperback": "..YYYYY"}),
    ("8.5x11", "US Letter", {"paperback": "..YYYYY"}),
    ("11x8.5", "Landscape", {"paperback": "......Y"}),
]
TRIM_ORDER = [k for k, _, _ in TRIM_TABLE]
TRIM_NAMES = {k: n for k, n, _ in TRIM_TABLE}
_AVAIL = {k: {b: {p for p, c in zip(PAPER_ORDER, s) if c == "Y"} for b, s in av.items()}
          for k, _, av in TRIM_TABLE}
# IngramSpark: 11 x 8.5 landscape is limited to 400 pages
_MAX_PAGES = {"11x8.5": 400}


def trim_size(key):
    w, h = key.split("x")
    return float(w), float(h)


def trim_label(key):
    w, h = key.split("x")
    name = TRIM_NAMES.get(key)
    return f"{w}″ × {h}″" + (f" ({name})" if name else "")


def available(trim, binding):
    """Papers this trim can be printed on in this binding (a set; empty = not offered)."""
    return _AVAIL.get(trim, {}).get(binding, set())


def availability():
    """{trim: {binding: [papers]}} — for the form's filtering."""
    return {t: {b: [p for p in PAPER_ORDER if p in ps] for b, ps in av.items()} for t, av in _AVAIL.items()}


def is_color(paper):
    return PAPERS[paper][1] == "color"


def verified(paper, binding):
    """Is the spine this app computes known to match IngramSpark's? Only the two 50 lb
    papers in paperback; everything else waits for the template."""
    return binding == "paperback" and PAPERS[paper][3]


def spine_estimate(pages, paper, binding):
    s = pages * PAPERS[paper][2]
    return s + 0.07 if binding == "jacket" else s   # the case boards add to a hardcover spine


def page_range(paper, binding, trim=None):
    lo, hi = PAPERS[paper][4 if binding == "paperback" else 5]
    return lo, min(hi, _MAX_PAGES.get(trim, hi))


def validate(trim, binding, paper):
    """→ list of problems with the combination (empty = IngramSpark prints it)."""
    if trim not in _AVAIL:
        return ["Unknown trim size."]
    if binding not in BINDINGS:
        return ["Unknown binding."]
    if paper not in PAPERS:
        return ["Unknown paper."]
    av = available(trim, binding)
    if not av:
        ok = [t for t in TRIM_ORDER if available(t, binding)]
        return [f"IngramSpark does not offer {BINDINGS[binding]} at {trim_label(trim)}. "
                f"Sizes it does: {', '.join(trim_label(t) for t in ok)}."]
    if paper not in av:
        return [f"IngramSpark does not print {trim_label(trim)} {BINDINGS[binding]} on "
                f"{PAPERS[paper][0]}. Available: {'; '.join(PAPERS[p][0] for p in PAPER_ORDER if p in av)}."]
    return []
