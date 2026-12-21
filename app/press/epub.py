"""EPUB 3 (with an EPUB 2 NCX for older readers) from the shared Manuscript model.

Built from the same sections as the print interior, so the two editions cannot
disagree. Follows tools/make_epub.py's house style; it has its own writer because
uploaded manuscripts carry prologues, parts and untitled chapters that the
pipeline's "CHAPTER ONE" format does not.
"""
import datetime
import html
import re
import uuid
import zipfile

from .model import P, SCENE, CENTER
from .interior import copyright_lines

CSS = """body{font-family:Georgia,'Times New Roman',serif;line-height:1.5;margin:5%;}
h1,h2{font-weight:normal;text-align:center;}
h2.label{margin-top:3em;letter-spacing:.15em;text-transform:uppercase;font-size:.95em;}
h1.title{font-size:1.5em;margin:.3em 0 1.8em;}
h1.title.solo{margin-top:3em;}
p{margin:0;text-indent:1.3em;text-align:justify;}
p.first{text-indent:0;}
p.scene{text-align:center;text-indent:0;margin:1.4em 0;letter-spacing:.4em;}
p.center{text-align:center;text-indent:0;font-style:italic;margin:.5em 0;}
.center{text-align:center;}
.title-main{font-size:1.8em;margin-top:25%;}
.subtitle{font-style:italic;font-size:1.15em;margin-top:.6em;}
.author{margin-top:3em;letter-spacing:.2em;text-transform:uppercase;}
.cp{font-size:.8em;text-align:center;line-height:1.6;margin-top:20%;}
.cp p{text-indent:0;text-align:center;margin:.6em 0;}
.ded{font-style:italic;text-align:center;margin-top:35%;}
.part{text-align:center;margin-top:35%;}
img.cover{max-width:100%;height:auto;display:block;margin:0 auto;}"""


def _x(title, body):
    return ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n'
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="en">\n'
            f'<head><title>{html.escape(title)}</title><meta charset="utf-8"/>'
            '<link rel="stylesheet" type="text/css" href="style.css"/></head>\n'
            f'<body>\n{body}\n</body>\n</html>\n')


def _xml_inline(t):
    """Model markup is HTML-ish; make sure it is well-formed XHTML."""
    return t.replace("<br/>", "<br />").replace("&nbsp;", "&#160;")


