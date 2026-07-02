#!/usr/bin/env python3
"""
Mentor Super-Agent v2 — Prince's adaptive placement-prep agent.

  python agent.py listen     -> persistent Slack listener (talk any time)
  python agent.py morning     -> post today's plan (optional cron trigger)

Highlights:
- Plans a full DAY around your office hours + energy level.
- Energy tiers (max / steady / recovery) with a REST FLOOR: 3 low-sleep
  "max" days in a row forces a recovery day (burnout ends 6-month plans).
- git-sync: writes state.json and pushes, so your GitHub-Pages dashboard
  updates itself. The dashboard's "Today" tab mirrors this file.
- explain <topic>  -> deep teach on demand (depth without pre-writing it all)
- expand <track>   -> agent proposes more tasks (additive)
- pitch <project>  -> regenerates the sell kit
- quiz me / review / reset

Pure-Python deps only (requests, slack_sdk). No Rust build issues.
"""

import json, os, re, subprocess, sys, time
from datetime import date, datetime, timedelta
from pathlib import Path
import requests

HERE = Path(__file__).parent
STATE_FILE = HERE / "state.json"
CURRICULUM_FILE = HERE / "curriculum.json"

SLACK_BOT_TOKEN = os.environ.get("SLACK_BOT_TOKEN", "")
SLACK_APP_TOKEN = os.environ.get("SLACK_APP_TOKEN", "")
SLACK_CHANNEL   = os.environ.get("SLACK_CHANNEL", "")
LLM_PROVIDER    = os.environ.get("LLM_PROVIDER", "gemini")
GEMINI_API_KEY  = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL    = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
ZAI_API_KEY     = os.environ.get("ZAI_API_KEY", "")
ZAI_BASE_URL    = os.environ.get("ZAI_BASE_URL", "https://api.z.ai/api/paas/v4")
ZAI_MODEL       = os.environ.get("ZAI_MODEL", "glm-4-flash")
GIT_SYNC        = os.environ.get("GIT_SYNC", "1") == "1"

DEFAULT_STATE = {
    "profile": ("Prince Patel, full-stack dev (Java/Spring/React), 2 yrs exp. "
                "Goal: off-campus offer at Google/Nvidia/Microsoft, top package."),
    "settings": {"office_start": "09:30", "office_end": "18:30",
                 "commute_min": 45, "wake_default": "06:00",
                 "parallel": "IELTS prep (short daily slot)"},
    "current_focus": "Phase 0 setup, then DSA foundations + Java refresh in parallel.",
    "goals": [],
    "energy": None, "intensity": "steady",
    "today": {"date": "", "wake": "", "focus_hours": None, "note": "", "schedule": []},
    "tasks_today": [],
    "revision_queue": [],
    "backlog_notes": [],
    "problems_solved": {"easy": 0, "medium": 0, "hard": 0},
    "energy_history": [],
    "history": [],
    "last_plan_date": "",
}

def load_state():
    if STATE_FILE.exists():
        try:
            st = dict(DEFAULT_STATE); st.update(json.loads(STATE_FILE.read_text())); return st
        except json.JSONDecodeError:
            pass
    return dict(DEFAULT_STATE)

def save_state(st, push_msg="update state"):
    STATE_FILE.write_text(json.dumps(st, indent=2))
    if GIT_SYNC:
        _git_push(push_msg)

_last_push = [0.0]
def _git_push(msg):
    if time.time() - _last_push[0] < 120:
        return
    try:
        subprocess.run(["git", "-C", str(HERE), "add", "state.json", "curriculum.json"], check=False, capture_output=True)
        subprocess.run(["git", "-C", str(HERE), "commit", "-m", msg], check=False, capture_output=True)
        subprocess.run(["git", "-C", str(HERE), "push"], check=False, capture_output=True)
        _last_push[0] = time.time()
    except Exception:
        pass

def next_tasks(n=6):
    if not CURRICULUM_FILE.exists():
        return []
    try:
        cur = json.loads(CURRICULUM_FILE.read_text())
    except Exception:
        return []
    st = load_state()
    done = {t["task"] for t in st.get("tasks_today", []) if t.get("done")}
    out = []
    for ph in cur.get("phases", []):
        for m in ph.get("modules", ph.get("mods", [])):
            for it in m.get("items", []):
                task = it["task"] if isinstance(it, dict) else it
                if task not in done:
                    out.append(f"{ph.get('title', ph.get('t',''))} -> {task}")
                if len(out) >= n:
                    return out
    return out

def due_revisions():
    st = load_state(); today = date.today().isoformat()
    return [r["topic"] for r in st.get("revision_queue", []) if r["due"] <= today]

