# Success Scholar — Integrated Website + Python + SQLite

This is the integrated version of your four uploaded pages. It connects the main website and student dashboard to the Python FastAPI backend and a local SQLite database.

## Folder layout

```text
success_scholar_integrated_site/
  index.html                 Main site + Log In / Create Account
  dashboard.html             Overview, My Courses, MindScore, Refer & Earn
  careers.html               Careers and job applications
  partnerships.html          Partnership enquiry form
  ss-api-client.js           Shared browser API client
  backend/
    app.py                   FastAPI backend
    schema.sql               SQLite tables and indexes
    seed_data.py             Three course catalogues / weekly topics
    requirements.txt         Python dependencies
    .env.example             Environment template
    data/                    Created automatically for the database
      success_scholar.db
```

## What is connected

- Sign Up -> `POST /api/auth/register`
- Log In -> `POST /api/auth/login`
- Signed-in student name and course summaries -> `GET /api/me/dashboard`
- Three enrolled courses and the selected course -> SQLite/API
- My Courses weekly status and release dates -> `GET /api/courses/{course_id}/weeks`
- Weekly lesson and quiz questions -> `GET /api/courses/{course_id}/weeks/{week_number}`
- Quiz marking and progress -> `POST /api/courses/{course_id}/weeks/{week_number}/submit`
- Reward balance and milestone claims -> reward API endpoints
- Notify Me preference -> `GET/PUT /api/me/notifications`
- Referral code and registration count -> `GET /api/me/referral`
- Careers application form -> `POST /api/careers/apply`
- Partnerships enquiry form -> `POST /api/public/partnership-enquiries`
- Logout clears the browser's current sign-in session.

The course score and correct answers are checked by Python, not trusted from the browser.

## 1. Install Python

Use Python 3.10 or newer:
https://www.python.org/downloads/

SQLite is built into Python. You do not need MySQL Server, MySQL Workbench, a database user, or a separate SQLite server.

## 2. Set up the backend

Open a VS Code terminal and enter the backend folder:

```powershell
cd backend
```

Create a virtual environment:

```powershell
py -m venv .venv
```

If PowerShell blocks script activation, use this process-scoped setting (it affects only this terminal session):

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force
.\.venv\Scripts\Activate.ps1
```

Or avoid activation entirely and use the environment's Python directly:

```powershell
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

For macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## 3. Configure the backend

Copy `backend/.env.example` to `backend/.env`.

Generate a fresh JWT signing secret:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Put it in `.env`:

```env
SQLITE_DB_PATH=data/success_scholar.db
JWT_SECRET=paste_the_generated_secret_here
ACCESS_TOKEN_MINUTES=90
CORS_ORIGINS=http://127.0.0.1:5500,http://localhost:5500
```

Do not share `.env`, your password, or an access token.

### Keep your existing database

If you already created a `success_scholar.db` using the earlier SQLite backend, preserve it:
- Copy your existing `success_scholar.db` into `backend/data/`, keeping the same filename; or
- Set `SQLITE_DB_PATH` in `.env` to the absolute path of your existing database file.

The updated backend runs `CREATE TABLE IF NOT EXISTS` on startup. It adds the two new enquiry tables without deleting existing student accounts, course attempts, or rewards.

If you do not have an existing database file, the backend creates a new one automatically.

## 4. Start the backend

Keep the terminal inside `backend/` and run:

```powershell
python -m uvicorn app:app --reload --host 127.0.0.1 --port 8000
```

If you did not activate `.venv`, run:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app:app --reload --host 127.0.0.1 --port 8000
```

Keep this terminal running.

Check the service:
- Health: http://127.0.0.1:8000/api/health
- API testing: http://127.0.0.1:8000/docs

The health response should show `"status": "ok"` and `"database": "SQLite"`.

## 5. Start the website

Open a **second** VS Code terminal in the project root (`success_scholar_integrated_site`, not the `backend` folder).

Run:

```powershell
py -m http.server 5500
```

Keep this terminal running as well.

Open the main site:

http://127.0.0.1:5500/index.html

Do not open the HTML using `file://`. The pages need to be served over HTTP so the browser can call the Python API.

## 6. Test sign-up and login

1. Open `index.html`.
2. Click Get Started / Create Account.
3. Create a student account using a valid email and a password of at least 10 characters.
4. The new student is automatically enrolled in the three courses.
5. The site redirects to `dashboard.html`.
6. Log out via the profile menu to return to the main site.
7. Sign in again using the same email and password.

