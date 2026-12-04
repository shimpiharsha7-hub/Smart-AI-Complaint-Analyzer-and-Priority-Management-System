# AI Smart Complaint Analyzer & Priority System

A web-based complaint management platform for educational institutions. Students submit complaints;
**NLP + machine-learning models** classify each one into a category and predict its priority; Admins/HODs
review the prediction and assign departmental staff; staff resolve the work; a Super Admin manages the system.

**Stack:** Django 6.1 · Python 3.13 · scikit-learn · PostgreSQL on **Neon** · hosted on **Render** · Gunicorn + WhiteNoise · ReportLab (PDF) · openpyxl (Excel)

![Admin dashboard](docs/screenshots/30_admin_dashboard.png)

---

## Features

| Module | Highlights |
|---|---|
| **Student** | Registration restricted to college email domains · login with password visibility toggle · dashboard with statistics · submit complaint with image/PDF/DOCX attachment · automatic AI analysis · search & filter own complaints · progress stepper + full status timeline · profile (protected username/email/role) · change password · logout with confirmation |
| **Staff** | Accounts created by Super Admin only (no self-registration) · dashboard + urgency-ordered work queue · only *assigned* complaints visible (enforced on the server) · status updates (In Progress / Resolved / Rejected with required remarks) · work updates · work history |
| **Admin / HOD** | Department-scoped dashboard with charts · urgent (HIGH) list · AI analysis panel with confidence, probability bars and the words behind the prediction · confirm/correct prediction (original kept separately) · assign/reassign to staff **of the same department only** · assignment history · reopen · SLA monitoring (overdue, unassigned, stalled, staff workload) · filters by status/department/category/priority/date + search · reports (department, category, priority, monthly/yearly, resolution time, staff performance) · **PDF & Excel export** · live AI analyzer |
| **Super Admin** | System dashboard · departments (add/edit/activate, duplicate prevention) · staff & admin accounts (create with one-time temporary password, edit, assign departments, activate/deactivate, secure credential reset) · students (search, activate/deactivate) · college settings, SLA targets, authorised email domains · AI model metrics + retraining · audit logs. **Cannot assign complaints**: assignment belongs to Admins. |
| **AI engine** | Text preprocessing → word + character TF-IDF → classifier chosen by cross-validation (Logistic Regression / Linear SVM / Naive Bayes) · separate category and priority models · accuracy, precision, recall, F1, confusion matrix · retraining with admin-corrected complaints · explanations |
| **Platform** | Complaint IDs `CMP-2026-00001` · in-app notifications + email (SMTP optional) · audit logging · attachments stored in the database (survive Render redeploys) · responsive mobile layout · no CDN dependencies |

---

## Quick start (local)

Requires Python 3.12+.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

python manage.py migrate
python manage.py createcachetable
python manage.py train_models          # trains + evaluates both models (~15 s)
python manage.py seed_demo             # optional: demo departments, accounts and complaints
python manage.py runserver
```

Open http://127.0.0.1:8000. Locally the app uses SQLite and `DEBUG` is on; no `.env` is needed.
To use Neon locally as well, set `DATABASE_URL` before running the commands.

### Demo accounts (after `seed_demo`)

College: **Marathwada Mitra Mandal Polytechnic, Thergaon (MMP)**. Password for all: **`Demo@2026`** (or `DEMO_PASSWORD`).
Only `@mmpolytechnic.com` emails can register as students.

| Portal | Username | Departments |
|---|---|---|
| Super Admin | `superadmin` | whole system (created by `seed_demo` only if no Super Admin exists yet) |
| HOD | `hod_aiml` | Artificial Intelligence & Machine Learning |
| HOD | `hod_co` | Computer Engineering |
| HOD | `hod_ee` | Electrical + Electronics Engineering |
| HOD | `hod_mech` | Mechanical, Automobile, Mechatronics, Automation & Robotics |
| HOD | `hod_sh` | Science & Humanities |
| HOD | `hod_admin` | Administrative Department + Library |
| Staff | `staff_aiml1`, `staff_co1`, `staff_co2`, `staff_ee1`, `staff_ej1`, `staff_me1`, `staff_mk1`, `staff_sh1`, `staff_lib1`, `staff_adm1`, `staff_adm2` | one department each |
| Student | `student1` … `student5` | |

**Who creates accounts:** students register themselves (college email only); staff and HOD accounts are created
by the Super Admin, who gets a one-time temporary password to hand over; the user must change it at first login.

Demo people and complaints are fictional, but every demo complaint was submitted through the real
application code, so its AI prediction, timeline and notifications are genuine outputs.

---

## Deploy on Render + Neon (same setup as the NGO project)

### 1. Neon database
1. In the Neon console create a project (or a new database in your existing project), e.g. `smartcomplaint`.
2. Copy the **connection string** (`postgresql://…neon.tech/…?sslmode=require`). The pooled string works too.

### 2. GitHub
```bash
git init && git add . && git commit -m "AI Smart Complaint Analyzer"
git branch -M main
git remote add origin https://github.com/<you>/smart-complaint-system.git
git push -u origin main
```

### 3. Render
**Option A, Blueprint (recommended):** Render dashboard → **New → Blueprint** → choose the repo. `render.yaml`
creates the web service; Render asks for the variables marked `sync: false`.

