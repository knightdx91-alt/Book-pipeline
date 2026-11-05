#!/usr/bin/env python3
"""life_audit.py — every character's voice comes from their life (author, 2026-10-29).

The no-tics law says what a character must NOT have (a tic, a catchphrase, a device such as counting).
This tool checks the positive half: every character is distinct BECAUSE OF THEIR HISTORY, and stays so
across the whole book. It checks two parts, and a book has "had it done" only when both are clean.

  PART A — the character bible (mechanical, every card):
    each named character's card in <book>/character-bible.md carries
      - their life: a "Life:" / "Life it comes from:" / "Source facts:" / "History:" / "Backstory:" field
      - the four axes: Attention / worldview, Syntax fingerprint, Evasion (never says), Physicality / silence
      - "Verbal tic: none — distinguished by …"
    Animal cards (a horse, a familiar) need only the life field. A card heading is a "#### NAME …" block
    that carries at least one of the fields above.

  PART B — the whole-book life audit (judgment, by book-evaluator in LIFE AUDIT mode):
    <book>/evaluations/life-audit.md: every chapter read; each character's behaviour traced to their life;
    any true-to-life trait that has become a device through repetition (a reader could state its rule)
    found and fixed. The file ends with a manifest written by `life_audit.py stamp` that records the
    exact chapter text it covered, and an "Open findings: N" line. It is CURRENT only when N is 0 and
    no chapter has changed or been added since the stamp.

  python3 tools/life_audit.py check books/<slug>            # both parts; exit 1 if either is not done
  python3 tools/life_audit.py check books/<slug> --part a   # the bible only
  python3 tools/life_audit.py stamp books/<slug>            # record the chapters the audit covered
  python3 tools/life_audit.py status                        # one line per book (session start, doctor)
"""
import hashlib, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIFE = re.compile(r"^(?:life(?: it comes from)?|source facts|history|backstory)\b", re.I)
FIELDS = {
    "attention / worldview": re.compile(r"^(?:attention|worldview)\b", re.I),
    "syntax fingerprint": re.compile(r"^syntax\b", re.I),
    "evasion": re.compile(r"^evasion\b", re.I),
    "physicality / silence": re.compile(r"^physicality\b", re.I),
}
TIC = re.compile(r"^verbal tics?\b", re.I)
ANIMAL = re.compile(r"\b(horse|mule|donkey|dog|cat|raven|wolf|bloodwolf|familiar|bird|hound|mare|stallion|"
                    r"goat|ox|animal|beast)\b", re.I)
MANIFEST_HEAD = "LIFE-AUDIT-MANIFEST v1"
GROUP = re.compile(r"walk-?ons?\b|mention-only|unnamed", re.I)   # group notes, not one character's card


def books():
    out = []
    for st in sorted((ROOT / "books").rglob("STATE.yaml")):
        rel = st.parent.relative_to(ROOT).as_posix()
        if any(p.startswith("_") for p in rel.split("/")) or re.search(r"superseded|prior-run|research", rel):
            continue
        out.append(st.parent)
    return out


def chapters(book):
    d = book / "manuscript" / "chapters"
    files = sorted(d.glob("chapter-*.md"), key=lambda p: int(re.findall(r"\d+", p.name)[0])) if d.is_dir() else []
    return [p for p in files if re.fullmatch(r"chapter-\d+\.md", p.name)]


def label(line):
    m = re.match(r"^\s*[-*]\s+(?:\*\*)?([^:*]{2,60}?)(?:\*\*)?\s*:", line)
    return m.group(1).strip() if m else None


def cards(text):
    """[(heading, [field labels], tic_value, body)] for every card-like #### block."""
    out, cur = [], None
    for line in text.splitlines():
        if line.startswith("#### "):
            cur = [line[5:].strip(), [], None, []]
            out.append(cur)
            continue
        if line.startswith("#") and not line.startswith("#####"):
            cur = None
            continue
        if cur is None:
            continue
        cur[3].append(line)
        lab = label(line)
        if lab:
            cur[1].append(lab)
            if TIC.match(lab):
                cur[2] = line.split(":", 1)[1].strip().strip("* ")
    return [c for c in out if any(LIFE.match(l) or TIC.match(l) or any(r.match(l) for r in FIELDS.values())
                                  for l in c[1]) and not c[0].startswith("[") and not is_group(c[0])]


def is_group(head):
    """A group note (per-chapter walk-ons, mention-only names), not one character's card. Judged on the NAME part
    of the heading only, so a card like 'THEANO — the Pythia (glimpsed Ch.8 unnamed …)' is still a card."""
    name = re.split(r"\s+[—–-]\s+|\s+\(", head)[0]
    return bool(GROUP.search(name)) or bool(re.match(r"ch\.?\s*\d", name, re.I))


