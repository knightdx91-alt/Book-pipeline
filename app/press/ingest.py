"""Any manuscript format in, one `Manuscript` out.

Every format is first converted to HTML (pandoc, with LibreOffice in front of it for
the legacy word-processor formats and pdftotext for PDF), because HTML keeps what
matters — paragraphs, headings, italics, scene breaks — without the escaping traps of
round-tripping through Markdown. The HTML is then read into blocks, and the chapter
structure is found from those blocks.

Structure detection, in order of trust:
  1. paragraphs/headings that SAY what they are: "Chapter 7", "CHAPTER SEVEN: The
     Well", "Ch. 7", "Prologue", "Epilogue", "Part Two" …
  2. the manuscript's own heading styles (Heading 1/2 in Word), when they repeat
  3. bare chapter numbers on a line of their own ("7", "VII"), when there are several
  4. nothing found: the whole text is one section, and the report says so.

Everything it guesses is written to `Manuscript.notes`, which the report shows the
author — a guess the author can see is a guess they can correct.
"""
import html
import os
import re
import shutil
import subprocess
import tempfile
from html.parser import HTMLParser

from .model import Manuscript, Section, P, SCENE, CENTER

PANDOC_IN = {
    ".docx": "docx", ".odt": "odt", ".rtf": "rtf", ".epub": "epub", ".html": "html",
    ".htm": "html", ".xhtml": "html", ".fb2": "fb2", ".md": "markdown+smart",
    ".markdown": "markdown+smart", ".txt": "markdown+smart", ".text": "markdown+smart",
    ".rst": "rst", ".org": "org", ".tex": "latex", ".textile": "textile",
}
LIBREOFFICE_IN = {".doc", ".docm", ".dotx", ".dot", ".wpd", ".wps", ".pages", ".sxw", ".abw"}
SUPPORTED = sorted(set(PANDOC_IN) | LIBREOFFICE_IN | {".pdf"})


class IngestError(Exception):
    pass


# ----------------------------------------------------------------------------- convert

def _run(cmd, timeout=300):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise IngestError(f"{cmd[0]} is not installed on this server")
    except subprocess.TimeoutExpired:
        raise IngestError(f"{cmd[0]} took too long converting the file")
    if r.returncode != 0:
        raise IngestError(f"{cmd[0]} could not read the file: {r.stderr.strip()[:400]}")
    return r.stdout


def _prepare_plain_text(path, workdir, notes):
    """A .txt where every paragraph is one line with no blank line between them is
    the most common plain-text export. Markdown would glue those lines into one
    paragraph, so put the blank lines in first."""
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [l for l in text.split("\n")]
    nonblank = sum(1 for l in lines if l.strip())
    blank = len(lines) - nonblank
    if nonblank > 20 and blank < nonblank * 0.2:
        text = "\n\n".join(l for l in lines if l.strip())
        notes.append("Plain text had one paragraph per line — treated every line as a paragraph.")
    out = os.path.join(workdir, "prepared.md")
    open(out, "w", encoding="utf-8").write(text)
    return out


