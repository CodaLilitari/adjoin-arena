# Candidate v142 lane (Unified JHS + C3 CTF + JKWeb WASM Parity)

Candidate `v142` extends the opt-in hash-pinned `v140` candidate lane (`docs/CANDIDATE_V140.md`) by unifying:

1. **Dynamic 1× wall-clock deadline (`native_force_observation.py`, `train_matches.py`)**: replaces the hardcoded `172s` `overall_deadline` with `default_wall_deadline(duration, pace_rate)` plus `--wall-deadline`, preserving `172s` for legacy `<= 75s` runs, keeping `rate 0` tight (`max(172, duration // 4 + 97)`), and unblocking real-time `1×` long-duration matches (such as 360–600s C3 CTF).
2. **Jedi's High School (JHS) autonomous navigation & roof traversal**:
   - Unified `Bot_StandingFloor` merging `shallow-wading`, `supported-ramp` (`RAYCAST_10` uphill-chute verification), and standable static fixtures (`FALLDEATH` bridges/platforms).
   - Built-in `jkBotRouteHints.inc` (JHS sector 5→7 bridge exit, lip landing, and `Platform_Recover`), plus shelf-lift dismount in `jkBot_ObserveItemTouch` and close-range saber tracking (`saber-combat.patch` parity).
   - Generalized autonomous breakable adjoins (`00_SLASHGRATE.COG` grates cut with heavy saber `FIRE2`; `00_BREAKINGGLASS.COG` glass broken with primary fire/saber) in `jkBotTraps.inc` / `jkBotNavigate.inc`, allowing lift-node endpoints (`grate 868/327` → lift thing 11).
   - Generalized 2-frame COG `"elevator"` discovery in `Bot_AddLiftNodes` (discovers JHS diagonal `trooptran` thing 9 under `SPEEDER.COG`), diagonal ride-forward & lip-hop dismount, and immediate bailout (`event=uncallable`) when waiting at an enter-only `SPEEDER.COG` top stop with zero call buttons/plates/thresholds (eliminating the JHS roof lift-11 stall).
   - Scoped `Bot_GuardGround` raised-shaft exclusion so bots freely walk out of pass-through shaft alcoves (such as JHS secret armory sector 197 → sector 76 when lift 65 is parked overhead) while still avoiding recessed elevator pits (`> 0.09` deep) and descending decks.
3. **C3 CTF return-leg & airlock fixes**:
   - `Bot_BindLifts` binds `C3_MTRIGELEV.COG` `plate0..plate3` floor pressure plates and `cross0..cross3` threshold adjoins.
   - `Bot_LiftTrigger` triggers pressure plates outside the shaft footprint (preferring an adjacent non-current plate, or exiting the actual polygon bounding box of large `0.77`-unit plates like sectors 505/513/529 before re-entering), eliminating `sec 505 / 513 / 386` stalls.
   - `Bot_LiftMove` preserves `nav.liftStep` across waypoint changes (eliminating `step-dropped`), waits past `C3_MTRIGELEV.COG`'s `delay=3.0s` return timer at `frame 1` before stepping off, and supports `step-off-plate` re-triggering when stuck riding at `frame 0` on buttonless plate lifts (e.g. thing 30 in sector 793).
   - `Bot_InLiftPit` excludes recessed vertical elevator pits (C3 sectors 380 / 530) from non-item floor nodes; `Bot_LiftExitShaft` provides pit jump-out recovery.
   - `Bot_Move` closes the final step to closed sliding/airlock doors (`C3_SASCOLORED.COG` / `00_DOOR.COG`) when `SectorAdjoins(..., 0)` stops `Bot_SafeDirection` short of `sithPlayerActions_Activate` reach, eliminating the 450-second C3 sector 605 Gold airlock trap.
4. **Opt-in `RED_TACTICS_V2` multi-head tactical policy (`native/red_tactics_v2.inc`)**: see [`docs/TACTICS_V2.md`](TACTICS_V2.md). Backwards-compatible with `RED_NEURAL_V1`; zero behavioral drift when `ADJOIN_TACTICS_MODEL` is unset.
5. **JKWeb WASM parity port (`web_bots/candidate/unified-v142.patch`, `web_bots/candidate/build_unified_v142.py`)**: ports the verified navigation, JHS, breakable, diagonal-transporter, airlock, and C3 lift upgrades cleanly onto the packaged JKWeb stack + `c3-door-access.patch` without breaking the shipped `web_bots/BUILD.json` manifest.

## Frozen Build & Reproducibility Pins

