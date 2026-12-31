# Candidate v181 · Multiplayer hostile actor (RBots) targeting, safety fixes, and `redmfit.3do`

Candidate v181 builds on [Candidate v180](CANDIDATE_V180.md) using the same [OpenJedaii](https://github.com/CodaLilitari/OpenJedaii) base (`afab1e7c`), adding multiplayer hostile `SITH_THING_ACTOR` combat targeting (for RBots), fixing the MotS `jkPlayer_SetMpcInfo` self-copy UB, carrying the OpenJedaii RBots/COG safety guards, and preferring `redmfit.3do` for `Bot_Red` in the Python launchers.

## What changed

### Native bot controller (`src/AI/jkBot*`, 10 files)

- **Multiplayer hostile actor targeting.** Added a dedicated actor target identity (`targetActorIdx`, `targetActorGuid`, `targetActorSignature`, `targetActorSeenAt`, `targetActorSeenPos`) alongside `targetSlot`. While targeting an actor, `bot.targetSlot` stays `-1`, and every player-slot table access (`jkPlayer_playerInfos[]`, `bot.peers[]`, `bot.seenSlotAt[]`) remains gated behind valid slot checks.
- **Eligibility & team safety.** `Bot_EnemyActorBase` restricts actor targeting to multiplayer (`sithNet_isMulti`), living non-disabled/non-destroyed/non-invulnerable `SITH_THING_ACTOR` things with finite positive health/maxHealth, valid collision, AI control/class (`pClass || controlType == SITH_CT_AI`), and excludes `SITH_AF_INVULNERABLE`, `SITH_AF_NOTARGET`, and `SITH_AF_DROID`. In teamplay/CTF, `Bot_ActorTeam` reads both `userval` (1/2) and RBots CTF model names (`red-<n>` / `yel-<n>`) so both host and joiner bots exclude friendly-team actors.
- **PvP priority & combat integration.** `Bot_UpdateTarget`, `Bot_SafeLine`, `Bot_GunSafe`, `Bot_SelectWeapon`, `Bot_MotsSelectWeapon`, `Bot_Combat`, `Bot_EvadeProjectiles`, `Bot_CombatDuckDodge`, `Bot_IncomingDeflectable`, `Bot_EnemySplashThreat`, `Bot_ElitePursuit`, and `jkBot_ObserveDamage`/`jkBot_ObserveProjectile` all support hostile multiplayer actors while keeping PvP player targeting slightly prioritized (`1.15×` actor distance weight) and leaving stock FFA/TDM/CTF/MotS PvP behavior intact.

### Engine & MotS safety fixes

- **`src/Gui/jkGUIMultiplayer.c` & `src/World/jkPlayer.c`.** `jkGuiMultiplayer_BotCharacter` copies `jkPlayer_name`, `jkPlayer_model`, and `jkPlayer_soundClass` into local buffers before calling `jkPlayer_SetMpcInfo`, eliminating the C99 `strncpy-param-overlap` UB caught by AddressSanitizer in MotS; `jkPlayer_SetMpcInfo` and `jkPlayer_SetPlayerName` also guard NULL and self-copy pointers.
- **RBots/COG crash guards.** `src/Cog/sithCogFunctionThing.c`, `src/World/sithThing.c`, `src/Engine/sithParticle.c`, and `src/Cog/jkCog.c` guard `SetThingModel`, `sithParticle_*`, and `jkCog_SetWeaponMesh` against particle `renderData` union confusion and non-actor/player `playerInfo` allocation.
- **`src/stdPlatform.c`.** Desktop (non-`TARGET_TWL`, non-`TARGET_DREAMCAST`) builds use standard `memset`/`memcpy` in `stdPlatform_Mem{zero,set,cpy}32` instead of 16-bit read-modify-write tails, preventing 1-byte over-reads on odd-sized heap allocations under ASan.

### Launcher skin preference (`redmfit.3do`)

- `web_bots/serve.py` updates `ROSTER_MODELS["red"]` so seat `"red"` prefers `redmfit.3do` when mounted, falling back to `redmando.3do` (and preserving `redmando.3do` over `redmandot.3do` when `redmfit.3do` is absent) in both JK and MotS.
- `bots/jkzone.py` prefers `redmfit.3do` over `redmandot.3do` for `--mandalorian-red` while continuing to accept packs containing only `redmandot.3do`.

## Verification

- **Build & relink.** Built cleanly from OpenJedaii `afab1e7c` plus [`bot-openjedaii-v181.patch`](../native/candidate/bot-openjedaii-v181.patch) via [`native/build_jkzone.py`](../native/build_jkzone.py) linked against Ubuntu 24.04 (`noble`) runtime libraries (`GLIBC_2.38` max, `GLIBCXX_3.4.32` max, zero 4-byte `wcs*` imports on touched objects). Independent relink from `native/jkzone-relink-linux-x86_64.tar.gz` (`python3 -B relink.py --original-objects --noble ...`) matched `bin/bots-linux-x86_64/jk-bot-jkzone` byte for byte.
- **Live & ASan combat runs (4 Arena bots with `clean_skins_redmfit`, `Bot_Red` wearing `redmfit.3do`, 60 Hz):**
  - Release `rbots-jk:oasis-1.jkl` (70 s): 4/4 joined, 0 crashes, `avg_dt=0.0170 s`, explicit host kill receipts (`Sariss was killed by Bot_Lilitari`, `Jerec was killed by Bot_Red`, `Bot_Lilitari was killed by Bot_T800Hybrid`).
  - ASan `rbots-jk:oasis-1.jkl` (70 s): 4/4 joined, 0 crashes, 0 ASan errors, 5 explicit RBot kills by Arena bots (`Jerec was killed by Bot_Red`, `Boba Fett was killed by Bot_Lilivane` ×2, `Sariss was killed by Bot_Lilivane` ×2).
  - ASan `rbots-ctf:duel-1.jkl` (`multi_flags=0x121`, 65 s): 4/4 joined, 0 crashes, 0 ASan errors, 4 enemy-team RBot kills and 1 enemy-team PvP kill, 0 friendly-team kills (`GuNbOy was killed by Bot_Red` ×2, `Juztyn was killed by Bot_Lilitari` ×2, `Bot_Red was killed by Bot_Lilitari`).
  - ASan `rbots-mots:gantry-1.jkl` (`-motsCompat`, 65 s): 4/4 joined, 0 crashes, 0 ASan errors, explicit RBot kill receipt (`Luke was killed by Bot_Red`), 5 kills recorded across the 4 bots.
  - Release stock `JK1MP:m10.jkl` 4-bot FFA smoke (65 s): 4/4 joined, 0 crashes, `avg_dt=0.0170 s`, 7 PvP kills across the 4 bots.

## Offline verification

Run from the Arena root (no game launched):

    python3 -B qa/arena-v181/verify.py
    python3 -B qa/arena-v181/verify.py --engine "$OPENJEDAII"

The [build receipt](../native/jkzone-openjedaii-v181-build.json) records the base commit, patched tree, patch hash, compiler, linker, controller sources, and packaged file hashes.
