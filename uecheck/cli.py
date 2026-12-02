"""Command line entry point."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import campaign, config, engine, inventory, report

BANNER = """\
uecheck - UE mod crash screening
  game : %s (%s)
  paks : %s
  mods : %s
  plan : %d mod(s), groups of %d, %ss per launch
"""


def _root(args) -> Path:
    return Path(args.root).resolve() if args.root else Path.cwd()


def _cfg(args) -> tuple[Path, dict]:
    root = _root(args)
    return root, config.load(root)


def _mods(root: Path, cfg: dict) -> list[inventory.Mod]:
    try:
        inv = inventory.load(root)
    except FileNotFoundError:
        inv = []
    if not inv:
        inv = inventory.build(config.sources_dir(root, cfg))
        inventory.save(root, inv)
    return inv


def _pick(mods: list[inventory.Mod], only: str | None) -> list[inventory.Mod]:
    if not only:
        return mods
    wanted = [s.strip().lower() for s in only.split(",") if s.strip()]
    out = [m for m in mods if m.id in wanted or m.label.lower() in wanted]
    missing = set(wanted) - {m.id for m in out} - {m.label.lower() for m in out}
    if missing:
        raise SystemExit("unknown mod(s): %s\nrun `uecheck list` to see ids" % ", ".join(sorted(missing)))
    return out


# --------------------------------------------------------------------- commands
def cmd_init(args) -> int:
    root = _root(args)
    root.mkdir(parents=True, exist_ok=True)
    print("Looking for UE games in your Steam libraries...")
    guess = config.guess_install(args.hint or "") or {}
    if guess:
        print("found: %s" % guess.get("paks_dir"))

    def ask(prompt: str, default: str) -> str:
        if args.yes and default:
            return default
        val = input("%s [%s]: " % (prompt, default)).strip()
        return val or default

    paks = ask("Path to <Game>/Content/Paks", guess.get("paks_dir", ""))
    if not paks:
        print("aborted: a Paks folder is required")
        return 2
    proc = ask("Game process name (no .exe)", guess.get("process", ""))
    appid = ask("Steam app id (blank = launch exe directly)", str(guess.get("steam_appid", "") or ""))
    exe = ""
    if not appid:
        exe = ask("Game exe path", guess.get("exe", ""))
    name = ask("Game name", guess.get("name", Path(paks).parent.parent.name))

    cfg = config.default_config()
    cfg["game"].update({
        "name": name, "process": proc, "paks_dir": paks,
        "crash_dir": guess.get("crash_dir", ""), "exe": exe,
        "steam_appid": int(appid) if appid.isdigit() else 0,
        "branch": guess.get("branch", ""),
    })
    config.validate(cfg)
    path = config.save(root, cfg)
    (config.sources_dir(root, cfg)).mkdir(parents=True, exist_ok=True)
    print("\nwrote %s" % path)
    print("drop mod .zip files into %s, then run `uecheck list`" % config.sources_dir(root, cfg))
    return 0


def cmd_list(args) -> int:
    root, cfg = _cfg(args)
    mods = inventory.build(config.sources_dir(root, cfg))
    inventory.save(root, mods)
    if not mods:
        print("no mods found in %s" % config.sources_dir(root, cfg))
        return 1
    width = max(len(m.id) for m in mods)
    for m in mods:
        print("%-*s  %5.1f MB  %d pak(s)  %s" % (width, m.id, m.size / 1e6, len(m.paks), m.label))
    print("\n%d mod(s)" % len(mods))
    return 0


def cmd_screen(args) -> int:
    root, cfg = _cfg(args)
    if args.group_size:
        cfg["run"]["group_size"] = args.group_size
    if args.alive:
        cfg["run"]["alive_sec"] = args.alive
    mods = _pick(_mods(root, cfg), args.only)
    if args.limit:
        mods = mods[: args.limit]
    print(BANNER % (cfg["game"]["name"], cfg["game"]["process"], cfg["game"]["paks_dir"],
                    config.sources_dir(root, cfg), len(mods), cfg["run"]["group_size"],
                    cfg["run"]["alive_sec"]))
    if args.dry_run:
        for m in mods:
            print("  would test: %s" % m.id)
        return 0

    camp = campaign.Campaign(root, cfg, mods)
    camp.baseline()
    pending = [m for m in mods if not camp.status(m.id) or args.redo]
    print("%d mod(s) pending\n" % len(pending))
    try:
        camp.screen(pending)
        if not args.fast:
            # A group that survives proves nothing about its members: a broken pak
            # hides behind a healthy one that mounts later. Confirm one by one.
            confirm = [m for m in mods
                       if camp.status(m.id) in (campaign.OK_GROUP, campaign.UNKNOWN,
                                                campaign.NO_MOUNT)]
            if confirm:
                print("\nconfirming %d mod(s) individually" % len(confirm))
                camp.verify_all(confirm)
    except KeyboardInterrupt:
        print("\ninterrupted - progress saved, rerun to resume")
    finally:
        engine.restore(root, cfg)
    path = report.write(root, cfg)
    print("\nreport -> %s" % path)
    _print_summary(camp)
    return 0


def cmd_verify(args) -> int:
    root, cfg = _cfg(args)
    if args.alive:
        cfg["run"]["alive_sec"] = args.alive
    mods = _pick(_mods(root, cfg), args.only)
    camp = campaign.Campaign(root, cfg, mods)
    camp.baseline()
    targets = mods if args.redo else [
        m for m in mods if camp.status(m.id) in (None, campaign.OK_GROUP, campaign.UNKNOWN, campaign.NO_MOUNT)
    ]
    print("%d mod(s) to verify individually" % len(targets))
    if args.dry_run:
        for m in targets:
            print("  would verify: %s" % m.id)
        return 0
    try:
        camp.verify_all(targets)
    except KeyboardInterrupt:
        print("\ninterrupted - progress saved, rerun to resume")
    finally:
        engine.restore(root, cfg)
    path = report.write(root, cfg)
    print("\nreport -> %s" % path)
    _print_summary(camp)
    return 0


def cmd_run(args) -> int:
    """One manual round: --mod ID (repeatable) or --vanilla."""
    root, cfg = _cfg(args)
    mods = []
    if not args.vanilla:
        if not args.mod:
            raise SystemExit("pass --mod <id> (repeatable) or --vanilla")
        mods = _pick(_mods(root, cfg), ",".join(args.mod))
    res = engine.run_round(root, cfg, mods, "manual_" + str(int(__import__("time").time())))
    print(json.dumps(res.raw, indent=2, ensure_ascii=False))
    return 0 if res.verdict == "OK" else 1


def cmd_status(args) -> int:
    root, cfg = _cfg(args)
    st = campaign.Campaign(root, cfg, _mods(root, cfg))
    buckets = st.summary()
    print("baseline: %s" % st.state.get("baseline", "not run"))
    for key in (campaign.CRASH, campaign.UNKNOWN, campaign.NO_MOUNT,
                campaign.OK_SINGLE, campaign.OK_GROUP):
        rows = buckets.get(key, [])
        print("%-10s %3d  %s" % (key, len(rows), ", ".join(sorted(rows)[:8]) + (" ..." if len(rows) > 8 else "")))
    return 0


def cmd_report(args) -> int:
    root, cfg = _cfg(args)
    path = report.write(root, cfg)
    print(path.read_text(encoding="utf-8"))
    return 0


def cmd_restore(args) -> int:
    root, cfg = _cfg(args)
    n = engine.restore(root, cfg)
    print("removed %d probe pak(s) from %s" % (n, cfg["game"]["paks_dir"]))
    return 0


def _print_summary(camp: campaign.Campaign) -> None:
    buckets = camp.summary()
    print("\n--- summary ---")
    for key in (campaign.CRASH, campaign.UNKNOWN, campaign.NO_MOUNT,
                campaign.OK_SINGLE, campaign.OK_GROUP):
        print("%-10s %3d" % (key, len(buckets.get(key, []))))
    crashes = buckets.get(campaign.CRASH, [])
    if crashes:
        print("\nconfirmed crashes: %s" % ", ".join(sorted(crashes)))


# --------------------------------------------------------------------- parser
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="uecheck",
        description="Find UE4/UE5 mods that crash your game, silently and unattended.",
    )
    p.add_argument("--root", help="working folder holding uecheck.json (default: cwd)")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("init", help="detect the game and write uecheck.json")
    s.add_argument("--hint", help="part of the process name, e.g. FSD-Win64-Shipping")
    s.add_argument("-y", "--yes", action="store_true", help="accept detected values")
    s.set_defaults(func=cmd_init)

    s = sub.add_parser("list", help="scan the mods folder and refresh inventory.json")
    s.set_defaults(func=cmd_list)

    s = sub.add_parser("screen", help="group screening with bisection (fast pass)")
    s.add_argument("--group-size", type=int)
    s.add_argument("--alive", type=float, help="seconds a launch must survive")
    s.add_argument("--only", help="comma separated mod ids")
    s.add_argument("--limit", type=int, help="test at most N mods")
    s.add_argument("--redo", action="store_true", help="ignore previous results")
    s.add_argument("--fast", action="store_true",
                   help="stop after the group pass (may miss mods masked by groupmates)")
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(func=cmd_screen)

    s = sub.add_parser("verify", help="re-test mods one at a time (precise pass)")
    s.add_argument("--only", help="comma separated mod ids")
    s.add_argument("--alive", type=float)
    s.add_argument("--redo", action="store_true", help="include already verified mods")
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(func=cmd_verify)

    s = sub.add_parser("run", help="one manual round")
    s.add_argument("--mod", action="append", help="mod id (repeatable)")
    s.add_argument("--vanilla", action="store_true", help="launch with no probe pak")
    s.set_defaults(func=cmd_run)

    s = sub.add_parser("status", help="show the running tally")
    s.set_defaults(func=cmd_status)

    s = sub.add_parser("report", help="write and print report.md")
    s.set_defaults(func=cmd_report)

    s = sub.add_parser("restore", help="remove staged probe paks from the game")
    s.set_defaults(func=cmd_restore)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (config.ConfigError, FileNotFoundError, RuntimeError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
