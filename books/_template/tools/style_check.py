#!/usr/bin/env python3
"""
Cross-manuscript style checker (per-book copy — edit ALLOWLIST for THIS book).

Catches the three things the per-chapter agents can miss across the whole book:
  1. VERBAL TICS         — overused filler/crutch words (just, suddenly, seemed, somehow...)
  2. REPEATED PHRASES    — distinctive 4-6 word n-grams reused within or across chapters
  3. METAPHOR/SIMILE LOAD — simile markers per 1,000 words vs a ceiling

Also reports adverb (-ly) density and em-dash density per chapter.

Usage:
    python3 tools/style_check.py                 # scan manuscript/chapters/chapter-*.md
    python3 tools/style_check.py --max-simile 4  # set simile-per-1k ceiling (default 4)

Exit code is non-zero if any chapter breaches a ceiling or any cross-chapter
repeated phrase is found — so it can gate the pipeline.
"""
import argparse, glob, os, re, sys
from collections import Counter, defaultdict

# Crutch words / verbal tics to watch (lowercase, whole-word).
TIC_WORDS = [
    "just", "suddenly", "somehow", "seemed", "slightly", "simply", "really",
    "very", "almost", "perhaps", "actually", "felt like", "a beat",
    "for a moment", "for a long moment", "something like", "as if", "as though",
]
# Distinctive author fingerprints flagged in the session log to keep rare.
FINGERPRINT_PHRASES = [
    "there and gone", "the kind of", "not because", "deep water",
    "like water", "drew in", "made herself a smaller target",
]
SIMILE_MARKERS = re.compile(r"\b(like|as if|as though)\b", re.I)
ADVERB = re.compile(r"\b\w+ly\b", re.I)
WORD = re.compile(r"[a-z']+", re.I)

# FORESHADOWING / narratorial foreknowledge-intrusion — a retrospective narrator reaching
# FORWARD to spoil an unreached outcome. It is an AI-ish tell, and the pipeline bans it by default
# (--max-foreshadow 0, the standard The Hour of Ash proved); a book relaxes it only by an author
# ruling (-1 = informational, N = allow N). These patterns aim at the forward-gesture constructions
# and try to avoid ordinary past-facing reflection.
FORESHADOW_PATTERNS = [
    r"\b(?:i|we|she|he|they)\s+(?:did|does)\s*n[o']?t\s+(?:yet\s+)?know\b",
    r"\blittle\s+did\s+(?:i|we|she|he|they)\s+know\b",
    r"\b(?:i|we|she|he|they)\s+would\s+(?:soon\s+|later\s+|only\s+later\s+|one\s+day\s+|come\s+to\s+|learn|discover|understand|realise|realize|find\s+out|know|never)\b",
    r"\bwould\s+(?:later\s+)?(?:prove|turn\s+out|become|come\s+to\s+be)\b",
    r"\bas\s+(?:i|we|she|he|they)\s+would\s+(?:later\s+)?(?:learn|discover|come\s+to)\b",
    r"\bthe\s+last\s+\w+\s+(?:i|we|she|he|they)\s+would\b",
    r"\bfor\s+the\s+last\s+time\b",
    r"\b(?:in|over)\s+(?:all\s+)?the\s+years\s+(?:since|that\s+followed|to\s+come|after)\b",
    r"\bthe\s+(?:man|woman|girl|boy|day|night|word|moment)\s+(?:who|that)\s+would\b",
]
FORESHADOW_RE = [re.compile(p, re.I) for p in FORESHADOW_PATTERNS]

# Deliberate recurring motifs / canon terminology — NOT accidental reuse.
# Deliberate recurring motifs / canon terms — a CAPPED registry, not an exemption.
# An allowlisted phrase is ignored by the generic n-gram repeat check, BUT it is still
# held to a hard book-wide occurrence cap (author's standing rule: no signature narrative
# tic-phrase may recur more than MOTIF_CAP_DEFAULT times across the whole book — declaring
# a motif does NOT license unlimited use). Entries may be:
#   "phrase"            -> capped at MOTIF_CAP_DEFAULT
#   ("phrase", N)       -> capped at N (raise ONLY for a genuinely load-bearing image;
#                          e.g. a finale cosmology motif). Keep overrides rare and small.
MOTIF_CAP_DEFAULT = 3
ALLOWLIST = [
    # Add THIS book's deliberate recurring motifs / canon terms here (string or (string, cap)).
]

def _motif_caps(default):
    """Normalize ALLOWLIST into {phrase_lower: cap} and a list of allow-substrings."""
    caps = {}
    for e in ALLOWLIST:
        if isinstance(e, (tuple, list)):
            caps[str(e[0]).lower()] = int(e[1])
        else:
            caps[str(e).lower()] = default
    return caps

# n-gram repetition settings
NGRAM_MIN, NGRAM_MAX = 4, 6
# stopword-only n-grams are noise; require at least this many "content" words
STOP = set("the a an and or but of to in on at for with as is was were be been "
           "her his its their my your she he it they i you we him them me".split())


