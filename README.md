# uecheck

**Find the UE4/UE5 mods that crash your game — unattended, without watching a single launch.**

Point it at a folder of mod `.pak` files (or the `.zip` archives mod sites hand out).
It stages one mod at a time into the game's `Paks` folder, launches the game off-screen,
watches for a crash, and writes a report saying which mods are broken.

Built and battle-tested on *Deep Rock Galactic* with 100+ mods on the experimental branch.

```
uecheck list                  # scan your mods folder
uecheck screen                # group pass, then confirm everything individually
uecheck report                # markdown table of what crashed and why
```

---

## Why this is not just "launch the game N times"

Five things make mod crash testing lie to you. `uecheck` handles all five:

| Problem | What happens without handling | What uecheck does |
| --- | --- | --- |
| **Group masking** | Put 5 mods in, the game runs fine — because a healthy mod's pak mounted *after* the broken one and overwrote the bad asset. The broken mod looks innocent. | Groups are only a prefilter. Every survivor is re-tested alone (`--fast` skips this, and the report says so). |
| **Steam DRM** | Launching `Game-Win64-Shipping.exe` directly hangs on "waiting for Steam". You conclude the game is broken. | Launches through `steam -applaunch <appid>` when an app id is configured. |
| **Crash reporter** | The game "exits" 30 s later because the crash dialog is waiting for a click; timing is meaningless. | Kills the reporter process during the run, and reads `Saved/Crashes/*/CrashContext.runtime-xml` for the real error. |
| **Pak not mounted** | A mod pak with a bad name is silently ignored. The game runs, you mark the mod "compatible". | After 8 s it opens each staged pak with zero sharing — an engine-mounted pak is locked, an ignored one is not. Verdict: `NO-MOUNT`. |
| **Your desktop** | A 1600×900 game window pops up 85 times. | Window is moved off-screen (`-32000,-32000`), shown without activation, and the process is set to idle priority. |

## Results you can trust

Every mod ends in exactly one bucket:

| Verdict | Meaning |
| --- | --- |
| `crash` | Game died with crash evidence (crash dir or Application event log). Reproducible. |
| `ok-single` | Survived the full window **alone** — real evidence. |
| `ok-group` | Survived inside a group only. **Not proof.** Report keeps it separate and warns you. |
| `unknown` | Exited early with no crash evidence, or never launched. Needs a human look. |
| `no-mount` | The engine never opened the pak. Fix the file name, not the mod. |

`uecheck screen` (without `--fast`) converts every `ok-group` into `ok-single`, so the final
report is fully individually verified. That is the default because the group pass *will* miss
things — on our own test data a mod that crashes 100 % of the time alone passed a group of three.

## Install

No dependencies. Python 3.10+ and the PowerShell that ships with Windows 10/11.

```bat
git clone https://github.com/EricDasha/uecheck.git
cd uecheck
python -m uecheck init
```

If github.com is slow or blocked where you are, install through jsDelivr instead —
same files, served from a CDN:

```bat
powershell -ExecutionPolicy Bypass -File install.ps1
:: or, without cloning anything:
curl -O https://cdn.jsdelivr.net/gh/EricDasha/uecheck@v1.0.1/install.ps1
```

Individual files are browsable at
`https://cdn.jsdelivr.net/gh/EricDasha/uecheck@v1.0.1/` — e.g. the skill alone is
`.../skill/SKILL.md`.

`init` looks through your Steam libraries for a UE game (any folder with `*/Content/Paks`),
proposes the values it found, and writes `uecheck.json`. Edit it by hand any time:

