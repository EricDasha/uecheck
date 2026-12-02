# Case study: 92 mods on Deep Rock Galactic (experimental branch)

Real run, November 2026. This is the data that shaped the tool's defaults.

## Setup

- Game: DRG on Steam, beta branch `experimental`
- Baseline: 5 framework mods merged by a mod manager (DRGLib, SGG Framework Files,
  LB's Base Kit, Miracle Mod Manager, Mod Hub) — the manager's merged `*_Mods.pak` stays untouched
- Mods: 92 pak archives pulled from the manager's download cache
- Harness: groups of 5, `alive_sec = 14`, bisect on crash

## What the group pass reported

3 crashes out of 92: `aichis-beer-selector`, `playable-bugs`, `no-more-dollar-store-flashlights-5x`.

## What was actually true

`no-more-dollar-store-flashlights-3x` — the **3×** variant, same author, same asset —
crashed **100 % of the time when installed alone**:

```
Fatal error!
Unhandled Exception: EXCEPTION_ACCESS_VIOLATION reading address 0xffffffffffffffff
0x00007ff7e819d170 FSD-Win64-Shipping.exe!UnknownFunction []
...
Crash in runnable thread FAsyncLoadingThread
```

plus, from `CrashContext.runtime-xml`:

```
LowLevelFatalError [File:Unknown] [Line: 3227]
TimelineTemplate /Game/Character/BP_PlayerCharacter.BP_PlayerCharacter_C:
ShieldRegenTimeline_Template: Serial size mismatch: Got 69, Expected 553
```

Yet in a group of five it **passed** — twice, including a control run with three mods.
A mod that repacks the same game assets mounted after it and overwrote the broken one,
so the broken asset was never loaded. The crash disappears with the evidence.

## What this changed in the tool

1. **Group pass never grants "compatible".** Survivors are marked `ok-group` and re-tested alone.
   `uecheck screen` does that confirmation automatically; `--fast` skips it and the report says so.
2. **`NO-MOUNT` is a first-class verdict.** A pak the engine never opened produces a clean launch
   that means nothing. Detected by opening each staged pak with zero sharing at 8 s.
3. **Baseline is mandatory.** A harness that cannot start the unmodded game can produce any
   result you like.
4. **Evidence, not exit codes.** The crash reporter keeps the process alive long after the game
   died; the verdict reads the crash directory diff and the `CrashContext.runtime-xml`.

## Reading the numbers

- Time per mod: ~20 s (4–8 s launch, 14 s window, cleanup)
- 85 mods individually: ~30 min, unattended, resumable
- Mods that break mid-mission are out of scope entirely — this measures launch stability only

## Takeaway

If you only remember one thing: **the same pak that crashes alone can pass in a group.**
Any compatibility list produced by group testing is a lower bound on the broken set, never a
proof of the working set.
