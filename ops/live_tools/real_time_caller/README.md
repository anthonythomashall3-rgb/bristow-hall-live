# Real-time State caller (1238/1239/1243)

`overlay/1032/code/state_real_time_caller_1238.py` sets each State, at each completed month-end, to no call, a Disturbance call or a Recession call, and keeps a ledger (RECORD-1237 to RECORD-1239). There is no Watch tier.

Since 1243 the live run calls it before the State chronology is rebuilt. A State with a live call and no period of the chronology from the call on gets an open period from the call (`state_calls_1243.py`, read by the chronology's builder), graded and classed by the chronology's own rule and written to the two files the State page and the stress map both read.

`ledger_seed_two_tiers_through_2026-09_1239.json` seeds the ledger the first time: the research readings as published, January 1995 to September 2026, fed through the tool's own `step()`. On that record: 180 calls, none meeting no State period.
