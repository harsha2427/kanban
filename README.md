# Kanban Board

A full-stack kanban board for managing tasks across three columns: **To Do**, **In Progress** and **Done**.

- **Frontend:** vanilla HTML, CSS and JavaScript (no frameworks, no build step)
- **Backend:** Python with FastAPI
- **Database:** SQLite (a single file, no database server needed)
- **AI assistant:** Claude, through the Anthropic API

## Features

- Create, edit and delete tasks (title plus optional description)
- Add and edit tasks in a popup form
- Ask the AI assistant to list, add, edit, move or delete tasks in plain English
- Move tasks between columns with drag-and-drop or the status dropdown on each card
- Task count in each column heading
- Tasks are saved in SQLite and survive server restarts
- Clear error message if the server can't be reached
- Responsive layout: columns stack on narrow screens

## Project structure

```
kanban/
├── README.md
├── .gitignore
├── backend/
│   ├── main.py            # FastAPI app: database, models, API endpoints, AI tools and chat
│   └── requirements.txt   # Python dependencies
└── frontend/
    ├── index.html         # page structure
    ├── style.css          # layout and styling
    └── app.js             # rendering, user actions, API calls, chat panel
```

`backend/kanban.db` (the database), `backend/.venv` (the virtual environment) and `backend/.env` (your API key) exist only on your machine and are not committed.

## Requirements

- Python 3.10 or newer
- Git
- An Anthropic API key (only for the AI assistant; the board works without one)

## Installation

```bash
git clone <repository-url>
cd kanban/backend

python -m venv .venv
source .venv/Scripts/activate    # Windows (Git Bash)
# source .venv/bin/activate      # macOS / Linux

pip install -r requirements.txt
```

## Running the app

For the AI chat, create `backend/.env` containing your Anthropic API key:

```
ANTHROPIC_API_KEY=your-key-here
```

This file is git-ignored; never commit it.

From `kanban/backend`, with the virtual environment activated:

```bash
uvicorn main:app --reload
```

Then open:

- **App:** http://127.0.0.1:8000
- **Interactive API docs:** http://127.0.0.1:8000/docs

Stop the server with `Ctrl+C`. The database file `backend/kanban.db` is created automatically on first start.

## AI assistant

Click **Ask AI** and type a request, for example:

- `add buy milk and eggs`
- `move eggs to in progress`
- `what is left to do?`

How it works:

1. The browser sends the conversation to `POST /chat`.
2. The backend sends it to Claude with four tools: `list_all_tasks`, `add_task`, `change_task` and `remove_task`.
3. Claude chooses which tools to call. The backend runs them against the database and returns the results, up to 10 rounds.
4. Claude replies, and the board refreshes.

Good to know:

- Each message uses paid API credit.
- Your messages, and any tasks the assistant reads, are sent to Anthropic.
- The assistant is told to confirm before deleting more than one task. This is an instruction, not a block in the code.
- The conversation is lost when you refresh the page.

## API

| Method | Path | Body | Success | Errors |
| --- | --- | --- | --- | --- |
| GET | `/tasks` | – | 200, list of tasks | – |
| POST | `/tasks` | `{"title", "description"?}` | 201, the new task | 422 |
| PATCH | `/tasks/{task_id}` | any of `{"title", "description", "status"}` | 200, the updated task | 404, 422 |
| DELETE | `/tasks/{task_id}` | – | 204 | 404 |
| POST | `/chat` | `{"messages": [{"role", "content"}]}` | 200, `{"reply"}` | 422, 502, 503 |

A task looks like:

```json
{ "id": "3f2a9c1e-...", "title": "Buy milk", "description": "2 litres", "status": "todo" }
```

`status` is one of `todo`, `in-progress` or `done`.

## Resetting the data

Stop the server, delete `backend/kanban.db`, and start the server again. An empty database is created.

## Troubleshooting

| Problem | Fix |
| --- | --- |
| `ModuleNotFoundError: No module named 'fastapi'` | Activate the virtual environment first. |
| `Could not import module "main"` | Run `uvicorn` from inside `backend/`. |
| Changes to the frontend don't show | Hard refresh with `Ctrl+Shift+R`, or tick **Disable cache** in DevTools. |
| "Cannot reach the server" on the page | Start the server with `uvicorn main:app --reload`. |
| Chat says "The AI key is invalid" | Check `ANTHROPIC_API_KEY` in `backend/.env`, then restart the server. |
| Chat says "error 500" | Check the server terminal. "Could not resolve authentication method" means `backend/.env` is missing or has no key. |
