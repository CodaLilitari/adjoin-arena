# v180 private rooms

Every room ran on one machine with a local mock relay in its own network, no public lobby and no people. The host and the bots were native headless clients with the Elite profiles and competitive Force.

Run the check from the Arena root. It verifies the packaged files, recounts every number below from [rooms.json](rooms.json) and starts no game. The second command also checks the bot patch against a clean OpenJedaii checkout.

    python3 -B qa/arena-v180/verify.py
    python3 -B qa/arena-v180/verify.py --engine "$OPENJEDAII"

## What was compared

Both sides are packaged clients. `v179` is the client from the previous receipt. `v180` is the client in this one. `rooms.json` names both by SHA-256. Four bots play in each room.

@@TABLE@@

In a mixed room two seats run the old client and two the new one. The next room on the same map swaps them.

## Reading the numbers

- Kills and deaths come from the last status line of each seat. A room keeps running for a few seconds after its last status line, so the two sums differ slightly.
- `verify.py` also asks who got each kill and each death of a mixed room. It allows for the seat, because some characters are stronger than others. The ± figures are standard errors.
- Captures are counted once in each room from the announcement on one seat's screen.
- Each seat records the SHA-256 of its original private log. Logs, game files and the mod are not included.

A room is one sample. Kills in one room depend on each other, so treat small differences as chance.
