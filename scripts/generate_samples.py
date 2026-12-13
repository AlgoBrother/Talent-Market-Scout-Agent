import asyncio
import json
from pathlib import Path
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

try:
    from src.agent.graph import build_scout_graph
except ImportError:
    from src.agent.graph import build_scout_graph


async def run_clear_sample(graph, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    config = {"configurable": {"thread_id": "sample-clear-data-analyst-blr"}}
    request = "Data Analyst, Bangalore"

    print(f"[1/2] Running clear request: '{request}' ...")
    result = await graph.ainvoke({"raw_request": request}, config=config)
    assert "__interrupt__" not in result, "Expected clear request to skip interrupt!"

    brief = result["market_brief"]
    markdown = result["brief_markdown"]

    (out_dir / "brief.json").write_text(brief.model_dump_json(indent=2), encoding="utf-8")
    (out_dir / "brief.md").write_text(markdown, encoding="utf-8")
    (out_dir / "transcript.json").write_text(
        json.dumps(
            {
                "scenario": "clear_request",
                "input_request": request,
                "interrupted": False,
                "questions_asked": [],
                "user_answers": [],
                "deduplicated_postings_analyzed": len(result.get("postings") or []),
                "retries_used": result.get("retry_count", 0),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Saved clear sample to {out_dir}/")


async def run_ambiguous_sample(graph, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    config = {"configurable": {"thread_id": "sample-ambiguous-engineer-tx"}}
    request = "Engineer, Texas"

    print(f"[2/2] Running ambiguous request: '{request}' ...")
    paused = await graph.ainvoke({"raw_request": request}, config=config)
    assert "__interrupt__" in paused, "Expected ambiguous request to pause via interrupt()!"

    interrupt_payload = paused["__interrupt__"][0].value
    questions = interrupt_payload.get("questions") or []
    print("Agent paused with clarifying questions:", questions)

    # Simulated realistic CSM follow-up answers
    simulated_answers = [
        "Senior Backend Software Engineer (Python / Cloud)",
        "Austin, Texas (open to hybrid)",
    ][: max(1, len(questions))]

    resumed = await graph.ainvoke(Command(resume=simulated_answers), config=config)
    assert "__interrupt__" not in resumed

    brief = resumed["market_brief"]
    markdown = resumed["brief_markdown"]

    (out_dir / "brief.json").write_text(brief.model_dump_json(indent=2), encoding="utf-8")
    (out_dir / "brief.md").write_text(markdown, encoding="utf-8")
    (out_dir / "transcript.json").write_text(
        json.dumps(
            {
                "scenario": "ambiguous_request_with_hitl",
                "input_request": request,
                "interrupted": True,
                "questions_asked": questions,
                "user_answers": simulated_answers,
                "deduplicated_postings_analyzed": len(resumed.get("postings") or []),
                "retries_used": resumed.get("retry_count", 0),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Saved ambiguous sample to {out_dir}/")

# for the checkpoint serde, we need to allow the specific modules that contain our Pydantic models
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
CHECKPOINT_SERDE = JsonPlusSerializer(
    allowed_msgpack_modules=[
        ("src.schemas.job", "SearchPlan"),
        ("src.schemas.job", "NormalizedJob"),
        ("src.schemas.brief", "MarketBrief"),
    ]
)

async def main() -> None:
    db_path = Path("data/samples_checkpoints.db")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    async with AsyncSqliteSaver.from_conn_string(str(db_path)) as checkpointer:
        checkpointer.serde = CHECKPOINT_SERDE
        graph = build_scout_graph(checkpointer=checkpointer)
        await run_clear_sample(graph, Path("samples/01_clear_data_analyst_bangalore"))
        await run_ambiguous_sample(graph, Path("samples/02_ambiguous_engineer_texas"))


if __name__ == "__main__":
    asyncio.run(main())