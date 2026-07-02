# Launch Control — Deploy & 3-Day Test

Two halves, both free: the **dashboard** (hosted on GitHub Pages) and the
**agent** (running on your phone via Termux). The agent writes `state.json`
and pushes it; the dashboard reads it and updates itself. Your phone is the
only "server" — GitHub Pages just serves static files.

```
        Slack  <—talk—>  agent.py (Termux)  —git push—>  GitHub repo
                                                              │  serves
                                                              ▼
                                        dashboard (GitHub Pages) —fetch every 60s
```

---

## Part A — Deploy the dashboard (~4 min, one time)

1. Create a **public** repo, e.g. `launch-control`.
2. Put these files in the repo root:
   - `index.html`  ← rename `launch_control_v2.html` to this
   - `curriculum.json`
   - `agent.py`, `requirements.txt`, `DEPLOY.md`
   - (`state.json` appears automatically once the agent runs)
3. Repo **Settings → Pages → Build and deployment → Deploy from a branch →
   `main` / `root` → Save.**
4. Wait ~1 min. Your dashboard is live at
   `https://<username>.github.io/launch-control/`.

The dashboard works immediately (roadmap, depth cards, log, capstone).
The **Today** tab stays empty until the agent starts pushing `state.json`.

> Note: a free public repo means your *study progress* is public (no secrets
> in it). If you'd rather keep it private, serve the same folder from Termux
> with `python -m http.server 8080` + Tailscale — also free.

---

## Part B — Run the agent on Termux (~10 min, one time)

**1. Slack app** (reuse your existing bot, just add these):
- Enable **Socket Mode** → create an App-Level Token (`connections:write`) → `xapp-...`
- Bot Token Scopes: `chat:write`, `im:history`, `channels:history`, `app_mentions:read`
- Event Subscriptions → bot events: `message.im`, `message.channels`
- Reinstall the app; DM the bot or `/invite` it to a channel.

**2. Install**
```bash
pkg update && pkg install python git
cd ~ && git clone https://github.com/<username>/launch-control.git
cd launch-control
pip install -r requirements.txt
```

**3. Git auth for push** (fine-grained token, scoped to THIS repo only):
- GitHub → Settings → Developer settings → Fine-grained tokens → new token,
  repository access = only `launch-control`, permission **Contents: Read/Write**.
- Then:
```bash
git config user.name "prince"
git config user.email "you@example.com"
git remote set-url origin https://<TOKEN>@github.com/<username>/launch-control.git
```

**4. Environment** (add to `~/.bashrc`, then `source ~/.bashrc`):
```bash
export SLACK_BOT_TOKEN="xoxb-..."
export SLACK_APP_TOKEN="xapp-..."
export SLACK_CHANNEL="C0123..."      # channel ID for morning posts
export LLM_PROVIDER="gemini"          # or "zai"
export GEMINI_API_KEY="..."           # free: aistudio.google.com
# export ZAI_API_KEY="..." ; export ZAI_BASE_URL="https://api.z.ai/api/paas/v4" ; export ZAI_MODEL="glm-4-flash"
export GIT_SYNC="1"                   # push state to the repo
```

**5. Run**
```bash
termux-wake-lock
python agent.py listen
```
Keep it alive across reboots (you already use termux-services):
```bash
mkdir -p ~/.termux/service/mentor
printf '#!/data/data/com.termux/files/usr/bin/sh\ncd ~/launch-control\nexec python agent.py listen 2>&1\n' > ~/.termux/service/mentor/run
chmod +x ~/.termux/service/mentor/run && sv-enable mentor
```
Optional morning nudge (cron):
```
0 6 * * * cd ~/launch-control && python agent.py morning
```

---

## Daily use (this is the loop you're testing)

Every morning, in Slack:
```
energy 8            (or: energy drained)
plan
```
The agent posts a time-blocked day (wake → morning block → commute theory →
lunch → evening deep work), and it appears on the dashboard's **Today** tab
within ~60s.

Through the day:
```
done 2                 mark task 2 complete
solved 3 medium        log problems
explain B+ tree index  learn a concept in depth, right now
more                   finished early → stretch set
note struggled with DP tomorrow's plan adds reinforcement
```
End of week: `review`.

---

## The 3-day test protocol

You've got 3 days before exams — here's how to actually judge if this works.

- **Day 1 (push):** `energy 8` → `plan`. Follow the schedule. Use `explain`
  on 2–3 concepts. `solved N ...` as you go. Note whether the plan felt
  concrete and doable around office.
- **Day 2 (vary it):** set a *different* energy (`energy 5` or `energy tired`)
  and see if the plan genuinely lightens and reshuffles. Try `more` if you
  finish early. Try `note ...` and check tomorrow reflects it.
- **Day 3 (review):** run `review`. Ask yourself the three test questions:
  1. Did the daily plan save me thinking-time and feel right for my energy?
  2. Did `explain` teach me things well enough to rely on?
  3. Did the dashboard + Slack staying in sync feel useful or fiddly?

Jot answers in `note ...` — they become our build list for after exams.

---

## Reset (for the real start after exams)

Two independent resets:

- **Agent/state:** in Slack type `reset`. It backs up the current
  `state.json` to `state_backup_<date>.json`, wipes progress, keeps your
  office/wake settings, and pushes. Then `energy N` → `plan` to begin fresh.
- **Dashboard local ticks:** the roadmap checkboxes you click live in the
  browser — use the **Reset all progress** button on the Resources tab.

Both are safe: the agent keeps a backup, and everything is in git, so any
bad state is one `git revert` away.

---

## Honest scope note for the trial

Deep `detail` cards are fully written for the **Java/Spring** track so far —
that's your depth-format proof. For every other topic during these 3 days,
use **`explain <topic>`** in Slack to get the same depth on demand. After the
trial, based on your Day-3 notes, we roll the written depth across all tracks
and add whichever extras earned their place (revision analytics, commute
playlists, per-company readiness, quizzing).
