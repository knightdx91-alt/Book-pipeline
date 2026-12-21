"""The cover: front panel (the author's art, or a typographic cover made here), then the
full wrap — back + spine + front — built by the pipeline's own tools/compose_wrap.py, so
the app and the pipeline share one implementation of the IngramSpark geometry.

The spine width is pages × paper factor, which is why this runs AFTER the interior:
the interior's final page count is the input.
"""
import os
import re
import subprocess
import sys
import textwrap

import yaml
from PIL import Image, ImageDraw, ImageFont, ImageStat

from .interior import TRIMS, FONT_DIR
from . import specs

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS = os.path.join(ROOT, "tools")
BLEED = 0.125
PPI = 300

PAPER_FACTOR = {k: v[2] for k, v in specs.PAPERS.items()}   # inches per page (estimates but two)

# Typographic cover themes: (background, title, secondary, accent)
THEMES = {
    "midnight": ("#11151F", "#ECE6D6", "#B9B3A6", "#C9A25A"),
    "ember":    ("#2A1511", "#F4E7D4", "#D9C3A8", "#E08A3C"),
    "tide":     ("#0E2B30", "#E7F1EE", "#B5CCC7", "#86C3B8"),
    "forest":   ("#16231A", "#ECEBDD", "#BFC4AE", "#B9A15E"),
    "paper":    ("#EEE7D8", "#1C1A18", "#4A4540", "#8C3A2C"),
    "rose":     ("#3A1622", "#F6E8EA", "#DDBFC6", "#E7A4B2"),
}


def spine_inches(pages, paper, binding="paperback"):
    return specs.spine_estimate(pages, paper, binding)


def _font(name, size):
    return ImageFont.truetype(os.path.join(FONT_DIR, name), size)


def _wrap_to_width(draw, text, font, max_w):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def typographic_front(book, out_path):
    """A clean, type-only front cover at 300 ppi including the outer bleed. Not a
    substitute for designed art — the report says so — but a cover that prints."""
    tw, th = TRIMS[book.trim][:2]
    W, H = round((tw + BLEED) * PPI), round((th + 2 * BLEED) * PPI)
    bg, fg, fg2, accent = THEMES.get(book.cover_theme, THEMES["midnight"])
    im = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(im)
    safe = round((0.375 + BLEED) * PPI)
    left, right = safe - round(BLEED * PPI), W - safe        # the spine edge has no bleed
    max_w = right - left

    # Subtle frame: a thin inset rule in the accent colour
    inset = round(0.42 * PPI)
    d.rectangle([inset - round(BLEED * PPI), inset, W - inset, H - inset], outline=accent, width=4)

    # Title: largest size whose wrapped lines fit in 3 lines across the safe width
    title = book.title.strip()
    for size in range(330, 90, -6):
        f = _font("Gloock-Regular.ttf", size)
        lines = _wrap_to_width(d, title, f, max_w * 0.86)
        if len(lines) <= 3 and all(d.textlength(l, font=f) <= max_w * 0.86 for l in lines):
            break
    lh = round(size * 1.08)
    y = round(H * 0.22)
    cx = (left + right) // 2
    for l in lines:
        d.text((cx, y), l, font=f, fill=fg, anchor="mt")
        y += lh
    y += round(0.18 * PPI)
    d.line([cx - round(0.5 * PPI), y, cx + round(0.5 * PPI), y], fill=accent, width=6)
    y += round(0.22 * PPI)
    if book.subtitle:
        sf = _font("Lora-Italic.ttf", 64)
        for l in _wrap_to_width(d, book.subtitle, sf, max_w * 0.8):
            d.text((cx, y), l, font=sf, fill=fg2, anchor="mt")
            y += 84

    # Author, tracked capitals, near the foot
    name = book.author.upper()
    for asz in range(96, 40, -4):
        af = _font("Lora-Regular.ttf", asz)
        track = asz * 0.18
        width = sum(d.textlength(ch, font=af) for ch in name) + track * (len(name) - 1)
        if width <= max_w * 0.9:
            break
    x = cx - width / 2
    ay = H - round(1.35 * PPI)
    for ch in name:
        d.text((x, ay), ch, font=af, fill=fg, anchor="ls")
        x += d.textlength(ch, font=af) + track
    im.save(out_path, "PNG", dpi=(PPI, PPI))
    return out_path


def prepare_art(src, out_path):
    """Flatten whatever was uploaded (PNG with alpha, CMYK JPEG, WebP…) to RGB PNG."""
    im = Image.open(src)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bgim = Image.new("RGB", im.size, (255, 255, 255))
        bgim.paste(im, mask=im.split()[-1])
        im = bgim
    else:
        im = im.convert("RGB")
    im.save(out_path, "PNG")
    return out_path, im.size


