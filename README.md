# CareerBridge

Job Portal and Career Fair Management System featuring an AI Resume Analysis and Evaluation
(UniKL MIIT Final Year Project).

Built with Django 5.2, Bootstrap 5 and the Google Gemini API. It uses SQLite on a developer laptop and PostgreSQL on the live site (set DATABASE_URL). Python 3.11 or newer.

---

## 1. Run it on your laptop

Open a terminal in this folder (the one with `manage.py`).

```
pip install -r requirements.txt
copy .env.example .env          (on macOS/Linux: cp .env.example .env)
```

Open `.env` and fill in `DJANGO_SECRET_KEY` and `GEMINI_API_KEY`. To create a secret key, run:

```
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"
```

Then create the database, add demo data and start the server:

```
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Open http://127.0.0.1:8000. All demo accounts use the password `Demo@12345`:

| Email | Role |
|---|---|
| admin@demo.test | Admin |
| aina@demo.test | Job seeker (computing, good resume) |
| haziq@demo.test | Job seeker (business, weak resume: shows the verified resume feature) |
| techverse@demo.test | Employer |
| greenleaf@demo.test | Employer |

To create your own Admin account: `python manage.py createsuperuser`.

**No Gemini key?** Set `AI_PROVIDER=offline` in `.env`. The AI pages then use simple keyword
rules on your laptop, and each result says it came from the offline provider.

**Run the automated tests:** `python manage.py test` (they always use the offline provider and never send email).

**Forgot password on a laptop:** the reset email is printed in the terminal where `runserver` is running.
Copy the link from there.

**Google sign-in** is shown as a greyed-out button until `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` are in `.env`.
Step-by-step setup is in `SETUP_GUIDE.md`.

---

## 2. Project structure

The project has one settings package (`config`) and one Django app per SRS module, all inside `apps/`.
Every app has the same layout, so you always know where to look:

| File | What it holds |
|---|---|
| `models.py` | Database tables |
| `forms.py` | Form fields and validation |
| `services.py` | Business rules (the "how"), kept out of views so they can be reused and tested |
| `views.py` or `views/` | What each page does: read the request, call services, render a template |
| `urls.py` | Web addresses of the app's pages |
| `templates/<app>/` | HTML pages of the app |
| `admin.py` | Django admin screens (developers only, at `/django-admin/`) |
| `tests.py`, `test_*.py` | Automated tests (`python manage.py test` runs them all) |

```
job-portal/
├── manage.py
├── requirements.txt
├── .env.example            Copy to .env (secrets; never upload .env)
├── config/                 Project settings
│   ├── settings/
│   │   ├── base.py         Shared settings
│   │   ├── dev.py          Laptop (used by runserver)
│   │   ├── prod.py         Live server (HTTPS, secure cookies)
│   │   └── test.py         Automated tests (offline AI, temporary uploads)
│   └── urls.py             Mounts every app under its own prefix
├── apps/
│   ├── core/               Shared pieces used by every module
│   ├── accounts/           Module 1  Account and Access          /accounts/
│   ├── jobs/               Module 2  Job Recruitment             /jobs/
│   ├── applications/       Module 3  Application Tracking        /applications/
│   ├── career_fairs/       Module 4  Career Fair Management      /career-fairs/
│   ├── ai_tools/           Module 5  AI Resume and Career Tools  /ai/
│   └── administration/     Module 6  Administration              /administration/
├── templates/              Shared layout only: base.html, error pages, includes/ (navigation, footer, form parts)
│   ├── account/            ┐ file names required by django-allauth; each file is one line pointing to the
│   └── socialaccount/      ┘ real page in apps/accounts/templates/accounts/
└── static/                 CSS, JavaScript and the CareerBridge logo
```

### How a request flows (MVT)

Every page follows the same path: **URL → View → Model → Template**. Example, a job seeker saving a vacancy:

```
POST /jobs/12/save/
config/urls.py      "jobs/"           -> apps/jobs/urls.py
apps/jobs/urls.py   "<int:id>/save/"  -> views.toggle_saved              (URL)
apps/jobs/views.py  toggle_saved()    checks the role, saves or removes  (View)
apps/jobs/models.py SavedJob          the saved_job table                (Model)
apps/jobs/templates/jobs/_save_button.html  the button the user sees     (Template)
```

Template file names starting with `_` (for example `_job_card.html`) are small parts included in other pages.

### Where each feature lives

| Feature | App | Main files |
|---|---|---|
| F01 Register Account, F02 Log In, F05 Log Out | accounts | `views.py` (register, login_view, logout_view) |
| F03 Manage Job Seeker Profile | accounts | `views.py` (edit_profile), `services.py` (save_resume) |
| F04 Manage Company Profile | accounts | `views.py` (edit_company) |
| F06 Search and View Jobs | jobs | `views.py` (job_list, job_detail), `services.py` (search_jobs) |
| F07 Apply for Job | jobs | `views.py` (apply), `applications/services.py` (submit_application) |
| F08 Manage Job Postings | jobs | `views.py` (my_postings, create/edit/close/delete) |
| F09 Track Application Status | applications | `views.py` (my_applications, application_history) |
| F10 Review Applicants and Update Status | applications | `views.py` (job_applicants, applicant_detail, update_status), `services.py` (change_status) |
| F11 Register for Career Fair | career_fairs | `views/jobseeker.py` |
| F12 Join Career Fair and Provide Fair Details | career_fairs | `views/employer.py` |
| F13 Manage Career Fair Events and Agenda | career_fairs | `views/manage.py` (fairs and sessions) |
| F14 Manage Participating Employers and Registrations | career_fairs | `views/manage.py` (participants, decide, registrations) |
| F15 Analyse and Evaluate Resume | ai_tools | `views/analysis.py`, `services/resume_analysis.py` |
| F16 Generate Verified Resume | ai_tools | `views/verified_resume.py`, `services/verified_resume.py` |
| F17 View Recommended Jobs | ai_tools | `views/recommendations.py`, `services/recommendations.py` |
| F18 Prepare for Career Fair with AI | ai_tools | `views/fair_prep.py`, `services/fair_prep.py` |
| F19 Access Admin Dashboard | administration | `views.py` (dashboard), `services.py` (dashboard_stats) |
| F20 Manage Users | administration | `views.py` (user_list, user_detail, set_active, delete_user) |
| F21 Moderate Job Postings | administration | `views.py` (posting_list, posting_detail, restore) |
| F22 Configure AI Settings | administration | `views.py` (ai_settings), `services.py` (save_ai_settings) |
| F01/F02 extensions: Google sign-in | accounts | `social.py` (rules and "One more step" form), `config/urls.py` (`/auth/`), templates `accounts/social_*.html` |
| F02 extensions: forgot password, Account security | accounts | `views.py` (password_reset..., account_security, confirm_identity, unlink_provider), `security.py`, templates `accounts/password_reset_*.html`, `accounts/security.html` |
| Look of the sign-in, register and reset pages | accounts | `templates/accounts/auth/` (layout, side panel, Google button, role cards) |
| F23 Save Jobs | jobs | `models.py` (SavedJob), `views.py` (toggle_saved, saved_jobs), templates `jobs/saved_jobs.html`, `jobs/_save_button.html` |
| F24 Report a Concern | core | `views.py` (report_concern, report_sent), `forms.py` (ConcernForm), `models.py` (ConcernReport), templates `core/report_*.html` |
| F24 Report a Concern: Concerns page for the Admin | administration | `views.py` (concern_list, concern_detail), templates `administration/concern_*.html` |
| Home page (search, job type links, recent vacancies, upcoming fairs) | core | `views.py` (home), `templates/core/home.html` |
| Job seeker and employer dashboards (set-up panel, needs attention, charts) | core | `views.py` (jobseeker_dashboard, profile_checklist, employer_dashboard), `templates/core/dashboard_*.html` |
| Page band on list and form pages (all roles) | – | `templates/includes/page_header.html` |
| Dashboard welcome banner with time range (employer, Admin) | – | `templates/includes/range_header.html` |
| Footer (Report a Concern) and navigation menu | – | `templates/includes/footer.html`, `templates/includes/nav_links.html` |

### apps/core (shared)

| File | Purpose |
|---|---|
| `views.py` | Home page, the job seeker / employer dashboards (the Admin goes to `administration`) and Report a Concern |
| `decorators.py` | `jobseeker_required`, `employer_required`, `admin_required` (page access by role) |
| `forms.py` | `StyledFormMixin` (Bootstrap styling for every form) and skills field validation |
| `skills.py` | Reading and comparing comma-separated skills ("Python, Django") |
| `pdf.py` | Reading text from a PDF resume, and building the ATS-friendly PDF |
| `validators.py` | Resume (PDF, 5 MB) and logo (JPG/PNG, 2 MB) checks |
| `choices.py` | Field of study list shared by profiles, vacancies and fairs |
| `pagination.py`, `ratelimit.py` | Page numbers for long lists; rate limits (sign-up, password reset, Report a Concern) |
| `mail.py` | Sends the password reset email through Brevo's HTTPS API (Render's free plan blocks SMTP) |
| `context_processors.py` | Google button state for every page, and the number of new concerns for the Admin |
| `models.py` | `ConcernReport`: the concerns that users report |
| `templatetags/cb_tags.py` | `status_badge`, `score_colour` and `query_with` for templates |
| `management/commands/seed_demo.py` | `python manage.py seed_demo` |
| `testing.py` | Helpers that create test data for every app's `tests.py` |

### apps/ai_tools (AI)

| File | Purpose |
|---|---|
| `prompts.py` | The fixed prompts and the scoring rubric sent to Gemini |
| `schemas.py` | Checks every AI reply before it is saved (scores 0 to 100, known IDs only) |
| `services/providers.py` | Chooses Gemini or offline (`AI_PROVIDER`) and logs every call for the AI status |
| `services/gemini.py` | Gemini API client (standard library only; the key is sent in a header) |
| `services/offline.py` | Rule-based provider for demos and tests |

---

## 3. Scope notes

* Application statuses are the four in the SRS: Pending, Shortlisted, Accepted, Rejected.
  Accepted and Rejected ask the employer to confirm first.
* Employers do not need Admin approval to register (not in the SRS). Job seekers cannot withdraw an application.
* Bootstrap 5.3 and Bootstrap Icons are used for the interface, and Chart.js for the dashboard charts.
* The AI score is advisory and never changes an application status.
* Resumes are never served as public files: `/accounts/resumes/<id>/` checks who is asking.

## 4. Before going live

* Use `config.settings.prod` (set in `config/wsgi.py`) with a new `DJANGO_SECRET_KEY`.
* Set `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS`, then run `python manage.py collectstatic`.
* Let the web server serve only `/static/` and `/media/logos/`. Do not serve `/media/resumes/`.
* Set `EMAIL_BACKEND`, `DEFAULT_FROM_EMAIL` and `SITE_URL` so password reset emails are delivered (see `.env.example`).
  Without them the live site sends no email at all (it never prints reset links into the logs).
* For Google sign-in, add the live callback URL in the Google console (see `SETUP_GUIDE.md`).