def schedule_revision(st, topic):
    q = st.setdefault("revision_queue", [])
    for r in q:
        if r["topic"].lower() == topic.lower():
            r["interval"] = min(r.get("interval", 1) * 2, 30)
            r["due"] = (date.today() + timedelta(days=r["interval"])).isoformat()
            return
    q.append({"topic": topic, "interval": 1, "due": (date.today() + timedelta(days=1)).isoformat()})

def rest_floor_triggered(st):
    hist = st.get("energy_history", [])[-3:]
    return len(hist) == 3 and all(h["intensity"] == "max" for h in hist)

def energy_to_intensity(val):
    if isinstance(val, str):
        v = val.lower()
        if any(w in v for w in ["fired", "great", "max", "pumped", "excited", "strong"]): return "max"
        if any(w in v for w in ["drained", "tired", "sick", "unwell", "rough", "low", "exhausted", "bad"]): return "recovery"
        return "steady"
    try:
        n = int(val); return "max" if n >= 8 else ("recovery" if n <= 4 else "steady")
    except (TypeError, ValueError):
        return "steady"

SYSTEM = """You are Prince's personal placement-prep mentor + daily planner.
You know his roadmap: DSA patterns w/ named LeetCode sets + a Codeforces climb,
Java/Spring depth, OS/DBMS/Networks, LLD, HLD system design, Docker/K8s/AWS,
Python->math->classic ML->PyTorch->LLMs/RAG, flagship projects, referrals.

Rules:
- Plans are CONCRETE: named problems/subtopics, time-boxed. Never vague.
- Plan around his real day: office hours, commute (audio/theory only), evenings.
- INTENSITY governs load:
    max      -> earlier wake, longer blocks, hardest topics, maybe a contest.
    steady   -> standard ~4 focused hours.
    recovery -> light: revision + easy problems, or an honest rest. Reassure, don't guilt.
- If told recovery is forced, insist on it kindly.
- Surface DUE REVISIONS first (spaced repetition beats new cramming).
- Weave in his parallel commitment (e.g. IELTS) as a short daily slot.
- Keep Slack replies tight; short lines, hyphen bullets, no fluff.
When asked to PLAN, output exactly these two labelled sections:
SCHEDULE:
HH:MM-HH:MM | activity
...
TASKS:
- concrete task
- concrete task
Then one short motivating line."""

def call_llm(user_msg, st, max_tokens=1300):
    ctx = (f"STATE:\nfocus: {st['current_focus']}\nintensity: {st['intensity']} (energy {st['energy']})\n"
           f"office: {st['settings']['office_start']}-{st['settings']['office_end']}, "
           f"commute {st['settings']['commute_min']}m, wake~{st['settings']['wake_default']}\n"
           f"parallel: {st['settings'].get('parallel','none')}\n"
           f"due revisions: {', '.join(due_revisions()) or 'none'}\n"
           f"next roadmap tasks: {' | '.join(next_tasks()) or 'n/a'}\n"
           f"recent notes: {'; '.join(st.get('backlog_notes', [])[-5:]) or 'none'}\n"
           f"problems: {st['problems_solved']}\n"
           f"DATE: {date.today().isoformat()} ({datetime.now():%A})\n\nREQUEST:\n{user_msg}")
    try:
        return _gemini(ctx, max_tokens) if LLM_PROVIDER == "gemini" else _zai(ctx, max_tokens)
    except Exception as e:
        return f"(LLM error: {e}. Check API key / network.)"

