"""Mod inventory: turn a folder of zips/dirs into a list of testable mods."""
from __future__ import annotations

import hashlib
import json
import re
import zipfile
from dataclasses import dataclass, field, asdict
from pathlib import Path

INVENTORY_NAME = "inventory.json"


@dataclass
class Mod:
    id: str
    label: str
    source: str
    kind: str                 # "zip" | "dir"
    paks: list[str] = field(default_factory=list)   # archive members, or paths
    size: int = 0
    fingerprint: str = ""

    @property
    def testable(self) -> bool:
        return bool(self.paks)


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s or "mod"


def _fingerprint(path: Path) -> str:
    h = hashlib.sha1()
    h.update(str(path.stat().st_size).encode())
    h.update(str(int(path.stat().st_mtime)).encode())
    return h.hexdigest()[:12]


def _from_zip(path: Path) -> Mod:
    paks: list[str] = []
    try:
        with zipfile.ZipFile(path) as zf:
            for name in zf.namelist():
                if name.lower().endswith(".pak") and not name.endswith("/"):
                    paks.append(name)
    except zipfile.BadZipFile:
        pass
    return Mod(
        id=slug(path.stem),
        label=path.stem,
        source=str(path),
        kind="zip",
        paks=sorted(paks),
        size=path.stat().st_size,
        fingerprint=_fingerprint(path),
    )


def _from_dir(path: Path) -> Mod:
    paks = sorted(str(p) for p in path.rglob("*") if p.suffix.lower() == ".pak")
    size = sum(Path(p).stat().st_size for p in paks)
    return Mod(
        id=slug(path.name),
        label=path.name,
        source=str(path),
        kind="dir",
        paks=paks,
        size=size,
        fingerprint=_fingerprint(path),
    )


def build(sources: Path) -> list[Mod]:
    """Scan a folder for mod archives and already-unpacked mod folders."""
    if not sources.is_dir():
        raise FileNotFoundError("mod source folder not found: %s" % sources)
    mods: dict[str, Mod] = {}
    for entry in sorted(sources.iterdir()):
        if entry.is_file() and entry.suffix.lower() == ".zip":
            mod = _from_zip(entry)
        elif entry.is_dir() and not entry.name.startswith("."):
            mod = _from_dir(entry)
        else:
            continue
        if not mod.testable:
            continue
        # de-duplicate: same slug -> keep the larger (newer builds are bigger)
        prev = mods.get(mod.id)
        if prev is None or mod.size > prev.size:
            mods[mod.id] = mod
    return sorted(mods.values(), key=lambda m: m.label.lower())


def save(root: Path, mods: list[Mod]) -> Path:
    p = Path(root) / INVENTORY_NAME
    p.write_text(
        json.dumps([asdict(m) for m in mods], indent=1, ensure_ascii=False),
        encoding="utf-8",
    )
    return p


def load(root: Path) -> list[Mod]:
    p = Path(root) / INVENTORY_NAME
    if not p.exists():
        raise FileNotFoundError("no inventory - run `uecheck list` first")
    return [Mod(**row) for row in json.loads(p.read_text(encoding="utf-8"))]
