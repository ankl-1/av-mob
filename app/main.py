"""FastAPI application — exposes POST /command, GET /task/{id}, and GET /apps."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import db
from .agent_loop import run_task

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    yield


app = FastAPI(
    title="AEVORA — Mobile Control",
    version="0.2.0",
    lifespan=lifespan,
)

# Allow all origins for development — tighten in production.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------- Request / response models ----------


class CommandRequest(BaseModel):
    task: str = Field(..., min_length=1, description="Natural-language task to execute")
    app: str | None = Field(
        None,
        description="Target app name (e.g. 'whatsapp').  Defaults to ACTIVE_APP env var.",
    )


class CommandResponse(BaseModel):
    task_id: int | None
    status: str
    steps_taken: int
    final_message: str


class StepInfo(BaseModel):
    id: int
    step_number: int
    action_json: str
    reasoning: str | None
    screenshot_hash: str | None
    created_at: str


class TaskDetail(BaseModel):
    id: int
    task_text: str
    status: str
    created_at: str
    completed_at: str | None
    steps: list[StepInfo]


class AppInfo(BaseModel):
    name: str
    package: str


# ---------- Endpoints ----------


@app.post("/command", response_model=CommandResponse)
async def command_endpoint(body: CommandRequest) -> dict:
    """Submit a natural-language task to be executed on the connected device.

    Runs in a background thread so the event loop stays responsive.
    """
    result = await asyncio.to_thread(
        run_task, body.task.strip(), None, body.app,
    )
    return result


@app.get("/task/{task_id}", response_model=TaskDetail)
def task_detail(task_id: int) -> dict:
    """Fetch a task and its full step history."""
    task = db.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    steps = db.get_steps(task_id)
    return {**task, "steps": steps}


@app.get("/apps", response_model=list[AppInfo])
def list_apps():
    """List all registered and available apps."""
    from .apps import list_apps as _list_apps
    return [{"name": a.name, "package": a.package} for a in _list_apps()]
