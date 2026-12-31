# Candidate v182 · Bounded collision stack recursion guards and aim-filtered observer raycasts

Candidate v182 builds on [Candidate v181](CANDIDATE_V181.md) using the same [OpenJedaii](https://github.com/CodaLilitari/OpenJedaii) base (`afab1e7c`), adding bounded 16-slot collision stack recursion guards in `sithCollision.c` and pre-filtering projectile/weapon observer raycasts in `jkBotBehavior.inc`.

## What changed

### Native bot controller (`src/AI/jkBotBehavior.inc`, 1 file)

- **Aim-cone pre-filter before `sithCollision_HasLOS`.** `jkBot_ObserveProjectile` now evaluates the scalar projection (`along > 0`) and perpendicular miss threshold (`miss2 <= maxMiss²` covering direct hits `margin`, splash dodge hops `0.45`, and Force projectiles `1.8`) **before** calling `sithCollision_HasLOS(shooter, self, 0)`, eliminating unnecessary nested collision raycasts for shots aimed away from the bot while preserving identical threat, dodge-jump, and provocation behavior.
- **Collision stack headroom & sector guards.** Added `Bot_HasCollisionStackHeadroom()` (`sithCollision_searchStackIdx + 1 < SITHCOLLISION_MAX_STACK`, falling back to `< 4` on older headers) and explicit `self->sector` / `shooter->sector` checks in `jkBot_ObserveProjectile` and `jkBot_ObserveWeapon` (while preserving unconditional peer weapon tracking in `jkBot_ObserveWeapon`).

### Engine collision search stack safety (`src/engine_config.h`, `symbols.syms`, `src/Engine/sithCollision.c`)

- **`SITHCOLLISION_MAX_STACK`.** Raises the static collision search stack depth from `4` to `16` on standalone desktop/WASM/mobile builds (`defined(NO_JK_MMAP) && !defined(TARGET_RETRO_HOMEBREW)`) while keeping `4` for legacy retail mmap and retro-homebrew targets (`symbols.syms` updated to `[SITHCOLLISION_MAX_STACK]`).
- **Full bounds & underflow guards.** Guards all stack-indexing functions in `src/Engine/sithCollision.c` (`sithCollision_Startup`, `PopStack`, `SearchForCollisions`, `DecreaseStackLevel`, `SearchForThingCollisions`, `SearchForSurfaceCollisions`, `FindSectorInRadius`, `MoveThing`, `HasLOS`, `PopClosest`, `RaycastFromCamera`, `RaycastSector`, `CheckPathClear`):
  - `sithCollision_MoveThing` returns `0.0` at the stack ceiling so over-nested synchronous chains (such as point-blank saber-deflection ping-pong loops) terminate cleanly with the projectile held safely at its start position instead of overflowing globals or tunneling through walls.
  - `sithCollision_HasLOS` and `sithCollision_CheckPathClear` fail closed (`return 0`) on stack overflow instead of falsely reporting unobstructed lines of sight.
  - `sithCollision_SearchForCollisions` keeps `sithCollision_searchStackIdx` balanced across arbitrary nested overflows so paired `sithCollision_DecreaseStackLevel` calls unwind cleanly back to `-1`.

## Verification

- **Build & relink.** Built cleanly from OpenJedaii `afab1e7c` plus [`bot-openjedaii-v182.patch`](../native/candidate/bot-openjedaii-v182.patch) via [`native/build_jkzone.py`](../native/build_jkzone.py) linked against Ubuntu 24.04 (`noble`) runtime libraries (`GLIBC_2.38` max, `GLIBCXX_3.4.32` max, zero 4-byte `wcs*` imports on touched objects). Independent relink from `native/jkzone-relink-linux-x86_64.tar.gz` (`python3 -B relink.py --original-objects --noble ...`) matched `bin/bots-linux-x86_64/jk-bot-jkzone` byte for byte.
- **Live AddressSanitizer (`__asan_init`) & Release combat runs (4 Arena bots with `clean_skins_redmfit`, `Bot_Red` wearing `redmfit.3do`, 60 Hz):**
  - ASan `rbots-mots:gantry-1.jkl` (`-motsCompat`, 65 s): 4/4 joined, 0 crashes, 0 ASan errors, `avg_dt=0.0170 s`, 14 RBot spawns, 17 total kills including 11 RBot kills by Arena bots (`Luke`/`Vader`/`Mara Jade`) and 4 PvP kills.
  - ASan `rbots-jk:oasis-1.jkl` (65 s): 4/4 joined, 0 crashes, 0 ASan errors, `avg_dt=0.0170 s`, 17 RBot spawns, 14 total kills including 9 RBot kills by Arena bots (`Jerec`/`Sariss`/`Boba Fett`/`Yun`) and 3 PvP kills.
  - ASan `rbots-ctf:duel-1.jkl` (`multi_flags=0x121`, 60 s): 4/4 joined, 0 crashes, 0 ASan errors, `avg_dt=0.0170 s`, 16 RBot spawns, 7 total kills including 5 enemy-team RBot kills (`GuNbOy`/`Lightside`/`Nature Paladin`), 1 enemy-team PvP kill, and 0 friendly kills.
  - Release stock `JK1MP:m10.jkl` 4-bot FFA smoke (45 s): 4/4 joined, 0 crashes, `avg_dt=0.0170 s`.

## Offline verification

Run from the Arena root (no game launched):

    python3 -B qa/arena-v182/verify.py
    python3 -B qa/arena-v182/verify.py --engine "$OPENJEDAII"

The [build receipt](../native/jkzone-openjedaii-v182-build.json) records the base commit, patched tree, patch hash, compiler, linker, controller sources, and packaged file hashes.
