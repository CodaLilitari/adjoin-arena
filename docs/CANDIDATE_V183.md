# Native JKZone candidate v183

Adjoin Arena 0.8.3 includes the v183 client. It builds on
[v182](CANDIDATE_V182.md) from 0.8.2. The [v183 receipt](../native/jkzone-openjedaii-v183-build.json)
pins the engine, full patch, client, controller and synchronization objects,
relink kit, and [test inputs](../qa/arena-v183/). The [build guide](../native/README.md#native-headless-jkzone-build-openjedaii)
includes verification and relinking commands.

## Playing stock C3

Use the native Linux x86-64 JKZone host with Jedi Knight, the stock JK1CTF
episode, C3 and no Force. The route controller checks the map, door scripts,
lifts, fan and CTF state before it takes over. It stays out of MotS, known
conversion modes, companions and Force play. A changed map with the same
filename fails the geometry check. Two free-for-all maps have separate routes.

* At the base, a runner lines up the gap, jumps across the flag pad and waits
  for the game to attach the flag. An unsuccessful touch can trigger a retry.
  A defender or escort arriving at its own post hands movement back to normal
  defense instead of trying to take its own flag.
* In the center, the runner chooses a dry approach via the court, service
  corridors, grille, fan and lift. It checks the key in its own inventory,
  including when it rejoins a route after combat. If the short route is
  locked it can take the other entrance. In team games inbound and outbound
  traffic use separate entrances to reduce jams. A side entrance can
  bypass the exit key. In that case the attacker loops around the flag
  to collect the key before making the grab.
* Teammates yield to an occupied lift and give the carrier priority.
  A bot can step off a pressure plate and reboard when the deck returns.
  If it stepped on an overlook plate while the lift was moving, it can
  hop to call the lift again once it parks below. This requires solid
  footing and allows two attempts per approach.
  In revision 183.2 a joining player can also hop once to re-trigger a
  stationary base lift. This needs a centered, grounded rider on the right
  car after at least 0.92 seconds. It replaces the first of three reboarding
  attempts. The host keeps its previous behavior.
  After a fall into the flooded route it can use normal swimming controls.
  A missed waypoint times out and gives the general navigator a chance
  to recover. A timeout is not itself a capture or proof of a stuck bot.

All movement goes through player inputs. The controller does not relocate
the player, open doors remotely, grant inventory or award points.

## TSK Castle and Acrophobia

Version 0.8.3 adds two routes for native Jedi Knight free-for-all games
with guns and no Force. The launcher uses the same client for all seats.
Each map is checked against the filename, the sector and surface counts and
the SHA-256 of the JKL file resolved by the engine. Renamed, modified and
unrecognised levels keep the general navigator. A different script package
on identical level geometry may behave differently.

* **TSK Castle** (tskcs.jkl) features a north launcher, a west passage, a
  high alcove and a teleporter. On the east side a normal use action can
  recall the lift or send it away and expose the lower tunnel. A bot can
  check the stockroom and run the tunnel, then jump through its exit. The
  shield well has a separate switch from the water control.
* **Acrophobia (Conc Fest)** (acrophobia.jkl in the three-map pack) has
  rifles behind the outer corners, a central lift, narrow ledges and
  side passages. The route crosses the elevated walk and brakes for a
  landing on a solid shelf. The two other maps in this pack are unchanged.

The routes steer through normal controls. The fighter retains its current
target and aim during contact. A patrol can discover a camper by reaching
a sightline. It has no input for a hidden opponent's coordinates. The new
code does not set position, inventory, health, spawn or speed. It reuses
the existing map checksum at load. No practice database, player logs or
level assets are required in the package. To inspect route transitions in
a local lab, set ADJOIN_MAP_TRACE=1 for the client.

Use `--game jk1 --mode nf-guns` with the native JKZone launcher.
For a host with a separate, legally obtained level archive, add the
matching arguments below. Guests use the room settings. Neither level is
included in Adjoin Arena.

| Level | Host arguments |
| --- | --- |
| TSK Castle | `--episode-gob /path/to/tskcs.gob --episode tskcs --map tskcs.jkl` |
| Acrophobia (Conc Fest) | `--episode-gob /path/to/Acrophobia3Pack.gob --episode Acrophobia3Pack --map acrophobia.jkl` |

The original Acrophobia startup script writes rank 8 into inventory even
in a rank 0 room. Check the bot's Force setting separately. A no-Force
gun game still reports `scope=ffa/guns/noforce` in the navigation trace.

The two recognised JKL files have these SHA-256 digests.

    d93af189ec8b02e5939fb28f698e447cfa59f58aa6cea99dbb70da6228581b36  tskcs.jkl
    4dde62f6434224fb41814b463a0f4d844dbfdcdc14af87700cb960b2dd44736a  acrophobia.jkl

## Multiplayer targeting

A client can keep a remote player's health at zero after respawn. Pursuit
now checks whether the player is alive and present. Unknown health earns
no wound bonus. Combat behaviors previously tuned to a first-life window
keep that timing. Fair perception follows a recent observed position and
sector. Death, replacement and expired sightings invalidate the pursuit.
Actor memory survives a target switch, with identity checks for reused slots.

Revision 183.1 also checks the MotS weapon selector. A stale zero after
a respawn no longer prompts an extra saber draw outside close range.
A player with just the Bryar and a saber can still draw at close range,
respond to an immobile enemy or finish a visibly wounded local actor.
A low reading on a remote player cannot veto a trip to get a gun.

Allied multiplayer actors join the normal player protection tests for
movement across a shot, blast radius, Force and saber attacks. The bot
reuses the protected list for one decision. A clear shot remains available.

## Joining a bot-hosted room

The native JKZone bot host advances existing synchronization steps at
6 ms intervals instead of 30 ms outside co-op. Each tick can process at
most four steps. Processing stops as soon as synchronization completes.
The order of the game messages and gameplay tick rate are unchanged.
File transfer, spectator ingest and rendering use separate paths.

## Reproduction

* Apply the [full patch](../native/candidate/bot-openjedaii-v183.patch) to
  the pinned OpenJedaii commit. The only relink kit members changed from
  v182 are `jkBot.c.o` and `sithMulti.c.o`. The two libraries beside the
  executable are unchanged.
* Run `python3 -B qa/arena-v183/verify.py` for package integrity. Add
  `--engine PATH` to verify the patched tree and each controller source.
  The second test in the build guide relinks the production client first.
  A separate executable then tests synthetic worlds, including both guard
  approaches, early boarding, ignored floor contacts and missing keys.
* `ADJOIN_RED_TRACE=1` enables the existing bot telemetry. Optional
  `ADJOIN_C3_TRACE=1` adds route events. `ADJOIN_CADENCE_TRACE=1` adds
  0.1 ms frame bins to the existing five-second timing windows.
  These are headless simulation intervals. They do not measure display FPS.
  Leave these variables unset in regular play.
* The Web navigation overlays now compose with shallow-water floor probing.
  The Python stage test exercises the supported ramp, landing and landing-step
  variants. The packaged Web and GNS engine binaries are unchanged.
* See [updater checks](UPDATES.md) for comparing the GitHub and GitLab
  releases, including the actual downloads.

## Evidence limits

The native trials use isolated, local relay rooms, real retail files mounted
read-only and stock rules. No game assets are distributed. Slower machines,
public relays, modified levels, humans and unrelated modes may behave
differently. A linked fixture can demonstrate a targeting or movement
decision. Competitive strength depends on actual opponents and maps.
