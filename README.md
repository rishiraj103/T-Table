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
accounts/     Custom User model (email login), admin, auth API
pages/        Serves the HTML pages in templates/
templates/    The site's pages (index.html, auth/, app/, 404.html)
static/       CSS and images
```

- **Users** sign in with email; there is no username. The model is `accounts.User`, and passwords are hashed with Argon2.
- **The API** lives under `/api/`. Every endpoint requires a logged-in user unless it opts out, and login state comes from Django's session cookie.
- **Emails** print to the terminal running `runserver` during development.
- **Page URLs** match the template paths: `/auth/login.html` renders `templates/auth/login.html`, so the pages' relative links keep working.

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
