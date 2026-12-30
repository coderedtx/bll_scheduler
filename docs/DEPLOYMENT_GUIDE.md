# BLL Scheduler — Deployment Guide

This guide explains how to put the Bellaire Little League scheduling app online so the **5–8 authorized BLL users** can sign in with an email and password and share one live season schedule.

The app is a Streamlit dashboard (`app.py`) on top of the Python `bll_scheduler` engine. It ships with:

- **Email + password sign-in** with an allowlist of users (`bll_scheduler/auth.py`). Passwords are stored only as salted PBKDF2-SHA256 hashes.
- **Shared persistent storage** (`bll_scheduler/storage.py`) in the folder named by `BLL_DATA_DIR`: user accounts (`users.json`) and saved shared seasons (`seasons/<name>/`, with versioned backups).
- **Deployment files**: `Dockerfile`, `.dockerignore`, and `render.yaml`.

---

## 1. Deploy the app (Render recommended)

### Render (using the included Blueprint)

1. Put this repository in a GitHub (or GitLab) repository that Render can read.
2. In Render, choose **New → Blueprint** and select the repository. Render reads `render.yaml` and proposes one Docker web service named `bll-scheduler` with a **1 GB persistent disk mounted at `/data`** and `BLL_DATA_DIR=/data`.
3. When prompted, enter the two secrets:
   - `BLL_ADMIN_EMAIL` — the email address of the first admin (for example Cody's).
   - `BLL_ADMIN_PASSWORD` — a strong temporary password (at least 8 characters).
4. Click **Apply** and wait for the build to finish. Render gives you a URL such as `https://bll-scheduler.onrender.com`.
5. Open `https://<your-service>.onrender.com/_stcore/health`. It should say `ok`.

Notes:
- The Blueprint uses the **Standard** instance because a full 38-team season solve runs for about 1–3 minutes and benefits from multiple CPU cores and memory. A smaller instance works for testing but solves more slowly.
- The persistent disk is what keeps accounts and saved seasons across redeploys. Do not remove it.
- If the logs show a permission error writing to `/data`, the mounted disk is not writable by the app's non-root user. The data folder must be writable for accounts and shared seasons to save.

### Railway or Fly.io (alternatives)

Both can build the same `Dockerfile`.

- **Railway:** New Project → Deploy from repo (it detects the `Dockerfile`). Add a **Volume** mounted at `/data`. Set variables `BLL_DATA_DIR=/data`, `BLL_ADMIN_EMAIL`, `BLL_ADMIN_PASSWORD`.
- **Fly.io:** `fly launch` (accept the detected Dockerfile, do not deploy yet), `fly volumes create bll_data --size 1`, mount it at `/data` in `fly.toml`, set `BLL_DATA_DIR=/data`, set secrets with `fly secrets set BLL_ADMIN_EMAIL=... BLL_ADMIN_PASSWORD=...`, then `fly deploy`. Keep one machine running (Streamlit sessions are tied to one server).

Use a single instance everywhere: the app keeps each user's session in that server's memory.

---

## 2. Set the initial admin and add the 5–8 BLL users

1. Open the app URL. If `BLL_ADMIN_EMAIL` and `BLL_ADMIN_PASSWORD` were set before the first launch, the admin account already exists — sign in with those credentials.
2. If no admin was configured, the app shows a **first-time setup** form, **Create Initial Admin Account**, so nobody gets locked out. Fill it in once.
3. Open the **Admin** tab (only admins see it) and use **Add a New User** for each authorized person: email, name, a temporary password, and a role:
   - **admin** — can schedule and also manage users.
   - **scheduler** — can use every scheduling tab and save/load shared seasons, but cannot manage users.
4. Tell each person their email and temporary password through a private channel. An admin can change anyone's password later with **Reset a Password**.
5. Other Admin controls: **Activate / Deactivate** (blocks sign-in without deleting the account) and **Remove a User**. The app refuses to delete, deactivate, or demote the last active admin.

After the first admin signs in, the `BLL_ADMIN_PASSWORD` environment variable is no longer read (it is only used when `users.json` does not exist yet). You may remove it.

### Shared seasons

In the sidebar, **Shared Seasons** lets any signed-in user **Save Shared Season** (the current Season Inputs and schedule), **Load** a saved season, or **Make Active**. Every new session opens the active shared season automatically, so all users see the same live schedule. Saving over an existing season keeps the previous version as a backup, which preserves rainout history.

---

## 3. Point `scheduler.bellairell.org` at the app

1. In your hosting provider, add the custom domain:
   - **Render:** service → **Settings → Custom Domains → Add** → `scheduler.bellairell.org`. Render shows the target hostname (for example `bll-scheduler.onrender.com`).
   - **Railway / Fly.io:** add the custom domain in the service's domain settings and copy the target they show.
2. Where `bellairell.org` DNS is managed (your domain registrar, Cloudflare, or web host), add a DNS record:

   | Type  | Name (host) | Value                              |
   |-------|-------------|------------------------------------|
   | CNAME | `scheduler` | the target hostname from step 1  |

3. Wait for DNS to propagate (often minutes, sometimes a few hours). The host then issues a free HTTPS certificate automatically.
4. Visit `https://scheduler.bellairell.org` and confirm the Bellaire sign-in screen appears.

---

## 4. Link or embed it from the `bellairell.org` WordPress site

**Link (recommended):** In WordPress, add a menu item or button on an admin/private page that links to `https://scheduler.bellairell.org`. Because the app has its own sign-in, the link can be public; only allowlisted users can get past the sign-in screen. For extra privacy, put the link on a password-protected WordPress page.

**Embed (optional):** Add a **Custom HTML** block to a WordPress page:

```html
<iframe src="https://scheduler.bellairell.org"
        title="Bellaire Little League Scheduler"
        style="width:100%; height:1200px; border:0;"
        loading="lazy"></iframe>
```

If the embedded frame stays blank, the browser is blocking it because of framing headers. Streamlit sends `X-Frame-Options` protection when its CORS/XSRF protection is on. In that case, use the link approach, which always works.

---

## 5. Connect the cloud solve engine (GitHub Actions)

A full Spring season solve needs more memory than the Render Starter instance (512 MB) has. With the cloud solve engine connected, clicking **Generate Schedule** sends the season inputs to a GitHub Actions runner (4 CPU, 16 GB RAM), waits for the solve, and loads the finished schedule back into the Dashboard. Schedulers do not need a GitHub account and never see GitHub. Private repositories include 2,000 free Actions minutes per month, and one solve uses roughly 3-5 minutes.

One-time setup (about a minute):

1. Sign in to GitHub as the owner of `coderedtx/bll_scheduler` and open **Settings -> Developer settings -> Personal access tokens -> Fine-grained tokens -> Generate new token**.
2. Name it `BLL Scheduler cloud engine`. Set **Expiration** (up to 1 year; GitHub emails a reminder before it expires).
3. Under **Repository access**, choose **Only select repositories** and pick `coderedtx/bll_scheduler`.
4. Under **Permissions -> Repository permissions**, set **Actions** to **Read and write** and **Contents** to **Read and write**. Leave everything else as is.
5. Click **Generate token** and copy the token (it starts with `github_pat_`). GitHub shows it only once.
6. In Render, open the `bll-scheduler` service -> **Environment** and add:
   - `BLL_GITHUB_TOKEN` = the token from step 5
   - `BLL_GITHUB_REPO` = `coderedtx/bll_scheduler`
7. Save. Render redeploys. On the Dashboard, open **Solve Details**: it should say **Active engine: Cloud Engine**.

Optional settings:

- `BLL_SOLVE_MODE` = `auto` (default: cloud when the token and repo are set, otherwise the web server), `remote`, or `local`.
- `BLL_GITHUB_WORKFLOW` (default `solve_schedule.yml`) and `BLL_GITHUB_REF` (default `main`).

In **Solve Details**, **Run locally on web server** forces a solve on the Render instance, and **Load Recent Cloud Solve** reloads a finished cloud solve if the browser was closed while it was running.

When the token expires, generate a new one with the same permissions and replace `BLL_GITHUB_TOKEN` in Render. Until then, check **Run locally on web server** only for small seasons, because a full Spring solve can exceed Starter memory.

The workflow lives in `.github/workflows/solve_schedule.yml`. Job inputs are stored briefly on the `solve-jobs` branch under `jobs/<job_id>/config.json` and removed after the run. Results are kept as workflow artifacts for 7 days.

---


## 6. Optional: Enable conversational AI in Ask the Scheduler (`GEMINI_API_KEY`)

**Ask the Scheduler** works out of the box with no API key. To enable full conversational AI for all users at **$0/month**, create a free Google AI Studio API key under a league Google Workspace account and add it to your Render environment variables:

1. Sign into [Google AI Studio](https://aistudio.google.com/) with a league account and click **Get API key → Create API key**.
2. In Render → **Environment**, add:
   - `GEMINI_API_KEY` = your Gemini API key (`AQ...` or `AIza...`; uses `gemini-3.5-flash-lite` by default; override with `BLL_GEMINI_MODEL` if desired).
3. *(Alternatives)* You can also set `XAI_API_KEY` (Grok) or `OPENAI_API_KEY` (OpenAI), or paste any of the three keys directly into the **AI Key** popover in the header of **Ask the Scheduler** for a single session.

## Local development

Run without sign-in on your own laptop:

```sh
BLL_AUTH_DISABLED=1 streamlit run app.py
```

Run locally with sign-in, storing data in `./data`:

```sh
BLL_ADMIN_EMAIL=you@example.com BLL_ADMIN_PASSWORD=change-me-now streamlit run app.py
```

Never set `BLL_AUTH_DISABLED=1` on the hosted production app.