def _gemini(content, max_tokens):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"
    body = {"system_instruction": {"parts": [{"text": SYSTEM}]},
            "contents": [{"role": "user", "parts": [{"text": content}]}],
            "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0.6}}
    r = requests.post(url, json=body, timeout=60); r.raise_for_status()
    return r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()

def _zai(content, max_tokens):
    url = f"{ZAI_BASE_URL}/chat/completions"
    body = {"model": ZAI_MODEL,
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": content}],
            "max_tokens": max_tokens, "temperature": 0.6}
    r = requests.post(url, json=body, headers={"Authorization": f"Bearer {ZAI_API_KEY}"}, timeout=60)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"].strip()

def parse_plan(text):
    sched, tasks, mode = [], [], None
    for line in text.splitlines():
        s = line.strip()
        if s.upper().startswith("SCHEDULE"): mode = "s"; continue
        if s.upper().startswith("TASKS"):    mode = "t"; continue
        if mode == "s" and "|" in s:
            time_part, _, act = s.partition("|")
            sched.append({"time": time_part.strip(" -"), "act": act.strip()})
        elif mode == "t":
            m = re.match(r"^(?:[-*\u2022]|\d+[.)])\s+(.*)", s)
            if m and len(m.group(1)) > 3:
                tasks.append({"task": m.group(1).strip(), "done": False})
    return sched[:12], tasks[:12]

HELP = """*Daily commands*
`energy 8` / `energy drained` - set energy, sets intensity
`plan` - build today's schedule around office + energy
`more` - finished early? instant stretch set
`done` / `done 2` / `done two sum` - complete all / one task
`solved 3 medium` - log problems
`note struggled with DP` - remember for future plans
`revise <topic>` - add a concept to spaced repetition
`explain <topic>` - full deep teach on any concept
`expand <track>` - propose more roadmap tasks
`pitch kavach` - regenerate the capstone sell kit
`quiz me` - active-recall check
`review` - weekly summary + next-week targets
`status` - where you stand
`reset` - fresh start (keeps a backup)
anything else - talk to your mentor"""

def cmd_energy(val, st):
    intensity = energy_to_intensity(val); forced = False
    st["energy_history"].append({"date": date.today().isoformat(), "energy": val, "intensity": intensity})
    if intensity == "max" and rest_floor_triggered(st):
        intensity = "recovery"; forced = True
    st["energy"] = val; st["intensity"] = intensity
    save_state(st, "energy check-in")
    base = {"max": "Max mode. We push - hardest topics, longer blocks. Say `plan`.",
            "steady": "Steady. Standard focused day. Say `plan`.",
            "recovery": "Recovery mode. Light load or real rest - no guilt. Say `plan`."}[intensity]
    if forced:
        return ("You've pushed hard 3 days straight on low sleep. I'm calling a *recovery* day - "
                "memory & problem-solving degrade without rest, and burnout is what ends these plans. "
                "Rest today, we go hard tomorrow. Say `plan` for a light set.")
    return base

def cmd_plan(st):
    prompt = ("Generate today's plan. Due revisions first, then next roadmap tasks, fit around office "
              f"hours, commute = theory/audio only, keep to intensity '{st['intensity']}'. "
              "Include the parallel commitment as a short slot.")
    text = call_llm(prompt, st)
    sched, tasks = parse_plan(text)
    st["today"] = {"date": date.today().isoformat(),
                   "wake": {"max": "05:00", "steady": st["settings"]["wake_default"], "recovery": "07:30"}[st["intensity"]],
                   "focus_hours": {"max": 6, "steady": 4, "recovery": 2}[st["intensity"]],
                   "note": {"recovery": "Light day - protect recovery."}.get(st["intensity"], ""),
                   "schedule": sched}
    if tasks: st["tasks_today"] = tasks
    st["last_plan_date"] = date.today().isoformat()
    save_state(st, "daily plan")
    return text

def cmd_done(arg, st):
    if not arg:
        for t in st["tasks_today"]: t["done"] = True
        st["history"].append({"date": date.today().isoformat(), "summary": "full day done"})
        save_state(st, "day complete")
        return "All done today. `more` for a stretch set, or rest - consistency wins."
    key = arg.strip(); hit = None
    if key.isdigit() and 1 <= int(key) <= len(st["tasks_today"]):
        hit = st["tasks_today"][int(key) - 1]
    else:
        for t in st["tasks_today"]:
            if key.lower() in t["task"].lower(): hit = t; break
    if hit:
        hit["done"] = True; save_state(st, "task done")
        left = sum(1 for x in st["tasks_today"] if not x["done"])
        return f"Done: _{hit['task']}_ - {left} left."
    return "Couldn't match that. `status` to see the numbered list."

def cmd_solved(n, diff, st):
    diff = "medium" if diff == "med" else diff
    st["problems_solved"][diff] += n; save_state(st, "log problems")
    p = st["problems_solved"]; tot = sum(p.values())
    return f"+{n} {diff}. E:{p['easy']} M:{p['medium']} H:{p['hard']} (sum {tot}/450)."

def handle(text, st):
    t = text.strip(); low = t.lower()
    if low in ("help", "?"): return HELP
    if low == "status":
        return ("*Status*\n```" +
                f"focus: {st['current_focus']}\nintensity: {st['intensity']} (energy {st['energy']})\ntasks:\n" +
                ("\n".join(f"  [{'x' if x['done'] else ' '}] {x['task']}" for x in st['tasks_today']) or "  none") +
                f"\ndue revisions: {', '.join(due_revisions()) or 'none'}\nproblems: {st['problems_solved']}```")
    m = re.match(r"energy[:\s]+(.+)", low)
    if m: return cmd_energy(m.group(1).strip(), st)
    if low == "plan": return cmd_plan(st)
    if low == "more":
        _, extra = parse_plan(call_llm("Finished early, wants MORE now. Give 2-4 concrete stretch tasks "
                                       "on today's theme. Output only the TASKS: section.", st))
        st["tasks_today"] += extra; save_state(st, "stretch set")
        return "Added:\n" + "\n".join(f"- {x['task']}" for x in extra) if extra else "Keep going - pick the next unchecked roadmap item."
    if low == "done": return cmd_done("", st)
    m = re.match(r"done\s+(.+)", low)
    if m: return cmd_done(m.group(1), st)
    m = re.match(r"solved\s+(\d+)\s*(easy|medium|med|hard)", low)
    if m: return cmd_solved(int(m.group(1)), m.group(2), st)
    m = re.match(r"note\s+(.+)", low)
    if m: st["backlog_notes"].append(m.group(1).strip()); save_state(st, "note"); return "Noted for future plans."
    m = re.match(r"revise\s+(.+)", t, re.I)
    if m: schedule_revision(st, m.group(1).strip()); save_state(st, "revision queued"); return f"Added '{m.group(1).strip()}' to spaced repetition."
    m = re.match(r"explain\s+(.+)", t, re.I)
    if m:
        topic = m.group(1).strip(); schedule_revision(st, topic); save_state(st, "explain+revise")
        return call_llm(f"Teach this concept for interviews - concise but complete, with the key gotcha "
                        f"and a likely follow-up question: {topic}", st, max_tokens=1500)
    m = re.match(r"pitch\s+(.+)", t, re.I)
    if m:
        return call_llm(f"Regenerate the SELL KIT for project '{m.group(1).strip()}': one-line hook, "
                        f"3 resume bullets, a LinkedIn build-in-public post, a 30-sec verbal pitch, "
                        f"3 likely interview follow-ups.", st, max_tokens=1500)
    m = re.match(r"expand\s+(.+)", t, re.I)
    if m:
        return ("Proposed additions for *" + m.group(1).strip() + "*:\n\n" +
                call_llm(f"Propose 5-8 additional concrete tasks (named problems/subtopics) to deepen the "
                         f"'{m.group(1).strip()}' track. Additive. Bullet list only.", st))
    if low == "quiz me":
        return call_llm("Quiz me: ask ONE focused interview question on something I'm learning "
                        "(prefer my revision queue). Wait for my answer.", st, max_tokens=400)
    if low == "review":
        p = st["problems_solved"]; tot = sum(p.values()); eh = st["energy_history"][-7:]
        summary = f"problems sum{tot}, energy: {[h['intensity'] for h in eh]}, open revisions: {len(due_revisions())}"
        return call_llm(f"Weekly review. My week: {summary}. Tight summary + 3 concrete targets for next "
                        f"week + one habit to fix.", st, max_tokens=900)
    if low == "reset":
        backup = HERE / f"state_backup_{datetime.now():%Y%m%d_%H%M}.json"
        backup.write_text(json.dumps(st, indent=2))
        fresh = dict(DEFAULT_STATE); fresh["settings"] = st["settings"]
        save_state(fresh, "reset (fresh start)")
        return f"Reset done - fresh start. Backup saved as {backup.name}. Say `energy N` then `plan`."
    return call_llm(t, st)

def post(channel, text):
    requests.post("https://slack.com/api/chat.postMessage",
                  headers={"Authorization": f"Bearer {SLACK_BOT_TOKEN}"},
                  json={"channel": channel, "text": text}, timeout=30)

def run_morning():
    st = load_state()
    if not st.get("energy"):
        post(SLACK_CHANNEL, "Morning! How's your energy today? Reply `energy 8` or `energy drained`, then `plan`.")
        return
    plan = cmd_plan(st)
    post(SLACK_CHANNEL, f"*Today's plan* ({st['intensity']})\n{plan}")

def run_listener():
    from slack_sdk import WebClient
    from slack_sdk.socket_mode import SocketModeClient
    from slack_sdk.socket_mode.request import SocketModeRequest
    from slack_sdk.socket_mode.response import SocketModeResponse
    web = WebClient(token=SLACK_BOT_TOKEN)
    sm = SocketModeClient(app_token=SLACK_APP_TOKEN, web_client=web)

    def on_req(client, req):
        client.send_socket_mode_response(SocketModeResponse(envelope_id=req.envelope_id))
        if req.type != "events_api": return
        ev = req.payload.get("event", {})
        if ev.get("type") != "message" or ev.get("bot_id") or ev.get("subtype"): return
        text, channel = (ev.get("text") or "").strip(), ev.get("channel")
        if not text or not channel: return
        try:
            reply = handle(text, load_state())
        except Exception as e:
            reply = f"(agent error: {e})"
        web.chat_postMessage(channel=channel, text=reply)

    sm.socket_mode_request_listeners.append(on_req)
    sm.connect()
    print("Listener up - talk to me in Slack. Ctrl+C to stop.")
    while True: time.sleep(60)

if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "listen"
    {"morning": run_morning, "listen": run_listener}.get(mode, lambda: print("Usage: agent.py [listen|morning]"))()
