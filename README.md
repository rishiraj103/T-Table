# T-Table

**Timetable**, a minimal weekly planner. Dark theme, Linear-inspired.

The front end is plain HTML and CSS. The backend is **Django** with **Django REST Framework**, which serves the pages and the JSON API from one server.

## Run it

Requires Python 3.11+.

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt

cp .env.example .env              # then set DJANGO_SECRET_KEY (the command is in the file)
python manage.py migrate
python manage.py createsuperuser  # an account for the admin panel
python manage.py runserver 4173
```

Then open:

- http://localhost:4173: the site
- http://localhost:4173/admin/: Django admin
- http://localhost:4173/api/health/: API check

### PostgreSQL (optional)

Without database settings the app uses SQLite (`db.sqlite3`). To use PostgreSQL, start it with Docker, uncomment the `POSTGRES_*` lines in `.env`, and migrate again:

```bash
docker compose up -d
python manage.py migrate
```

## Project layout

```
config/       Django settings and root URLs
accounts/     Users and everything about signing in
  models.py         User, OneTimeCode, RecoveryCode, SocialAccount, UserSession
  views.py          Sign up, verify, log in (+2FA), log out, magic link, reset, /me
  account_views.py  Settings: password, email, sessions, 2FA setup, delete account
  oauth.py          Sign in with Google / GitHub (OAuth 2.0, by hand)
  services.py       Emails, finishing a login, checking 2FA codes
  tests/            One file per area; run with `python manage.py test accounts`
