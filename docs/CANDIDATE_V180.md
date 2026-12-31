# Candidate v180 · The bots on current OpenJedaii

The Linux x86-64 JKZone client now builds on [OpenJedaii](https://github.com/CodaLilitari/OpenJedaii) at `afab1e7c`, the state of its `main` branch after release 2026.12.30.1. v179 used the fork as it was on 19 December, when it was still called OpenJKDF2-MotS-Fixes. The bot controller has not changed: all 31 of its source files are the v179 files.

## What the new base brings to a bot

118 commits went into the fork in between. Most of them concern Infernal Machine, DroidWorks and graphics, which a headless bot never runs. These do matter in a room:

- **Sabers.** A swinging blade is tested where it is on every game step. The body used to be posed once per drawn frame, so a quick cut could pass through its target when several steps shared a frame. Both blades of a dual wielder share that pose.
- **Other players' movement.** Remote players no longer stop between two position packets while they crouch-walk, and one who comes to rest stops walking in place.
- **Animation stops.** A stop message ends the animation that is playing now. It could pick an older one that was still fading out.
- **Sounds.** Sounds from the game's static level arrive under the right number, so bots hear them too.
- **Mods.** Jedi Knight mods can use all 32 action hotkeys instead of 20. Things keep the movement settings that their level gave them.
- **JK Zone.** The room list tells demo and co-op rooms apart, and a room that changes its mode between the list and the join is refused. The spectator feed, playlists and demo rooms used to be part of the bot patch and are now the fork's own.

The online protocol is the same (netcode 2). v179 and v180 bots play in the same room, and so do v180 bots and OpenJedaii players.

A host that names no map now opens Freezer (`mdm02_freezer.jkl`) for Mysteries of the Sith. The engine named `jkm_mp1.jkl`, which the game doesn't have. The launcher always names a map, so its rooms were never affected.

## One patch and one command

The client used to need a base commit and twelve patches in order. It is now one patch, [`bot-openjedaii-v180.patch`](../native/candidate/bot-openjedaii-v180.patch), and [`build_jkzone.py`](../native/build_jkzone.py) applies it, builds the client, packs the relink kit and links the client from that kit. @@REPRO@@ [Build guide](../native/README.md#native-headless-jkzone-build-openjedaii)

The patch holds the controller in `src/AI` and the private training scripts. It also changes 25 other engine sources, the build files and one test script. Everything it adds to those engine sources is a call into the bot code or a headless path.

## Results

@@RESULTS@@

## Limits

- No person and no public lobby took part. How the bots feel to play against is untested.
- The Purgatory rooms of v179 are from 22 December. The other rooms were played side by side.
- The GNS and JKWeb clients stay at v171.

## Open points

The rooms also showed three places where bots of both versions lose time. All three are older than this build.

- **Canyon Oasis.** Behind one of the start rooms is a crawl tunnel that leads up through a hole in its ceiling. A bot that wanders in can stay there for up to three minutes.
- **c3.** A bot alone on the map stood still for about 30% of the time, mostly on lifts, and never brought a flag home.
- **c2.** @@C2@@

## Offline verification

Run these from the Arena root. The second also checks that the patch fits a clean OpenJedaii checkout. Neither starts a game.

    python3 -B qa/arena-v180/verify.py
    python3 -B qa/arena-v180/verify.py --engine "$OPENJEDAII"

The [build receipt](../native/jkzone-openjedaii-v180-build.json) lists the base, patch, compiler and hashes.
