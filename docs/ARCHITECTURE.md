# System design

PNG versions of every diagram are in [`docs/diagrams/`](diagrams/) for use in the project report;
the Mermaid sources (`*.mmd`) render directly on GitHub.

## 1. System architecture

![Architecture](diagrams/architecture.png)

| Layer | Technology | Responsibility |
|---|---|---|
| Presentation | Django templates, custom CSS design system, vanilla JS, self-hosted SVG charts | 4 role portals + landing page, responsive (mobile/desktop), no CDN dependency |
| Application | Django 6.1, Gunicorn | Views per role (`complaints/views_*.py`, `superadmin/views.py`), forms with validation |
| Business rules | `complaints/services.py`, `complaints/access.py` | Submission, assignment, status transitions, overrides, reopen; **server-side** permission checks and data scoping |
| AI | scikit-learn, joblib (`ai_engine/`) | Preprocessing, TF-IDF, classifiers, evaluation, explanations, retraining |
| Data | Neon PostgreSQL (SQLite locally) | All modules share one normalised database |
| Hosting | Render web service, WhiteNoise | HTTPS, static files, build pipeline (`build.sh`) |

## 2. Database (ER diagram)

![ER diagram](diagrams/er.png)

Normalisation notes:
* One `User` table for authentication; role-specific data lives in `StudentProfile`, `StaffProfile`, `AdminProfile` (1:1).
* Admin ↔ Department is many-to-many (an HOD can manage several departments); staff belong to exactly one department.
* The AI's original output (`AIPrediction`, 1:1) is stored separately from the final, admin-approved
  `Complaint.category` / `Complaint.priority`.
* `ComplaintAssignment` keeps full assignment history; a partial unique constraint allows only one active assignment per complaint.
* `ComplaintUpdate` is the timeline (status changes, comments, AI, reviews) with a `visible_to_student` flag for internal notes.
* Case-insensitive unique constraints on department name/code and user email; unique enrollment and employee IDs.
* Attachments are stored in the database (`BinaryField`, SHA-256 recorded) because Render's free disk is erased on each deploy.

## 3. Data flow diagram (level 1)

![DFD](diagrams/dfd.png)

## 4. Use cases

![Use cases](diagrams/usecase.png)

## 5. Sequence: complaint lifecycle

![Sequence](diagrams/sequence.png)

## 6. Complaint status workflow

```mermaid
stateDiagram-v2
  [*] --> Pending: student submits (AI analyses)
  Pending --> Assigned: Admin assigns staff (same department)
  Assigned --> Assigned: Admin reassigns
  Assigned --> InProgress: Staff starts work
  Assigned --> Resolved: Staff resolves (remarks required)
  InProgress --> Resolved: Staff resolves (remarks required)
  Assigned --> Rejected: Staff rejects (reason required)
  InProgress --> Rejected
  Resolved --> Assigned: Admin reopens (reason required)
  Rejected --> Assigned: Admin reopens
```

## 7. Security design

| Threat | Control |
|---|---|
| Unauthorised access | `role_required` decorator on every view; querysets scoped by role in `complaints/access.py` (out-of-scope records return 404); services re-check permissions |
| Cross-department actions | Admin may only act on complaints of their departments; staff must belong to the complaint's department (form + service + test) |
| Super Admin assigning | Not possible: assignment views are Admin-only and the service rejects non-admins |
| Password theft | PBKDF2 hashing, Django password validators, temporary passwords + forced change, brute-force lock-out (5 attempts / 15 min, shared DB cache) |
| CSRF / clickjacking | Django CSRF middleware on all POST forms (logout is POST-only), `X-Frame-Options: DENY` |
| SQL injection | Django ORM only (parameterised queries) |
| Malicious uploads | Extension whitelist, size limit, content check (Pillow decode / `%PDF-` / DOCX zip structure), served with `nosniff` and a restrictive CSP, only to authorised users |
| Session hijacking | HTTPS-only secure cookies, HttpOnly, SameSite=Lax, 4 h expiry, ends with browser; deactivated users lose access immediately |
| Accountability | `AuditLog` records logins, failed logins, submissions, assignments, overrides, status changes, account and settings changes with IP address |
