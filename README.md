# Odvut-Activity-System

A single, maintainable repository that unifies three original projects into **one
Render Web Service**:

| Component | Original repository | Role |
|-----------|--------------------|------|
| **Activity Website** | `Odvut-Activity-Web` | Flask + Gunicorn leaderboard, Activity Cards, Telegram Mini App |
| **Activity Telegram Bot** | `Odvut-Activity-Bot` | Tracks group activity, scoring, admin stats & data management |
| **Guard Telegram Bot** | `OdvutGuardBot` | Deletes links posted by non-admins in groups |

All three run together in one process / one deployment:

- The **Flask website** is served by **Gunicorn** on `0.0.0.0:$PORT`.
- The **Activity Bot** and **Guard Bot** run headless (no port) as managed
  worker threads that long-poll Telegram.

---

## 1. Repository structure

```
Odvut-Activity-System/
├── activity_web/            # Flask website (served by Gunicorn)
│   ├── __init__.py
│   ├── app.py               # routes, scoring, Mini App initData verification
│   ├── templates/index.html
│   └── static/              # app.js, style.css, avatar-fallback.svg
├── activity_bot/           # Activity Telegram bot
│   ├── __init__.py
│   └── bot.py
├── guard_bot/              # Guard Telegram bot (link deletion)
│   ├── __init__.py
│   └── bot.py
├── shared/
│   ├── __init__.py
│   └── runner.py           # safe, single-instance bot worker threads
├── tests/                  # pytest suite (mocks for Telegram & DB)
├── run.py                  # ONE-SERVICE orchestrator (entry point)
├── requirements.txt        # runtime deps (Render build)
├── requirements-dev.txt    # test deps (local only)
├── runtime.txt             # python-3.12
├── render.yaml             # single Render Web Service
├── .gitignore
├── .env.example
└── README.md
```

---

## 2. Features preserved (verified in source)

### Activity Website (`activity_web`)
- Current-month and historical (`YYYY-MM`) public leaderboard (eligible members
  only — minimum 5 active days).
- Same 0–100 Activity Score formula as the bot.
- Server-side Telegram **profile-photo proxy** (`/avatar/<telegram_user_id>`) —
  the browser never sees `ACTIVITY_BOT_TOKEN`.
- Telegram **Mini App** support with server-side `initData` verification
  (`/api/me`, header `X-Telegram-Init-Data`).
- **Activity Card** with PNG download, Telegram Story share, and group-media
  share (`/api/card-media`, `/api/prepare-share`, `/media/...`).
- Admin "funny-comment" Activity Card mode.
- `/health` endpoint (now also pings the database — see §7).

### Activity Bot (`activity_bot`) — commands
- `/myrank` — a member's own rank & score (admins get the rotating joke reply).
- `/top` — admin-only Top 10.
- `/stats` — admin-only full member summary (eligible + not eligible).
- `/stat @username` — admin-only individual member stats.
- `/export` — admin-only CSV export of the month.
- `/backup [YYYY-MM]` — admin-only copy into `activity_logs_backup`.
- `/resetstats YYYY-MM` — admin-only, **requires a confirmed backup first**
  (inline confirmation button).
- `/id` — admin-only chat ID helper.
- `/leaderboard` — *added convenience command* (see §7) that sends the Mini App
  URL so members can open their Activity Card.
- Admin permission: configured `ADMIN_ID` anywhere, or any Telegram group
  admin **inside the configured `GROUP_ID`**.

### Guard Bot (`guard_bot`)
- Deletes messages containing links (URL/text-link entities **or** plain-text
  link patterns) posted by **non-admin** members.
- Ignores admins and creators. No database required.

---

## 3. Environment variables

Copy `.env.example` to `.env` locally, or set these as **Render environment
variables**. Never commit real secrets.

| Variable | Used by | Purpose |
|----------|---------|---------|
| `ACTIVITY_BOT_TOKEN` | Website **and** Activity Bot | The Activity Bot's Telegram token. The website uses it for profile photos and Mini App verification, so the website and the Activity Bot **share this token**. |
| `GUARD_BOT_TOKEN` | Guard Bot | The Guard Bot's Telegram token. **Must be a different bot** from the Activity Bot. |
| `DATABASE_URL` | Website + Activity Bot | Supabase PostgreSQL connection string (`postgresql://...`). The Guard Bot does **not** use a database. |
| `GROUP_ID` | Website + Activity Bot | Numeric chat ID of the INFO group to track. |
| `ADMIN_ID` | Website + Activity Bot | Numeric Telegram ID of the primary admin. |
| `SECRET_KEY` | Website | Flask secret key (generate a long random value). |
| `PUBLIC_URL` | Website | Public HTTPS URL of this service (used for shareable card media). Set to your Render URL. |
| `WEBAPP_URL` | Activity Bot | URL exposed via `/leaderboard` and as the Mini App target. Usually the same as `PUBLIC_URL`. |
| `MEDIA_DIR` | Website | Temp directory for card PNGs (default `/tmp/odvut_activity_media`). |
| `PORT` | All | Injected by Render (`10000` locally). The website binds this; bots do **not** bind a port. |