def _pdf_to_text(path, workdir, notes):
    """Best effort. A PDF has lines, not paragraphs; rebuild paragraphs from line
    lengths and punctuation, and drop the page numbers and running heads."""
    txt = _run(["pdftotext", "-enc", "UTF-8", path, "-"])
    pages = txt.split("\f")
    # running heads/feet: a short line that recurs on many pages
    from collections import Counter
    edge = Counter()
    for pg in pages:
        ls = [l.strip() for l in pg.split("\n") if l.strip()]
        for l in ls[:2] + ls[-2:]:
            if len(l) < 60:
                edge[re.sub(r"\d+", "#", l)] += 1
    recurring = {k for k, n in edge.items() if n >= max(3, len(pages) // 4)}
    lines = []
    for pg in pages:
        for l in pg.split("\n"):
            s = l.strip()
            if re.fullmatch(r"[-–—\s]*\d{1,4}[-–—\s]*", s) or re.sub(r"\d+", "#", s) in recurring:
                continue
            lines.append(s)
        lines.append("")
    lengths = sorted(len(l) for l in lines if l)
    typical = lengths[int(len(lengths) * 0.8)] if lengths else 70
    paras, cur = [], []
    for i, l in enumerate(lines):
        if not l:
            continue
        if classify("p", html.escape(l)):           # a chapter/part heading is always its own line
            if cur:
                paras.append(" ".join(cur))
            # a contents line carries a trailing page number; a heading ("CHAPTER 12") does not
            stripped = re.sub(r"\s+\d{1,4}$", "", l)
            paras.append(stripped if len(stripped.split()) >= 3 and classify("p", html.escape(stripped)) else l)
            cur = []
            continue
        cur.append(l)
        nxt = next((x for x in lines[i + 1:] if x), "")
        short = len(l) < typical * 0.8
        ends = bool(re.search(r"[.!?…\"”’:)\]]$", l))
        if short and (ends or not nxt or nxt[:1].isupper() or nxt[:1] in "\"“‘'"):
            paras.append(" ".join(cur))
            cur = []
    if cur:
        paras.append(" ".join(cur))
    text = "\n\n".join(re.sub(r"(\w)- (\w)", r"\1\2", p) for p in paras)
    out = os.path.join(workdir, "from-pdf.md")
    open(out, "w", encoding="utf-8").write(text)
    notes.append("PDF input: paragraphs were rebuilt from line breaks and page numbers removed. "
                 "Italics are lost in PDF text extraction — upload the Word or text file if you have it.")
    return out


def to_html(path, workdir, notes):
    ext = os.path.splitext(path)[1].lower()
    # pandoc's RTF reader drops characters after some \u escapes; LibreOffice reads RTF faithfully
    if ext in LIBREOFFICE_IN or (ext == ".rtf" and (shutil.which("soffice") or shutil.which("libreoffice"))):
        soffice = shutil.which("soffice") or shutil.which("libreoffice")
        if not soffice:
            raise IngestError("LibreOffice is needed for " + ext + " files and is not installed")
        _run([soffice, "--headless", "--convert-to", "docx", "--outdir", workdir, path], timeout=600)
        path = os.path.join(workdir, os.path.splitext(os.path.basename(path))[0] + ".docx")
        if not os.path.exists(path):
            raise IngestError("LibreOffice could not convert the file")
        notes.append(f"Converted {ext} to .docx with LibreOffice first.")
        ext = ".docx"
    if ext == ".pdf":
        path, ext = _pdf_to_text(path, workdir, notes), ".md"
    elif ext in (".txt", ".text"):
        path = _prepare_plain_text(path, workdir, notes)
    if ext not in PANDOC_IN:
        raise IngestError(f"Unsupported file type {ext or '(none)'}. Supported: {', '.join(SUPPORTED)}")
    return _run(["pandoc", "-f", PANDOC_IN[ext], "-t", "html5", "--wrap=none", path])


# ----------------------------------------------------------------------------- html → blocks

class _Blocks(HTMLParser):
    """Flatten pandoc's HTML into [(tag, inline_markup)] with tag in h1..h6, p, hr."""
    BLOCK = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "dt", "dd", "pre"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks, self.cur, self.tag = [], None, None
        self.skip = 0          # inside footnotes / nav / script / style
        self.images = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style", "nav", "head") or (
                tag in ("section", "aside", "div") and ("footnotes" in (a.get("class") or "")
                                                        or a.get("role") == "doc-endnotes")):
            self.skip += 1
            return
        if self.skip:
            return
        if tag == "hr":
            self._flush()
            self.blocks.append(("hr", ""))
        elif tag in self.BLOCK:
            self._flush()
            self.cur, self.tag = [], tag
        elif tag in ("em", "i", "cite", "var"):
            self._put("<i>")
        elif tag in ("strong", "b"):
            self._put("<b>")
        elif tag == "br":
            self._put("<br/>")
        elif tag == "img":
            self.images += 1
        elif tag == "sup" and "footnote" in (a.get("class") or "") + (a.get("role") or ""):
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "nav", "head", "section", "aside", "div", "sup") and self.skip:
            self.skip -= 1
            return
        if self.skip:
            return
        if tag in ("em", "i", "cite", "var"):
            self._put("</i>")
        elif tag in ("strong", "b"):
            self._put("</b>")
        elif tag in self.BLOCK:
            self._flush()

    def handle_data(self, data):
        if self.skip:
            return
        if self.cur is None:
            if not data.strip():
                return
            self.cur, self.tag = [], "p"
        self._put(html.escape(data, quote=False))

    def _put(self, s):
        if self.cur is None:
            self.cur, self.tag = [], "p"
        self.cur.append(s)

    def _flush(self):
        if self.cur is not None:
            text = re.sub(r"\s+", " ", "".join(self.cur)).strip()
            text = re.sub(r"(<br/>\s*)+$", "", text)
            if re.sub(r"<[^>]+>", "", text).strip():
                self.blocks.append((self.tag, _tidy(text)))
        self.cur, self.tag = None, None

    def close(self):
        super().close()
        self._flush()


def _tidy(t):
    t = re.sub(r"<i>(\s*)</i>|<b>(\s*)</b>", r"\1\2", t)
    t = re.sub(r"</i>(\s*)<i>", r"\1", t)
    t = re.sub(r"</b>(\s*)<b>", r"\1", t)
    return smart_quotes(t)