```json
{
  "game": {
    "name": "Deep Rock Galactic",
    "process": "FSD-Win64-Shipping",
    "steam_appid": 548430,
    "paks_dir": "F:\\SteamLibrary\\steamapps\\common\\Deep Rock Galactic\\FSD\\Content\\Paks",
    "crash_dir": "F:\\SteamLibrary\\steamapps\\common\\Deep Rock Galactic\\FSD\\Saved\\Crashes",
    "launch_args": "-windowed -ResX=480 -ResY=270 -nosound",
    "probe_prefix": "zzz_uecheck_",
    "probe_suffix": "_P.pak"
  },
  "run": { "alive_sec": 14, "group_size": 5, "retries": 1, "off_screen": true },
  "sources": { "dir": "mods" }
}
```

Prefer to fill it in by hand? Copy `uecheck.example.json` to `uecheck.json` and edit the paths.

Then drop mod `.zip` files (or unpacked mod folders) into `mods/`. A zip may contain the pak
directly or in a subfolder; both work.

## Use it from Claude Code (optional)

`skill/` is a ready-made Claude Code skill. Install it once:

```bat
xcopy /E /I skill "%USERPROFILE%\.claude\skills\testing-ue-mods"
```

After that, "which of my mods crash the game after this update?" runs this workflow
automatically — same verdicts, same report, no prompt engineering on your side.

## Commands

| Command | What it does |
| --- | --- |
| `uecheck init` | Detect the game, write `uecheck.json`. |
| `uecheck list` | Scan `mods/`, show what is testable, write `inventory.json`. |
| `uecheck screen [--group-size N] [--alive SEC] [--only a,b] [--limit N] [--fast] [--dry-run]` | Baseline launch, group screening with bisection, then individual confirmation. Resumable: re-run after Ctrl-C and it continues. |
| `uecheck verify [--only a,b] [--redo]` | Individually test everything not yet individually tested. |
| `uecheck run --mod <id>` / `--vanilla` | One manual round, prints the raw judgement JSON. |
| `uecheck status` | Tally so far. |
| `uecheck report` | Write and print `report.md`. |
| `uecheck restore` | Delete every staged probe pak. Safe to run at any time. |

Tuning: `alive_sec` is how long the game must survive to count as "works". Games with long
shader-compile intros need 20–30 s; an unfocused 480×270 window with sound off is cheap.

## How a round works

1. Copy the mod's `.pak` into `Paks/` as `zzz_uecheck_<label>_NN_P.pak` — the `zzz` prefix
   plus `_P` suffix makes it mount last, so it wins asset conflicts.
2. Kill leftovers (game, crash reporter), launch through Steam (or the exe).
3. Move the window off-screen, drop priority to idle, kill any crash reporter that appears.
4. At 8 s, check whether every staged pak is held open by the engine (`NO-MOUNT` detection).
5. Wait `alive_sec`; if the process is alive, kill it and judge `OK`.
6. Diff `Saved/Crashes` before/after and read the newest `CrashContext.runtime-xml`.
7. Delete the probe paks — always, including on Ctrl-C (`finally`).

A `state.json` keeps every verdict, keyed to the mod, so long sweeps resume.

## Caveats worth knowing

- **Only catches launch-time crashes.** Mods that break mid-mission are invisible to this.
- **Needs the game to reach a stable main menu** without mods. The baseline round enforces that.
- **Pak order is not fully under our control.** When a group survives, that is never proof.
- **Anti-cheat / online games**: staging files can trip anti-cheat. Use offline only.
- **`runner.ps1` must stay pure ASCII** — Windows PowerShell 5.1 parses scripts with the ANSI
  code page, and a single UTF-8 comment breaks the whole file.

## Repo layout

```
uecheck/            the package
  cli.py            argument parsing and commands
  config.py         config + Steam library detection
  inventory.py      mod discovery (zip / folder -> testable mods)
  engine.py         staging, one launch round, cleanup
  campaign.py       baseline -> groups -> bisect -> resume
  report.py         markdown report
  runner.ps1        the only Windows-specific part: launch, monitor, judge
_sandbox/           a filled-in example (mods + config) you can copy
skill/              Claude Code skill wrapping the tool
docs/               case study: why group passes are not proof
uecheck.example.json  config template
tests/              offline tests, no game required
```

## License

MIT.
