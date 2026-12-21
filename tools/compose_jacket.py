#!/usr/bin/env python3
"""
Compose a print-ready hardcover DUST JACKET for any book (author, 2026-11-01: "make sure we are able to
make it a full cover or jacket"). The jacketed twin of tools/compose_wrap.py, and the shared version of
the one-off books/sygl-book/delivery/cover/build_jacket.py.

    python3 tools/compose_jacket.py books/<slug>              # build from delivery/cover.yaml
    python3 tools/compose_jacket.py books/<slug> --estimate   # PROOF geometry before the template exists
    python3 tools/compose_jacket.py books/<slug> --out /tmp/jacket-proof.pdf
    python3 tools/compose_jacket.py books/<slug> --config other.yaml

Layout, left to right (all inside one bleed box):
    back flap | wrap | back panel | spine | front panel | wrap | front flap

It reads the SAME delivery/cover.yaml as compose_wrap.py (palette, fonts, styles, front art, spine text,
back-panel blocks, author block, barcode), plus a `jacket:` block:

    jacket:
      isbn: 979-...                 # the HARDCOVER ISBN (each edition has its own); EAN-13 on the back panel
      # geometry: copy these from IngramSpark's own "Dust Jacket Cover Template" for that ISBN.
      panel_width: 6.438            # one board panel (front or back), trim edge to fold
      panel_height: 9.25
      spine: 0.813
      flap: 3.25
      wrap: 0.25                    # the board-edge wrap between panel and flap
      bleed: 0.125
      page: {width: 24.0, height: 12.5, art_x: 2.5625, art_y: 0.5}   # optional: the template's full
                                    # document size and where the bleed box sits on it (IngramSpark
                                    # wants the PDF at the template's document size)
      front_flap: [{style: fpara, text: "..."}]   # flowed top-down; styles from `styles:`
      back_flap:  [{style: fpara, text: "..."}]   # e.g. ABOUT THE AUTHOR, ALSO BY

WHAT IT DOES NOT DO: design the front. The front art (with its title and author already on it, as the
ebook cover has) is placed over the front panel and its wrap, scale-to-fill, centre crop. The flaps, back
panel and spine are set on the palette background. Output is an RGB proof; convert for upload with
    bash tools/make_noicc.sh cmyk <jacket.pdf> <jacket-CMYK-noicc.pdf>

THE GEOMETRY MUST COME FROM INGRAMSPARK'S TEMPLATE FOR THE HARDCOVER ISBN. --estimate derives proof numbers
from the trim and page count (panel = trim + 0.438 x trim + 0.25; spine = pages x paper factor + 0.07) so
the design can be seen early; the PDF is then stamped "PROOF GEOMETRY" and must not be uploaded.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compose_wrap as cw  # noqa: E402  (shared fonts, styles, barcode, art fitting, defaults)
import yaml  # noqa: E402
from reportlab.lib.colors import Color  # noqa: E402
from reportlab.lib.units import inch  # noqa: E402
from reportlab.pdfgen import canvas as rl_canvas  # noqa: E402
from reportlab.platypus import Frame  # noqa: E402


def flow(c, blocks, styles, x, y, w, h, where, bookpath):
    items = []
    for i, blk in enumerate(blocks or []):
        st = blk.get("style")
        if st not in styles:
            sys.exit(f"ERROR: {where}[{i}] uses style '{st}', not defined under styles: {sorted(styles)}")
        items.append(cw.block_paragraph(blk, styles, bookpath))
    if not items:
        return
    Frame(x, y, w, h, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0,
          showBoundary=0).addFromList(items, c)
    if items:
        print(f"  WARNING: {len(items)} block(s) in {where} did not fit and were dropped.", file=sys.stderr)


def build(book_dir, out_path=None, estimate=False, config_path=None):
    book_dir = os.path.abspath(book_dir)
    cfg_path = config_path or os.path.join(book_dir, "delivery", "cover.yaml")
    if not os.path.exists(cfg_path):
        sys.exit(f"ERROR: no cover config at {cfg_path} (start from books/_template/delivery/cover.yaml)")
    cfg = cw.deep_merge(cw.DEFAULTS, yaml.safe_load(open(cfg_path, encoding="utf-8")) or {})
    jk = cfg.get("jacket") or {}

    def bookpath(p):
        return p if os.path.isabs(p) else os.path.join(book_dir, p)

    # ---- geometry --------------------------------------------------------------------------------
    trim = cfg["trim"]
    if estimate:
        pages = int(cw.require(cfg, "pages"))
        paper = cfg["paper"]
        factor = float(paper["factor"]) if paper.get("factor") is not None else \
            cw.PAPER_STOCKS[str(paper.get("stock", "cream50")).lower()]
        g = {"panel_width": float(trim["width"]) + 0.438, "panel_height": float(trim["height"]) + 0.25,
             "spine": round(pages * factor + 0.07, 3), "flap": 3.25, "wrap": 0.25, "bleed": 0.125}
    else:
        missing = [k for k in ("panel_width", "panel_height", "spine", "flap", "wrap") if jk.get(k) is None]
        if missing:
            sys.exit("ERROR: jacket geometry missing: " + ", ".join(missing) +
                     " — copy them from IngramSpark's Dust Jacket Cover Template for the hardcover ISBN, "
                     "or run with --estimate for a proof.")
        g = {k: float(jk[k]) for k in ("panel_width", "panel_height", "spine", "flap", "wrap")}
        g["bleed"] = float(jk.get("bleed", 0.125))
    PW, PH, SP, FL, WR, BL = (g[k] for k in ("panel_width", "panel_height", "spine", "flap", "wrap", "bleed"))
    SAFE = float(trim.get("safe", 0.375))
    art_w = 2 * FL + 2 * WR + 2 * PW + SP + 2 * BL
    art_h = PH + 2 * BL
    page = jk.get("page") or {}
    page_w = float(page.get("width", art_w)) if not estimate else art_w
    page_h = float(page.get("height", art_h)) if not estimate else art_h
    ox = float(page.get("art_x", 0)) if not estimate else 0.0
    oy = float(page.get("art_y", 0)) if not estimate else 0.0
    if page_w + 1e-6 < art_w + ox or page_h + 1e-6 < art_h + oy:
        sys.exit(f"ERROR: jacket.page ({page_w}x{page_h}) is smaller than the bleed box ({art_w:.3f}x{art_h:.3f}) at its offset")

    # x positions of each trim-edge panel, measured from the page origin
    x0 = ox + BL
    x_bflap = x0
    x_back = x_bflap + FL + WR
    x_spine = x_back + PW
    x_front = x_spine + SP
    x_fflap = x_front + PW + WR
    y0 = oy + BL

    isbn = jk.get("isbn") or (None if estimate else None)
    bc_cfg = cfg["barcode"]
    if bc_cfg.get("enabled", True) and not isbn and not estimate and not bc_cfg.get("reserve_only"):
        sys.exit("ERROR: jacket.isbn (the HARDCOVER ISBN) is required for the barcode, "
                 "or set barcode.enabled: false")
    if isbn:
        cw.isbn_digits(isbn)

    palette = cfg["palette"]
    fcfg = dict(cfg.get("fonts") or {})
    if fcfg.get("dir"):
        fcfg["dir"] = bookpath(fcfg["dir"])          # a book-relative fonts dir (e.g. delivery/fonts)
    fonts, font_dir = cw.register_fonts(fcfg)
    styles = {n: cw.make_style(n, s, fonts, palette) for n, s in (cfg.get("styles") or {}).items()}

    if out_path:
        out = os.path.abspath(out_path)
    else:
        name = (cfg["output"].get("name") or "COVER").replace("FULL-WRAP", "") or "COVER"
        out = os.path.join(bookpath(cfg["output"]["dir"]), f"{name.rstrip('-')}-hardcover-JACKET.pdf")
    os.makedirs(os.path.dirname(out), exist_ok=True)

    front_src = bookpath(cw.require(cfg, "front.art"))
    if not os.path.exists(front_src):
        sys.exit(f"ERROR: front art not found: {front_src}")

    c = rl_canvas.Canvas(out, pagesize=(page_w * inch, page_h * inch))
    meta = cfg.get("metadata") or {}
    c.setTitle((meta.get("title") or "") + " — dust jacket")
    c.setAuthor(meta.get("author") or "")
    if page_w > art_w or page_h > art_h:          # template margin outside the bleed box stays white
        c.setFillColor(Color(1, 1, 1))
        c.rect(0, 0, page_w * inch, page_h * inch, fill=1, stroke=0)
    c.setFillColor(cw.color_of(palette["bg"], palette))
    c.rect(ox * inch, oy * inch, art_w * inch, art_h * inch, fill=1, stroke=0)

    # optional background art behind everything except the front panel (back flap .. spine), and
    # behind the front flap; cover-fitted, so it survives geometry changes
    bg_cfg = cfg.get("background") or {}
    if bg_cfg.get("art"):
        bg_src = bookpath(bg_cfg["art"])
        if not os.path.exists(bg_src):
            sys.exit(f"ERROR: background.art not found: {bg_src}")
        for bx0, bwid in ((ox, x_front - ox), (x_front + PW + WR, ox + art_w - (x_front + PW + WR))):
            if bwid > 0:
                bfit, _ = cw.draw_cover_fit(c, bg_src, bx0, oy, bwid, art_h)
                cw._TMPS.append(bfit)

    # front art: front panel + its wrap, with the top/bottom bleed
    fit, art_stats = cw.draw_cover_fit(c, front_src, x_front, oy, PW + WR, art_h)
    cw._TMPS.append(fit)

    # spine, read top-to-bottom (shared with the paperback wrap: band, title runs, author)
    sp = cfg["spine"]
    cw.draw_spine(c, sp, fonts, palette, x_spine, SP, oy, art_h,
                  y0 + PH / 2 + float(sp["title_offset"]), y0 + SAFE + float(sp["author_offset"]))

    # back panel copy, clear of the barcode
    bw = float(bc_cfg["width"]) if bc_cfg.get("enabled", True) else 0.0
    bh = float(bc_cfg["height"]) if bc_cfg.get("enabled", True) else 0.0
    back_flow = [cw.block_paragraph(b, styles, bookpath) for b in (cfg["back"].get("blocks") or [])]
    if back_flow:
        left_over = cw.place_copy(c, back_flow, cfg["back"], palette, (x_back + SAFE) * inch,
                                  (y0 + SAFE + bh + 0.28) * inch, (PW - 2 * SAFE) * inch,
                                  (y0 + PH - SAFE) * inch)
        if left_over:
            print(f"  WARNING: {len(left_over)} back.blocks block(s) did not fit", file=sys.stderr)

    # flaps
    fpad = 0.32
    flow(c, jk.get("front_flap"), styles, (x_fflap + fpad) * inch, (y0 + 0.6) * inch,
         (FL - 2 * fpad) * inch, (PH - 1.35) * inch, "jacket.front_flap", bookpath)
    flow(c, jk.get("back_flap"), styles, (x_bflap + fpad) * inch, (y0 + 0.6) * inch,
         (FL - 2 * fpad) * inch, (PH - 1.35) * inch, "jacket.back_flap", bookpath)

    # EAN-13 of the hardcover ISBN, bottom-right of the back panel
    if bc_cfg.get("enabled", True):
        bx, by = (x_spine - SAFE - bw) * inch, (y0 + SAFE) * inch
        c.setFillColor(Color(1, 1, 1))
        c.rect(bx, by, bw * inch, bh * inch, fill=1, stroke=0)
        # barcode.reserve_only: a clear white box for a barcode placed afterwards (IngramSpark's own,
        # copied from its jacket template) -- the same switch as compose_wrap.py
        png = cw.render_ean13(isbn, os.path.dirname(out)) if isbn and not bc_cfg.get("reserve_only") else None
        if bc_cfg.get("reserve_only"):
            print(f"  barcode  box reserved ({bw}x{bh}\"), no bars drawn")
        elif png:
            px, py = float(bc_cfg["pad_x"]) * inch, float(bc_cfg["pad_y"]) * inch
            c.drawImage(png, bx + px, by + py, bw * inch - 2 * px, bh * inch - 2 * py,
                        preserveAspectRatio=True, anchor="c", mask=None)
            os.remove(png)
        else:
            c.setFillColor(Color(0.45, 0.45, 0.45))
            c.setFont(fonts["regular"], 7)
            c.drawCentredString(bx + bw * inch / 2, by + bh * inch / 2 - 3,
                                f"ISBN {isbn}" if isbn else "HARDCOVER ISBN — BARCODE HERE")

    if estimate:   # unmistakable on screen, so a proof is never uploaded
        c.saveState()
        c.setFillColor(Color(0.85, 0.1, 0.1, alpha=0.9))
        c.setFont(fonts["bold"], 11)
        c.drawCentredString((x_back + PW / 2) * inch, (y0 + PH - 0.25) * inch,
                            "PROOF GEOMETRY — replace with IngramSpark's jacket template numbers")
        c.restoreState()

    c.showPage()
    c.save()
    cw._cleanup_tmps()
    print(f"wrote {out}")
    print(f"  page     {page_w:.3f}\" x {page_h:.3f}\"   bleed box {art_w:.3f}\" x {art_h:.3f}\" at ({ox}, {oy})")
    print(f"  panels   flap {FL} | wrap {WR} | back {PW} | spine {SP} | front {PW} | wrap {WR} | flap {FL}"
          f"  (height {PH}, bleed {BL})" + ("   [ESTIMATE — proof only]" if estimate else ""))
    ppi = art_stats["effective_ppi"]
    print(f"  art ppi  {ppi} across the {PW + WR:.3f}\" front panel" + ("" if ppi >= 300 else
          "  [UNDER 300 — will print soft; supply larger art]"))
    return out


def main():
    ap = argparse.ArgumentParser(description="Build a hardcover dust jacket from delivery/cover.yaml.")
    ap.add_argument("book")
    ap.add_argument("--out")
    ap.add_argument("--config", help="cover config (default: <book>/delivery/cover.yaml)")
    ap.add_argument("--estimate", action="store_true", help="proof geometry from trim + pages (not for upload)")
    a = ap.parse_args()
    build(a.book, a.out, a.estimate, a.config)


if __name__ == "__main__":
    main()
