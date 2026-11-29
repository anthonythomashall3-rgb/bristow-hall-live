# Real-time State caller (1238): not wired in, not on any page

`overlay/1032/code/state_real_time_caller_1238.py` computes a Recession call and a Watch for each State at each completed month-end and keeps a ledger so dates never change afterwards (RECORD-1237, RECORD-1238 in the project).

`ledger_seed_through_2026-09_1238.json` is the ledger's seed: the research readings as published, January 1995 to September 2026, fed through the tool's own `step()`. It reproduces the 180 Recession calls of the research record exactly.

Nothing runs this yet. Wiring it into the live tools, and what any page shows, wait for Anthony's ruling on wording.