def smart_quotes(t):
    t = re.sub(r'(^|[\s(\[—–-]|<[ib]>|<br/>)"', "\\1“", t)
    t = t.replace('"', "”")
    t = re.sub(r"(^|[\s(\[—–-]|<[ib]>|<br/>)'(?=\w)", "\\1‘", t)
    t = t.replace("'", "’")
    t = re.sub(r"(?<!-)--(?!-)", "—", t)
    t = t.replace("...", "…")
    return t


def plain(t):
    return html.unescape(re.sub(r"<[^>]+>", "", t)).strip()


# ----------------------------------------------------------------------------- structure

NUMWORD = (r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|"
           r"fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|"
           r"eighty|ninety|hundred)(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?")
NUM = rf"(?:\d{{1,3}}|[ivxlc]{{1,8}}|{NUMWORD})"
SEP = r"\s*(?:[:.\-–—|]\s*)?"
CHAP_RE = re.compile(rf"^(?:chapter|chap\.|ch\.)\s+({NUM})\b{SEP}(.*)$", re.I)
PART_RE = re.compile(rf"^(?:part|book)\s+({NUM})\b{SEP}(.*)$", re.I)
SPECIAL_RE = re.compile(
    r"^(prologue|epilogue|interlude|introduction|preface|foreword|afterword|coda|"
    r"acknowledge?ments|about the author|author[’']s note|a note from the author)\b"
    + SEP + r"(.*)$", re.I)
BARE_RE = re.compile(rf"^({NUM})\.?$", re.I)
SCENE_RE = re.compile(r"^[\W_xo]{1,9}$", re.I)       # "* * *", "#", "~~~", "x x x", "§"
FRONT_MATTER_HINT = re.compile(r"copyright|all rights reserved|isbn|table of contents|^contents$|"
                               r"dedicat|for my |for the ", re.I)


def _num_label(n):
    return n.upper() if re.fullmatch(r"[ivxlc]+", n, re.I) and not re.fullmatch(NUMWORD, n, re.I) \
        else (n if n[0].isdigit() else n.title())


def classify(tag, text):
    """→ (kind, label, inline_title) if this block is a heading by its words, else None."""
    t = plain(text)
    if len(t) > 90:
        return None
    m = CHAP_RE.match(t)
    if m:
        return "chapter", f"Chapter {_num_label(m.group(1))}", m.group(2).strip()
    m = PART_RE.match(t)
    if m:
        word = t.split()[0].title()
        return "part", f"{word} {_num_label(m.group(1))}", m.group(2).strip()
    m = SPECIAL_RE.match(t)
    if m:
        word = m.group(1)
        kind = word.lower() if word.lower() in ("prologue", "epilogue") else "other"
        return kind, word.title().replace("’S", "’s").replace("'S", "'s"), m.group(2).strip()
    return None


def _looks_like_title(tag, text):
    t = plain(text)
    return (tag.startswith("h") or (0 < len(t) <= 60 and not re.search(r"[.!?,;…]$", t)
            and t[:1] not in "“‘\"'—" and len(t.split()) <= 9))


