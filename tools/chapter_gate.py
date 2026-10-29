#!/usr/bin/env python3
"""chapter_gate.py — the quality gate that runs on EVERY commit (git pre-commit, .githooks/).

Agents are told to run tools/check_chapter.sh before finalizing a chapter; this makes it impossible
to skip. It runs for every commit by anyone (a session, a sub-agent, a scheduled loop, a person at a
terminal), because git runs it, not the model. There are NO exceptions (author, 2026-10-27): no
grandfathered chapters, no recorded debt, no oversized exemption lists. A chapter is finished only
if it passes.

What it checks, per book with staged chapter work (books/<book>/manuscript/chapters/chapter-N.md):

  Book prerequisites (blocking):
    - the book's gate kit is current with books/_template/tools (tools/sync_gates.py)
    - its motif ALLOWLIST (tools/gate_config.py) holds at most 5 phrases
    - character-bible.md exists, and no rulebook (voice-dna.md / foundation.md / character-bible.md)
      gives any character a verbal tic or a device (counting, pricing, cataloguing…) — the no-tics
      law, "voices from lives, not rules"
    - chapters live at manuscript/chapters/chapter-N.md, where the gates can read them

  Every changed chapter: tools/check_chapter.sh N runs against the STAGED text.
    - Draft (not in STATE.yaml chapters.completed): reported, not blocking. Checkpoint freely.
    - Finished (in chapters.completed): must be ALL CLEAN.

  Every changed chapter: may not ADD hidden text (HTML comments). Chapter files hold only the story;
    working notes (scene budgets, word counts, pass logs) go to manuscript/reports/chapter-N-notes.md
    (author, 2026-10-28). Comments already in older books' chapters are not re-checked.

  Every chapter newly added to chapters.completed: also needs a character bible whose every card is built
  from the character's life (tools/life_audit.py check <book> --part a), and an evaluation with a
  "## Life check" section (author, 2026-10-29). It also needs evaluations/chapter-N-eval.md and a
  STATE.yaml score at or above the Genesis Floor (GENESIS_FLOOR in .claude/pipeline.conf, 8.5), and the
  book's ENTITY_STATE.yaml must hold ZERO open contradictions (author, 2026-10-27; tools/contradiction_check.py).

Renames with unchanged text (a renumbering) are not re-checked.

  python3 tools/chapter_gate.py precommit                  # what .githooks/pre-commit runs
  python3 tools/chapter_gate.py check books/<slug> [N…]    # same verdicts on the working tree, any time
"""
import os, re, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CH_RX = re.compile(r"^(books/.+?)/manuscript/chapters/chapter-(\d+)\.md$")
# Chapter prose anywhere else in a book (manuscript/chapter-NN.md, a top-level chapters/ folder, ch01-title.md)
# cannot be read by the gates, so it is refused rather than silently left unchecked.
_ODD_NAME = re.compile(r"^(?:chapter|ch)[-_ ]?\d+(?:[-_ ][^/]*)?\.md$", re.I)


def odd_chapter(p):
    parts = p.split("/")
    if len(parts) < 4 or parts[0] != "books" or CH_RX.match(p) or not _ODD_NAME.match(parts[-1]):
        return False
    if re.search(r"report|eval|outline|storyboard|script|notes|audit", parts[-1], re.I):
        return False
    return parts[-2] in ("manuscript", "chapters") and not ({"research", "superseded", "evaluations"} & set(parts))
TIC_LINE = re.compile(r"verbal tics?\**\s*:\**\s*(.*)", re.I)
# A rulebook line that hands a character a device, in any wording ("he counts things", "starts counting",
# "prices feelings in coppers", "a counting-under-pressure tell", "lists/counts when she's coping").
DEVICE_LINE = re.compile(
    r"\b(?:he|she|they)\s+(?:counts|tallies|catalogues|catalogs|inventories|quantifies)\b"
    r"|\bstarts?\s+counting\b|\bcounting[- ]under[- ]pressure\b|\blists?/counts?\b|\bcounts? things\b"
    r"|\bprices?\s+(?:feelings|events)\b|\bquantifies\b|\brates rooms\b", re.I)
RULEBOOKS = ("voice-dna.md", "foundation.md", "character-bible.md")
ALLOWLIST_MAX = 5


def conf(name, default):
    p = ROOT / ".claude" / "pipeline.conf"
    if p.exists():
        m = re.search(rf'^\s*{name}\s*=\s*"?([^"\n#]*)"?', p.read_text(), re.M)
        if m:
            return m.group(1).strip()
    return default


def git(*args, check=True):
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout


