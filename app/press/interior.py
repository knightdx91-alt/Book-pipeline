"""Typeset the print interior: a trade-paperback PDF ready for the no-ICC grayscale pass.

What a print interior needs that a reading copy does not:
  * mirrored margins — a wider INSIDE margin (the gutter) that grows with page count,
    so text does not disappear into the binding of a thick book
  * front matter in the conventional order: half title, blank, title page, copyright,
    dedication, contents — none of it carrying page numbers or running heads
  * chapters that open on a fresh page (optionally always on a right-hand page),
    with no running head on the opening page
  * running heads (author on the left page, title on the right) and folios
  * an EVEN page count — a printed book is leaves, and IngramSpark wants the count even
  * every font embedded (reportlab's unembedded Helvetica slot is aliased away — the
    lesson that cost a rejected upload, see tools/compose_wrap.py)

Two passes, deterministically: both page templates have the same frame width (the
gutter only moves the frame), so text flows identically on left and right pages and
pass 1's page positions are exact. Pass 2 inserts the blank pages a right-hand opener
needs, fills the contents page numbers and pads to an even count.
"""
import os

from reportlab.lib.enums import TA_JUSTIFY, TA_CENTER, TA_RIGHT, TA_LEFT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer,
                                PageBreak, Flowable, Table, TableStyle, KeepTogether)

from .model import P, SCENE, CENTER
from . import specs

FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")



def _body_size(w):
    """Body type for a page width: small for pocket sizes, a touch larger on big pages."""
    for limit, size, lead in ((4.5, 10.0, 13.4), (5.0, 10.5, 14.0), (5.5, 11.0, 14.7),
                              (6.0, 11.25, 15.2), (7.0, 11.5, 15.6)):
        if w < limit:
            return size, lead
    return 12.0, 16.4


# Every IngramSpark trim (press.specs). (width, height, body size, leading)
TRIMS = {k: (*specs.trim_size(k), *_body_size(specs.trim_size(k)[0])) for k in specs.TRIM_ORDER}

MAX_MEASURE = 5.0   # inches of text line; beyond ~70 characters a line reads poorly


def gutter_for(pages):
    """Inside margin in inches. IngramSpark's minimum is 0.5" plus binding allowance;
    thicker books curve more into the spine."""
    if pages < 150:
        return 0.75
    if pages < 400:
        return 0.85
    if pages < 600:
        return 0.95
    return 1.05


_FONTS_DONE = False


def register_fonts():
    global _FONTS_DONE
    if _FONTS_DONE:
        return
    reg = lambda n, f: pdfmetrics.registerFont(TTFont(n, os.path.join(FONT_DIR, f)))
    reg("Body", "CrimsonPro-Regular.ttf")
    reg("Body-It", "CrimsonPro-Italic.ttf")
    reg("Body-Bd", "CrimsonPro-Bold.ttf")
    reg("Display", "Gloock-Regular.ttf")
    pdfmetrics.registerFontFamily("Body", normal="Body", italic="Body-It",
                                  bold="Body-Bd", boldItalic="Body-Bd")
    # reportlab declares a Helvetica resource even when unused, NOT embedded; IngramSpark
    # preflight fails a file for an unembedded font, so point the slot at an embedded face.
    reg("Helvetica", "CrimsonPro-Regular.ttf")
    _FONTS_DONE = True


class Mark(Flowable):
    """Zero-size flowable that records which physical page it landed on."""
    def __init__(self, kind, key=None):
        super().__init__()
        self.kind, self.key = kind, key
        self.width = self.height = 0

    def wrap(self, *a):
        return 0, 0

    def draw(self):
        self.canv._doctemplate.marks.append((self.kind, self.key, self.canv.getPageNumber()))