def structure(blocks, notes):
    marks = []          # (block index, kind, label, title)
    for i, (tag, text) in enumerate(blocks):
        c = classify(tag, text) if tag != "hr" else None
        if c:
            marks.append((i, *c))
    how = "chapter headings in the text"
    marks = _drop_contents_runs(marks, notes)
    if sum(1 for m in marks if m[1] == "chapter") < 2:
        # fall back to the document's own heading styles
        levels = {}
        for i, (tag, text) in enumerate(blocks):
            if tag in ("h1", "h2", "h3"):
                levels.setdefault(tag, []).append(i)
        level = next((lv for lv in ("h1", "h2", "h3") if len(levels.get(lv, [])) >= 2), None)
        if level:
            how = f"the manuscript's {level.upper()} heading style"
            # keep the Prologue/Part/Epilogue already found; headings at this level that
            # are not one of those are the chapters
            have = {m[0] for m in marks}
            marks += [(i, "chapter", "", plain(blocks[i][1]))
                      for i in levels[level] if i not in have and not classify(*blocks[i])]
            marks = _drop_contents_runs(sorted(marks), notes)
        else:
            bare = [i for i, (tag, text) in enumerate(blocks) if tag != "hr" and BARE_RE.match(plain(text))]
            if len(bare) >= 3:
                how = "chapter numbers standing on their own line"
                marks = [(i, "chapter", f"Chapter {_num_label(plain(blocks[i][1]).rstrip('.'))}", "")
                         for i in bare]
    marks.sort()

    sections = []
    if not marks:
        notes.append("No chapter headings found — the whole manuscript is set as one continuous "
                     "section. Mark chapters with lines like “Chapter 1” (or Word’s Heading 1 "
                     "style) and upload again.")
        sec = Section("other", "", "")
        _fill(sec, blocks)
        return [sec]

    # what comes before the first heading
    pre = blocks[:marks[0][0]]
    pre_words = sum(len(plain(t).split()) for _, t in pre)
    if pre:
        if pre_words < 400 or (pre_words < 1500 and any(FRONT_MATTER_HINT.search(plain(t)) for _, t in pre[:12])):
            sample = "; ".join(plain(t)[:40] for _, t in pre[:4])
            notes.append(f"Dropped {len(pre)} short lines before the first chapter (looks like the "
                         f"source's own title/copyright page — this app makes those): “{sample}…”")
        else:
            sec = Section("other", "", "")
            _fill(sec, pre)
            sections.append(sec)
            notes.append(f"Text before the first heading ({pre_words} words) kept as an untitled "
                         "opening section.")

    for k, (i, kind, label, title) in enumerate(marks):
        end = marks[k + 1][0] if k + 1 < len(marks) else len(blocks)
        body = blocks[i + 1:end]
        if not title and body and _looks_like_title(*body[0]) and not classify(*body[0]) \
                and (len(body) > 1 or kind == "part"):
            title = plain(body[0][1])
            body = body[1:]
        sec = Section(kind, label, title)
        _fill(sec, body)
        sections.append(sec)

    # a tiny section whose heading appears again later is a contents-list leftover
    later = {}
    for n, sec in enumerate(sections):
        if sec.label:
            later.setdefault(sec.label.lower(), []).append(n)
    dupes = {ns[0] for ns in later.values() if len(ns) > 1 and sections[ns[0]].words < 60}
    if dupes:
        sections = [sec for n, sec in enumerate(sections) if n not in dupes]
        notes.append(f"Ignored {len(dupes)} heading(s) that appear twice, the first time with almost "
                     "no text (a contents list).")
    empty = [s for s in sections if not s.paras and s.kind != "part"]
    if empty:
        sections = [s for s in sections if s.paras or s.kind == "part"]
        notes.append(f"Ignored {len(empty)} heading(s) with no text under them "
                     "(usually the manuscript's own table of contents).")
    counts = {}
    for s in sections:
        counts[s.kind] = counts.get(s.kind, 0) + 1
    notes.insert(0, "Found " + ", ".join(f"{n} {k}{'s' if n != 1 else ''}" for k, n in counts.items())
                 + f" using {how}.")
    return sections


def _drop_contents_runs(marks, notes):
    """A source's own table of contents reads as a run of headings with (almost) nothing
    between them. Three or more in a row, each followed by at most one line, is a contents
    list, not the book — remove the whole run, Part entries included."""
    if len(marks) < 3:
        return marks
    drop, k = set(), 0
    while k < len(marks):
        j = k
        while j + 1 < len(marks) and marks[j + 1][0] - marks[j][0] <= 2:
            j += 1
        # marks[j] is followed by real text, so it is the book's first heading, not an entry
        if j - k >= 3:
            drop.update(range(k, j))
        k = j + 1
    if drop:
        notes.append(f"Skipped the manuscript's own table of contents ({len(drop)} entries) — "
                     "turn on “Include a table of contents” to have one made with correct page numbers.")
    return [m for n, m in enumerate(marks) if n not in drop]


def _fill(sec, blocks):
    for tag, text in blocks:
        pt = plain(text)
        if tag == "hr" or (SCENE_RE.match(pt) and not re.search("[“”‘’\"'…]", pt)):
            if sec.paras and sec.paras[-1][0] != SCENE:
                sec.paras.append((SCENE, ""))
            continue
        sec.paras.append((CENTER if tag.startswith("h") else P, text))
    while sec.paras and sec.paras[-1][0] == SCENE:
        sec.paras.pop()


# ----------------------------------------------------------------------------- entry point

def ingest(path):
    notes = []
    ext = os.path.splitext(path)[1].lower()
    with tempfile.TemporaryDirectory() as wd:
        doc = to_html(path, wd, notes)
    parser = _Blocks()
    parser.feed(doc)
    parser.close()
    if parser.images:
        notes.append(f"{parser.images} image(s) in the manuscript were left out — this version "
                     "sets text-only interiors.")
    if not parser.blocks:
        raise IngestError("No text could be read from the file.")
    ms = Manuscript(structure(parser.blocks, notes), notes, ext.lstrip("."))
    if ms.words < 1000:
        notes.append(f"Only {ms.words} words were found — check the right file was uploaded.")
    return ms
