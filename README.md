# 2 Minute Drill

A simple, mobile-first web app for running a dental office's daily morning huddle — shared notes, a day calendar, training videos, and a control panel. Built to be dead simple to run: **pure Python standard library, no dependencies to install.**

> ⚠️ **Privacy:** this app stores staff accounts and can contain patient info (names, birthdays, photos). The data files (`db.json`, `uploads/`) are **git-ignored on purpose** — they never go to GitHub. **Use a PRIVATE repository.**

## Features
- **Daily Meeting** — a shared notepad per day. Notes can be department-tagged (Hygiene / Front / Back Office), flagged as action items (people check ✓ done, attach photo proof), pinned ASAP, 👍 read-receipted, replied to, and reordered. Search across every day.
- **Calendar** — post-based (only the times you add show). Open slots recur every day until someone marks them **Filled** (great for unfilled appointment gaps or patient-birthday reminders).
- **Training** — post Google-Drive / video links. Members must submit a **one-sentence takeaway** (optional question) per video — the card stays red until they do.
- **Control Panel** (admin) — per-member activity, who hasn't read posts, and every video's takeaways + questions + who's missing.

## Run it
Requires **Python 3.11+** (no packages needed).

```bash
python server.py
```

Then open **http://localhost:5050**. (On Windows you can also double-click `start.bat`.)

- The **first account created becomes the admin** (the office lead). Everyone else is a member.
- Change the port: `PORT=8080 python server.py`.

## Use it across the office
Others on the same network open `http://<this-computer-IP>:5050` (find the IP with `ipconfig` / `ifconfig`). Allow Python through the firewall the first time.

## Data & backup
Everything lives in two places next to `server.py`:
- `db.json` — all accounts, notes, calendar, training.
- `uploads/` — proof photos.

Back up by copying those two. Delete `db.json` to start fresh. **Neither is committed to git.**

## Hosting (optional)
For always-on access beyond one office PC, run it on a small always-on machine or VPS (`PORT=80 python server.py` behind a firewall, ideally with HTTPS via a reverse proxy). The built-in server is fine for a small team on a trusted network; it is **not** hardened for the public internet.

## Tech
- Backend: `server.py` — Python `http.server` only. Storage is a JSON file. Passwords are PBKDF2-hashed; sessions are bearer tokens.
- Frontend: `public/` — vanilla HTML/CSS/JS, mobile phone-frame UI.
