#!/usr/bin/env python3
"""contradiction_check.py — every book must have ZERO open contradictions (author, 2026-10-27).

"Fix the contradictions as well, there should be none across the book, this goes for any book I do."

Reads a book's ENTITY_STATE.yaml and lists every contradiction that is still open. It understands the
shapes the entity-tracker has written across books:
  - a count:            open_contradictions: 3
  - a list of entries:  any list under a key containing "contradiction" or "conflict"
                        (meta.contradictions, conflicts, conflicts_index …); an entry is OPEN when its
                        flag / status / state says UNRESOLVED, OPEN or PENDING (and not RESOLVED / CLOSED)
  - per-field conflicts: a `conflict:` sub-field holding `flag: UNRESOLVED`
A contradiction is resolved only when the two places agree on their face — by fixing the page or the
record that is wrong. "Compatible if read this way", "by design" or "recorded, not judged" is NOT resolved.

  python3 tools/contradiction_check.py books/<slug>      # exit 1 if any contradiction is open
The commit gate (tools/chapter_gate.py) refuses to finalize a chapter while its book has any open.
"""
import re, sys
from pathlib import Path

OPEN_RX = re.compile(r"^\s*(unresolved|open|pending)\b", re.I)
CLOSED_RX = re.compile(r"^\s*(resolved|closed|fixed|auto-resolved|n/?a)\b", re.I)
STATUS_KEYS = ("flag", "status", "state", "resolution_status")


def _entry_open(e):
    if not isinstance(e, dict):
        return isinstance(e, str) and bool(e.strip()) and not CLOSED_RX.match(e)
    vals = [str(e[k]) for k in STATUS_KEYS if k in e and e[k] is not None]
    if not vals:
        return False                                  # an entry with no status field is a record, not a flag
    if any(CLOSED_RX.match(v) for v in vals):
        return False
    return any(OPEN_RX.match(v) for v in vals)


def _label(e, path):
    if isinstance(e, dict):
        ident = e.get("id") or e.get("entity") or path
        what = e.get("summary") or e.get("note") or e.get("prose") or e.get("value") or ""
        return f"{ident}: {str(what).strip()[:120]}"
    return f"{path}: {str(e).strip()[:120]}"


def open_contradictions(data):
    """Return (count_from_counters, [labels of open entries])."""
    counted, found = 0, []

    def walk(o, path, in_list_key=False):
        nonlocal counted
        if isinstance(o, dict):
            for k, v in o.items():
                key = str(k).lower()
                p = f"{path}.{k}" if path else str(k)
                if key == "open_contradictions" and isinstance(v, int):
                    counted = max(counted, v)
                    continue
                if key == "conflict" and isinstance(v, (dict, list)):      # per-field conflict sub-field
                    items = v if isinstance(v, list) else [v]
                    for i, e in enumerate(items):
                        if _entry_open(e):
                            found.append(_label(e, p))
                    continue
                if ("contradiction" in key or "conflict" in key) and isinstance(v, list):
                    for i, e in enumerate(v):
                        if _entry_open(e):
                            found.append(_label(e, f"{p}[{i}]"))
                    continue
                walk(v, p)
        elif isinstance(o, list):
            for i, e in enumerate(o):
                walk(e, f"{path}[{i}]")

    walk(data, "")
    return counted, found


def check_text(text):
    try:
        import yaml
        data = yaml.safe_load(text) or {}
    except Exception as exc:
        # Hand-edited files that are not strict YAML: read the counters and flags as text instead.
        # Say so loudly: a file that USED to parse and has just been broken by an edit must not pass
        # silently (found on The Brilliant Mind, 2026-11-18, when a bad quote broke ENTITY_STATE.yaml).
        first = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
        print(f"  WARNING: ENTITY_STATE.yaml is not valid YAML ({first}); fell back to a text scan, "
              f"which can miss contradictions. Fix the YAML if this file normally parses.", file=sys.stderr)
        counted = max([int(m) for m in re.findall(r"(?m)^\s*open_contradictions:\s*(\d+)", text)] or [0])
        found = [f"line {text[:m.start()].count(chr(10)) + 1}: flag UNRESOLVED"
                 for m in re.finditer(r"""(?mi)^\s*-?\s*(?:flag|status):\s*["']?(?:unresolved|open)\b""", text)]
        return max(counted, len(found)), found
    counted, found = open_contradictions(data)
    n = max(counted, len(found))
    return n, found


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    bad = 0
    for a in argv:
        p = Path(a) / "ENTITY_STATE.yaml"
        if not p.exists():
            print(f"{a}: no ENTITY_STATE.yaml — nothing to check")
            continue
        n, found = check_text(p.read_text())
        if n:
            bad += 1
            print(f"{a}: {n} OPEN contradiction(s) — zero allowed (author, 2026-10-27)")
            for f in found:
                print("  - " + f)
        else:
            print(f"{a}: 0 open contradictions")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
