import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

try:
    from src.agent.graph import build_scout_graph
except ImportError:
    from src.agent.graph import build_scout_graph

from src.api.models import ResumeRunRequest, RunResponse, StartRunRequest
from src.config import get_settings



from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
CHECKPOINT_SERDE = JsonPlusSerializer(
    allowed_msgpack_modules=[
        ("src.schemas.job", "SearchPlan"),
        ("src.schemas.job", "NormalizedJob"),
        ("src.schemas.brief", "MarketBrief"),
    ]
)

@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    db_path = settings.ensure_data_dir()
    async with AsyncSqliteSaver.from_conn_string(str(db_path)) as checkpointer:
        checkpointer.serde = CHECKPOINT_SERDE
        app.state.checkpointer = checkpointer
        app.state.graph = build_scout_graph(checkpointer=checkpointer)
        yield


################### FAST API CONFIFGURATION AND ROUTES ###################
app = FastAPI(
    title="Joveo Talent Market Scout Agent",
    version="0.1.0",
    lifespan=lifespan,
)

from fastapi.staticfiles import StaticFiles

UI_DIR = Path(__file__).resolve().parent.parent / "ui"
UI_HTML_PATH = UI_DIR / "index.html"

app.mount("/static", StaticFiles(directory=str(UI_DIR)), name="static")

from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5500",
        "http://localhost:5500",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
#####################################################################


def _format_run_response(thread_id: str, state_values: dict, interrupt_payload: dict | None = None) -> RunResponse:
    if interrupt_payload is not None:
        questions = interrupt_payload.get("questions") or state_values.get("clarifying_questions") or []
        return RunResponse(
            thread_id=thread_id,
            status="interrupted",
            role=interrupt_payload.get("extracted_role") or state_values.get("role"),
            location=interrupt_payload.get("extracted_location") or state_values.get("location"),
            clarifying_questions=questions,
        )

    brief = state_values.get("market_brief")
    markdown = state_values.get("brief_markdown")
    if brief is not None or markdown:
        return RunResponse(
            thread_id=thread_id,
            status="completed",
            role=state_values.get("role"),
            location=state_values.get("location"),
            clarifying_questions=state_values.get("clarifying_questions") or [],
            market_brief=brief,
            brief_markdown=markdown,
        )

    return RunResponse(
        thread_id=thread_id,
        status="in_progress",
        role=state_values.get("role"),
        location=state_values.get("location"),
    )


@app.get("/health")
async def health_check() -> dict[str, str]:
    has_graph = getattr(app.state, "graph", None) is not None
    return {"status": "ok" if has_graph else "initializing", "service": "talent-market-scout"}


@app.get("/", response_class=HTMLResponse)
async def serve_ui() -> HTMLResponse:
    if not UI_HTML_PATH.exists():
        raise HTTPException(status_code=404, detail="UI template not found.")
    return HTMLResponse(content=UI_HTML_PATH.read_text(encoding="utf-8"))


@app.post("/runs", response_model=RunResponse)
async def start_run(payload: StartRunRequest) -> RunResponse:
    thread_id = payload.thread_id or str(uuid.uuid4())
    config = {"configurable": {"thread_id": thread_id}}
    graph = app.state.graph

    try:
        result = await graph.ainvoke({"raw_request": payload.request}, config=config)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Agent execution failed: {exc}") from exc

    interrupts = result.get("__interrupt__")
    interrupt_val = interrupts[0].value if interrupts else None
    return _format_run_response(thread_id, result, interrupt_payload=interrupt_val)


@app.post("/runs/{thread_id}/resume", response_model=RunResponse)
async def resume_run(thread_id: str, payload: ResumeRunRequest) -> RunResponse:
    config = {"configurable": {"thread_id": thread_id}}
    graph = app.state.graph

    snapshot = await graph.aget_state(config)
    if not snapshot or not snapshot.values:
        raise HTTPException(status_code=404, detail=f"No run found for thread_id='{thread_id}'.")
    if not snapshot.next:
        raise HTTPException(status_code=409, detail="This run is not currently paused for clarification.")

    try:
        result = await graph.ainvoke(Command(resume=payload.answers), config=config)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to resume run: {exc}") from exc

    interrupts = result.get("__interrupt__")
    interrupt_val = interrupts[0].value if interrupts else None
    return _format_run_response(thread_id, result, interrupt_payload=interrupt_val)


@app.get("/runs/{thread_id}", response_model=RunResponse)
async def get_run_status(thread_id: str) -> RunResponse:
    config = {"configurable": {"thread_id": thread_id}}
    graph = app.state.graph

    snapshot = await graph.aget_state(config)
    if not snapshot or not snapshot.values:
        raise HTTPException(status_code=404, detail=f"No run found for thread_id='{thread_id}'.")

    interrupt_val = None
    if snapshot.tasks:
        for task in snapshot.tasks:
            if getattr(task, "interrupts", None):
                interrupt_val = task.interrupts[0].value
                break

    return _format_run_response(thread_id, snapshot.values, interrupt_payload=interrupt_val)