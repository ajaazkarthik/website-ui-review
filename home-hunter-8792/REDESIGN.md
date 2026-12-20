# Redesign Preview (port 8796)

- Copy of `preview_site/` made on 2026-12-18 for visual/UI redesign.
- Port: `8796` (live `8792` and preview `8793` untouched).
- Design-only changes (CSS, layout, photo thumbnails, visual hierarchy); same data, sections, and numbers. Not live.
- Start command:
  ```bash
  cd ~/Projects/NSW_First_Home_Hunter/redesign_site && \
  HOME_HUNTER_READ_ONLY=1 BUYER_FEEDBACK_DB=../redesign_site_data/redesign_feedback.sqlite \
  /opt/homebrew/bin/python3 server.py --port 8796 > ../redesign_site_data/server.log 2>&1
  ```