> **Supabase:** the projects use Supabase purely as a PostgreSQL provider via
> `DATABASE_URL`. No separate Supabase API key/URL is used by the source code, so
> only `DATABASE_URL` is required. The database provider was **not** changed.

---

## 4. Database schema

Both the website and the Activity Bot use the **same** table
`public.activity_logs`. The Activity Bot's `init_database()` performs a **safe,
idempotent migration** (adds `activity_time_seconds` / `last_message_at` columns
if missing, creates `activity_logs_backup`), but it expects the base table to
already exist. Create it once in Supabase with:

```sql
CREATE TABLE IF NOT EXISTS public.activity_logs (
    chat_id            BIGINT   NOT NULL,
    user_id            BIGINT   NOT NULL,
    username           TEXT     DEFAULT '',
    first_name         TEXT     DEFAULT '',
    month              TEXT     NOT NULL,
    message_count      INTEGER  NOT NULL DEFAULT 0,
    active_days        INTEGER  NOT NULL DEFAULT 0,
    last_active_date   DATE,
    activity_time_seconds BIGINT NOT NULL DEFAULT 0,
    last_message_at    TIMESTAMPTZ,
    PRIMARY KEY (chat_id, user_id, month)
);

CREATE INDEX IF NOT EXISTS activity_logs_month_idx
    ON public.activity_logs (chat_id, month);

-- Backup table (created automatically by init_database too):
CREATE TABLE IF NOT EXISTS public.activity_logs_backup (
    backup_id BIGSERIAL PRIMARY KEY,
    backup_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    chat_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    username TEXT DEFAULT '',
    first_name TEXT DEFAULT '',
    month TEXT NOT NULL,
    message_count INTEGER NOT NULL DEFAULT 0,
    active_days INTEGER NOT NULL DEFAULT 0,
    last_active_date DATE,
    activity_time_seconds BIGINT NOT NULL DEFAULT 0,
    last_message_at TIMESTAMPTZ
);
```

> **Migration policy:** startup only ever runs `ADD COLUMN IF NOT EXISTS` and
> `CREATE TABLE IF NOT EXISTS`. It never resets, truncates, or deletes
> production data automatically. The only destructive operation (`/resetstats`)
> requires an explicit admin confirmation and takes a verified backup first.

---

## 5. Local testing

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements-dev.txt

# Run the test suite (Telegram & DB are mocked):
pytest -q