def palette_from_art(path):
    """Sample the art's spine-side edge: the back panel and spine continue from it."""
    im = Image.open(path).convert("RGB")
    w, h = im.size
    edge = im.crop((0, 0, max(1, w // 12), h)).resize((1, 1), Image.LANCZOS).getpixel((0, 0))
    r, g, b = [int(c * 0.82) for c in edge]                     # a touch darker than the art
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    hexc = lambda c: "#%02X%02X%02X" % c
    if lum < 140:
        return dict(bg=hexc((r, g, b)), primary="#F2EEE6", secondary="#D6D0C4", accent="#E2C27A")
    return dict(bg=hexc((r, g, b)), primary="#16140F", secondary="#2E2A24", accent="#6B2A1F")


def ebook_cover(front_png, out_jpg, trim):
    """The front panel without its bleed, at a retailer-friendly 1800 px wide."""
    im = Image.open(front_png).convert("RGB")
    tw, th = TRIMS[trim][:2]
    target = tw / th
    w, h = im.size
    if w / h > target:
        nw = round(h * target)
        im = im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
    else:
        nh = round(w / target)
        im = im.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))
    im = im.resize((1800, round(1800 / target)), Image.LANCZOS)
    im.save(out_jpg, "JPEG", quality=92)
    return out_jpg


def build_wrap(book, pages, front_png, jobdir, out_pdf, palette=None, template=None,
               template_barcode=False):
    """Write a cover.yaml for compose_wrap.py and run it. → (stdout text, spine inches).

    With an IngramSpark `template` (press.template.read), its measured spine replaces the
    paper-factor estimate, and with `template_barcode` the barcode box is sized to the
    template's and left clear for IngramSpark's own barcode to be copied in."""
    spine = template["spine"] if template else spine_inches(pages, book.paper)
    cfg = _base_cfg(book, pages, front_png, spine, palette)
    cfg["paper"] = {"factor": spine / pages}
    if template_barcode and template and template.get("barcode"):
        bx0, by0, bx1, by1 = template["barcode"]
        cfg["barcode"] = {"enabled": True, "reserve_only": True,
                          "width": round(bx1 - bx0, 4), "height": round(by1 - by0, 4)}
    return _run_tool("compose_wrap.py", cfg, jobdir, out_pdf), spine


def _run_tool(tool, cfg, jobdir, out_pdf, *extra):
    cfg_path = os.path.join(jobdir, "cover.yaml")
    with open(cfg_path, "w", encoding="utf-8") as fh:
        yaml.safe_dump(cfg, fh, sort_keys=False, allow_unicode=True)
    r = subprocess.run([sys.executable, os.path.join(TOOLS, tool), jobdir,
                        "--config", cfg_path, "--out", out_pdf, *extra],
                       capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        raise RuntimeError(f"{tool} failed: " + (r.stderr or r.stdout).strip()[-800:])
    return (r.stdout + r.stderr).strip()


def _paras(text):
    return [p.strip() for p in re.split(r"\n\s*\n", (text or "").strip()) if p.strip()]


def _base_cfg(book, pages, front_png, spine, palette):
    tw, th = TRIMS[book.trim][:2]
    sp_pt = spine * 72
    pal = palette or dict(zip(("bg", "primary", "secondary", "accent"),
                              THEMES.get(book.cover_theme, THEMES["midnight"])))
    blurb = _paras(book.blurb)
    blocks = []
    for i, p in enumerate(blurb):
        style = "hook" if i == 0 and len(p) < 220 and len(blurb) > 1 else "para"
        blocks.append({"style": style, "text": _cover_markup(p)})
    if not blocks:
        blocks = [{"style": "hook", "text": _cover_markup(book.title)}]

    spine_cfg = {"title_color": "primary", "author_color": "secondary"}
    # IngramSpark keeps spine text 1/16" clear of each fold; under ~1/4" that leaves no
    # room for legible type, so a thin spine stays plain.
    if spine >= 0.25:
        title_size = max(6.0, min(16.0, (sp_pt - 9) * 0.9))
        avail = (th - 2 * 0.5) * 72 * 0.62
        width = lambda s: len(book.title) * s * 0.52
        while title_size > 6 and width(title_size) > avail:
            title_size -= 0.5
        spine_cfg.update(title=book.title, author=book.author,
                         title_size=round(title_size, 1),
                         author_size=round(max(6.0, min(11.0, (sp_pt - 9) * 0.75)), 1),
                         title_font="regular", author_font="italic")

    cfg = {
        "pages": pages,
        "isbn": book.print_isbn or None,
        "barcode": {"enabled": bool(book.print_isbn), "width": 1.9, "height": 1.1},
        "metadata": {"title": book.title, "author": book.author},
        "output": {"dir": ".", "name": "cover-wrap"},
        "trim": {"width": tw, "height": th, "bleed": BLEED, "safe": 0.375},
        "palette": pal,
        "front": {"art": front_png},
        "spine": spine_cfg,
        "fonts": {"dir": FONT_DIR, "regular": "Lora-Regular.ttf", "italic": "Lora-Italic.ttf",
                  "bold": "Lora-Bold.ttf", "bolditalic": "Lora-BoldItalic.ttf"},
        "styles": {
            "hook": {"font": "bolditalic", "size": 12, "leading": 16, "color": "primary",
                     "align": "center", "space_after": 14},
            "para": {"font": "regular", "size": 10, "leading": 14.5, "color": "secondary",
                     "align": "left", "space_after": 9},
        },
        "back": {"frame_gap": 0.28, "blocks": blocks},
    }
    if book.bio.strip():
        cfg["author_block"] = {"name": book.author, "bio": _cover_markup(book.bio.strip()[:400])}
    return cfg


def build_jacket(book, pages, front_png, jobdir, out_pdf, palette=None, template=None,
                 template_barcode=False):
    """A hardcover dust jacket through the pipeline's tools/compose_jacket.py.
    → (log, spine, geometry dict).

    Without an IngramSpark jacket template the geometry is compose_jacket's estimate and
    the PDF is stamped PROOF GEOMETRY — never an upload file. With one, every panel comes
    from the template and the PDF is made at the template's document size, the art where
    the template's blue box is (as IngramSpark's File Creation Guide asks)."""
    spine = template["spine"] if template else spine_inches(pages, book.paper, "jacket")
    cfg = _base_cfg(book, pages, front_png, spine, palette)
    tw, th = TRIMS[book.trim][:2]
    cfg["paper"] = {"factor": specs.PAPERS[book.paper][2]}
    cfg.pop("author_block", None)                 # the author's bio goes on the back flap
    flap_text = book.front_flap.strip() or book.blurb.strip()
    if book.front_flap.strip():
        back_blocks = cfg["back"]["blocks"]        # flap copy given separately: blurb stays on the back
    else:                                         # the blurb moved to the flap: a quiet back panel
        back_blocks = [{"style": "hook", "text": _cover_markup(book.title)},
                       {"style": "byline", "text": _cover_markup(book.author)}]
    cfg["back"]["blocks"] = back_blocks
    if not book.front_flap.strip():
        cfg["back"]["valign"] = "center"
    cfg["styles"]["byline"] = {"font": "italic", "size": 11, "leading": 15, "color": "secondary",
                               "align": "center"}
    cfg["styles"]["fpara"] = {"font": "regular", "size": 9.5, "leading": 13.5, "color": "secondary",
                              "align": "left", "space_after": 8}
    cfg["styles"]["fhead"] = {"font": "bold", "size": 8, "leading": 12, "color": "accent",
                              "align": "left", "space_after": 6}
    front_flap = [{"style": "fpara", "text": _cover_markup(p)} for p in _paras(flap_text)]
    back_flap = []
    if book.bio.strip():
        back_flap = [{"style": "fhead", "text": "ABOUT THE AUTHOR"}] + \
                    [{"style": "fpara", "text": _cover_markup(p)} for p in _paras(book.bio)]
    jk = {"isbn": book.print_isbn or None, "front_flap": front_flap, "back_flap": back_flap}
    extra = []
    if template:
        g = template["jacket"]
        jk.update(panel_width=g["panel_width"], panel_height=g["panel_height"], spine=g["spine"],
                  flap=g["flap"], wrap=g["wrap"], bleed=g["bleed"],
                  page={"width": template["page_w"], "height": template["page_h"],
                        "art_x": template["art_box"][0],
                        "art_y": round(template["page_h"] - template["art_box"][3], 4)})
    else:
        extra = ["--estimate"]
    cfg["jacket"] = jk
    cfg["barcode"] = dict(cfg["barcode"], enabled=bool(book.print_isbn) or bool(template_barcode))
    if template_barcode and template and template.get("barcode"):
        bx0, by0, bx1, by1 = template["barcode"]
        cfg["barcode"] = {"enabled": True, "reserve_only": True,
                          "width": round(bx1 - bx0, 4), "height": round(by1 - by0, 4)}
    log = _run_tool("compose_jacket.py", cfg, jobdir, out_pdf, *extra)
    geo = {}
    m = re.search(r"panels\s+flap ([\d.]+) \| wrap ([\d.]+) \| back ([\d.]+) \| spine ([\d.]+).*?height ([\d.]+), bleed ([\d.]+)", log)
    if m:
        geo = dict(zip(("flap", "wrap", "panel_width", "spine", "panel_height", "bleed"), map(float, m.groups())))
        spine = geo["spine"]
    return log, spine, geo


def _cover_markup(text):
    from html import escape
    t = escape(text, quote=False)
    t = re.sub(r"\*(.+?)\*", r"<i>\1</i>", t)
    return t.replace("\n", " ")