def words(text):
    return [w.lower() for w in WORD.findall(text)]


def ngrams(toks, n):
    return [tuple(toks[i:i+n]) for i in range(len(toks)-n+1)]


def content_rich(ng):
    return sum(1 for w in ng if w not in STOP) >= max(2, len(ng)-2)


def scan():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="manuscript/chapters")
    ap.add_argument("--max-simile", type=float, default=4.0,
                    help="simile markers per 1,000 words ceiling")
    ap.add_argument("--max-adverb", type=float, default=20.0,
                    help="-ly adverbs per 1,000 words ceiling")
    ap.add_argument("--tic-ratio", type=float, default=6.0,
                    help="per-1,000-words ceiling for any single tic word")
    ap.add_argument("--max-emdash", type=int, default=4,
                    help="ABSOLUTE em-dashes allowed per chapter (AI tell — keep near zero)")
    ap.add_argument("--max-theway", type=int, default=2,
                    help="ABSOLUTE 'the way [x]' explanatory tic per chapter (pipeline "
                         "fingerprint — HARD CAP 2, and stagger: aim 0-1 in alternating chapters)")
    ap.add_argument("--motif-cap", type=int, default=MOTIF_CAP_DEFAULT,
                    help="book-wide occurrence cap for any ALLOWLIST motif (author rule: "
                         "no signature tic-phrase recurs more than this; per-entry (phrase,N) overrides)")
    ap.add_argument("--max-foreshadow", type=int, default=0,
                    help="per-book cap on narratorial FORESHADOWING / foreknowledge intrusions "
                         "('I would learn', 'the last time I would', etc). Pipeline default 0 (banned; "
                         "the standard proven on The Hour of Ash). -1 = informational only, N to allow N "
                         "— relax it only by an author ruling recorded in STATE.yaml.")
    ap.set_defaults(**STYLE_DEFAULTS)
    args = ap.parse_args()
    motif_caps = _motif_caps(args.motif_cap)

    base = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(base)
    chap_dir = os.path.join(root, args.dir)
    files = sorted(glob.glob(os.path.join(chap_dir, "chapter-*.md")),
                   key=lambda p: int(re.search(r"chapter-(\d+)", p).group(1)))
    if not files:
        print("no chapter files found in", chap_dir); return 1

    problems = 0
    phrase_chapters = defaultdict(set)   # ngram -> {chapter numbers}
    phrase_counts = Counter()
    motif_book_counts = Counter()        # motif phrase -> book-wide raw occurrences
    foreshadow_hits = []                  # (chapter, matched snippet)
    motif_chapters = defaultdict(set)    # motif phrase -> {chapter numbers it appears in}

    print("=" * 70)
    print("PER-CHAPTER STYLE REPORT")
    print("=" * 70)
    for f in files:
        n = int(re.search(r"chapter-(\d+)", f).group(1))
        text = open(f, encoding="utf-8").read()
        text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)  # ignore editorial comments
        toks = words(text)
        wc = len(toks) or 1
        per1k = lambda c: round(c / wc * 1000, 1)

        similes = len(SIMILE_MARKERS.findall(text))
        adverbs = len(ADVERB.findall(text))
        emdash = text.count("—")

        sim1k, adv1k, em1k = per1k(similes), per1k(adverbs), per1k(emdash)
        flags = []
        if sim1k > args.max_simile:
            flags.append(f"SIMILE {sim1k}/1k > {args.max_simile}"); problems += 1
        if adv1k > args.max_adverb:
            flags.append(f"ADVERB {adv1k}/1k > {args.max_adverb}"); problems += 1
        if emdash > args.max_emdash:
            flags.append(f"EM-DASH {emdash}/chapter > {args.max_emdash} (density {em1k}/1k)"); problems += 1

        low = text.lower()
        for phrase in motif_caps:
            c = low.count(phrase)
            if c:
                motif_book_counts[phrase] += c
                motif_chapters[phrase].add(n)
        for frx in FORESHADOW_RE:
            for m in frx.finditer(text):
                a, b = max(0, m.start()-20), min(len(text), m.end()+20)
                snip = " ".join(text[a:b].split())
                foreshadow_hits.append((n, snip))
        theway = len(re.findall(r"\bthe (?:same )?way\b", low))
        if theway > args.max_theway:
            flags.append(f"THE-WAY ×{theway}/chapter > {args.max_theway} (pipeline fingerprint)"); problems += 1

        tic_hits = []
        for t in TIC_WORDS:
            c = len(re.findall(r"\b"+re.escape(t)+r"\b", low))
            if c and per1k(c) > args.tic_ratio:
                tic_hits.append(f"{t}×{c} ({per1k(c)}/1k)"); problems += 1
        fp_hits = [f"'{p}'×{low.count(p)}" for p in FINGERPRINT_PHRASES
                   if low.count(p) > 1]

        print(f"\nCh{n:>2}  {wc} words | simile {sim1k}/1k | adverb {adv1k}/1k | em-dash {emdash} ({per1k(emdash)}/1k)")
        if flags:    print("   CEILING:", "; ".join(flags))
        if tic_hits: print("   TICS:   ", "; ".join(tic_hits))
        if fp_hits:  print("   FINGERPRINTS:", "; ".join(fp_hits)); problems += len(fp_hits)

        # collect n-grams for cross-chapter repetition
        for nlen in range(NGRAM_MIN, NGRAM_MAX+1):
            for ng in ngrams(toks, nlen):
                if content_rich(ng):
                    phrase_counts[ng] += 1
                    phrase_chapters[ng].add(n)

    print("\n" + "=" * 70)
    print("REPEATED PHRASES (4-6 words, content-rich)")
    print("=" * 70)
    # A repeat is only DISTINCTIVE (and therefore a gate failure) when the phrase
    # is long enough to be a real signature AND it recurs strongly:
    #   >= 5 words  AND  (used 3+ times overall OR spread across 3+ chapters).
    # Shorter / x2 generic n-grams are common in any prose — report them as
    # informational context only; they do not fail the gate.
    def distinctive(ng, cnt, chs):
        return len(ng) >= 5 and (cnt >= 3 or len(chs) >= 3)

    candidates = [(ng, phrase_counts[ng], sorted(phrase_chapters[ng]))
                  for ng in phrase_counts
                  if (len(phrase_chapters[ng]) >= 2 or phrase_counts[ng] >= 3)]
    # prefer longer / more-repeated phrases, drop ones fully contained in a flagged longer one
    candidates.sort(key=lambda x: (-len(x[0]), -x[1]))
    shown_flag, shown_info = [], []
    for ng, cnt, chs in candidates:
        s = " ".join(ng)
        # declared motifs are exempt from the GENERIC repeat flag (they are deliberate),
        # but they are separately held to the book-wide cap below.
        if any(allowed in s or s in allowed for allowed in motif_caps):
            continue
        scope = f"chapters {chs}" if len(chs) >= 2 else f"chapter {chs[0]}"
        if distinctive(ng, cnt, chs):
            if any(s in bigger for bigger in shown_flag):
                continue
            shown_flag.append(s)
            print(f"  FLAG ×{cnt}  [{scope}]  \"{s}\"")
            problems += 1
        else:
            if len(shown_info) < 25 and not any(s in bigger for bigger in shown_flag):
                shown_info.append(s)
    if not shown_flag:
        print("  none distinctive (gate clean)")
    if shown_info:
        print(f"\n  (informational — {len(shown_info)} generic/×2 repeats, not gated):")
        for s in shown_info[:25]:
            print(f"     · \"{s}\"")

    # --- MOTIF CAP: declared motifs may not exceed their book-wide cap -------------
    if motif_caps:
        print("\n" + "=" * 70)
        print(f"MOTIF CAP (book-wide occurrences; default cap {args.motif_cap})")
        print("=" * 70)
        over = []
        for phrase, cap in sorted(motif_caps.items()):
            cnt = motif_book_counts.get(phrase, 0)
            if cnt > cap:
                chs = sorted(motif_chapters[phrase])
                over.append((phrase, cnt, cap, chs))
        if over:
            for phrase, cnt, cap, chs in sorted(over, key=lambda x: -x[1]):
                print(f"  OVER ×{cnt} > {cap}  chapters {chs}  \"{phrase}\"")
                problems += 1
        else:
            print("  all motifs within cap (clean)")

    # --- FORESHADOWING scan (narratorial foreknowledge intrusion) --------------------
    fc = len(foreshadow_hits)
    label = "informational" if args.max_foreshadow < 0 else f"cap {args.max_foreshadow}"
    print("\n" + "=" * 70)
    print(f"FORESHADOWING / foreknowledge intrusions (book-wide: {fc}; {label})")
    print("=" * 70)
    if fc:
        for ch, snip in foreshadow_hits[:40]:
            print(f"  Ch{ch}: …{snip}…")
        if fc > 40:
            print(f"  … and {fc-40} more")
    else:
        print("  none found")
    if args.max_foreshadow >= 0 and fc > args.max_foreshadow:
        print(f"  OVER: {fc} > {args.max_foreshadow} (foreshadowing banned/limited for this book)")
        problems += 1

    print("\n" + "=" * 70)
    print(f"RESULT: {problems} issue(s) flagged." if problems else "RESULT: clean.")
    print("=" * 70)
    return 1 if problems else 0


# ---- per-book settings -------------------------------------------------------------------------
# This script is SHARED: every book carries a byte-identical copy (tools/sync_gates.py keeps them in
# step with books/_template). A book's own choices live in tools/gate_config.py, which overrides the
# defaults above. Never edit a book's copy of this script; edit gate_config.py, or the template.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from gate_config import *  # noqa: F401,F403
except ImportError:
    pass
FORESHADOW_RE = [re.compile(p, re.I) for p in FORESHADOW_PATTERNS]
STYLE_DEFAULTS = globals().get("STYLE_DEFAULTS", {})   # e.g. {"max_emdash": 6} — argparse dest names


if __name__ == "__main__":
    sys.exit(scan())