**Option B, manual:** New → Web Service → the repo, then
* Build command: `bash build.sh`
* Start command: `gunicorn config.wsgi:application --workers 2 --timeout 120`
* Environment variables as below.

| Variable | Value |
|---|---|
| `DATABASE_URL` | Neon connection string |
| `SECRET_KEY` | long random string (Blueprint generates it) |
| `SUPERADMIN_USERNAME`, `SUPERADMIN_PASSWORD`, `SUPERADMIN_EMAIL` | your first Super Admin (created once by `bootstrap`) |
| `ALLOWED_EMAIL_DOMAINS` | `mmpolytechnic.com` (pre-filled in `render.yaml`) |
| `COLLEGE_NAME` | `Marathwada Mitra Mandal Polytechnic, Thergaon` (pre-filled) |
| `SEED_DEMO` | `1` to load demo data once (good for the project demo), `0` for a clean system |
| `DEMO_PASSWORD` | optional, password for demo accounts |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` | optional SMTP (e.g. Gmail with an App Password). Without them, emails are written to the Render log and in-app notifications still work |

Python 3.13 is selected by `.python-version`. Each deploy runs `build.sh`: install → collectstatic → migrate (Neon) →
cache table → bootstrap → **train models** (so they always match the installed scikit-learn, including admin
corrections from the database) → optional demo seed.

> Render free instances sleep after ~15 min idle; the first request then takes about a minute. Neon's free
> compute also auto-suspends, and the app reconnects automatically.

---

## Project structure

```
config/            settings (env-based, Neon URL parser), urls, wsgi
accounts/          custom User (role), Student/Staff/Admin profiles, login/registration/profile, RBAC decorators, middleware
core/              Department, SystemSetting, AllowedEmailDomain, Notification, AuditLog, landing, notifications,
                   management commands: bootstrap, seed_demo
complaints/        Complaint, AIPrediction, Attachment, Assignment, Update models
                   access.py (data scoping) · services.py (business rules) · reports.py (PDF/Excel)
                   views_student.py · views_staff.py · views_admin.py · tests.py (42 tests)
superadmin/        Super Admin views and forms
ai_engine/         textproc.py (preprocessing + cue features) · training.py · predictor.py
                   dataset/ (synthetic CSV, generator, DATASET.md) · artifacts/ (models + metrics.json)
templates/ static/ UI (custom CSS design system, icons, SVG charts)
docs/              ARCHITECTURE.md (diagrams) · AI_MODEL.md · TESTING_REPORT.md · screenshots/ · diagrams/
build.sh render.yaml requirements.txt .python-version .env.example
```

## AI results (synthetic sample data)

| Model | Algorithm (chosen by grouped CV) | Accuracy | Macro precision | Macro recall | Macro F1 |
|---|---|---|---|---|---|
| Category (11 classes) | Linear SVM (calibrated) | 94.6 % | 94.7 % | 94.6 % | 94.2 % |
| Priority (3 classes) | Logistic Regression | 69.4 % | 66.7 % | 66.9 % | 66.7 % |

Measured on 336 held-out rows describing **22 problems never seen in training**. The dataset is synthetic,
written for this project; it is **not real institutional data**. Details, rubric and limitations:
[`docs/AI_MODEL.md`](docs/AI_MODEL.md) and [`ai_engine/dataset/DATASET.md`](ai_engine/dataset/DATASET.md).

## Testing

```bash
python manage.py test
```
42 automated tests (registration, login, lock-out, role isolation, department restrictions, AI predictions,
assignment, status workflow, uploads, reports/exports, notifications, Super Admin functions) pass.
See [`docs/TESTING_REPORT.md`](docs/TESTING_REPORT.md).

## Backup and recovery

* **Neon:** point-in-time restore / branching from the Neon console (history window depends on your plan).
  Before big changes, create a branch of the database as a snapshot.
* **Manual backup:** `pg_dump "$DATABASE_URL" -Fc -f backup.dump`, restore with `pg_restore -d "$DATABASE_URL" --clean backup.dump`.
* **App-level export:** `python manage.py dumpdata --exclude contenttypes --exclude auth.permission -o backup.json`,
  restore with `loaddata`.
* Code and model training are reproducible from Git; models are rebuilt on every deploy.

### Login OTP (two-step verification)
Students, Staff and HODs get a 6-digit code by email after entering the correct password. The code
expires in 5 minutes, allows 3 tries and can be re-sent after 60 seconds. The Super Admin signs in
with password only so the system can always be administered.

OTP turns on automatically when SMTP is configured. On Render add these environment variables
(Gmail: turn on 2-Step Verification, then create an App Password at myaccount.google.com/apppasswords):

```
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_HOST_USER=yourcollegeaccount@gmail.com
EMAIL_HOST_PASSWORD=<16-character app password>
DEFAULT_FROM_EMAIL=SmartComplaint <yourcollegeaccount@gmail.com>
```
Set `LOGIN_OTP_ENABLED=0` to switch OTP off without removing email.

## Security summary

Role-based access on every view plus server-side data scoping · PBKDF2 password hashing + validators ·
CSRF protection · ORM-only queries · upload content validation · secure, HttpOnly, SameSite cookies over HTTPS ·
login lock-out · forced password change for issued credentials · immediate effect of deactivation · audit logging.
Details in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md#7-security-design).

## Credits

Icons are original SVG line icons drawn in the style of Feather Icons (MIT). Charts are a small custom SVG renderer (`static/js/charts.js`).