class Doc(BaseDocTemplate):
    def __init__(self, path, book, trim, gutter, **kw):
        self.book, self.marks = book, []
        w, h = trim[0] * inch, trim[1] * inch
        self.trim_w, self.trim_h = w, h
        # IngramSpark's minimum margin is 0.5" on every side
        m_out = 0.5 if trim[0] < 5 else 0.6
        extra = trim[0] - gutter - m_out - MAX_MEASURE
        if extra > 0:                       # big pages: keep a readable line, centre the block
            m_out += extra / 2
            gutter += extra / 2
        self.m_out, self.m_top, self.m_bot = m_out * inch, 0.75 * inch, 0.75 * inch
        g = gutter * inch
        super().__init__(path, pagesize=(w, h), title=book.title, author=book.author,
                         creator="Press", **kw)
        fw, fh = w - g - self.m_out, h - self.m_top - self.m_bot
        recto = Frame(g, self.m_bot, fw, fh, id="r", leftPadding=0, rightPadding=0,
                      topPadding=0, bottomPadding=0)
        verso = Frame(self.m_out, self.m_bot, fw, fh, id="v", leftPadding=0, rightPadding=0,
                      topPadding=0, bottomPadding=0)
        self.addPageTemplates([PageTemplate("recto", [recto], onPageEnd=self._end),
                               PageTemplate("verso", [verso], onPageEnd=self._end)])
        self.body_start = None
        self.quiet = set()      # pages with no head or folio: front matter, blanks, openers
        self.no_head = set()

    def beforeDocument(self):
        self.canv._doctemplate = self

    def _end(self, canv, doc):
        page = canv.getPageNumber()
        # mirrored margins: the next page's template follows its parity
        self.handle_nextPageTemplate("verso" if (page + 1) % 2 == 0 else "recto")
        for kind, key, pg in self.marks:
            if pg != page:
                continue
            if kind == "body" and self.body_start is None:
                self.body_start = page
            if kind in ("front", "blank"):
                self.quiet.add(page)
            if kind == "opener":
                self.no_head.add(page)
        if page in self.quiet or self.body_start is None or page < self.body_start:
            return
        canv.saveState()
        canv.setFillGray(0)
        folio = str(page - self.body_start + 1)
        canv.setFont("Body", 10)
        canv.drawCentredString(self.trim_w / 2, 0.45 * inch, folio)
        if page not in self.no_head:
            head = (self.book.author if page % 2 == 0 else self.book.title).upper()
            canv.setFont("Body", 8.5)
            tw = pdfmetrics.stringWidth(head, "Body", 8.5) + 1.6 * (len(head) - 1)
            t = canv.beginText((self.trim_w - tw) / 2, self.trim_h - 0.5 * inch)
            t.setFont("Body", 8.5)
            t.setCharSpace(1.6)
            t.textOut(head)
            canv.drawText(t)
        canv.restoreState()


def styles(trim):
    size, lead = trim[2], trim[3]
    s = {}
    s["body"] = ParagraphStyle("body", fontName="Body", fontSize=size, leading=lead,
                               alignment=TA_JUSTIFY, firstLineIndent=0.25 * inch,
                               allowWidows=0, allowOrphans=0, hyphenationLang=None)
    s["first"] = ParagraphStyle("first", parent=s["body"], firstLineIndent=0)
    s["center"] = ParagraphStyle("center", parent=s["body"], alignment=TA_CENTER,
                                 firstLineIndent=0, fontName="Body-It", spaceBefore=4, spaceAfter=4)
    s["scene"] = ParagraphStyle("scene", parent=s["body"], alignment=TA_CENTER, firstLineIndent=0,
                                spaceBefore=lead * 0.6, spaceAfter=lead * 0.6)
    s["label"] = ParagraphStyle("label", fontName="Body", fontSize=10.5, leading=14,
                                alignment=TA_CENTER, spaceAfter=10)
    s["ctitle"] = ParagraphStyle("ctitle", fontName="Display", fontSize=21, leading=26,
                                 alignment=TA_CENTER, spaceAfter=6)
    s["half"] = ParagraphStyle("half", fontName="Display", fontSize=20, leading=26,
                               alignment=TA_CENTER)
    s["ttitle"] = ParagraphStyle("ttitle", fontName="Display", fontSize=32, leading=38,
                                 alignment=TA_CENTER)
    s["tsub"] = ParagraphStyle("tsub", fontName="Body-It", fontSize=14, leading=19,
                               alignment=TA_CENTER, spaceBefore=14)
    s["tauthor"] = ParagraphStyle("tauthor", fontName="Body", fontSize=13, leading=18,
                                  alignment=TA_CENTER)
    s["small"] = ParagraphStyle("small", fontName="Body", fontSize=8.5, leading=12,
                                alignment=TA_LEFT, spaceAfter=6)
    s["ded"] = ParagraphStyle("ded", fontName="Body-It", fontSize=12, leading=17,
                              alignment=TA_CENTER)
    s["toc"] = ParagraphStyle("toc", fontName="Body", fontSize=11, leading=15)
    s["tocn"] = ParagraphStyle("tocn", parent=s["toc"], alignment=TA_RIGHT)
    s["part"] = ParagraphStyle("part", fontName="Display", fontSize=24, leading=30,
                               alignment=TA_CENTER, spaceAfter=8)
    return s


