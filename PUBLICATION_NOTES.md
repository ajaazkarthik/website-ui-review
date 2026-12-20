# Public review publication notes

Published for **source/design critique only** (21 December 2026).

- `stock-engine-8795/`: frontend and read-only projection code from the actual Stock Engine secondary website on port 8795.
- `home-hunter-8792/`: frontend and Python page source from the actual Home Hunter website on port 8792.
- This is not an independently deployable clone; it omits private backend data and secrets, broker sessions, market-data caches, user holdings, buyer feedback, contracts and document/photo archives.
- A static scan found no literal email addresses, Australian mobile numbers, known credential formats or embedded literal bearer tokens in this public snapshot. Static checks cannot guarantee the absence of all confidential information.
- To avoid identifying the owner's local Mac user, private absolute source paths were removed from the manifest, and personal name attributions in a few comments were replaced with generic buyer references. LaunchAgent namespace labels in `home-hunter-8792/scheduler.py` were anonymized. These are intentional **review-only changes**, not edits to the actual running service.
- The manifest has an `original_local_sha256` and a `published_review_sha256` for each copied source; differences are flagged with `sanitized`.
- Bundled Leaflet 1.9.4 files (`home-hunter-8792/vendor/`) are third-party, under BSD-2-Clause, with a notice in `THIRD_PARTY_NOTICES/`.
- Unless explicitly licensed otherwise, making the repository readable does not grant permission to copy or deploy proprietary application code.
- No hosted public application is deployed by publishing this repository. Do not direct GitHub Pages to invoke the private backend.

## Safe feedback workflow

External design agents may read the code, recommend navigation/component/layout changes, and return designs or written feedback. Run those changes on separate local preview services and review before moving anything to production.
