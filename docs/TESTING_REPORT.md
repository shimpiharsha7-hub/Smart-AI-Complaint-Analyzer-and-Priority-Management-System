# Testing report

**Date:** 02 Dec 2026 · **Build:** Django 6.1, Python 3.13, scikit-learn 1.9 · **Environment:** SQLite (local test database)

## 1. Automated tests: 42 tests, all passing

Run with `python manage.py test` (≈15 s). Source: `complaints/tests.py`.

| Area | Tests | What is verified |
|---|---|---|
| Registration | 4 | Allowed college domain only; password confirmation; weak/common/numeric passwords rejected; duplicate username/email/enrollment rejected; invalid phone rejected; no role field on the form; password stored hashed |
| Login / logout / session | 6 | Username or email login; login refused on the wrong portal; lock-out after 5 failures; deactivated accounts cannot log in and existing sessions stop working; logout is POST-only (CSRF protected); audit entry on login |
| Profile / password | 2 | Username, email and role cannot be changed through the profile form; password change requires the current password |
| Role permissions | 7 | Every role gets 403 on every other role's area; anonymous users redirected to login; **students cannot see other students' complaints**; **staff only see complaints assigned to them** (and cannot update others); **admins only see their departments**; **Super Admin cannot assign** (view 403 + service PermissionDenied); attachment downloads authorised per role |
| Complaint submission | 4 | Complaint ID format `CMP-YYYY-NNNNN`; AI prediction saved with probabilities; invalid input rejected; inactive departments not selectable |
| File uploads | 1 | `.exe` rejected; fake PNG (not decodable) rejected; fake PDF rejected; oversize rejected; valid PDF stored |
| AI category / priority | 6 | Valid labels and probabilities summing to 1; WiFi text → Internet / Network; live-wire text → Electrical + HIGH; "minor inconvenience" text → LOW; metrics + confusion matrix recorded; grouped split has no issue overlap and covers all categories; preprocessing keeps negations, removes stop words, stems, normalises digits |
| Assignment | 1 | Cross-department staff rejected (form and service); assignment sets status and notifies staff; reassignment keeps history with exactly one active assignment; audit entry |
| Staff status updates & tracking | 1 | Work update without status change; Assigned → In Progress → Resolved; short resolution remark rejected; invalid transition from Resolved blocked; student sees timeline and receives a notification |
| AI override | 1 | Final category/priority updated, original AI prediction untouched, override flags + reviewer stored, audit entry, internal note hidden from student |
| Reopen | 1 | Rejected complaint reopened to Assigned with reason |
| Search & filters | 1 | Category filter, title search, priority + date filter |
| Notifications | 1 | Department admins notified (other departments not); HIGH complaints emailed |
| Reports | 2 | Report aggregates correct; PDF and Excel exports (report and list) are valid files; report scoped to admin's departments |
| Super Admin | 6 | Department create / case-insensitive duplicate prevention / deactivate; staff creation with one-time temporary password and forced password change; admin with multiple departments; credential reset; student deactivation; email domain add + validation; SLA settings validation; audit log search |

## 2. Browser testing (Chromium via Playwright, real server)

| Check | Result |
|---|---|
| All 23 main screens for all four roles rendered at 1440×900 | ✅ no server errors, **0 JavaScript console errors** |
| Login through the real form for each portal | ✅ |
| Student submits a complaint with an image on a **mobile viewport (390×844)** | ✅ classified *Electrical / High*, attachment stored, redirected to tracking page |
| Mobile sidebar menu opens and closes | ✅ |
| Confirmation dialog (retrain models) → confirm → action executed | ✅ retrained in ≈3 s with 10 admin-reviewed complaints |
| Every role page smoke test (50 URLs incl. filters, exports) via Django test client | ✅ all HTTP 200 |
| `python manage.py check --deploy` with production settings | ✅ only HSTS-subdomain/preload advisories (intentionally off for `onrender.com`) |

Screenshots: [`docs/screenshots/`](screenshots/).

## 3. Bugs found and fixed during testing

| # | Bug | Fix |
|---|---|---|
| 1 | Confusion-matrix colour filter received the wrong argument (template error) | Filter now takes the whole row |
| 2 | Demo data could place an "In Progress" event after "Resolved" on a timeline | Seeder timestamps are now strictly ordered |
| 3 | AI page showed the training timestamp as `2026-12-0216:27` | Parsed and shown in local time |
| 4 | "Latest complaints" table too cramped in a half-width card | Moved to full width, minimum title column width |
| 5 | Chart axes showed uneven ticks (3, 5, 8) | Axis maximum now divisible by 4 |
| 6 | Category confusion matrix clipped in a half-width card | Full-width card |

## 4. Not tested here (honest limitations)

* **PostgreSQL / Neon** was not exercised in this test environment (no PostgreSQL driver available offline).
  The code uses only standard Django ORM features supported by PostgreSQL (functional unique constraints,
  partial unique constraint, JSONField, BinaryField, TruncMonth). Verify after the first Render deploy:
  the build log must show `migrate` and `train_models` succeeding.
* **SMTP email delivery** was tested with Django's test mail outbox, not a real mail server.
* **Load/performance testing** was not performed; Render free instances sleep after inactivity (first request ≈ 1 min).
* AI metrics are on **synthetic** data (see `docs/AI_MODEL.md`).
