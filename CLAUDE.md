# Weekend flight watch: setup brief for Claude Code

This folder is a finished, tested app (see README.md). Don't rewrite the code. Your job is to get it running on GitHub for Henry with as little effort from him as possible.

When Henry says "set it up" (or similar), do these in order, running the commands yourself:

1. **GitHub CLI.** Run `gh auth status`. If it's not logged in, run `gh auth login` and walk him through it.
2. **SerpApi key.** This is the only thing he has to get himself. Run `open https://serpapi.com/users/sign_up` and ask him to sign up (free plan, Google sign-in is fine) and paste the API key from the dashboard. Don't write the key to any file.
3. **Repo.** First move the workflow into place (it couldn't be copied into a dot-folder directly): `mkdir -p .github/workflows && mv github-workflow/watch.yml .github/workflows/ && rmdir github-workflow`. Then `git init -b main`, commit everything, then `gh repo create weekend-flight-watch --private --source . --push`.
4. **Secrets.**
   - `gh secret set SERPAPI_KEY --body "<key he pasted>"`
   - `gh secret set NTFY_TOPIC --body "henry-flights-kkxcybag"`
5. **Let the workflow save its price history:**
   `gh api -X PUT repos/{owner}/weekend-flight-watch/actions/permissions/workflow -f default_workflow_permissions=write`
6. **First run.** `gh workflow run watch.yml`, then `gh run watch` on the newest run. Show him the price lines from the log (`gh run view --log | grep -E "R[0-9]|no flights|search"`). If it fails, read the log and fix the setup, not the app logic.
7. **Phone.** Tell him to install the **ntfy** app and subscribe to these three topics (default server ntfy.sh), then rename them in the app:
   - `henry-flights-kkxcybag-cpt-grj` → "Cape Town to George"
   - `henry-flights-kkxcybag-grj-cpt` → "George to Cape Town"
   - `henry-flights-kkxcybag-cpt-pbz` → "Cape Town to Plett"
   On iPhone, he must allow notifications for ntfy when asked.
8. **Test ping.** Once he says he's subscribed, send one test message to each topic with
   `curl -H "Title: Test" -d "Flight watch is connected" https://ntfy.sh/henry-flights-kkxcybag-cpt-grj` (and the other two) so he sees it works.

After that it runs every morning at 07:23 on its own. Later changes (deal targets, time windows) go in `config.toml`; commit and push.

Style: Henry is direct and informal. Keep messages short, no em dashes.
