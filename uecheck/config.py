"""Configuration: load, validate, and auto-detect a game install.

Everything is plain JSON so a user can hand-edit it.  No third-party deps.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

CONFIG_NAME = "uecheck.json"

DEFAULTS = {
    "game": {
        "name": "",
        "process": "",          # e.g. FSD-Win64-Shipping
        "steam_appid": 0,       # preferred launch path (Steam DRM)
        "branch": "",           # informational: public / experimental / beta
        "exe": "",              # fallback when steam_appid is 0
        "paks_dir": "",         # <Game>/Content/Paks
        "crash_dir": "",        # <Game>/Saved/Crashes (optional)
        "launch_args": "-windowed -ResX=480 -ResY=270 -nosound",
        "probe_prefix": "zzz_uecheck_",
        "probe_suffix": "_P.pak",
    },
    "run": {
        "alive_sec": 14,
        "launch_timeout_sec": 75,
        "settle_ms": 1200,
        "group_size": 5,
        "retries": 1,
        "off_screen": True,
    },
    "sources": {
        "dir": "mods",          # folder holding mod .zip files and/or mod folders
    },
}


class ConfigError(RuntimeError):
    pass


def _merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def default_config() -> dict:
    """A fresh copy of the defaults, safe to mutate."""
    return _merge(DEFAULTS, {})


def config_path(root: Path) -> Path:
    return Path(root) / CONFIG_NAME


def load(root: Path) -> dict:
    p = config_path(root)
    if not p.exists():
        raise ConfigError(
            "no %s in %s - run `uecheck init` first" % (CONFIG_NAME, root)
        )
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError("%s is not valid JSON: %s" % (p, exc))
    cfg = _merge(DEFAULTS, raw)
    validate(cfg)
    return cfg


def save(root: Path, cfg: dict) -> Path:
    p = config_path(root)
    p.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return p


def validate(cfg: dict) -> None:
    game = cfg["game"]
    for key in ("process", "paks_dir"):
        if not game.get(key):
            raise ConfigError("game.%s is required" % key)
    paks = Path(game["paks_dir"])
    if not paks.is_dir():
        raise ConfigError("game.paks_dir does not exist: %s" % paks)
    if not game.get("steam_appid") and not game.get("exe"):
        raise ConfigError("set game.steam_appid or game.exe")
    if game.get("exe") and not Path(game["exe"]).exists():
        raise ConfigError("game.exe does not exist: %s" % game["exe"])
    if not game.get("probe_suffix", "").lower().endswith(".pak"):
        raise ConfigError("game.probe_suffix must end with .pak")
    if cfg["run"]["alive_sec"] <= 0:
        raise ConfigError("run.alive_sec must be > 0")


def sources_dir(root: Path, cfg: dict) -> Path:
    d = Path(cfg["sources"]["dir"])
    return d if d.is_absolute() else Path(root) / d


# ---------------------------------------------------------------- detection

_STEAM_ROOTS = [
    r"C:\Program Files (x86)\Steam",
    r"C:\Program Files\Steam",
    r"D:\Steam",
    r"E:\Steam",
]


def steam_exe() -> Path | None:
    try:
        import winreg  # noqa: PLC0415  (windows only)

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            path = winreg.QueryValueEx(k, "SteamExe")[0]
            if path and Path(path).exists():
                return Path(path)
    except Exception:
        pass
    for base in _STEAM_ROOTS:
        exe = Path(base) / "steam.exe"
        if exe.exists():
            return exe
    return None


def steam_libraries() -> list[Path]:
    """Every library folder Steam knows about."""
    out: list[Path] = []
    steam = steam_exe()
    if not steam:
        return out
    root = steam.parent
    out.append(root)
    folders = root / "steamapps" / "libraryfolders.vdf"
    if folders.exists():
        text = folders.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(r'"path"\s+"([^"]+)"', text):
            p = Path(m.group(1).replace("\\\\", "\\"))
            if p.exists() and p not in out:
                out.append(p)
    return out


def _steam_meta(lib: Path, install_dir: str) -> dict:
    """appid / beta branch / buildid for an installed game, from appmanifest_*.acf."""
    for acf in (lib / "steamapps").glob("appmanifest_*.acf"):
        try:
            text = acf.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        m = re.search(r'"installdir"\s+"([^"]+)"', text)
        if not m or m.group(1).strip().lower() != install_dir.lower():
            continue
        beta = re.search(r'"BetaKey"\s+"([^"]*)"', text)
        build = re.search(r'"buildid"\s+"(\d+)"', text)
        return {
            "steam_appid": int(acf.stem.split("_")[1]),
            "branch": (beta.group(1) if beta else "") or "public",
            "buildid": build.group(1) if build else "",
        }
    return {}


def guess_install(process_hint: str = "") -> dict | None:
    """Best-effort: find a UE game whose Paks dir sits under a Steam library."""
    for lib in steam_libraries():
        apps = lib / "steamapps" / "common"
        if not apps.is_dir():
            continue
        for game_dir in apps.iterdir():
            if not game_dir.is_dir():
                continue
            for paks in game_dir.glob("*/Content/Paks"):
                if not paks.is_dir():
                    continue
                exes = list((paks.parent.parent / "Binaries" / "Win64").glob("*.exe"))
                exes = [e for e in exes if "Shipping" in e.name] or exes
                if not exes:
                    continue
                proc = exes[0].stem
                if process_hint and process_hint.lower() not in proc.lower():
                    continue
                found = {
                    "name": game_dir.name,
                    "process": proc,
                    "paks_dir": str(paks),
                    "crash_dir": str(paks.parent.parent / "Saved" / "Crashes"),
                    "exe": str(exes[0]),
                }
                found.update(_steam_meta(lib, game_dir.name))
                return found
    return None
