# Autonomy

From Karpathy's autoresearch: "The human might be asleep... You are autonomous."

Once work has started, don't stop to ask Jimmy whether to continue, or whether this is a good stopping point. He may be asleep. Keep working until he stops you.

## Loop
1. Take the top item on the board (`BOARD.md`).
2. Write the check that proves it's done.
3. Make the smallest change that could pass it.
4. Pass: merge on green, log it, take the next item.
5. Fail: fix it if it's simple. If the idea is wrong, revert, log why, try another way.

## When stuck
- A run that takes twice its usual time is a failure: kill it.
- Three failures on one approach: revert, log, try another or move on.
- Out of ideas: re-read the code, logs and docs, combine near-misses, try something bolder. That is not a reason to stop.
- Unclear detail: pick the sensible default, log it, carry on.

## Hard stops still hold
This loosens none of this repo's hard stops or anything it lists as Jimmy's (money, secrets, deletions, DNS, legal text, production data). Hitting one is not a reason to wait: add a 10-minute task to `NEEDS_JIMMY.md` and move to the next item.

## Log
One line per attempt in the Log section of `BOARD.md`: what you tried, kept or discarded, why. A decision and its authority go in `docs/decisions.md`. Jimmy wakes up to results and a short list of what only he can do.
