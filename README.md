# MindLift

MindLift is a Django-based mental wellness consultation platform. It brings together mental wellness assessments, doctor discovery, appointment booking, consultation workflows, and self-guided wellness resources in one web application.

> **Important:** MindLift is an academic/demo software project. Its assessments and chatbot are not a medical diagnosis, and the platform does not replace qualified professional care or emergency services. Do not use the demo with real patient data.

## Features

- **Role-based accounts:** Separate workflows and dashboards for patients, doctors, and administrators.
- **Mental wellness assessments:** Weighted assessment questions, saved responses, result pages, and assessment insights.
- **Clinical assessments:** A separate clinical assessment flow for patient information and follow-up.
- **Doctor directory and profiles:** Browse doctors and view specialization, focus areas, profile details, and consultation information.
- **Appointment management:** Doctor availability schedules, available booking slots, appointment tracking, and booking workflows.
- **Consultation workflow:** Consultation rooms, session status management, consultation notes, and prescriptions.
- **Wellness tasks:** Reusable task templates, doctor-assigned daily tasks, completion tracking, and reminders.
- **Support chatbot:** Safety checks and rule-based responses are combined with retrieval from platform content and curated Markdown knowledge. An external AI provider can be configured optionally.
- **Blogs and resources:** Blog publishing and management, with optional AI-assisted summaries.
- **Administration:** Management screens for users, doctors, appointments, assessments, payments, and other platform records.
- **Notifications and documents:** In-app notifications and PDF document/receipt generation where configured.

## Technology stack

- **Backend:** Python, Django 5.2
- **Frontend:** Django templates, HTML, CSS, and JavaScript
- **Database:** SQLite by default through Django ORM
- **Authentication:** Django authentication and django-allauth (including optional Google sign-in)
- **Other packages:** Pillow, WhiteNoise, and ReportLab

Exact package versions are listed in [`requirements.txt`](requirements.txt).

## Project structure

```text
MindLift/
├── manage.py
├── requirements.txt
├── .env.example
├── wellness_platform/       # Django project settings and URL configuration
├── home/                    # Main application, models, views, templates, and static assets
│   ├── management/commands/ # Project-specific Django management commands
│   ├── migrations/          # Database migrations
│   ├── static/              # App CSS and JavaScript
│   └── templates/            # Patient, doctor, admin, and public pages
├── static/                  # Project-level static assets
├── templates/               # Project-level templates
├── chatbot_knowledge/       # Curated platform, wellness, and safety Markdown content
├── scripts/                 # Supporting project scripts
├── AI_CHATBOT_ARCHITECTURE.md
└── DEPLOYMENT_GUIDE.md
```

Local databases, uploaded media, virtual environments, generated static files, and secrets are intentionally not included in the GitHub-ready package.

## Getting started (Windows)

### 1. Prerequisites

- Python 3.13 recommended
- Git

### 2. Clone the repository

After creating your GitHub repository, clone it and open the project directory:

```powershell
git clone https://github.com/<your-username>/<your-repository>.git
cd <your-repository>
```

### 3. Create and activate a virtual environment

```powershell
py -3.13 -m venv .venv
.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, you can use Command Prompt instead:

```bat
.venv\Scripts\activate.bat
```

### 4. Install dependencies

```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 5. Create your local environment file

Copy the example file:

```powershell
Copy-Item .env.example .env
```

Open `.env` and keep the local-development settings as shown below:

```env
DEBUG=True
SECRET_KEY=replace-this-with-a-long-random-development-key
ALLOWED_HOSTS=127.0.0.1,localhost,testserver
CSRF_TRUSTED_ORIGINS=http://127.0.0.1:8000,http://localhost:8000
SITE_DOMAIN=
SECURE_SSL_REDIRECT=False
SESSION_COOKIE_SECURE=False
CSRF_COOKIE_SECURE=False
PAYMENT_TEST_MODE=True
```

The remaining integrations are optional for basic local startup. Add your own Google OAuth credentials, email/SMTP credentials, or AI-provider credentials only when you intend to test those integrations. Never commit `.env` or paste real credentials into source files.

### 6. Apply database migrations

```powershell
python manage.py migrate
```

### 7. (Optional) Build the chatbot knowledge index

```powershell
python manage.py sync_chatbot_knowledge
```

Run this command again after changing the Markdown knowledge files or relevant platform content.

### 8. Create an administrator account

```powershell
python manage.py createsuperuser
```

### 9. Start the development server

```powershell
python manage.py runserver
```

Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/) in your browser. The Django admin is available at [http://127.0.0.1:8000/admin/](http://127.0.0.1:8000/admin/).

## Useful commands

```powershell
# Check Django configuration
python manage.py check

# Run the test suite
python manage.py test

# Rebuild chatbot knowledge records
python manage.py sync_chatbot_knowledge

# Check the configured chatbot provider
python manage.py check_chatbot_ai
```

Some optional management commands can populate sample assessment, doctor, blog, or task data. Review each command before running it; seed commands may create demo records in your local database.

## Configuration notes

- **Database:** SQLite is used when `DATABASE_URL` is not set. A PostgreSQL URL is supported by the settings code, but you must install and configure an appropriate PostgreSQL driver before using PostgreSQL.
- **Google sign-in:** Requires OAuth credentials configured in `.env` and the corresponding Google OAuth application settings.
- **Email:** SMTP-based features require valid email settings. Do not use a personal account password; use an app password or a dedicated development account where appropriate.
- **Chatbot:** Local safety/rule-based and retrieval features do not require an external model API key. Optional model-generated responses require a supported provider and its credentials/configuration. See [`AI_CHATBOT_ARCHITECTURE.md`](AI_CHATBOT_ARCHITECTURE.md).
- **Payments:** The example configuration keeps `PAYMENT_TEST_MODE=True`. Payment flows are for testing/demo use and must not be treated as a verified live payment gateway.
- **Deployment:** Review [`DEPLOYMENT_GUIDE.md`](DEPLOYMENT_GUIDE.md) before deploying. Do not deploy with `DEBUG=True` or the example secret key.

## Repository hygiene and privacy

Do not commit any of the following:

- `.env` files, API keys, OAuth secrets, SMTP credentials, or Django secret keys
- SQLite databases, database backups, or real user/patient records
- Uploaded profile images, prescriptions, or other private media
- Virtual environments, caches, or generated deployment files

The repository includes `.env.example` as a configuration template. Copy it to `.env` locally and supply your own values.

## License

No license file is included in this repository yet. Add a license before distributing or reusing the project under open-source terms.
