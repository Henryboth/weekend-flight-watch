# Weekend flight watch: notes for Claude Code

This app is set up and running (see README.md). Henry is direct and informal. Keep messages short, no em dashes.

- Repo: Henryboth/weekend-flight-watch (public, so GitHub Pages is free). Page: https://henryboth.github.io/weekend-flight-watch/
- Price checks run daily at 07:23 SAST via `.github/workflows/watch.yml`; Monday 07:41 sends a summary. Pushes to main only rebuild the page (no searches).
- Alerts go to phones as Web Push from the home-screen page, same pattern as Henry's Dive Call app. Phone list: Cloudflare worker `flight-watch-push` (in `worker/`, deploy with `npx wrangler@4 deploy` from that folder). Keys: `.secrets/push.json` locally, GitHub secrets `VAPID_PRIVATE_KEY` and `PUSH_ADMIN_TOKEN`, variable `PUSH_API`.
- Test notification: `gh workflow run watch.yml -f test_alert=true`.
- Changes to deal targets or time windows go in `config.toml`; commit and push.
- Never write the SerpApi key or push keys into committed files.
