from typing import Annotated, TypedDict
from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages
from src.schemas.brief import MarketBrief
from src.schemas.job import NormalizedJob, SearchPlan


def merge_jobs(
    existing: list[NormalizedJob], new_items: list[NormalizedJob]
) -> list[NormalizedJob]:
    """Reducer that appends newly fetched jobs while preserving prior batches."""
    if not existing:
        return list(new_items)
    seen = {job.job_id for job in existing}
    merged = list(existing)
    for item in new_items:
        if item.job_id not in seen:
            merged.append(item)
            seen.add(item.job_id)
    return merged


class ScoutState(TypedDict, total=False):
    # --- 1. Raw Intake & Clarification ---
    raw_request: str
    role: str
    location: str
    seniority: str | None
    remote_preference: str | None
    preferred_currency: str | None

    is_clear: bool
    clarifying_questions: list[str]
    clarifying_answers: list[str]
    clarification_completed: bool

    # --- 2. Search Planning & Tool-Calling Loop ---
    search_plan: SearchPlan | None
    messages: Annotated[list[BaseMessage], add_messages]
    retry_count: int
    broadening_history: list[str]
    api_errors: list[str]

    # --- 3. Collected & Deduplicated Postings ---
    raw_fetched_count: int
    postings: Annotated[list[NormalizedJob], merge_jobs]

    # --- 4. Deterministic + Batched LLM Analysis ---
    deterministic_stats: dict
    batch_summaries: list[str]

    # --- 5. Final Deliverables ---
    market_brief: MarketBrief | None
    brief_markdown: str