pages/        Serves the HTML pages in templates/ and blocks app pages for logged-out visitors
templates/    The site's pages (index.html, auth/, app/, 404.html)
static/       CSS, images and the pages' JavaScript (static/js/)
```

- **Users** sign in with email; there is no username. The model is `accounts.User`, and passwords are hashed with Argon2.
- **The API** lives under `/api/`. Every endpoint requires a logged-in user unless it opts out, and login state comes from Django's session cookie.
- **Emails** print to the terminal running `runserver` during development. That's where verification codes and reset and login links appear.
- **Page URLs** match the template paths: `/auth/login.html` renders `templates/auth/login.html`, so the pages' relative links keep working.

## Authentication

| Feature | How |
| --- | --- |
| Sign up | Name, email and password; a 6-digit code is emailed to verify the address. The app is locked until it's verified. |
| Log in | Email and password, with "keep me signed in for 30 days". 10 attempts per minute per IP. |
| Magic link | A single-use login link by email, valid for 30 minutes. |
| Google / GitHub | OAuth 2.0 written out in `accounts/oauth.py`. Needs the client ids in `.env` (see `.env.example`). |
| Two-factor | Authenticator-app codes (TOTP) plus 10 single-use recovery codes. Applies to every way of logging in. |
| Forgot password | A single-use reset link valid for 30 minutes; resetting logs out every device. |
| Settings | Change name, password and email (confirmed by code); see and revoke sessions; connect or disconnect providers; delete the account. |

### API

| Method and path | Who | Does |
| --- | --- | --- |
| `POST /api/auth/signup/` | anyone | Create an account and log in |
| `POST /api/auth/verify-email/` · `…/resend/` | logged in | Check the emailed code · send a new one |
| `POST /api/auth/login/` · `…/login/2fa/` | anyone | Log in · second step for 2FA accounts |
| `POST /api/auth/logout/` | anyone | End this session |
| `POST /api/auth/magic-link/` · `…/magic-link/login/` | anyone | Email a login link · use it |
| `POST /api/auth/password/forgot/` · `…/reset/check/` · `…/reset/` | anyone | Email a reset link · check it · set the new password |
| `GET` / `PATCH /api/auth/me/` | logged in | Current user · change name |
| `POST /api/auth/password/change/` | logged in | Change (or first set) the password |
| `POST /api/auth/email/change/` · `…/confirm/` | logged in | Email a code to the new address · confirm it |
| `GET /api/auth/sessions/` · `DELETE …/<id>/` · `POST …/logout-others/` | logged in | List · revoke one · revoke all but this one |
| `DELETE /api/auth/social/<provider>/` | logged in | Disconnect Google or GitHub |
| `POST /api/auth/2fa/setup/` · `…/enable/` · `…/disable/` | logged in | QR code · turn on (returns recovery codes) · turn off |
| `POST /api/auth/account/delete/` | logged in | Delete the account |
| `GET /auth/oauth/<provider>/start/` · `…/callback/` | anyone | Browser redirects for Google / GitHub |

Every `POST`, `PATCH` and `DELETE` needs the `X-CSRFToken` header (see `static/js/api.js`).

## Screens

| Area | Template (in `templates/`) | What it shows |
| --- | --- | --- |
| Landing | `index.html` | Hero, product preview, features, insights teaser, pricing |
| Auth | `auth/login.html` | OAuth (Google, GitHub, Apple) + email/password, magic link |
| | `auth/signup.html` | OAuth + name/email/password, strength meter, terms |
| | `auth/verify-email.html` | 6-digit code after sign-up |
| | `auth/forgot-password.html` → `check-email.html` → `reset-password.html` → `reset-success.html` | Full forgot-password flow |
| | `auth/oauth-callback.html` | OAuth loading state and error state |
| Home | `app/index.html` | Minimal dashboard: monthly stats, streak, today's agenda, tasks due soon |
| Timetables | `app/timetables.html` | List, archive, delete (with confirm), empty state |
| | `app/timetable-form.html` | Create / edit a timetable |
| | `app/timetable.html` | Week grid + list view of a timetable's blocks |
| Blocks | `app/block.html` | Block detail: tasks, attachments, image preview, activity, comments |
| | `app/block-form.html` | Create / edit a block, file uploads (uploading / done / failed states) |
| Tasks | `app/task.html` | Task detail: subtasks, attachments, comments, status/priority/due |
| Insights | `app/insights.html` | Monthly completions, streaks, heatmap, weekly bars, per-timetable breakdown |
| Account | `app/profile.html` | Profile, achievements, recent activity, edit-profile modal with avatar upload |
| | `app/settings.html` | Email, password, 2FA, sessions, connected accounts, notifications, appearance, delete account |
| Misc | `404.html` | Not found |

## How things nest

The UI is built around four levels, so every create, read, update and delete happens inside a parent:

```
Timetable
└── Block            (a recurring slot in the week, e.g. "Operating Systems, Mon/Wed/Fri 09:00")
    ├── Attachment   (images, PDFs, docs)
    ├── Comment
    └── Task
        ├── Subtask
        ├── Attachment
        └── Comment
```

The breadcrumbs on each screen follow the same path (Timetables / Semester 5 / Operating Systems / Read chapter 6).

## Where to find CRUD in the UI

- **Create:** the "New timetable" form, the "New block" form, the "New task" modal on a block (`block.html#new-task`), quick-add rows for tasks and subtasks, and the upload dropzones.
- **Read:** list pages, detail pages, the dashboard and insights.
- **Update:** the edit forms, inline-editable task fields, checkboxes, and moving a block or task to a different parent (`#move-block`, `#move-task`).
- **Delete:** confirm modals for a timetable, block, task, attachment and account. The timetable confirm asks you to type its name.

## Conventions

- `static/css/base.css` holds the design tokens (colours, type, spacing) and shared components: buttons, inputs, badges, menus and modals.
- `static/css/app.css` styles the signed-in app: sidebar, top bar, lists, week grid, attachments and editor.
- `static/css/landing.css`, `static/css/auth.css` and `static/css/insights.css` are styles for one page or one group of pages.
- Modals open with the URL hash (`:target`). Link to `#modal-id` to open one and to `#` to close it.
- Dropdown menus use `<details>` / `<summary>`.
- Icons are inline SVG, drawn with a 1.6px stroke.
- Images in `static/assets/` are placeholder art for uploaded files.