| Artifact | SHA-256 |
| --- | --- |
| `native/candidate/candidate-v142.patch` | `118f58ced6145e04c730e6b30a8c3374c4dcfd6426928c55641b99171df833fc` |
| `native/red_tactics_v2.inc` | `95c83fafd2d1c4d5ee09928761bf268d0962d0a5dc73f1753736d6ca51f23d31` |
| Native `v142` `jk-bot-client` (`native/red-candidate-build.json`) | `f51c85c3841f6d3852b49e9ed0feab2b435bed5026c20f327d381fdd51f6e3f3` |
| `web_bots/candidate/unified-v142.patch` | `c036c21f627ea5fc7c9f07060972b94910c0ec84283162da73e5f6441c236269` |
| JKWeb WASM `openjkdf2.wasm` (Emscripten 6.0.12, bit-exact across 2 independent builds) | `086464a6b0dfbe06dbb0edb46bcd2ed0332499d10dca9832930ff6deb33ae713` (`4,133,585` B) |
| JKWeb WASM `openjkdf2.js` (Emscripten 6.0.12) | `4cdca441cde03533a1d6a738466a7d32ea46e03828f9e15a290eba8726e539bf` (`573,024` B) |

## Measured Verification Evidence (2026-11-28)

All counts come from `live_join_and_loadout_verified` receipts in unique external output directories under `/root/adjoin-mega-runs/` using owned game files pinned by SHA-256 (`c3.jkl` `b4d80459…`, `jhs.jkl` `90e2641a…`, `jhs.gob` `a62c9478…`, `m_boss15.jkl` `1f8502de…`, `m4.jkl` `150eda1c…`, `m5.jkl` `61713ac7…`, `nar-drill.gob` `33f91472…`).

| Suite | Pace / Duration | Verified | Key Measured Outcomes |
| --- | --- | ---: | --- |
| **C3 CTF (`v142` pooled 600s)** | `rate 0`, 600 s | `29/30` | **14 captures** across 13 matches (Red + Gold both captured; e.g. `v142r1` 4 caps / 6 games, `v142r2` 6 caps / 12 games, `v142final` 4 caps across 11 verified + 1 mid-match server ejection). Zero `step-dropped`, zero `sec 605` airlock traps, zero `sec 380/386` stalls. |
| **C3 CTF Long-Duration 1×** | `rate 1`, 420 s | `1/1` | `wall=445.87s`, clocks `1.000/1.000/1.000×`; 25 and 22 distinct sectors; `light` grabbed enemy Red flag and entered `objective=return` (0 captures in this single `n=1` sample; unblocks 1× long-duration C3 qualification). |
| **Original JHS 4-Cell Coverage** (FFA guns FF, FFA sabers NF, TDM guns NF, TDM sabers FF) | `rate 0`, 180 s | `8/8` | 100% verified (vs `0/2` on `v140` stuck in sector 5). Both owners leave sector 5, visit upper halls & **autonomously reach the JHS roof (`max_z=4.52–4.75`) in 5 of 8 matches** without any external coach; zero sector-197 stalls; `event=uncallable` eliminates roof lift-11 stall; all 3 vertical grates bound. |
| **Stock Regression Gate** (BGJ FF sabers, Bespin guns FF, BoD guns FF) | `rate 0`, 180 s | `12/12` | BGJ: 21 kills, 18 runjump/surge events; Bespin: 16 kills, 13 runjump events; BoD: 16 kills, 8 runjump events. |
| **Nar Drill V4 NF-Guns Verification** (`7e88e16d…` on `v140` baseline) | `rate 0`, 90 s | `8/8` | V4 beat teacher `5W–2L–1D` (`11–7` kills) across `2,766` live `BOT_DUEL` decisions. |

### Honest Scope & Open Caveats

- **C3 1× capture-at-1x**: The fixed dynamic wall deadline unblocked our first 420s real-time 1× C3 match (`live_join_and_loadout_verified`, live flag grab + `objective=return`), though `n=1` did not finish a capture; running a multi-match 600s 1× C3 block remains the gate for claiming statistically reliable capture-at-1x.
- **JHS glass windows `250/301` & `252/295`**: Vertical slashable grates (`868/327`, `129/479`, `140/1367`) bind cleanly (`gates=2, 1, 2`), while the thin `0.04`-unit glass sills in sector 25/26 (`250/301`, `252/295`) still report `gates=0` because sector 19 nodes sit on a raised sill step; bots reach the roof reliably via `trooptran` (thing 9) and lift 65/11 regardless.
- **JKWeb WASM runtime**: `web_bots/candidate/unified-v142.patch` is verified to apply cleanly (`--fuzz=0`) and compile/link bit-for-bit with Emscripten `6.0.12`; live headless-Chrome JKWeb browser matches were not run in this Linux headless environment because `playwright` / `aiohttp` are not installed here.
