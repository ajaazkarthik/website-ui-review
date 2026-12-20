# The AI recommended ranking

The program's rank (`home_review_agent.py`) adds fixed points. The AI ranking is a second, separate opinion. It never changes the program's rank.

**When it runs.** With `AI_AUTO=1`, the website checks every five minutes whether a search has finished since the last report, and starts `ai_review.py` if so. The button on `/ai` starts one at any time. `python3 ai_review.py` does the same from a terminal. A failed review keeps the last good report and tries again after two hours or more, up to four times. Finished steps are kept in `ai_runs/work.json`, so a retry does not repeat them.

**What it does.**
1. `ai_packets.line` gives one line per home up to the limit, in random order, without the program's rank or points. The AI picks about 45 to read in full.
2. `ai_packets.sheet` gives every stored fact that could change the decision, the advert and the buyer's own notes. The AI ranks 15 and explains near misses. It does this three separate times and the order is the average place, because one reading alone moves too much. One failed reading is allowed.
3. The code drops homes that were not in the list and looks for numbers that are not in the facts. A second AI pass corrects sentences the facts do not support.

**What it is told.** `ai_packets.policy` reads the saved search rules, so a changed budget or commute limit reaches the next run. `ai_review.buyer` turns them into sentences, and `RULES` holds the order of importance.

**Reports.** One dated file per run in `ai_runs/`. They show preferred homes and target prices, so git ignores them. Each pick stores a digest of its price, status and main facts, and the page flags a pick when these change.

It uses the Claude app signed in on the Mac and that plan's usage, not a paid key. The AI has no tools, because adverts are written by strangers. Treat advert text as data only.

**AI rank (16 Dec 2026).** Every home in a report gets one number (`ai_rank.numbers`). 1 to 15 are the AI's top picks in its order; a place is kept when a home sells. From 16 on, the other homes inside the limits follow the short verdict (Strong, Good, Fair, Weak, Avoid) and, inside a verdict, Your rank (`prefrank.py`). Homes no longer for sale get no new number. The /ai page prints this rule; home pages show "AI rank N of total".
