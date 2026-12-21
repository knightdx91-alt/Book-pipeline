"""Make a stand-in for IngramSpark's emailed cover template, for tests.

Same geometry and colours as the real ones (measured from two templates used for accepted
uploads): a 15" x 12" page, three blue bleed panels anchored at the right edge, pink safe
areas inset 0.25" from the trim edges (0.0625" from the spine folds), and a white barcode box
with vector bars on the back panel. The file name follows the generator's pattern.
"""
import os

from reportlab.lib.colors import Color
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas

BLUE = Color(0.67, 0.88, 0.98)
PINK = Color(0.99, 0.91, 0.95)


def make(outdir, isbn, pages, spine, trim=(6.0, 9.0), paper="creme", name=None):
    tw, th = trim
    b = 0.125
    W, H = 15.0, 12.0
    fname = name or f"{isbn}-IngramSpark-PerfectBound-cover-template-{tw:g}x{th:g}-{pages}pp-{paper}.pdf"
    path = os.path.join(outdir, fname)
    c = canvas.Canvas(path, pagesize=(W * inch, H * inch))
    top = H                                  # panels hang from the top edge
    y = (top - (th + 2 * b)) * inch
    hh = (th + 2 * b) * inch
    front_x = W - (tw + b)
    spine_x = front_x - spine
    back_x = spine_x - (tw + b)

    def box(x, w, col, inset_top=0.0, inset_bot=0.0, ix0=0.0, ix1=0.0):
        c.setFillColor(col)
        c.rect((x + ix0) * inch, y + inset_bot * inch, (w - ix0 - ix1) * inch,
               hh - (inset_top + inset_bot) * inch, fill=1, stroke=0)

    for x, w in ((back_x, tw + b), (spine_x, spine), (front_x, tw + b)):
        box(x, w, BLUE)
    s = 0.25                                 # from the bleed edge; 0.125" from a fold
    box(back_x, tw + b, PINK, s, s, s, 0.125)
    box(spine_x, spine, PINK, s, s, 0.0625, 0.0625)
    box(front_x, tw + b, PINK, s, s, 0.125, s)
    # barcode box + bars
    bw, bh = 1.755, 1.0
    bx = spine_x - 0.314 - bw
    by = top - (th + 2 * b - 0.443)          # bottom of the box 0.443" above the bleed edge
    c.setFillColor(Color(1, 1, 1))
    c.rect(bx * inch, by * inch, bw * inch, bh * inch, fill=1, stroke=0)
    c.setFillColor(Color(0.14, 0.12, 0.13))
    x = bx + 0.08
    for i, d in enumerate(isbn * 4):
        wbar = 0.008 + 0.006 * (int(d) % 3)
        if i % 2 == 0:
            c.rect(x * inch, (by + 0.15) * inch, wbar * inch, 0.75 * inch, fill=1, stroke=0)
        x += wbar + 0.012
        if x > bx + bw - 0.1:
            break
    c.showPage()
    c.save()
    return path
