"""Staging mod paks into the game and running one silent launch round."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .inventory import Mod

PS1 = Path(__file__).with_name("runner.ps1")
LEDGER = "staged.json"
CACHE = "cache"


@dataclass
class RoundResult:
    label: str
    mods: list[str]
    verdict: str
    started: bool
    launch_sec: float | None
    exit_sec: float | None
    mounted: list[bool] | None
    crash_dirs: list[str]
    crash: dict | None
    event_log: list[str]
    raw: dict


class Stager:
    """Copies mod paks into the game's Paks dir under names that load last."""

    def __init__(self, root: Path, cfg: dict):
        self.root = Path(root)
        self.game = cfg["game"]
        self.paks_dir = Path(self.game["paks_dir"])
        self.prefix = self.game.get("probe_prefix", "zzz_uecheck_")
        self.suffix = self.game.get("probe_suffix", "_P.pak")
        self.cache = self.root / CACHE
        self.cache.mkdir(parents=True, exist_ok=True)

    # ---------------------------------------------------------------- helpers
    def _ledger(self) -> list[str]:
        p = self.root / LEDGER
        if not p.exists():
            return []
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return []

    def _write_ledger(self, paths: list[str]) -> None:
        (self.root / LEDGER).write_text(json.dumps(paths), encoding="utf-8")

    def sweep(self) -> int:
        """Remove probe paks we (or a crashed earlier run) left behind."""
        removed = 0
        for p in list(self.paks_dir.glob(self.prefix + "*" + self.suffix)):
            try:
                p.unlink()
                removed += 1
            except OSError:
                pass
        self._write_ledger([])
        return removed

    def _materialise(self, mod: Mod) -> list[Path]:
        out: list[Path] = []
        if mod.kind == "zip":
            dest = self.cache / mod.id
            dest.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(mod.source) as zf:
                for member in mod.paks:
                    target = dest / Path(member).name
                    if target.exists() and target.stat().st_size > 0:
                        out.append(target)
                        continue
                    with zf.open(member) as src, open(target, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    out.append(target)
        else:
            out = [Path(p) for p in mod.paks]
        return out

    def stage(self, mods: list[Mod], token: str) -> list[Path]:
        self.sweep()
        staged: list[Path] = []
        index = 0
        for mod in mods:
            for pak in self._materialise(mod):
                index += 1
                name = "%s%s_%02d%s" % (self.prefix, token, index, self.suffix)
                dst = self.paks_dir / name
                shutil.copy2(pak, dst)
                staged.append(dst)
        self._write_ledger([str(p) for p in staged])
        return staged

    def clear(self) -> None:
        for raw in self._ledger():
            try:
                Path(raw).unlink()
            except OSError:
                pass
        self._write_ledger([])


def run_round(root: Path, cfg: dict, mods: list[Mod], label: str,
              alive_sec: float | None = None) -> RoundResult:
    """Stage `mods` (empty list = vanilla baseline), launch, judge, clean up."""
    root = Path(root)
    game = cfg["game"]
    run = cfg["run"]
    results = root / "results"
    results.mkdir(exist_ok=True)

    stager = Stager(root, cfg)
    alive = alive_sec if alive_sec is not None else run["alive_sec"]
    token = "".join(ch for ch in label.lower() if ch.isalnum())[:24] or "run"

    try:
        probes = stager.stage(mods, token)
        out_file = results / ("%s.json" % label)
        argv = [
            "powershell", "-NoProfile", "-NonInteractive",
            "-ExecutionPolicy", "Bypass", "-File", str(PS1),
            "-ProcessName", game["process"],
            "-PaksDir", game["paks_dir"],
            "-AliveSec", str(alive),
            "-LaunchTimeoutSec", str(run["launch_timeout_sec"]),
            "-SettleMs", str(run["settle_ms"]),
            "-OutFile", str(out_file),
            "-ProbePrefix", game.get("probe_prefix", "zzz_uecheck_"),
        ]
        if game.get("crash_dir"):
            argv += ["-CrashDir", game["crash_dir"]]
        if game.get("steam_appid"):
            argv += ["-SteamAppId", str(game["steam_appid"])]
            argv += ["-LaunchArgs", game.get("launch_args", "")]
        else:
            argv += ["-DirectExe", game["exe"]]
            argv += ["-LaunchArgs", game.get("launch_args", "")]
        if probes:
            argv += ["-ProbesRaw", "|".join(str(p) for p in probes)]
        if run.get("off_screen", True):
            argv += ["-OffScreen"]

        proc = subprocess.run(argv, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        if proc.returncode != 0 or not out_file.exists():
            raise RuntimeError(
                "runner failed (exit %s)\n%s\n%s"
                % (proc.returncode, (proc.stdout or "")[-2000:], (proc.stderr or "")[-2000:])
            )
        raw = json.loads(out_file.read_text(encoding="utf-8-sig"))
    finally:
        stager.clear()

    return RoundResult(
        label=label,
        mods=[m.id for m in mods],
        verdict=raw.get("verdict", "SUSPECT"),
        started=bool(raw.get("started")),
        launch_sec=raw.get("launchSec"),
        exit_sec=raw.get("exitSec"),
        mounted=raw.get("pakLocked"),
        crash_dirs=raw.get("crashDirs") or [],
        crash=raw.get("crashSummary"),
        event_log=raw.get("eventLog") or [],
        raw=raw,
    )


def restore(root: Path, cfg: dict) -> int:
    """Public cleanup: always safe to run, even after a crashed sweep."""
    return Stager(root, cfg).sweep()


def kill_stale(cfg: dict) -> list[str]:
    """Kill leftover game / crash-reporter processes so a round starts clean."""
    killed: list[str] = []
    names = [cfg["game"]["process"], "CrashReport", "CrashReportClient"]
    for name in names:
        try:
            proc = subprocess.run(
                ["taskkill", "/F", "/IM", name + ".exe"],
                capture_output=True, text=True,
            )
            if proc.returncode == 0:
                killed.append(name)
        except OSError:
            pass
    return killed


if __name__ == "__main__":  # pragma: no cover
    sys.exit("run `python -m uecheck` instead")
