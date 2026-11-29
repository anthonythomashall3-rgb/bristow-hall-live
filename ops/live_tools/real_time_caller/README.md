# Real-time State caller (1238/1239): not wired in, not on any page

`overlay/1032/code/state_real_time_caller_1238.py` sets each State, at each completed month-end, to no call, a Disturbance call or a Recession call, and keeps a ledger so dates never change afterwards (RECORD-1237, RECORD-1238, RECORD-1239 in the project). There is no Watch tier (Anthony, 29 Nov 2026).

`ledger_seed_two_tiers_through_2026-09_1239.json` is the ledger's seed: the research readings as published, January 1995 to September 2026, fed through the tool's own `step()`. On that record: 180 calls, none meeting no State period; 115 Recession calls, none meeting no State recession.

Nothing runs this yet. Wiring it into the live tools, and what any page shows, wait for Anthony's ruling.
