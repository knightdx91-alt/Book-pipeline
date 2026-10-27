#!/usr/bin/env python3
"""chapter_gate.py — the quality gate that runs on EVERY commit (git pre-commit, .githooks/).

Agents are told to run tools/check_chapter.sh before finalizing a chapter; this makes it impossible
to skip. It runs for every commit by anyone (a session, a sub-agent, a scheduled loop, a person at a
terminal), because git runs it, not the model.

What it checks, per book with staged chapter work (books/<book>/manuscript/chapters/chapter-N.md):

  Book prerequisites (blocking):
    - the book's gate kit is current with books/_template/tools (tools/sync_gates.py)
    - character-bible.md exists, and no rulebook (voice-dna.md / foundation.md / character-bible.md)
      gives any character a verbal tic — the no-tics law, "voices from lives, not rules"
    - chapters live at manuscript/chapters/chapter-N.md, where the gates can read them

  Every changed chapter: tools/check_chapter.sh N runs against the STAGED text.
    - Draft (not yet in STATE.yaml chapters.completed): reported, not blocking. Checkpoint freely.
    - Final (in chapters.completed): must be ALL CLEAN, or, for a chapter finalized before these
      gates existed, must not be worse than its recorded debt in tools/gate_baseline.json. The
      baseline only ratchets DOWN: an improvement is written back and staged automatically, a clean
      chapter leaves the baseline for good, and a commit that loosens it is refused.

  Every chapter newly added to chapters.completed: also needs evaluations/chapter-N-eval.md and a
  STATE.yaml score at or above the Genesis Floor (GENESIS_FLOOR in .claude/pipeline.conf, 8.5).

Renames with unchanged text (a renumbering) are not re-checked.

  python3 tools/chapter_gate.py precommit                  # what .githooks/pre-commit runs
  python3 tools/chapter_gate.py check books/<slug> [N…]    # same checks on the working tree, any time
  python3 tools/chapter_gate.py baseline books/<slug>      # record a legacy book's current debt
"""
import json, os, re, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CH_RX = re.compile(r"^(books/.+?)/manuscript/chapters/chapter-(\d+)\.md$")
ODD_CH_RX = re.compile(r"^(books/.+?)/manuscript/(?!chapters/)(?:.*/)?chapter-\d+\.md$")
TIC_LINE = re.compile(r"verbal tics?\**\s*:\**\s*(.*)", re.I)
RULEBOOKS = ("voice-dna.md", "foundation.md", "character-bible.md")
METRICS = ("fails", "echoes", "tics")
# When the commit gate went in (Books commit 8708d6d). A chapter whose text was last committed before this
# was written under the older process: it may be marked finished with its current state recorded as debt
# (a STATE.yaml that lagged the book, e.g. Saeren Book Two). Text written after it must be clean.
GATE_EPOCH = 1793059444
# Bumped whenever a metric's MEASUREMENT is corrected (not when a standard changes). A baseline recorded under
# an older version is re-measured, so a corrected count is never mistaken for loosening. v2: echo totals were
# read from check_chapter's display, which is cut at 120 lines, and recorded 0 for the worst chapters.
METRICS_VERSION = 2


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
    bad = []
    for i, line in enumerate((text or "").splitlines(), 1):
        m = TIC_LINE.search(line)
        if m and not re.match(r"\s*\**\s*(none|n/a|—|-|\[)", m.group(1), re.I) and "never" not in line.lower()[:m.start()]:
            bad.append(f"line {i}: {line.strip()[:110]}")
    return bad


def run_check(bookdir, n):
    r = subprocess.run(["bash", "tools/check_chapter.sh", str(n)], cwd=bookdir, capture_output=True, text=True)
    out = r.stdout + r.stderr
    # the echo total from check_chapter's own count (its listing is truncated; the RESULT line can be cut off)
    m_e = (re.search(r"FAIL — (\d+) cross-chapter echo", out) or re.search(r"advisory: (\d+) echoes", out)
           or re.search(r"^RESULT: (\d+) echo", out, re.M))
    m_t = re.search(r"RESULT: FAIL — (\d+) recurring", out)
    met = {"fails": len(re.findall(r"RESULT: *FAIL|over a figurative ceiling", out)),
           "echoes": int(m_e.group(1)) if m_e else 0,
           "tics": int(m_t.group(1)) if m_t else 0}
    fail_lines = [l.strip() for l in out.splitlines() if re.search(r"RESULT: *FAIL|over a figurative ceiling", l)]
    return r.returncode, met, fail_lines


