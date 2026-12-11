# Timetable UI

Static screens for **Timetable**, a minimal weekly planner. Dark theme, Linear-inspired.

Everything here is **plain HTML and CSS**. There is no JavaScript, no API, and no data model. The pages are the front end you build a backend for.

## Run it

Open `index.html` in a browser, or serve the folder:

```bash
python3 -m http.server 4173
```

Then go to http://localhost:4173.

## Screens

| Area | File | What it shows |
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

- `css/base.css` holds the design tokens (colours, type, spacing) and shared components: buttons, inputs, badges, menus and modals.
- `css/app.css` styles the signed-in app: sidebar, top bar, lists, week grid, attachments and editor.
- `css/landing.css`, `css/auth.css` and `css/insights.css` are styles for one page or one group of pages.
- Modals open with the URL hash (`:target`). Link to `#modal-id` to open one and to `#` to close it.
- Dropdown menus use `<details>` / `<summary>`.
- Icons are inline SVG, drawn with a 1.6px stroke.
- Images in `assets/` are placeholder art for uploaded files.
