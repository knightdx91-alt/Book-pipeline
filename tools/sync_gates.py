#!/usr/bin/env python3
"""sync_gates.py — keep every book's gate kit identical to books/_template/tools.

The gate scripts (check_chapter.sh, style_check, tic_report, voice_wear_check, …) are SHARED: each
book carries a byte-identical copy so it can run on its own, and a book's own choices live in its
tools/gate_config.py. This tool is what keeps "identical" true. A book whose gates lag the template
is checked by an older standard, so the pre-commit gate (tools/chapter_gate.py) refuses chapter
commits for it until it is synced.

  python3 tools/sync_gates.py books/<slug>     # upgrade one book
  python3 tools/sync_gates.py --all            # upgrade every book
  python3 tools/sync_gates.py --check [--all | books/<slug>]   # report; exit 1 if any book lags

First sync of a book written before gate_config.py existed: its settings (style ALLOWLIST, world
terms, narrator, retired phrases, threshold calibration) are read out of its old scripts and
written to tools/gate_config.py, so nothing the book had decided is lost. Old "deliberate motif"
and character-device lists are NOT carried over as exemptions: under the no-tics law they are the
very habits the gates now catch. They are recorded in gate_config.py as a comment for the reviser.
"""
import ast, filecmp, os, pprint, shutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "books" / "_template" / "tools"
# The shared scripts. Everything else in a book's tools/ (gate_config.py, closed_ledger.tsv,
# echo_grandfathered.txt, gate_baseline.json, build_pdf.py, book-specific helpers) is the book's own.
SHARED = ["check_chapter.sh", "style_check.py", "grammar_check.py", "rhythm_check.py",
          "show_tell_check.py", "voice_wear_check.py", "tic_report.py", "metaphor_check.py",
          "closed_check.py"]
SEEDED = ["closed_ledger.tsv", "echo_grandfathered.txt"]   # created empty if missing, never overwritten


def books():
    out = []
    for st in sorted((ROOT / "books").glob("**/STATE.yaml")):
        d = st.parent
        rel = d.relative_to(ROOT / "books")
        if rel.parts[0].startswith("_") or "research" in rel.parts or "superseded" in rel.parts:
            continue
        out.append(d)
    return out


def stale(book):
    t = book / "tools"
    return [f for f in SHARED if not (t / f).exists() or not filecmp.cmp(TEMPLATE / f, t / f, shallow=False)]


def literal(path, name):
    """The literal value assigned to NAME at module level in PATH, or None."""
    try:
        tree = ast.parse(path.read_text())
    except (OSError, SyntaxError):
        return None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            try:
                return ast.literal_eval(node.value)
            except ValueError:
                return None
    return None


def argdefault(path, flag):
    """Default of an argparse option in PATH (e.g. '--max-emdash'), or None."""
    try:
        tree = ast.parse(path.read_text())
    except (OSError, SyntaxError):
        return None
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "add_argument" and node.args:
            if isinstance(node.args[0], ast.Constant) and node.args[0].value == flag:
                for kw in node.keywords:
                    if kw.arg == "default":
                        try:
                            return ast.literal_eval(kw.value)
                        except ValueError:
                            return None
    return None


