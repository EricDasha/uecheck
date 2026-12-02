"""Human-readable report built from state.json."""
from __future__ import annotations

import json
import time
from pathlib import Path

from .campaign import CRASH, NO_MOUNT, OK_GROUP, OK_SINGLE, STATE, UNKNOWN

ORDER = [CRASH, UNKNOWN, NO_MOUNT, OK_SINGLE, OK_GROUP]

TITLES = {
    CRASH: "Confirmed crashes",
    UNKNOWN: "Undecided (ran, but no usable evidence)",
    NO_MOUNT: "Not mounted (pak ignored by the engine)",
    OK_SINGLE: "Works alone (individually verified)",
    OK_GROUP: "Works in a group (not individually verified)",
}


def load_state(root: Path) -> dict:
    p = Path(root) / STATE
    if not p.exists():
        raise FileNotFoundError("no state.json - run a screen or verify first")
    return json.loads(p.read_text(encoding="utf-8"))


def build(root: Path, cfg: dict) -> str:
    st = load_state(root)
    results = st.get("results", {})
    buckets: dict[str, list[tuple[str, dict]]] = {k: [] for k in ORDER}
    for mod_id, rec in results.items():
        buckets.setdefault(rec["status"], []).append((mod_id, rec))
    for rows in buckets.values():
        rows.sort(key=lambda r: r[1].get("label", "").lower())

    total = len(results)
    counts = {k: len(buckets.get(k, [])) for k in ORDER}
    lines: list[str] = []
    add = lines.append

    add("# UE mod compatibility report")
    add("")
    add("- game: **%s** (`%s`)" % (cfg["game"].get("name") or "?", cfg["game"].get("process")))
    if cfg["game"].get("branch"):
        add("- branch: %s" % cfg["game"]["branch"])
    add("- generated: %s" % time.strftime("%Y-%m-%d %H:%M:%S"))
    add("- baseline launch: %s" % st.get("baseline", "not run"))
    add("- rounds: %d" % sum(1 for _ in st.get("log", [])))
    add("- mods judged: %d" % total)
    add("")
    add("| result | count |")
    add("| --- | --- |")
    for k in ORDER:
        add("| %s | %d |" % (TITLES[k], counts[k]))
    add("")

    if buckets.get(CRASH):
        add("## %s" % TITLES[CRASH])
        add("")
        add("| mod | signal | round |")
        add("| --- | --- | --- |")
        for mod_id, rec in buckets[CRASH]:
            d = rec.get("detail", {})
            sig = (d.get("error") or d.get("event") or d.get("crashType") or "crash dir created")
            sig = sig.replace("\n", " ").replace("|", "\\|")[:120]
            add("| `%s` | %s | %s |" % (mod_id, sig, d.get("round", "?")))
        add("")

    for key in (UNKNOWN, NO_MOUNT, OK_SINGLE, OK_GROUP):
        rows = buckets.get(key) or []
        if not rows:
            continue
        add("## %s" % TITLES[key])
        add("")
        add(", ".join("`%s`" % mid for mid, _ in rows))
        add("")
        if key == OK_GROUP:
            add("> These passed **inside a group only**. Mods in one group can overwrite each")
            add("> other's assets, so a bad mod can hide behind a good one. Run")
            add("> `uecheck verify` on this list before trusting them.")
            add("")

    add("## How to reproduce")
    add("")
    add("```")
    add("uecheck screen            # groups of %d, bisect on crash" % cfg["run"]["group_size"])
    add("uecheck verify --only-id  # individually re-test the ok-group list")
    add("uecheck report            # regenerate this file")
    add("uecheck restore           # remove staged probe paks")
    add("```")
    add("")
    return "\n".join(lines)


def write(root: Path, cfg: dict) -> Path:
    text = build(root, cfg)
    out = Path(root) / "report.md"
    out.write_text(text, encoding="utf-8")
    return out
