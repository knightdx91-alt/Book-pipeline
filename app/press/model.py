"""The one document model every output is built from.

Ingest turns whatever the author uploaded into a `Manuscript`; the interior PDF,
the EPUB and the report all read this, so the print book and the ebook can never
disagree about where a chapter starts or what it is called.

Paragraph text uses a tiny inline markup, already normalised by ingest:
    <i>…</i>  <b>…</b>   and HTML-escaped everything else.
"""
from dataclasses import dataclass, field

# Paragraph kinds
P = "p"            # body paragraph
SCENE = "scene"    # scene break
CENTER = "center"  # a centred line (epigraph attribution, letter sign-off…)


@dataclass
class Section:
    kind: str                  # "chapter" | "prologue" | "epilogue" | "part" | "other"
    label: str                 # what the heading says first: "Chapter 1", "Prologue", "Part Two"
    title: str = ""            # the chapter's own name, if it has one
    paras: list = field(default_factory=list)   # [(kind, text)]

    @property
    def words(self):
        return sum(len(t.split()) for k, t in self.paras if k == P)

    @property
    def toc_label(self):
        return f"{self.label}: {self.title}" if self.title and self.label else (self.title or self.label)


@dataclass
class Manuscript:
    sections: list = field(default_factory=list)
    notes: list = field(default_factory=list)      # what ingest did / could not do, for the report
    source_format: str = ""

    @property
    def words(self):
        return sum(s.words for s in self.sections)


@dataclass
class BookInfo:
    """Everything the author types into the form."""
    title: str
    author: str
    subtitle: str = ""
    publisher: str = ""
    year: int = 2026
    print_isbn: str = ""
    ebook_isbn: str = ""
    dedication: str = ""
    blurb: str = ""            # back cover copy, paragraphs separated by blank lines
    bio: str = ""
    trim: str = "6x9"          # key into interior.TRIMS (every IngramSpark trim: press.specs)
    paper: str = "cream50"     # key into specs.PAPERS: cream50 white50 gw38 white70 color50 color70 premium70
    binding: str = "paperback" # paperback | jacket (hardcover, cloth case + dust jacket)
    front_flap: str = ""       # jacket only: front-flap copy (defaults to the back cover copy)
    recto_chapters: bool = False
    toc: bool = False
    fiction: bool = True
    cover_theme: str = "midnight"