def part_a(book, text=None):
    """List of problems with the character bible ([] when clean). `text` checks a given (e.g. staged) bible."""
    bible = book / "character-bible.md"
    if text is None:
        if not bible.exists():
            return ["no character-bible.md"]
        text = bible.read_text(encoding="utf-8")
    probs = []
    found = cards(text)
    if not found:
        return ["character-bible.md has no character cards (#### NAME blocks with Life / Attention / … fields)"]
    for head, labs, tic, body in found:
        name = re.split(r"\s+[—–-]\s+|\s+\(", head)[0][:60]
        missing = []
        if not any(LIFE.match(l) for l in labs):
            missing.append("Life (the history the voice comes from)")
        animal = bool(ANIMAL.search(head))
        if not animal:
            missing += [k for k, rx in FIELDS.items() if not any(rx.match(l) for l in labs)]
            if tic is None:
                missing.append('Verbal tic: none — distinguished by …')
            elif not re.match(r"none\b", tic, re.I):
                missing.append(f'Verbal tic must be "none — distinguished by …" (it says: {tic[:50]})')
        if missing:
            probs.append(f"{name}: missing " + "; ".join(missing))
    return probs


def digest(book):
    return [(p.name, hashlib.sha256(p.read_bytes()).hexdigest()[:16]) for p in chapters(book)]


def part_b(book):
    """(state, detail): state is CURRENT, STALE, OPEN, MISSING or N/A (no chapters yet)."""
    chs = digest(book)
    if not chs:
        return "N/A", "no chapters yet — the audit runs once chapters exist"
    audit = book / "evaluations" / "life-audit.md"
    if not audit.exists():
        return "MISSING", "no evaluations/life-audit.md — run book-evaluator in LIFE AUDIT mode"
    text = audit.read_text(encoding="utf-8")
    m = re.search(r"^Open findings:\s*(\d+)", text, re.M | re.I)
    if not m:
        return "OPEN", 'life-audit.md has no "Open findings: N" line'
    if int(m.group(1)):
        return "OPEN", f"{m.group(1)} open finding(s) in life-audit.md — fix them, then re-stamp"
    if MANIFEST_HEAD not in text:
        return "STALE", "life-audit.md has no manifest — run: python3 tools/life_audit.py stamp " + rel(book)
    recorded = dict(re.findall(r"^(chapter-\d+\.md)\s+([0-9a-f]{16})$", text.split(MANIFEST_HEAD, 1)[1], re.M))
    changed = [n for n, h in chs if recorded.get(n) != h]
    if changed:
        short = ", ".join(c.replace("chapter-", "Ch.").replace(".md", "") for c in changed[:8])
        more = f" and {len(changed) - 8} more" if len(changed) > 8 else ""
        return "STALE", f"{len(changed)} chapter(s) changed or added since the audit: {short}{more}"
    return "CURRENT", f"covers all {len(chs)} chapters, 0 open findings"


def rel(book):
    return book.relative_to(ROOT).as_posix()


def stamp(book):
    audit = book / "evaluations" / "life-audit.md"
    if not audit.exists():
        sys.exit(f"error: {rel(audit)} does not exist — the audit has to be written before it is stamped")
    text = audit.read_text(encoding="utf-8").split("\n## Manifest")[0].rstrip()
    chs = digest(book)
    lines = ["", "", "## Manifest", "", "```", MANIFEST_HEAD, f"chapters: {len(chs)}"] + [f"{n} {h}" for n, h in chs] + ["```", ""]
    audit.write_text(text + "\n".join(lines), encoding="utf-8")
    print(f"stamped {rel(audit)}: {len(chs)} chapters")


def check(book, part=None):
    ok = True
    if part in (None, "a"):
        pa = part_a(book)
        print(f"{rel(book)} PART A (character bible): " + ("CLEAN" if not pa else f"{len(pa)} card problem(s)"))
        for p in pa:
            print("  - " + p)
        ok &= not pa
    if part in (None, "b"):
        state, detail = part_b(book)
        print(f"{rel(book)} PART B (whole-book life audit): {state} — {detail}")
        ok &= state in ("CURRENT", "N/A")
    return ok


def status_line(book):
    pa = part_a(book)
    state, detail = part_b(book)
    a = "bible clean" if not pa else (pa[0] if pa == ["no character-bible.md"] else f"bible: {len(pa)} card(s) incomplete")
    done = not pa and state in ("CURRENT", "N/A")
    return done, f"{rel(book)}: {a}; audit {state.lower()}" + ("" if state in ("CURRENT", "N/A") else f" ({detail})")


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd = argv[0]
    if cmd == "status":
        todo = [l for done, l in (status_line(b) for b in books()) if not done]
        for l in todo:
            print(l)
        return 1 if todo else 0
    if len(argv) < 2:
        sys.exit("error: give a book folder, e.g. books/the-hour-of-ash")
    book = (ROOT / argv[1]).resolve() if not Path(argv[1]).is_absolute() else Path(argv[1])
    if not (book / "STATE.yaml").exists():
        sys.exit(f"error: not a book folder: {argv[1]}")
    if cmd == "stamp":
        stamp(book)
        return 0
    if cmd == "check":
        part = argv[argv.index("--part") + 1].lower() if "--part" in argv else None
        return 0 if check(book, part) else 1
    sys.exit(f"error: unknown command {cmd}")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
