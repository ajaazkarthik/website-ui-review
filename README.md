# Website UI Review — public design-review snapshot (21 December 2026)

This repository contains a **sanitized source-level design-review snapshot** based on the websites running on the owner's Mac mini. It is intended for public read-only UI/UX feedback. Original source and public-review files are identified by hashes in SOURCE_MANIFEST.json:

- `home-hunter-8792/`: Home Hunter currently at `http://127.0.0.1:8792/`. Entry: `server.py`. Copied from `NSW_First_Home_Hunter/redesign_site/` (not the older `preview_site`).
- `stock-engine-8795/`: Stock Engine secondary/read-only preview currently at `http://127.0.0.1:8795/`. Entry: `preview.py`. Copied from generation `protection-desk-secondary-8795-20261220/`, **not** the older stock control website or production port 8794.

## Why this repository exists

Give a design reviewer (e.g. Fable) a precise, dated, read-only view of the **current frontend implementation** to critique hierarchy, navigation, information design, mobile experience, typography, colour, spacing, and the quality of actionable dashboards.

The source is split into two independent projects. Their production backends, databases, broker sessions and external sources are deliberately **not present**. This is a source-level review copy, not a deployable replacement for the locally running services. Both currently running websites remain on the Mac mini and are **not changed** by this snapshot.

## What was copied, and what was excluded

- Home Hunter: Python page/layout modules, JavaScript, CSS, static icons, and core design notes from the redesign site. No JSON data files (because they can contain buyer-specific records or private access configuration), feedback databases, contracts, downloaded home data, evidence, AI output, account files, logs or test fixtures.
- Stock Engine: private read-only preview entry point and the pinned `reader/` projection modules, frontend `assets/` and static UI assets. No broker credentials, browser profiles, sensitive data, generated account snapshots, cached production responses, runtime state or local `probe-runtime` files. The original local generation's runtime `manifest.json` was intentionally excluded.
- The full source path/hash inventory is in `SOURCE_MANIFEST.json`; hashes were verified against the exact local source files while building the snapshot.
- Any local absolute path you see in code is a reference to a dependency, **not** a bundled file. Reviewers cannot run live broker or private-data routes from a GitHub clone.

## Guidance for reviewers

1. Review `stock-engine-8795/assets/index.html`, `assets/style.css`, `assets/app.js` and the other CSS/JS modules. Read `preview.py` and `reader/` to understand what each panel is displaying.
2. Review `home-hunter-8792/server.py`, `redesign.css`, `redesign.js`, `glance.py`, `look.py`, `presentation.py`, `homes_map.py`, `control_centre.py` and other page modules.
3. Critique each website independently. For Stock Engine, make risk, portfolio changes, live-versus-cached broker status, protection state and next actions readable at a glance. For Home Hunter, make houses, price movements, due diligence and risks easy to compare.
4. Design mobile and desktop, light and dark. Provide multiple **materially different** high-fidelity directions and implementation-ready feedback. Do not casually change business logic or make claims about correctness of calculations.
5. **Do not commit production changes.** Provide written findings, component specifications or a separate proposal; the user will approve design changes before deployment.
6. This public review copy excludes live credentials, account data and private property documents. It is not licensed for reuse or deployment. The bundled Leaflet map library retains its separate BSD-2-Clause license in THIRD_PARTY_NOTICES/Leaflet-1.9.4-LICENSE.txt.

## Validation and limitations

All copied Python files were AST parsed, file hashes compared before privacy-only sanitization, the published review hashes recorded, and static secret/PII scans were run before publishing. These checks do **not** prove functional end-to-end equivalence, that GitHub can run the applications without the private data, or that the material is safe to make public automatically.

No live service, production database, broker order or scheduled task is changed by this snapshot.

## Public release scope

This snapshot is **not** the real websites, a working hosted demo, or the full repositories. Do not run live broker integrations from this copy, and do not interpret source examples as actual holdings. A few comments and local launch-agent identifiers were anonymized specifically for public review. See PUBLICATION_NOTES.md.