def baseline_of(text):
    try:
        return (json.loads(text) if text else {}).get("chapters", {})
    except json.JSONDecodeError:
        return {}


def baseline_version(text):
    try:
        return int((json.loads(text) if text else {}).get("metrics_version", 1))
    except (json.JSONDecodeError, ValueError):
        return 1


def write_baseline(path, chapters):
    data = {"_about": "Recorded gate debt of chapters finalized before the current gates. Ratchets DOWN only "
                      "(tools/chapter_gate.py). A chapter that reaches ALL CLEAN leaves this file for good.",
            "metrics_version": METRICS_VERSION,
            "chapters": {k: chapters[k] for k in sorted(chapters, key=int)}}
    path.write_text(json.dumps(data, indent=2) + "\n")


def judge(n, rc, met, base):
    """None = pass; otherwise the reason it is blocked."""
    if rc == 0:
        return None
    if base is None:
        return "not clean (a finalized chapter must pass check_chapter.sh)"
    worse = [f"{k} {met[k]} > recorded {base.get(k, 0)}" for k in METRICS if met[k] > base.get(k, 0)]
    return ("worse than its recorded debt: " + "; ".join(worse)) if worse else None


def book_problems(bookdir, rulebook_text, has_bible):
    sys.path.insert(0, str(ROOT / "tools"))
    import sync_gates
    probs = []
    stale = sync_gates.stale(bookdir) if (bookdir / "tools").exists() else ["(no tools/)"]
    if stale or not (bookdir / "tools" / "gate_config.py").exists():
        probs.append("gate kit is older than books/_template/tools (" + ", ".join(stale or ["gate_config.py missing"]) +
                     ") — run: python3 tools/sync_gates.py " + os.path.relpath(bookdir, ROOT))
    if not has_bible:
        probs.append("no character-bible.md — bash tools/ensure-character-bible.sh <book>, then populate it")
    for fn, text in rulebook_text.items():
        for b in tic_lines(text):
            probs.append(f"{fn} gives a character a verbal tic ({b}) — the no-tics law: rewrite it as the "
                         "character's worldview / syntax / evasion / physicality, drawn from their life")
    return probs