def _spaced(text, track=0.18):
    return f'<font name="Body">{text.upper()}</font>'


def copyright_lines(book):
    from html import escape as e
    lines = [f"Copyright © {book.year} {e(book.author)}", "All rights reserved."]
    if book.fiction:
        lines.append("This is a work of fiction. Names, characters, places, and incidents are either "
                     "the product of the author’s imagination or are used fictitiously.")
    lines.append("No part of this book may be reproduced in any form or by any electronic or "
                 "mechanical means without written permission from the author, except for the use "
                 "of brief quotations in a book review.")
    if book.print_isbn:
        lines.append(f"ISBN {e(book.print_isbn)} (paperback)")
    if book.ebook_isbn:
        lines.append(f"ISBN {e(book.ebook_isbn)} (ebook)")
    if book.publisher:
        lines.append(e(book.publisher))
    lines.append("First edition")
    return lines


def story(ms, book, st, frame_h, blanks=frozenset(), toc_pages=None, pad=False):
    """Build the flowables. `blanks` = indexes of sections that need a blank page in
    front of them (from pass 1); `toc_pages` = folio for each section index."""
    from html import escape as e
    out = []

    def page(*flows, kind="front"):
        out.extend([Mark(kind), *flows, PageBreak()])

    # 1 half title, 2 blank, 3 title, 4 copyright
    page(Spacer(1, frame_h * 0.28), Paragraph(e(book.title), st["half"]))
    page(Spacer(1, 1), kind="blank")
    title_flows = [Spacer(1, frame_h * 0.22), Paragraph(e(book.title), st["ttitle"])]
    if book.subtitle:
        title_flows.append(Paragraph(e(book.subtitle), st["tsub"]))
    title_flows += [Spacer(1, frame_h * 0.12), Paragraph(e(book.author), st["tauthor"])]
    if book.publisher:
        title_flows += [Spacer(1, frame_h * 0.25), Paragraph(e(book.publisher), st["label"])]
    page(*title_flows)
    cp = [Paragraph(l, st["small"]) for l in copyright_lines(book)]
    cp_h = sum(p.wrap(st["small"].fontSize * 30, frame_h)[1] + 6 for p in cp)
    page(Spacer(1, max(0, frame_h - cp_h * 1.6 - 20)), *cp)
    # 5 dedication, 6 blank
    if book.dedication.strip():
        page(Spacer(1, frame_h * 0.25), *[Paragraph(e(x), st["ded"]) for x in book.dedication.strip().split("\n")])
        page(Spacer(1, 1), kind="blank")
    # contents on a recto, padded to end on a verso
    if book.toc:
        rows = [[Paragraph(e(s.toc_label), st["toc"]),
                 Paragraph(str((toc_pages or {}).get(i, "00")), st["tocn"])]
                for i, s in enumerate(ms.sections) if s.label or s.title]
        tbl = Table(rows, colWidths=["85%", "15%"])
        tbl.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0),
                                 ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                 ("VALIGN", (0, 0), (-1, -1), "BOTTOM")]))
        out.extend([Mark("front"), Spacer(1, frame_h * 0.08), Paragraph("Contents", st["ctitle"]),
                    Spacer(1, 18), tbl, Mark("front"), PageBreak()])
        out.append(Mark("toc_end"))
    # body
    first_body = True
    for i, s in enumerate(ms.sections):
        if i in blanks:
            out.extend([Mark("blank"), Spacer(1, 1), PageBreak()])
        out.append(Mark("opener", i))
        if first_body:
            out.append(Mark("body"))
            first_body = False
        if s.kind == "part":
            out.extend([Spacer(1, frame_h * 0.3), Paragraph(_spaced(e(s.label)), st["label"])])
            if s.title:
                out.append(Paragraph(s.title, st["part"]))
            for k, t in s.paras:
                out.append(Paragraph(t, st["center"]))
            out.append(PageBreak())
            continue
        head = [Spacer(1, frame_h * 0.17)]
        if s.label:
            head.append(Paragraph(_spaced(e(s.label)), st["label"]))
        if s.title:
            head.append(Paragraph(s.title, st["ctitle"]))
        head.append(Spacer(1, 28))
        out.extend(head)
        first = True
        for k, t in s.paras:
            if k == SCENE:
                out.append(Paragraph("*&nbsp;&nbsp;&nbsp;*&nbsp;&nbsp;&nbsp;*", st["scene"]))
                first = True
            elif k == CENTER:
                out.append(Paragraph(t, st["center"]))
                first = True
            else:
                out.append(Paragraph(t, st["first"] if first else st["body"]))
                first = False
        out.append(PageBreak())
    if book.bio.strip():
        out.extend([Mark("opener", "bio"), Spacer(1, frame_h * 0.17),
                    Paragraph("About the Author", st["ctitle"]), Spacer(1, 24)])
        out.extend(Paragraph(e(x.strip()), st["first"] if j == 0 else st["body"])
                   for j, x in enumerate(p for p in book.bio.split("\n") if p.strip()))
        out.append(PageBreak())
    if pad:
        out.extend([Mark("blank"), Spacer(1, 1)])
    # drop the trailing PageBreak so reportlab does not emit an empty last page
    while out and isinstance(out[-1], PageBreak):
        out.pop()
    return out