def migrate_config(book):
    """Build gate_config.py from a book's pre-gate_config scripts."""
    t = book / "tools"
    tmpl = {n: literal(TEMPLATE / "gate_config.py", n) for n in
            ("ALLOWLIST", "MOTIFS", "WORLD_TERMS", "CREDENTIAL_PATTERNS", "CREDENTIAL_MAX", "DEFAULT_POV",
             "SELF_REPEAT_ALLOW", "EXTRA_RETIRED", "CHARACTER_DEVICES")}
    cfg, notes = dict(tmpl), []
    allow = literal(t / "style_check.py", "ALLOWLIST")
    if allow:
        cfg["ALLOWLIST"] = allow
    tic = t / "tic_report.py"
    new_tic = tic.exists() and "recurrence_scan" in tic.read_text()
    if new_tic:   # already the no-tics tic_report: its lists mean what gate_config means
        for n in ("MOTIFS", "WORLD_TERMS", "CREDENTIAL_PATTERNS", "CREDENTIAL_MAX"):
            v = literal(tic, n)
            if v not in (None, [], ""):
                cfg[n] = v
    else:
        old = literal(tic, "MOTIFS")
        if old:
            notes.append("old tic_report MOTIFS (deliberate-motif list, NOT carried: under the no-tics law "
                         f"these are habits to thin, not exemptions): {old!r}")
        if allow:
            cfg["MOTIFS"] = [a[0] if isinstance(a, (list, tuple)) else a for a in allow]
    vw = t / "voice_wear_check.py"
    pov = literal(vw, "DEFAULT_POV")
    if pov:
        cfg["DEFAULT_POV"] = pov
    sra = literal(vw, "SELF_REPEAT_ALLOW")
    if sra:
        cfg["SELF_REPEAT_ALLOW"] = sra
    elif allow:
        cfg["SELF_REPEAT_ALLOW"] = [str(a[0] if isinstance(a, (list, tuple)) else a).lower() for a in allow]
    retired = literal(vw, "BOOK_WIDE_RETIRED") or []
    base_retired = literal(TEMPLATE / "voice_wear_check.py", "BOOK_WIDE_RETIRED") or []
    extra = [r for r in retired if r not in base_retired]
    if extra:
        cfg["EXTRA_RETIRED"] = extra
    devs = literal(vw, "CHARACTER_DEVICES")
    if devs:
        notes.append("old voice_wear CHARACTER_DEVICES (per-character device CAPS — a device allowance, NOT "
                     "carried; the no-tics law gives no character a device): " + repr(devs))
    # Threshold calibration the book had: keep only values STRICTER than the pipeline standard.
    style, std = {}, {"--max-simile": 4.0, "--max-emdash": 4, "--max-adverb": 20.0, "--tic-ratio": 6.0}
    for flag, s in std.items():
        v = argdefault(t / "style_check.py", flag)
        if isinstance(v, (int, float)) and v < s:
            style[flag[2:].replace("-", "_")] = v
        elif isinstance(v, (int, float)) and v > s:
            notes.append(f"old style_check {flag} default {v} was LOOSER than the pipeline standard {s}; "
                         "the standard now applies (restore it in STYLE_DEFAULTS only on an author ruling)")
    cfg["STYLE_DEFAULTS"] = style
    cfg["METAPHOR_DEFAULTS"] = {}
    return cfg, notes


def write_config(book, cfg, notes):
    head = (TEMPLATE / "gate_config.py").read_text().split('"""', 2)
    doc = '"""' + head[1] + '"""\n'
    lines = [doc, "# Generated by tools/sync_gates.py from this book's pre-gate_config scripts. Edit freely.\n"]
    for n in notes:
        lines.append("# MIGRATION NOTE: " + n.replace("\n", " ") + "\n")
    lines.append("\n")
    for k, v in cfg.items():
        lines.append(f"{k} = {pprint.pformat(v, width=100, sort_dicts=False)}\n")
    (book / "tools" / "gate_config.py").write_text("".join(lines))


def sync(book, quiet=False):
    t = book / "tools"
    t.mkdir(exist_ok=True)
    msgs = []
    if not (t / "gate_config.py").exists():
        cfg, notes = migrate_config(book)
        write_config(book, cfg, notes)
        msgs.append("gate_config.py created" + (f" ({len(notes)} migration note(s))" if notes else ""))
    for f in SEEDED:
        if not (t / f).exists():
            shutil.copy2(TEMPLATE / f, t / f)
    changed = stale(book)
    for f in changed:
        shutil.copy2(TEMPLATE / f, t / f)
    if changed:
        msgs.append("synced " + ", ".join(changed))
    if not quiet:
        print(f"{book.relative_to(ROOT)}: " + ("; ".join(msgs) if msgs else "current"))
    return changed


def main(argv):
    check = "--check" in argv
    targets = [a for a in argv if not a.startswith("--")]
    if "--all" in argv or not targets:
        bl = books()
    else:
        bl = [Path(a).resolve() for a in targets]
    if check:
        bad = [(b, stale(b)) for b in bl]
        bad = [(b, s) for b, s in bad if s or not (b / "tools" / "gate_config.py").exists()]
        for b, s in bad:
            print(f"STALE {b.relative_to(ROOT)}: " + (", ".join(s) if s else "no gate_config.py"))
        if not bad:
            print(f"gates current in {len(bl)} book(s)")
        return 1 if bad else 0
    for b in bl:
        sync(b)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