# --------------------------------------------------------------------------------------------- precommit
def precommit():
    if conf("CHAPTER_GATES", "enforce") == "off":
        print("chapter gate: CHAPTER_GATES=off in .claude/pipeline.conf — not checking")
        return 0
    floor = float(conf("GENESIS_FLOOR", "8.5") or 8.5)
    lines = git("diff", "--cached", "--name-status", "--no-renames").splitlines()
    staged = {}
    for l in lines:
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
        elif ODD_CH_RX.match(p) and st != "D":
            blocks.append(f"{p}: chapters must live at <book>/manuscript/chapters/chapter-N.md so the gates can "
                          "read them — this one cannot be checked")
        elif p.endswith("/STATE.yaml") and p.startswith("books/") and not p.startswith("books/_"):
            books.setdefault(p[:-len("/STATE.yaml")], set())

    for book, changed in sorted(books.items()):
        bookdir = ROOT / book
        st_new, st_old = load_yaml(show(f":{book}/STATE.yaml")), load_yaml(show(f"HEAD:{book}/STATE.yaml"))
        final_new, final_old = completed(st_new), completed(st_old)
        newly_final = final_new - final_old
        # blobs of the chapters at HEAD: unchanged text that only moved is not re-checked
        head_blobs = {}
        for l in git("ls-tree", "-r", "HEAD", "--", f"{book}/manuscript/chapters/", check=False).splitlines():
            meta, _, path = l.partition("\t")
            m = CH_RX.match(path)
            if m:
                head_blobs[meta.split()[2]] = int(m.group(2))
        # Legacy registration: newly finalized, text unchanged in this commit, and last written before the gates.
        legacy = set()
        for n in newly_final:
            path = f"{book}/manuscript/chapters/chapter-{n}.md"
            s = git("ls-files", "-s", "--", path, check=False).split()
            head = git("rev-parse", f"HEAD:{path}", check=False).strip()
            last = git("log", "-1", "--format=%ct", "--", path, check=False).strip()
            if s and s[1] == head and last.isdigit() and int(last) < GATE_EPOCH:
                legacy.add(n)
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
                continue   # same text as at HEAD (a rename/renumber) — already judged
            todo.add(n)
        for n in sorted(newly_final - legacy):
            if not any(show(f":{book}/evaluations/{f}") is not None for f in (f"chapter-{n}-eval.md", f"chapter-{n:02d}-eval.md")):
                blocks.append(f"{book}: chapter {n} is being finalized with no evaluations/chapter-{n}-eval.md "
                              "(the book-evaluator's independent read is a gate)")
            sc = score(st_new, n)
            if sc is None or sc < floor:
                blocks.append(f"{book}: chapter {n} is being finalized with STATE score {sc} (Genesis Floor {floor} required)")
        if not todo:
            continue

        rule_text = {f: show(f":{book}/{f}") for f in RULEBOOKS}
        for p in book_problems(bookdir, {f: t for f, t in rule_text.items() if t}, rule_text["character-bible.md"] is not None):
            # A commit that only records pre-gate chapters as finished changes no prose: report, don't block.
            (notes if todo <= legacy else blocks).append(f"{book}: {p}")

        tmp = Path(tempfile.mkdtemp(prefix="chapter-gate-"))
        try:
            files = git("ls-files", "--", f"{book}/manuscript/chapters", f"{book}/tools", f"{book}/feedback",
                        f"{book}/voice-bank", f"{book}/STATE.yaml", "tools/shape_check.py").splitlines()
            for i in range(0, len(files), 200):
                git("checkout-index", f"--prefix={tmp}/", "--", *files[i:i + 200])
            exp = tmp / book
            print(f"chapter gate: {book} — checking chapter(s) {sorted(todo)} against the staged text …", flush=True)
            with ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 2)) as ex:
                results = dict(zip(sorted(todo), ex.map(lambda n: run_check(exp, n), sorted(todo))))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

        base_head = baseline_of(show(f"HEAD:{book}/tools/gate_baseline.json"))
        base_idx = baseline_of(show(f":{book}/tools/gate_baseline.json"))
        head_text = show(f"HEAD:{book}/tools/gate_baseline.json")
        # A baseline at HEAD measured by an older (buggy) metric is re-measured, not compared.
        if head_text is not None and baseline_version(head_text) == METRICS_VERSION:
            loosened = [k for k, v in base_idx.items()
                        if k not in base_head or any(v.get(m, 0) > base_head[k].get(m, 0) for m in METRICS)]
            same_multiset = sorted(json.dumps(v, sort_keys=True) for v in base_idx.values()) == \
                sorted(json.dumps(v, sort_keys=True) for v in base_head.values())
            loosened = [k for k in loosened if not (k not in base_head and int(k) in legacy)]
            if loosened and not same_multiset:
                blocks.append(f"{book}: tools/gate_baseline.json loosened for chapter(s) {loosened} — recorded debt "
                              "only ratchets down")
        base = dict(base_idx)
        for n, (rc, met, fl) in results.items():
            final = n in final_new
            if not final:
                notes.append(f"{book} ch.{n}: draft — " + ("ALL CLEAN" if rc == 0 else
                             f"{met['fails']} gate line(s) failing (not blocking until finalized): " + "; ".join(fl[:3])))
                continue
            if n in legacy and rc != 0 and str(n) not in base:
                base[str(n)] = met
                notes.append(f"{book} ch.{n}: finalized before the gates — current state recorded as debt {met} "
                             "(it may only improve from here)")
                continue
            why = judge(n, rc, met, base.get(str(n)))
            if why:
                blocks.append(f"{book}: chapter {n} {why}\n      " + "\n      ".join(fl[:8]))
            elif rc == 0:
                if str(n) in base:
                    del base[str(n)]
                    notes.append(f"{book} ch.{n}: ALL CLEAN — removed from the debt baseline")
                else:
                    notes.append(f"{book} ch.{n}: ALL CLEAN")
            else:
                b = base[str(n)]
                tighter = {k: min(b.get(k, 0), met[k]) for k in METRICS}
                if tighter != {k: b.get(k, 0) for k in METRICS}:
                    notes.append(f"{book} ch.{n}: legacy debt reduced {b} -> {tighter}")
                    base[str(n)] = tighter
                else:
                    notes.append(f"{book} ch.{n}: legacy debt held at {tighter} (no worse; still not clean)")
        if base != base_idx and not blocks:
            bp = bookdir / "tools" / "gate_baseline.json"
            write_baseline(bp, base)
            git("add", "--", str(bp.relative_to(ROOT)))

    for n in notes:
        print("  ✓ " + n)
    if blocks:
        print("\n✗ CHAPTER GATE — commit refused (the book pipeline's standards; docs/QUALITY-GATES.md):", file=sys.stderr)
        for b in blocks:
            print("  - " + b, file=sys.stderr)
        print("\nFix the chapter (book-editor on the failing gates) and commit again. Drafts that are not in "
              "chapters.completed are never blocked.", file=sys.stderr)
        return 1
    return 0


