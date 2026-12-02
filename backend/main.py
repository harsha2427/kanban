import json
import sqlite3
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

import anthropic
from anthropic import beta_tool
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StringConstraints

load_dotenv(Path(__file__).parent / ".env")

app = FastAPI()

client = anthropic.Anthropic()

SYSTEM_PROMPT = """You are the assistant built into a kanban board app.
The board has three columns: "todo", "in-progress" and "done".
Use the tools to read and change tasks. Never guess a task id; look it up with list_all_tasks.
Ask the user to confirm before deleting more than one task.
Keep replies short and say what you changed."""

DB_PATH = Path(__file__).parent / "kanban.db"

db = sqlite3.connect(DB_PATH)
db.execute("""
    CREATE TABLE IF NOT EXISTS tasks (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'todo' CHECK (status IN ('todo', 'in-progress', 'done'))
    )
""")
db.close()


def open_db() -> sqlite3.Connection:
    db = sqlite3.connect(DB_PATH, check_same_thread=False)
    db.row_factory = sqlite3.Row
    return db


def get_db():
    db = open_db()
    try:
        yield db
    finally:
        db.close()

Status = Literal["todo", "in-progress", "done"]


class Task(BaseModel):
    id: str
    title: str
    description: str = ""
    status: Status = "todo"


Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Description = Annotated[str, StringConstraints(strip_whitespace=True)]


class TaskCreate(BaseModel):
    title: Title
    description: Description = ""


class TaskUpdate(BaseModel):
    title: Title | None = None
    description: Description | None = None
    status: Status | None = None


def find_task(db: sqlite3.Connection, task_id: str) -> Task:
    row = db.execute(
        "SELECT id, title, description, status FROM tasks WHERE id = ?", (task_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return Task(**row)


@app.get("/tasks")
def list_tasks(db: sqlite3.Connection = Depends(get_db)) -> list[Task]:
    rows = db.execute("SELECT id, title, description, status FROM tasks ORDER BY rowid").fetchall()
    return [Task(**row) for row in rows]


@app.post("/tasks", status_code=201)
def create_task(data: TaskCreate, db: sqlite3.Connection = Depends(get_db)) -> Task:
    task = Task(id=str(uuid4()), title=data.title, description=data.description)
    db.execute(
        "INSERT INTO tasks (id, title, description, status) VALUES (?, ?, ?, ?)",
        (task.id, task.title, task.description, task.status),
    )
    db.commit()
    return task


@app.patch("/tasks/{task_id}")
def update_task(task_id: str, data: TaskUpdate, db: sqlite3.Connection = Depends(get_db)) -> Task:
    task = find_task(db, task_id)
    for field, value in data.model_dump(exclude_none=True).items():
        setattr(task, field, value)
    db.execute(
        "UPDATE tasks SET title = ?, description = ?, status = ? WHERE id = ?",
        (task.title, task.description, task.status, task.id),
    )
    db.commit()
    return task


@app.delete("/tasks/{task_id}", status_code=204)
def delete_task(task_id: str, db: sqlite3.Connection = Depends(get_db)) -> None:
    cursor = db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Task not found")
    db.commit()


# ---------- AI tools: wrappers Claude can call ----------

@beta_tool
def list_all_tasks() -> str:
    """List every task on the board with its id, title, description and status."""
    db = open_db()
    try:
        tasks = list_tasks(db)
        return json.dumps([task.model_dump() for task in tasks])
    finally:
        db.close()


@beta_tool
def add_task(title: str, description: str = "") -> str:
    """Create a new task. New tasks always start in the "todo" column.

    Args:
        title: Short title of the task.
        description: Optional longer details.
    """
    db = open_db()
    try:
        task = create_task(TaskCreate(title=title, description=description), db)
        return task.model_dump_json()
    except Exception as error:
        return f"Error: {error}"
    finally:
        db.close()


@beta_tool
def change_task(task_id: str, title: str | None = None, description: str | None = None, status: Status | None = None) -> str:
    """Change a task's title, description and/or status. Only the fields given are changed.

    Args:
        task_id: Id of the task to change, as returned by list_all_tasks.
        title: New title.
        description: New description.
        status: New column for the task.
    """
    db = open_db()
    try:
        task = update_task(task_id, TaskUpdate(title=title, description=description, status=status), db)
        return task.model_dump_json()
    except Exception as error:
        return f"Error: {error}"
    finally:
        db.close()


@beta_tool
def remove_task(task_id: str) -> str:
    """Delete a task permanently.

    Args:
        task_id: Id of the task to delete, as returned by list_all_tasks.
    """
    db = open_db()
    try:
        delete_task(task_id, db)
        return "Deleted."
    except Exception as error:
        return f"Error: {error}"
    finally:
        db.close()


# ---------- AI chat: the agent loop ----------

class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    messages: list[ChatMessage]


@app.post("/chat")
def chat(data: ChatRequest) -> dict:
    runner = client.beta.messages.tool_runner(
        model="claude-opus-5-5",
        max_tokens=16000,
        system=SYSTEM_PROMPT,
        tools=[list_all_tasks, add_task, change_task, remove_task],
        messages=[message.model_dump() for message in data.messages],
        output_config={"effort": "low"},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        max_iterations=10,
    )
    try:
        final = runner.until_done()
    except anthropic.AuthenticationError:
        raise HTTPException(status_code=502, detail="The AI key is invalid. Check ANTHROPIC_API_KEY in backend/.env.")
    except anthropic.RateLimitError:
        raise HTTPException(status_code=503, detail="The AI is busy right now. Try again in a moment.")
    except anthropic.AnthropicError:
        raise HTTPException(status_code=502, detail="The AI request failed.")

    if final.stop_reason == "refusal":
        return {"reply": "Sorry, I can't help with that request."}
    reply = "".join(block.text for block in final.content if block.type == "text")
    return {"reply": reply or "Sorry, I couldn't finish that request."}


app.mount("/", StaticFiles(directory=Path(__file__).parent.parent / "frontend", html=True))
