"""Screening campaign: baseline -> groups -> bisect crashes -> resume."""
from __future__ import annotations

import json
import time
from pathlib import Path

from . import engine, inventory
from .engine import RoundResult
from .inventory import Mod

STATE = "state.json"

CRASH = "crash"
OK_GROUP = "ok-group"        # passed inside a group: NOT proof it works alone
OK_SINGLE = "ok-single"      # passed on its own: real evidence
UNKNOWN = "unknown"          # exited without evidence / never mounted
NO_MOUNT = "no-mount"


class Campaign:
    def __init__(self, root: Path, cfg: dict, mods: list[Mod]):
        self.root = Path(root)
        self.cfg = cfg
        self.mods = {m.id: m for m in mods}
        self.state_path = self.root / STATE
        self.state = self._load()
        self.round_no = len(self.state.get("log", []))

    # ------------------------------------------------------------------ state
    def _load(self) -> dict:
        if self.state_path.exists():
            try:
                st = json.loads(self.state_path.read_text(encoding="utf-8"))
                if st.get("config") == self._config_key():
                    return st
            except Exception:
                pass
        return {"config": self._config_key(), "baseline": None, "results": {}, "log": []}

    def _config_key(self) -> str:
        g = self.cfg["game"]
        return "|".join([g.get("paks_dir", ""), g.get("process", ""), str(g.get("steam_appid", ""))])

    def save(self) -> None:
        self.state_path.write_text(
            json.dumps(self.state, indent=1, ensure_ascii=False), encoding="utf-8"
        )

    def set(self, mod_id: str, status: str, detail: dict | None = None) -> None:
        self.state["results"][mod_id] = {
            "status": status,
            "label": self.mods[mod_id].label if mod_id in self.mods else mod_id,
            "detail": detail or {},
            "at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        self.save()

    def status(self, mod_id: str) -> str | None:
        rec = self.state["results"].get(mod_id)
        return rec["status"] if rec else None

    def _log(self, line: str) -> None:
        self.state["log"].append(line)
        print(line, flush=True)

    # ------------------------------------------------------------------ rounds
    def _round(self, mods: list[Mod], tag: str) -> RoundResult:
        self.round_no += 1
        label = "%s_%03d" % (tag, self.round_no)
        names = ",".join(m.label for m in mods) or "(baseline)"
        print("[run %s] %s" % (label, names), flush=True)
        res = engine.run_round(self.root, self.cfg, mods, label)
        print("[run %s] -> %s (launch %ss, exit %ss)"
              % (label, res.verdict, res.launch_sec, res.exit_sec), flush=True)
        self._log("%s %s %s" % (label, res.verdict, ",".join(m.id for m in mods) or "-"))
        return res

    def _detail(self, res: RoundResult) -> dict:
        d = {"verdict": res.verdict, "round": res.label,
             "launchSec": res.launch_sec, "exitSec": res.exit_sec}
        if res.crash:
            d["error"] = res.crash.get("errorMessage", "")
            d["crashType"] = res.crash.get("crashType", "")
        if res.event_log:
            d["event"] = res.event_log[0][:300]
        if res.verdict == "NO-MOUNT":
            d["note"] = "engine never opened the pak"
        return d

    # ------------------------------------------------------------------ phases
    def baseline(self) -> bool:
        """Launch with no probes. Proves the harness itself works."""
        if self.state.get("baseline") == "OK":
            return True
        res = self._round([], "baseline")
        if res.verdict == "OK":
            self.state["baseline"] = "OK"
            self.save()
            return True
        self.state["baseline"] = res.verdict
        self.save()
        raise RuntimeError(
            "baseline is %s - the game does not start cleanly, fix that before testing mods. "
            "See results/%s.json" % (res.verdict, res.label)
        )

    def _mark_group(self, mods: list[Mod], res: RoundResult) -> None:
        status = OK_SINGLE if len(mods) == 1 else OK_GROUP
        for m in mods:
            self.set(m.id, status, self._detail(res))

    def _bisect(self, mods: list[Mod]) -> None:
        if len(mods) == 1:
            return
        mid = len(mods) // 2
        for part in (mods[:mid], mods[mid:]):
            if not part:
                continue
            res = self._round(part, "bisect")
            if res.verdict == "OK":
                self._mark_group(part, res)
            elif res.verdict == "CRASH":
                if len(part) == 1:
                    self.set(part[0].id, CRASH, self._detail(res))
                else:
                    self._bisect(part)
            else:
                for m in part:
                    self.set(m.id, UNKNOWN, self._detail(res))

    def screen(self, pending: list[Mod]) -> None:
        size = max(1, int(self.cfg["run"]["group_size"]))
        queue = list(pending)
        while queue:
            group, queue = queue[:size], queue[size:]
            if len(group) == 1:
                self.verify_one(group[0])
                continue
            res = self._round(group, "group")
            if res.verdict == "OK":
                self._mark_group(group, res)
            elif res.verdict == "CRASH":
                self._bisect(group)
            else:
                for m in group:
                    self.set(m.id, UNKNOWN, self._detail(res))

    def verify_one(self, mod: Mod) -> str:
        attempts = 1 + max(0, int(self.cfg["run"]["retries"]))
        detail: dict = {}
        for i in range(attempts):
            res = self._round([mod], "single")
            detail = self._detail(res)
            if res.verdict == "OK":
                self.set(mod.id, OK_SINGLE, detail)
                return OK_SINGLE
            if res.verdict == "CRASH":
                self.set(mod.id, CRASH, detail)
                return CRASH
        self.set(mod.id, UNKNOWN, detail)
        return UNKNOWN

    def verify_all(self, mods: list[Mod]) -> None:
        for mod in mods:
            self.verify_one(mod)

    # ------------------------------------------------------------------ output
    def summary(self) -> dict:
        buckets: dict[str, list[str]] = {}
        for mod_id, rec in self.state["results"].items():
            buckets.setdefault(rec["status"], []).append(mod_id)
        return buckets
