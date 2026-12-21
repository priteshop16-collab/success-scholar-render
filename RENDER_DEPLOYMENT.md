# Temporary Render deployment — Success Scholar

This project deploys as two Render services:
- `success-scholar-web`: static HTML/CSS/JS frontend.
- `success-scholar-api`: FastAPI backend.

Render's official FastAPI guidance uses a Python web service bound to `0.0.0.0:$PORT`.
The static site is deployed as a Static Site service.

## Before deploying

1. Create a GitHub account if you do not already have one.
2. Create a new **Private** GitHub repository, e.g. `success-scholar-render`.
3. Upload the CONTENTS of this `success_scholar_integrated_site` folder to the repository root:
   - `index.html`
   - `dashboard.html`
   - `careers.html`
   - `partnerships.html`
   - `ss-api-client.js`
   - `render-config.js`
   - `backend/`
4. Do not upload `backend/.env`, `backend/.venv`, or `backend/data/*.db`.
   Keep local database backups safely on your own computer.

## Deploy the backend API first

1. Sign in at https://dashboard.render.com/
2. Choose **New → Web Service**.
3. Connect the GitHub repository.
4. Enter these settings:

| Setting | Value |
|---|---|
| Name | `success-scholar-api` |
| Runtime | `Python 3` |
| Root Directory | `backend` |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `uvicorn app:app --host 0.0.0.0 --port $PORT` |
| Instance Type | `Free` for temporary demo |

5. In **Environment**, add:

| Key | Value |
|---|---|
| `JWT_SECRET` | Generate a new unique secret; do not reuse the local development value |
| `ACCESS_TOKEN_MINUTES` | `90` |
| `SQLITE_DB_PATH` | `data/success_scholar.db` |
| `CORS_ORIGINS` | `https://YOUR-FRONTEND-NAME.onrender.com` |

For `JWT_SECRET`, use a long random secret generated locally, e.g.
`python -c "import secrets; print(secrets.token_urlsafe(48))"`.

The frontend URL is not known until the Static Site has been created. You can temporarily enter `https://YOUR-FRONTEND-NAME.onrender.com`, create the backend, then return to Environment and replace it with the exact frontend URL Render assigns. Save changes and redeploy.

6. Click **Create Web Service** and wait for deployment to finish.
7. Copy the API URL, e.g. `https://success-scholar-api.onrender.com`.
8. Test `https://YOUR-API-URL.onrender.com/api/health`. It should return the SQLite health JSON.

## Deploy the frontend

1. In Render, choose **New → Static Site**.
2. Connect the same GitHub repository and branch.
3. Use these settings:

| Setting | Value |
|---|---|
| Name | `success-scholar-web` |
| Branch | `main` (or your chosen branch) |
| Root Directory | leave blank |
| Build Command | leave blank |
| Publish Directory | `.` |

4. Click **Create Static Site** and wait for the deploy.
5. Copy the site URL, e.g. `https://success-scholar-web.onrender.com`.

## Point the frontend to the hosted API

1. In your GitHub repository, open `render-config.js`.
2. Replace:
   `https://REPLACE-WITH-YOUR-API-SERVICE.onrender.com`
   with the actual API URL copied from the backend service.
3. Commit the change to `main`.
4. Render automatically redeploys the Static Site.

The config keeps local development working at `http://127.0.0.1:8000` and uses the Render API URL when the site is hosted elsewhere.

## Set CORS to the exact static-site URL

1. Open the `success-scholar-api` Web Service in Render.
2. Open **Environment**.
3. Set `CORS_ORIGINS` to the exact frontend origin, with no trailing slash, for example:
   `https://success-scholar-web.onrender.com`
4. If you still need local development too, use a comma-separated value:
   `https://success-scholar-web.onrender.com,http://127.0.0.1:5500,http://localhost:5500`
5. Save changes and let the API redeploy.

## Test the hosted website

1. Open the static-site URL over HTTPS.
2. Create a new test account using a unique email and a strong password.
3. Confirm it redirects to the dashboard.
4. Log out and log in again.
5. Test My Courses and one available quiz.
6. Check the browser DevTools Console if any API request fails.

## SQLite and Free-plan warning — read this

Render Free web services:
- spin down after 15 minutes without inbound traffic;
- take about a minute to start again after a request;
- use an ephemeral filesystem, so a local SQLite `.db` file is lost on a restart, sleep/spin-down, or redeploy;
- do not support persistent disks.

That means this free Render deployment is fine for a **temporary visual/API demo**, but it is not safe for retaining real student data or test accounts. A new user may need to register again after the API service restarts.

To keep SQLite data on Render, use a paid web service with a persistent disk mounted at `/opt/render/project/src/backend/data`, and set:
`SQLITE_DB_PATH=/opt/render/project/src/backend/data/success_scholar.db`.

For durable hosted relational data, use a managed database instead (Render Postgres). A Free Render Postgres instance currently expires after 30 days, so it is also only a temporary data option.

Do not upload your local `.env`, JWT secret, password, or SQLite database to a public repository.