# ----------------------------------------------------------------------------------------- check/baseline
def book_arg(a):
    d = (ROOT / a).resolve() if not Path(a).is_absolute() else Path(a)
    if not (d / "STATE.yaml").exists():
        sys.exit(f"not a book folder (no STATE.yaml): {a}")
    return d


def chapters_on_disk(bookdir):
    return sorted(int(m.group(1)) for p in (bookdir / "manuscript" / "chapters").glob("chapter-*.md")
                  if (m := re.match(r"chapter-(\d+)\.md$", p.name)))


def check(args):
    bookdir = book_arg(args[0])
    ns = [int(a) for a in args[1:]] or chapters_on_disk(bookdir)
    rule = {f: (bookdir / f).read_text() for f in RULEBOOKS if (bookdir / f).exists()}
    probs = book_problems(bookdir, rule, (bookdir / "character-bible.md").exists())
    for p in probs:
        print("BOOK: " + p)
    base = baseline_of((bookdir / "tools" / "gate_baseline.json").read_text()
                       if (bookdir / "tools" / "gate_baseline.json").exists() else None)
    final = completed(load_yaml((bookdir / "STATE.yaml").read_text()))
    bad = len(probs)
    with ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 2)) as ex:
        res = dict(zip(ns, ex.map(lambda n: run_check(bookdir, n), ns)))
    for n, (rc, met, fl) in res.items():
        tag = "final" if n in final else "draft"
        why = judge(n, rc, met, base.get(str(n))) if n in final else None
        state = "ALL CLEAN" if rc == 0 else (f"BLOCKED: {why}" if why else f"debt {met}")
        print(f"ch.{n:>3} [{tag}] {state}")
        bad += bool(why)
    return 1 if bad else 0


def baseline(args):
    bookdir = book_arg(args[0])
    bp = bookdir / "tools" / "gate_baseline.json"
    final = sorted(completed(load_yaml((bookdir / "STATE.yaml").read_text())) & set(chapters_on_disk(bookdir)))
    with ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 2)) as ex:
        res = dict(zip(final, ex.map(lambda n: run_check(bookdir, n), final)))
    old = baseline_of(bp.read_text()) if bp.exists() else None
    if bp.exists() and baseline_version(bp.read_text()) != METRICS_VERSION:
        old = None   # recorded by an older measurement: re-measure from scratch
    chapters = {}
    for n, (rc, met, _) in res.items():
        if rc != 0:
            if old is not None and str(n) not in old:
                print(f"ch.{n}: not clean but had no recorded debt — not adding it (fix the chapter)")
                continue
            chapters[str(n)] = met if old is None else {k: min(met[k], old[str(n)].get(k, 0)) for k in METRICS}
    write_baseline(bp, chapters)
    print(f"{bp.relative_to(ROOT)}: {len(chapters)} of {len(final)} finalized chapter(s) carry recorded debt")
    return 0


if __name__ == "__main__":
    cmd, rest = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("", [])
    sys.exit({"precommit": lambda: precommit(), "check": lambda: check(rest),
              "baseline": lambda: baseline(rest)}.get(cmd, lambda: print(__doc__) or 2)())