def show(rev_path):
    r = subprocess.run(["git", "show", rev_path], cwd=ROOT, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def load_yaml(text):
    if not text:
        return {}
    try:
        import yaml
        return yaml.safe_load(text) or {}
    except Exception:
        return {}


def completed(state):
    ch = (state or {}).get("chapters") or {}
    out = set()
    for c in ch.get("completed") or []:
        try:
            out.add(int(c))
        except (TypeError, ValueError):
            pass
    return out


def score(state, n):
    sc = ((state or {}).get("chapters") or {}).get("scores") or {}
    v = sc.get(n, sc.get(str(n)))
    if isinstance(v, dict):
        v = v.get("floor", v.get("genesis_floor"))
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def tic_lines(text):
    """Rulebook lines that give a character a tic or a device."""
    bad = []
    for i, line in enumerate((text or "").splitlines(), 1):
        low = line.lower()
        # the law itself, quoted in a rulebook, is not a violation
        if re.search(r"no[- ]tics|tic budget|tic-bearer|retired for everyone|never .{0,30}(tic|device)|not .{0,12}a device"
                     r"|no (?:counting|devices?)|is a tic|are a tic|becomes? a (?:tic|gimmick)", low):
            continue
        m = TIC_LINE.search(line)
        if m and not re.match(r"\s*\**\s*(none|n/a|—|-|\[)", m.group(1), re.I):
            bad.append(f"line {i}: {line.strip()[:110]}")
        elif not m and DEVICE_LINE.search(re.sub(r'"[^"]*"|\u201c[^\u201d]*\u201d', "", line)):   # quoted page lines are evidence, not rules
            bad.append(f"line {i}: {line.strip()[:110]}")
    return bad


def open_contradiction_list(entity_text):
    """(count, labels) of open contradictions in an ENTITY_STATE.yaml text; (0, []) when there is none."""
    if not entity_text:
        return 0, []
    sys.path.insert(0, str(ROOT / "tools"))
    import contradiction_check
    return contradiction_check.check_text(entity_text)


def run_check(bookdir, n):
    r = subprocess.run(["bash", "tools/check_chapter.sh", str(n)], cwd=bookdir, capture_output=True, text=True)
    out = r.stdout + r.stderr
    fail_lines = [l.strip() for l in out.splitlines() if re.search(r"RESULT: *FAIL|over a figurative ceiling", l)]
    return r.returncode, fail_lines


def allowlist_size(tools_dir):
    p = Path(tools_dir) / "gate_config.py"
    if not p.exists():
        return 0
    sys.path.insert(0, str(ROOT / "tools"))
    import sync_gates
    v = sync_gates.literal(p, "ALLOWLIST")
    return len(v or [])


def book_problems(bookdir, rulebook_text, has_bible, tools_dir=None):
    sys.path.insert(0, str(ROOT / "tools"))
    import sync_gates
    probs = []
    stale = sync_gates.stale(bookdir) if (bookdir / "tools").exists() else ["(no tools/)"]
    if stale or not (bookdir / "tools" / "gate_config.py").exists():
        probs.append("gate kit is older than books/_template/tools (" + ", ".join(stale or ["gate_config.py missing"]) +
                     ") — run: python3 tools/sync_gates.py " + os.path.relpath(bookdir, ROOT))
    n = allowlist_size(tools_dir or bookdir / "tools")
    if n > ALLOWLIST_MAX:
        probs.append(f"tools/gate_config.py ALLOWLIST exempts {n} phrases (cap {ALLOWLIST_MAX}, each used at most 3 "
                     "times) — an exemption list that size hides the tics the gates exist to catch")
    if not has_bible:
        probs.append("no character-bible.md — bash tools/ensure-character-bible.sh <book>, then populate it")
    for fn, text in rulebook_text.items():
        for b in tic_lines(text):
            probs.append(f"{fn} gives a character a tic or device ({b}) — the no-tics law: rewrite it as the "
                         "character's worldview / syntax / evasion / physicality, drawn from their life")
    return probs


# --------------------------------------------------------------------------------------------- precommit
def precommit():
    if conf("CHAPTER_GATES", "enforce") == "off":
        print("chapter gate: CHAPTER_GATES=off in .claude/pipeline.conf — not checking")
        return 0
    floor = float(conf("GENESIS_FLOOR", "8.5") or 8.5)
    staged = {}
    for l in git("diff", "--cached", "--name-status", "--no-renames").splitlines():
        st, _, p = l.partition("\t")
        staged[p] = st
    blocks, notes = [], []

    # A change to the template gate kit must reach every book in the same commit.
    if any(p.startswith("books/_template/tools/") for p in staged):
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "sync_gates.py"), "--check", "--all"],
                           cwd=ROOT, capture_output=True, text=True)
        if r.returncode:
            blocks.append("the template gate kit changed but books lag it — run: python3 tools/sync_gates.py --all "
                          "&& git add books\n      " + r.stdout.strip().replace("\n", "\n      "))

    books = {}
    for p, st in staged.items():
        m = CH_RX.match(p)
        if m and st != "D":
            books.setdefault(m.group(1), set()).add(int(m.group(2)))
        elif odd_chapter(p) and st != "D":
            blocks.append(f"{p}: chapters must live at <book>/manuscript/chapters/chapter-N.md so the gates can "
                          "read them — this one cannot be checked")
        elif p.endswith("/STATE.yaml") and p.startswith("books/") and not p.startswith("books/_"):
            books.setdefault(p[:-len("/STATE.yaml")], set())

    # Chapter files hold only the story (author, 2026-10-28): working notes go to
    # manuscript/reports/chapter-N-notes.md, never into the chapter as hidden HTML comments.
    for book, changed in sorted(books.items()):
        for n in sorted(changed):
            path = f"{book}/manuscript/chapters/chapter-{n}.md"
            added = [l[1:] for l in git("diff", "--cached", "-U0", "--", path, check=False).splitlines()
                     if l.startswith("+") and not l.startswith("+++") and ("<!--" in l or "-->" in l)]
            if added:
                blocks.append(f"{path} adds hidden text (HTML comments) — chapter files hold only the story; put "
                              f"working notes in {book}/manuscript/reports/chapter-{n}-notes.md\n      " +
                              "\n      ".join(a.strip()[:100] for a in added[:3]))

    for book, changed in sorted(books.items()):
        bookdir = ROOT / book
        st_new, st_old = load_yaml(show(f":{book}/STATE.yaml")), load_yaml(show(f"HEAD:{book}/STATE.yaml"))
        final_new, final_old = completed(st_new), completed(st_old)
        newly_final = final_new - final_old
        head_blobs = {}   # unchanged text that only moved (a renumbering) is not re-checked
        for l in git("ls-tree", "-r", "HEAD", "--", f"{book}/manuscript/chapters/", check=False).splitlines():
            meta, _, path = l.partition("\t")
            m = CH_RX.match(path)
            if m:
                head_blobs[meta.split()[2]] = int(m.group(2))
        todo = set()
        for n in changed | newly_final:
            path = f"{book}/manuscript/chapters/chapter-{n}.md"
            s = git("ls-files", "-s", "--", path, check=False).split()
            if not s:
                if n in newly_final:
                    blocks.append(f"{book}: chapter {n} added to chapters.completed but {path} is not in the commit")
                continue
            old_n = head_blobs.get(s[1])
            if old_n is not None and (n not in final_new or old_n in final_old):
                continue
            todo.add(n)
        for n in sorted(newly_final):
            if not any(show(f":{book}/evaluations/{f}") is not None for f in (f"chapter-{n}-eval.md", f"chapter-{n:02d}-eval.md")):
                blocks.append(f"{book}: chapter {n} is being finalized with no evaluations/chapter-{n}-eval.md "
                              "(the book-evaluator's independent read is a gate)")
            sc = score(st_new, n)
            if sc is None or sc < floor:
                blocks.append(f"{book}: chapter {n} is being finalized with STATE score {sc} (Genesis Floor {floor} required)")
        if newly_final:
            # Voices from lives (author, 2026-10-29): every card in the bible carries the character's life and
            # the four axes, and each newly finished chapter's evaluation checks its characters against them.
            sys.path.insert(0, str(ROOT / "tools"))
            import life_audit
            bible_text = show(f":{book}/character-bible.md")
            pa = life_audit.part_a(bookdir, bible_text) if bible_text is not None else ["no character-bible.md"]
            if pa:
                blocks.append(f"{book}: chapter(s) {sorted(newly_final)} cannot be finalized until every character card "
                              f"is built from the character's life ({len(pa)} card problem(s); "
                              f"python3 tools/life_audit.py check {book} --part a)\n      " + "\n      ".join(pa[:6]))
            for n in sorted(newly_final):
                ev = next((t for t in (show(f":{book}/evaluations/{f}") for f in
                                       (f"chapter-{n}-eval.md", f"chapter-{n:02d}-eval.md")) if t), "")
                if ev and not re.search(r"^#{1,4}\s*Life check", ev, re.M | re.I):
                    blocks.append(f"{book}: chapter {n}'s evaluation has no '## Life check' section — the evaluator must "
                                  "check every character on the page against the life on their card (book-evaluator.md)")
            n_open, found = open_contradiction_list(show(f":{book}/ENTITY_STATE.yaml"))
            if n_open:
                blocks.append(f"{book}: chapter(s) {sorted(newly_final)} cannot be finalized while ENTITY_STATE.yaml has "
                              f"{n_open} open contradiction(s) — zero allowed (author, 2026-10-27); fix the page or the "
                              "record that is wrong, then have the entity-tracker verify and mark it RESOLVED\n      " +
                              "\n      ".join(found[:8]))
        if not todo:
            continue

        tmp = Path(tempfile.mkdtemp(prefix="chapter-gate-"))
        try:
            files = git("ls-files", "--", f"{book}/manuscript/chapters", f"{book}/tools", f"{book}/feedback",
                        f"{book}/voice-bank", f"{book}/STATE.yaml", "tools/shape_check.py").splitlines()
            for i in range(0, len(files), 200):
                git("checkout-index", f"--prefix={tmp}/", "--", *files[i:i + 200])
            exp = tmp / book
            rule_text = {f: show(f":{book}/{f}") for f in RULEBOOKS}
            for p in book_problems(bookdir, {f: t for f, t in rule_text.items() if t},
                                   rule_text["character-bible.md"] is not None, exp / "tools"):
                blocks.append(f"{book}: {p}")
            print(f"chapter gate: {book} — checking chapter(s) {sorted(todo)} against the staged text …", flush=True)
            with ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 2)) as ex:
                results = dict(zip(sorted(todo), ex.map(lambda n: run_check(exp, n), sorted(todo))))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

        for n, (rc, fl) in results.items():
            if n not in final_new:
                notes.append(f"{book} ch.{n}: draft — " + ("ALL CLEAN" if rc == 0 else
                             f"{len(fl)} gate line(s) failing (blocks once the chapter is finalized): " + "; ".join(fl[:3])))
            elif rc == 0:
                notes.append(f"{book} ch.{n}: ALL CLEAN")
            else:
                blocks.append(f"{book}: chapter {n} is listed as finished but does not pass check_chapter.sh\n      " +
                              "\n      ".join(fl[:8]))

    for n in notes:
        print("  ✓ " + n)
    if blocks:
        print("\n✗ CHAPTER GATE — commit refused (the book pipeline's standards, no exceptions; docs/QUALITY-GATES.md):",
              file=sys.stderr)
        for b in blocks:
            print("  - " + b, file=sys.stderr)
        print("\nFix it and commit again. A chapter that is not yet clean stays out of STATE.yaml chapters.completed — "
              "drafts are otherwise never blocked.", file=sys.stderr)
        return 1
    return 0


