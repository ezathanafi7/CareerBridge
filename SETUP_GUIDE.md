# CareerBridge setup guide (Windows)

Commands are for **PowerShell** in VS Code (Terminal > New Terminal), run in the `job-portal` folder (the one with
`manage.py`). If `python` opens the Microsoft Store or isn't found, use `py` instead.

## 1. Install

You need **Python 3.11 or newer** (Google sign-in needs it). Check with:

```
python --version
```

Install the packages (again after every update of `requirements.txt`):

```
python -m pip install -r requirements.txt
```

This installs Django 5.2, django-allauth 65.23.2 (Google sign-in), django-axes, pypdf, ReportLab,
Pillow, Gunicorn and WhiteNoise.

## 2. Settings (.env)

If you don't have a `.env` file yet:

```
copy .env.example .env
```

Open `.env` and set at least `DJANGO_SECRET_KEY`. Generate one with:

```
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"
```

Never upload `.env`, `db.sqlite3` or the `media` folder (`.gitignore` already leaves them out).

## 3. Database and demo data

```
python manage.py migrate
python manage.py seed_demo
python manage.py add_demo_fairs
```

`migrate` creates all the tables (including saved jobs, support messages and the Google sign-in tables from
django-allauth). `seed_demo` and `add_demo_fairs` only add sample data; skip them if your database
already has your own data. Demo accounts (password `Demo@12345`): admin@demo.test, aina@demo.test,
haziq@demo.test, techverse@demo.test, greenleaf@demo.test.

## 4. Run

```
python manage.py runserver
```

Open **http://localhost:8000** (use `localhost`, not `127.0.0.1`, when you test Google sign-in, so that it matches the
callback address you registered).

### Offline mode (no Gemini key or no internet)

In `.env` set `AI_PROVIDER=offline`. The AI pages then use simple keyword rules on your laptop, and every result says
it came from the offline provider.

### Forgot password on your laptop

Leave `EMAIL_BACKEND` empty. When someone asks for a reset link, the whole email (with the link) is printed in the
terminal where `runserver` is running. Copy the link into the browser. Nothing is actually sent.

## 5. Sign in with Google (optional)

Until both Google values are in `.env`, the button is shown greyed out with a short note.

1. Open the Google Cloud console's **Google Auth Platform > Clients** page (https://console.cloud.google.com/auth/clients).
   Create a project if asked, and complete **Branding** (app name *CareerBridge*, support email, developer email).
2. Under **Audience**, choose **External**. While the app is in *Testing*, add the Google accounts that may sign in
   under *Test users*.
3. Under **Data access**, keep only the basic scopes: `openid`, `.../auth/userinfo.email`, `.../auth/userinfo.profile`.
   CareerBridge needs nothing else.
4. **Clients > Create client**: type *Web application*, name *CareerBridge*. Under **Authorized redirect URIs** add:
   - `http://localhost:8000/auth/google/login/callback/`
   - `http://127.0.0.1:8000/auth/google/login/callback/`
   - your live address, e.g. `https://careerbridge-lj68.onrender.com/auth/google/login/callback/`
5. Copy the **Client ID** and **Client secret** into `.env`:
   ```
   GOOGLE_CLIENT_ID=...
   GOOGLE_CLIENT_SECRET=...
   ```
6. Restart `runserver`. Changes in the Google console can take a few minutes to apply.

**How sign-in behaves:** a first-time Google user gets a "One more step" page to choose Job Seeker or
Employer; nothing is saved until they confirm. If the email already belongs to a CareerBridge account, they are asked
to sign in with their password first and link Google under *Account security*. Admin accounts can only use
email and password. Deactivated accounts are blocked with every method.

## 6. Email on the live site (password reset)

The live site never prints emails into its logs; without these settings it sends no email at all.

**Render free plan** (it blocks SMTP ports 25, 465 and 587), using Brevo's HTTPS API:

1. Create a free Brevo account (https://www.brevo.com), verify a sender address under *Senders, domains & dedicated IPs*,
   and create an API key under *SMTP & API > API keys*.
2. In Render > your service > **Environment**, add:
   ```
   EMAIL_BACKEND=apps.core.mail.BrevoAPIBackend
   BREVO_API_KEY=<your key>
   DEFAULT_FROM_EMAIL=CareerBridge <the-sender-you-verified@example.com>
   SITE_URL=https://careerbridge-lj68.onrender.com
   ```
3. Test: use *Forgot password?* with your own account, then check Brevo's *Transactional > Logs*.

**Paid hosting with SMTP**: set `EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend` with `EMAIL_HOST`,
`EMAIL_PORT`, `EMAIL_HOST_USER` and `EMAIL_HOST_PASSWORD` instead.

Optional: `SUPPORT_EMAIL` receives a copy of every Contact and Support message (they are always saved for the Admin
under **Support** in any case).

## 7. Render deployment checklist

1. Add the environment variables above (only the ones you use).
2. Create a PostgreSQL database (for example on Neon or Render) and add its connection string to Render as
   `DATABASE_URL`, for example `postgresql://user:password@host/dbname?sslmode=require`. Without it the live site
   falls back to SQLite, and the data is lost each time Render redeploys. Never commit this value.
3. Make sure the build or start command runs `python manage.py migrate` and
   `python manage.py collectstatic --noinput`.
4. Add the live callback URL to Google (section 5).

## 8. Tests and checks

```
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

Expected: no issues, "No changes detected", and all tests OK. The Google sign-in rule tests run only when
django-allauth is installed.
