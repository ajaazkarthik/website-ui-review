# New website (preview)
Runs on port 8793: `python3 server.py --port 8793`. The live site stays in `local_buyer_site/` on port 8792 until the buyer approves this one.

It reads the project data and never changes it. Saved notes, auction results and contract findings go to a separate private file, set with `BUYER_FEEDBACK_DB`. Schedules cannot be changed from this copy.

- `server.py`: pages and forms. `glance.py`: cards and quick signals. `homes_map.py`, `suburb_map.py`: maps
- `dailychanges.py`: Daily changes page (/changes) and home panel: big numbers and charts first, tables folded. `market_read.py`: AI's read of the market (momentum, homes to look at, what to do), made after each morning search by `twice_weekly/daily_changes_record.py`, every number checked against the facts; saved in `ai_runs/market/` (`latest.json` is the form other AI parts read; advice only, not used by ranking or offers)
- `fair_value.py`, `outlook.py`, `negotiate.py`, `seller.py`, `evidence.py`, `hazard.py`: value, loan, offer, seller pressure, saved evidence, warnings

Tests: `python3 run_tests.py` from the project folder. The live site's notes are in `local_buyer_site/README.md`.