The access token is stored in `sessionStorage` for the current browser tab and is sent to the API as a Bearer token.

## 7. Test My Courses

After sign-in:
1. Open My Courses.
2. Select Communication, Digital Skills, or Personality Development.
3. The course selector and weekly assignment statuses load from SQLite.
4. Open an available week.
5. Read the lesson and continue to the five-question activity.
6. Submit all five answers.
7. Python grades the submitted option indexes and saves the attempt and progress in SQLite.
8. Review the result or retry if your score is below 80%.

The API uses the enrollment date to calculate weekly release dates. Week 2 is not automatically unlocked immediately after passing Week 1; it follows the configured release schedule.

## 8. Test rewards and notifications

- Rewards are retrieved from SQLite for each course.
- A milestone can be claimed only after that milestone week is passed with at least 80%.
- Each milestone (Weeks 12, 24, 36 and 48) grants 200 coins once per course.
- Notify Me stores the signed-in student's preference in SQLite. Real email/push delivery is not configured.

## 9. Test Careers and Partnerships forms

- Open `careers.html` and submit a job application. The form shows success only after the API saves the application.
- Open `partnerships.html` and submit an enquiry. The form shows its confirmation only after the API saves the enquiry.
- Both records are stored in the same SQLite database.

## 10. Current scope and items still requiring development

These parts are not fully database-backed yet:

1. **MindScore assessment:** the displayed MindScore score and sample assessment history are still the existing static/demo content. The current page does not contain a live MindScore questionnaire/submission flow or matching backend scoring endpoints.
2. **Actual notifications:** Notify Me stores the preference only. An email or push provider and delivery job need to be configured to send real notifications.
3. **Referral rewards:** referral code and successful-registration count are loaded from the API; the existing bonus-claim display is not yet connected to a qualifying referral/reward rule.
4. **Password reset and social sign-in:** not configured in the SQLite backend. The UI reports that password reset is unavailable; Google/Apple require provider credentials and OAuth setup.
5. **Admin content management:** the starter lesson and quiz content should be reviewed and authored before real student use. Staff editing is not yet provided.

## 11. Useful API endpoints

| Method | Route | Purpose |
|---|---|---|
| POST | `/api/auth/register` | Create account and three course enrollments |
| POST | `/api/auth/login` | Sign in |
| GET | `/api/me/dashboard` | Student identity and course summaries |
| PUT | `/api/me/active-course` | Save selected course |
| GET | `/api/courses/{course_id}/weeks` | Week statuses / progress |
| GET | `/api/courses/{course_id}/weeks/{week_number}` | Lesson and quiz questions |
| POST | `/api/courses/{course_id}/weeks/{week_number}/submit` | Server-side quiz grading |
| GET | `/api/courses/{course_id}/rewards` | Milestones / coin balance |
| POST | `/api/courses/{course_id}/rewards/{milestone_week}/claim` | Claim milestone reward |
| GET / PUT | `/api/me/notifications` | Read/save Notify Me |
| GET | `/api/me/attempts` | Course quiz attempts |
| GET | `/api/me/referral` | Referral code and registrations |
| POST | `/api/careers/apply` | Save Careers job application |
| POST | `/api/public/partnership-enquiries` | Save partnership enquiry |

## 12. Backup your database

Stop the backend, then copy:

```text
backend/data/success_scholar.db
```

Keep backups outside the public website folder. Do not delete the `data` directory when updating HTML or Python files.


### Logout and browser Back protection

The dashboard requires a valid signed-in session. On logout it clears the browser token and uses a history replacement to return to the public home page. A dashboard page restored from the browser back/forward cache is hidden and its token is revalidated with the API before it is shown. If the token is missing, expired, or cannot be verified, the user is sent to the public page and must sign in again. Logout is also broadcast to other open tabs for this site.

Test it by signing in, opening the dashboard, logging out, then using the browser Back button or Backspace. The dashboard should not remain accessible; the public site should be shown and a fresh login is required to access the profile again.


## Temporary hosting on Render

See [`RENDER_DEPLOYMENT.md`](RENDER_DEPLOYMENT.md) for the current step-by-step setup of the Static Site and FastAPI Web Service, including the hosted API URL and CORS configuration.