def _build(path, ms, book, trim, gutter, **kw):
    doc = Doc(path, book, trim, gutter)
    frame_h = trim[1] * inch - doc.m_top - doc.m_bot
    doc.build(story(ms, book, styles(trim), frame_h, **kw))
    return doc


def build_interior(ms, book, out_path):
    """→ dict(pages, gutter, trim, path)."""
    register_fonts()
    trim = TRIMS[book.trim]
    w, h, size = trim[:3]
    words_per_page = max(120, int(330 * (min(w - 1.45, MAX_MEASURE) * (h - 1.5)) / (4.55 * 7.5)
                                  * (11.5 / size) ** 2))
    gutter = gutter_for(ms.words // words_per_page + 12)

    # pass 1: where does everything land with no blanks?
    d1 = _build(out_path, ms, book, trim, gutter)
    if gutter_for(d1.page) != gutter:                   # estimate was in the wrong bracket
        gutter = gutter_for(d1.page)
        d1 = _build(out_path, ms, book, trim, gutter)
    starts = {key: pg for kind, key, pg in d1.marks if kind == "opener"}
    toc_end = next((pg for kind, _, pg in d1.marks if kind == "toc_end"), None)

    # the body opens on a recto; a "part" page and (optionally) every chapter do too
    blanks, shift = set(), 0
    for i, s in enumerate(ms.sections):
        pg = starts[i] + shift
        prev_part = i > 0 and ms.sections[i - 1].kind == "part"
        needs_recto = i == 0 or s.kind == "part" or prev_part or book.recto_chapters
        if needs_recto and pg % 2 == 0:
            blanks.add(i)
            shift += 1
    body_start = starts[0] + (1 if 0 in blanks else 0)
    shifted = {}
    sh = 0
    for i in range(len(ms.sections)):
        sh += 1 if i in blanks else 0
        shifted[i] = starts[i] + sh - body_start + 1
    total = d1.page + shift
    pad = total % 2 == 1

    d2 = _build(out_path, ms, book, trim, gutter, blanks=frozenset(blanks),
                toc_pages=shifted, pad=pad)
    return dict(path=out_path, pages=d2.page, gutter=gutter, trim=book.trim,
                blanks_inserted=len(blanks), body_start=d2.body_start)