def build_epub(ms, book, cover_jpg, out_path):
    e = html.escape
    isbn = "".join(ch for ch in book.ebook_isbn if ch.isdigit() or ch in "Xx")
    uid = f"urn:isbn:{isbn}" if isbn else f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_URL, book.title + '|' + book.author)}"
    items = []   # (id, href, content, media-type, in_spine, toc_label)
    items.append(("coverimg", "cover.jpg", ("FILE", cover_jpg), "image/jpeg", False, None))
    items.append(("coverpage", "cover.xhtml",
                  _x("Cover", '<div class="center"><img class="cover" src="cover.jpg" alt="Cover"/></div>'),
                  "application/xhtml+xml", True, None))
    tp = (f'<div class="center"><div class="title-main">{e(book.title)}</div>'
          + (f'<div class="subtitle">{e(book.subtitle)}</div>' if book.subtitle else "")
          + f'<div class="author">{e(book.author)}</div></div>')
    items.append(("titlepage", "title.xhtml", _x("Title Page", tp), "application/xhtml+xml", True, "Title Page"))
    cp = '<div class="cp">' + "".join(f"<p>{l}</p>" for l in copyright_lines(book)).replace(
        "First edition", "Ebook edition") + "</div>"
    items.append(("copyright", "copyright.xhtml", _x("Copyright", cp), "application/xhtml+xml", True, None))
    if book.dedication.strip():
        ded = "<br />".join(e(l) for l in book.dedication.strip().split("\n"))
        items.append(("dedication", "dedication.xhtml", _x("Dedication", f'<div class="ded">{ded}</div>'),
                      "application/xhtml+xml", True, None))

    for i, s in enumerate(ms.sections, 1):
        body = []
        if s.kind == "part":
            body.append(f'<div class="part"><h2 class="label">{e(s.label)}</h2>'
                        + (f'<h1 class="title">{_xml_inline(s.title)}</h1>' if s.title else "") + "</div>")
        else:
            if s.label:
                body.append(f'<h2 class="label">{e(s.label)}</h2>')
            if s.title:
                cls = "title" if s.label else "title solo"
                body.append(f'<h1 class="{cls}">{_xml_inline(s.title)}</h1>')
        first = True
        for k, t in s.paras:
            if k == SCENE:
                body.append('<p class="scene">* * *</p>')
                first = True
            elif k == CENTER:
                body.append(f'<p class="center">{_xml_inline(t)}</p>')
                first = True
            else:
                body.append(f'<p{" class=\"first\"" if first else ""}>{_xml_inline(t)}</p>')
                first = False
        label = html.unescape(s.toc_label) or f"Section {i}"
        label = re.sub(r"<[^>]+>", "", label)
        items.append((f"s{i}", f"section-{i}.xhtml", _x(label, "\n".join(body)),
                      "application/xhtml+xml", True, label))

    if book.bio.strip():
        bio = "".join(f'<p{" class=\"first\"" if j == 0 else ""}>{e(p.strip())}</p>'
                      for j, p in enumerate(x for x in book.bio.split("\n") if x.strip()))
        items.append(("about", "about.xhtml", _x("About the Author",
                      '<h1 class="title solo">About the Author</h1>' + bio),
                      "application/xhtml+xml", True, "About the Author"))

    navlis = "".join(f'<li><a href="{h}">{e(l)}</a></li>\n' for (_i, h, _c, _m, _s, l) in items if l)
    nav = ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n'
           '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="en">\n'
           '<head><title>Contents</title><meta charset="utf-8"/></head>\n<body>\n'
           f'<nav epub:type="toc" id="toc"><h1>Contents</h1>\n<ol>\n{navlis}</ol></nav>\n'
           '<nav epub:type="landmarks" hidden=""><ol>'
           '<li><a epub:type="cover" href="cover.xhtml">Cover</a></li>'
           f'<li><a epub:type="bodymatter" href="section-1.xhtml">Start</a></li></ol></nav>\n'
           '</body></html>\n')
    points = "".join(
        f'<navPoint id="np{n}" playOrder="{n}"><navLabel><text>{e(l)}</text></navLabel>'
        f'<content src="{h}"/></navPoint>\n'
        for n, (_i, h, _c, _m, _s, l) in enumerate((it for it in items if it[5]), 1))
    ncx = ('<?xml version="1.0" encoding="utf-8"?>\n<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">\n'
           f'<head><meta name="dtb:uid" content="{uid}"/></head>\n'
           f'<docTitle><text>{e(book.title)}</text></docTitle>\n<navMap>\n{points}</navMap>\n</ncx>\n')
    manifest = ['<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
                '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
                '<item id="css" href="style.css" media-type="text/css"/>']
    spine = []
    for (i, h, _c, mt, insp, _l) in items:
        props = ' properties="cover-image"' if i == "coverimg" else ""
        manifest.append(f'<item id="{i}" href="{h}" media-type="{mt}"{props}/>')
        if insp:
            spine.append(f'<itemref idref="{i}"/>')
    modified = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    desc = e(" ".join(book.blurb.split())[:1000])
    opf = ('<?xml version="1.0" encoding="utf-8"?>\n'
           '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid">\n'
           '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
           f'<dc:identifier id="bookid">{uid}</dc:identifier>\n'
           f'<dc:title>{e(book.title)}</dc:title>\n<dc:language>en</dc:language>\n'
           f'<dc:creator>{e(book.author)}</dc:creator>\n'
           f'<dc:publisher>{e(book.publisher or book.author)}</dc:publisher>\n'
           + (f'<dc:description>{desc}</dc:description>\n' if desc else "")
           + f'<meta property="dcterms:modified">{modified}</meta>\n'
           '<meta name="cover" content="coverimg"/>\n</metadata>\n'
           '<manifest>\n' + "\n".join(manifest) + '\n</manifest>\n'
           '<spine toc="ncx">\n' + "\n".join(spine) + '\n</spine>\n</package>\n')
    with zipfile.ZipFile(out_path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?>\n<container version="1.0" '
                   'xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
                   '<rootfiles><rootfile full-path="OEBPS/content.opf" '
                   'media-type="application/oebps-package+xml"/></rootfiles></container>\n',
                   compress_type=zipfile.ZIP_DEFLATED)
        for name, data in (("content.opf", opf), ("nav.xhtml", nav), ("toc.ncx", ncx), ("style.css", CSS)):
            z.writestr("OEBPS/" + name, data, compress_type=zipfile.ZIP_DEFLATED)
        for (_i, h, c, _m, _s, _l) in items:
            if isinstance(c, tuple):
                z.write(c[1], "OEBPS/" + h, compress_type=zipfile.ZIP_DEFLATED)
            else:
                z.writestr("OEBPS/" + h, c, compress_type=zipfile.ZIP_DEFLATED)
    return out_path