# ---------------------------------------------------------------------------------------------- check
def check(args):
    d = (ROOT / args[0]).resolve() if not Path(args[0]).is_absolute() else Path(args[0])
    if not (d / "STATE.yaml").exists():
        sys.exit(f"not a book folder (no STATE.yaml): {args[0]}")
    on_disk = sorted(int(m.group(1)) for p in (d / "manuscript" / "chapters").glob("chapter-*.md")
                     if (m := re.match(r"chapter-(\d+)\.md$", p.name)))
    ns = [int(a) for a in args[1:]] or on_disk
    rule = {f: (d / f).read_text() for f in RULEBOOKS if (d / f).exists()}
    probs = book_problems(d, rule, (d / "character-bible.md").exists())
    es = d / "ENTITY_STATE.yaml"
    n_open, found = open_contradiction_list(es.read_text() if es.exists() else None)
    if n_open:
        probs.append(f"ENTITY_STATE.yaml has {n_open} open contradiction(s) — zero allowed; no chapter can be "
                     "finalized until each is fixed: " + "; ".join(f.split(":")[0] for f in found[:20]))
    for p in probs:
        print("BOOK: " + p)
    sys.path.insert(0, str(ROOT / "tools"))
    import life_audit
    done, line = life_audit.status_line(d)
    print("LIFE: " + ("done — " if done else "NOT DONE — ") + line.split(": ", 1)[1] +
          ("" if done else f"  (python3 tools/life_audit.py check {d.relative_to(ROOT).as_posix()})"))
    final = completed(load_yaml((d / "STATE.yaml").read_text()))
    bad = len(probs)
    with ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 2)) as ex:
        res = dict(zip(ns, ex.map(lambda n: run_check(d, n), ns)))
    for n, (rc, fl) in res.items():
        tag = "finished" if n in final else "draft"
        print(f"ch.{n:>3} [{tag}] " + ("ALL CLEAN" if rc == 0 else f"{len(fl)} failing gate line(s)"
                                       + ("  <- BLOCKS: listed as finished" if n in final else "")))
        bad += (rc != 0 and n in final)
    return 1 if bad else 0


if __name__ == "__main__":
    cmd, rest = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("", [])
    sys.exit({"precommit": lambda: precommit(), "check": lambda: check(rest)}.get(cmd, lambda: print(__doc__) or 2)())
