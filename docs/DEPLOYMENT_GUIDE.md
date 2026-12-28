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