# Run locally (needs real tokens + DATABASE_URL for live behavior):
cp .env.example .env   # then fill in real values
python run.py          # website on http://localhost:10000, bots polling
```

You can also run a component standalone:
- `python -m activity_bot.bot` — Activity Bot only (needs `ACTIVITY_BOT_TOKEN`, `DATABASE_URL`, `GROUP_ID`).
- `python -m guard_bot.bot` — Guard Bot only (needs `GUARD_BOT_TOKEN`).
- `python -m activity_web.app` — Flask dev server only (needs `DATABASE_URL`, `ACTIVITY_BOT_TOKEN`, `GROUP_ID`).

> The dev server (`activity_web.app`) is for local use only. **Production uses
> Gunicorn via `run.py`.**

---

## 6. Render deployment

1. Push this repository to GitHub (see §9).
2. In Render, create **ONE** Web Service from the repository.
3. Render auto-detects `render.yaml`; otherwise set:
   - **Build command:** `pip install -r requirements.txt`
   - **Start command:** `python run.py`
   - **Health check path:** `/health`
   - **Runtime:** Python 3.12 (from `runtime.txt`)
4. Add the environment variables from §3 (Secret / non-secret as appropriate).
5. Deploy. Gunicorn binds `0.0.0.0:$PORT`; both bots poll Telegram in threads.
6. Verify `/health` returns `200` (with a working `DATABASE_URL`).
7. Open the site, then test Telegram: `/top`, `/myrank`, and post a link in a
   group where the Guard Bot is present.

> **Mini App exposure:** in BotFather, set the bot's **Menu Button** URL to your
> Render `PUBLIC_URL` so members can open the Activity Card Mini App. The added
> `/leaderboard` command also links there.

---

## 7. Bugs fixed & compatibility changes

| # | Change | Reason |
|---|--------|--------|
| 1 | **Port conflict resolved.** Both original bots ran their own Flask server on `$PORT`. In one service that collides with Gunicorn. The bots no longer bind any port — they run headless; only the website serves HTTP. | Required for single-service deployment. |
| 2 | **Distinct bot tokens.** Original code used `BOT_TOKEN` for both bots. Renamed to `ACTIVITY_BOT_TOKEN` (Activity Bot + website) and `GUARD_BOT_TOKEN` (Guard Bot). `run.py` refuses to start if they are identical. | The two bots are different Telegram bots. |
| 3 | **One-service orchestration (`run.py` + `shared/runner.py`).** Web via Gunicorn subprocess; each bot in its own thread + asyncio loop. Graceful SIGTERM/SIGINT shutdown stops bots then Gunicorn. | Satisfies "run all three in one service" without blocking. |
| 4 | **Duplicate-polling prevention.** `run_bot_in_thread` registers each `Application` once and raises if started twice. | Prevents two pollers fighting over the same updates. |
| 5 | **Failure visibility.** `run.py` records missing/invalid components and exits non-zero when a required component fails, and `/health` now pings the database (returns `503` if configured-but-unreachable). | No silent "healthy" status when a component is broken. |
| 6 | **`/avatar-fallback.svg` route added.** The frontend referenced `/avatar-fallback.svg`, but Flask only serves static files under `/static`. Added an explicit route preserving that exact path. | Fixes a broken fallback image reference. |
| 7 | **`SECRET_KEY` support.** Website now reads `SECRET_KEY` (good practice; required by some Flask features). | Matches the requested environment-variable inventory. |
| 8 | **`/leaderboard` convenience command added** to the Activity Bot (sends `WEBAPP_URL`/`PUBLIC_URL`). | Realizes the Mini App exposure described in the original website README (the bot source had no such command). |
| 9 | **Removed Flask dependency from the bots** (they no longer run a web server), keeping a single `requirements.txt`. | Avoids redundant/conflicting web servers. |

**Not changed:** scoring formula & weights, all existing commands, admin
permission rules, link-deletion behavior, Mini App verification, database
provider, and table schemas. The Guard Bot still uses no database.

---

## 8. Testing & security

**Automated tests (`tests/`, 43 passing):** module imports, web routes,
score-formula consistency between website and bot, Mini App `initData`
verification, admin permission checks, message-tracking logic, Guard Bot link
detection/deletion, runner duplicate-prevention & shutdown, and Render/config
syntax. Telegram and the database are **mocked** — no live API or production DB
is touched by the tests.

**Test results:** 43 passed / 0 failed (run with `pytest -q` in the venv).
Live Telegram polling and production database access were **not** verified
automatically; those require real credentials and are validated at deploy time.

**Security review:**
- No hardcoded secrets; all credentials come from environment variables.
- Browser never receives `ACTIVITY_BOT_TOKEN` (avatar proxy is server-side).
- Mini App identity is verified server-side via Telegram `initData` HMAC;
  no browser-supplied user ID is trusted for `/api/me`.
- Admin commands remain restricted to `ADMIN_ID` and in-group Telegram admins.
- `/resetstats` requires explicit confirmation and a verified backup.
- Card media URLs are validated to belong to this service before sharing.

---

## 9. Licensing

No `LICENSE` file was present in any of the three source repositories. This
unified project therefore ships **without an added license** and does not claim
any rights over the original code. If you are the rights holder, add the
appropriate `LICENSE` before public distribution.

---

## 10. Next steps (deployment)

1. Download and extract `Odvut-Activity-System.zip`.
2. Create or open the target GitHub repository.
3. Push the project (`git init` / `git add` / `git commit` / `git push`).
4. In Render, create **ONE Web Service** from that repository.
5. Set build command `pip install -r requirements.txt` and start command
   `python run.py` (auto-configured by `render.yaml`).
6. Add the environment variables from §3 securely (Secret type for tokens/keys).
7. Deploy and watch the build/start logs.
8. Check `/health` (expect `200`) and the Render logs; confirm both bot worker
   threads started.
9. In Telegram: `/top`, `/myrank`, post a link where the Guard Bot is present,
   and open the Mini App via the Menu Button.
10. Troubleshooting: a `503` from `/health` means `DATABASE_URL` is wrong or the
    DB is down; a `ACTIVITY_BOT_TOKEN`/`GUARD_BOT_TOKEN` error in logs means the
    token is invalid; "duplicate token" error means both tokens are the same.
    Fix the variable and redeploy.
```
