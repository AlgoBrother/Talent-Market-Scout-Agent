import json
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.types import interrupt
from pydantic import BaseModel, Field

from src.agent.prompts.prompts import (
    INTAKE_SYSTEM_PROMPT,
    SEARCH_PLAN_SYSTEM_PROMPT,
    TOOL_CALL_SYSTEM_PROMPT,
    BATCH_ANALYSIS_SYSTEM_PROMPT,
    BRIEF_WRITER_SYSTEM_PROMPT,
)
from src.agent.state import ScoutState
from src.config import get_settings
from src.schemas.job import NormalizedJob, SearchPlan
from src.tools.jobs_api import search_jobs_tool


class IntakeAssessment(BaseModel):
    role: str = Field(description="Extracted role or job family.")
    location: str = Field(description="Extracted target city, state, or country.")
    seniority: str | None = Field(default=None, description="Junior, Mid, Senior, Lead, etc.")
    remote_preference: str | None = Field(default=None, description="remote, hybrid, onsite, or None.")
    preferred_currency: str | None = Field(default=None, description="3-letter currency code if specified.")
    is_clear: bool = Field(description="True if role and location are specific enough to search.")
    clarifying_questions: list[str] = Field(
        default_factory=list,
        max_length=3,
        description="1 to 3 targeted clarifying questions if is_clear is False.",
    )


def _get_llm(temperature: float = 0.0) -> ChatGoogleGenerativeAI:
    settings = get_settings()
    return ChatGoogleGenerativeAI(
        model=settings.gemini_model,
        google_api_key=settings.google_api_key,
        temperature=temperature,
    )


async def intake_node(state: ScoutState) -> dict:
    """Parse initial request and decide whether human clarification is needed."""
    llm = _get_llm().with_structured_output(IntakeAssessment)
    assessment: IntakeAssessment = await llm.ainvoke(
        [
            SystemMessage(content=INTAKE_SYSTEM_PROMPT),
            HumanMessage(content=state["raw_request"]),
        ]
    )
    questions = assessment.clarifying_questions[:3] if not assessment.is_clear else []
    return {
        "role": assessment.role,
        "location": assessment.location,
        "seniority": assessment.seniority,
        "remote_preference": assessment.remote_preference,
        "preferred_currency": assessment.preferred_currency,
        "is_clear": assessment.is_clear and len(questions) == 0,
        "clarifying_questions": questions,
        "retry_count": 0,
        "broadening_history": [],
        "api_errors": [],
        "raw_fetched_count": 0,
    }


def clarify_node(state: ScoutState) -> dict:
    """Pause the graph via interrupt() and resume with the user's answers."""
    questions = state.get("clarifying_questions") or [
        "Which specific role specialization and target city/region should we search?"
    ]
    # Graph execution halts here until Command(resume=...) is invoked on this thread_id
    user_response = interrupt(
        {
            "type": "clarification_needed",
            "questions": questions,
            "extracted_role": state.get("role", ""),
            "extracted_location": state.get("location", ""),
        }
    )

    if isinstance(user_response, list):
        answers = [str(item).strip() for item in user_response if str(item).strip()]
    elif isinstance(user_response, dict):
        answers = [f"{k}: {v}" for k, v in user_response.items() if str(v).strip()]
    else:
        answers = [str(user_response).strip()] if str(user_response).strip() else ["No additional details provided."]

    return {
        "clarifying_answers": answers,
        "clarification_completed": True,
        "is_clear": True,
    }


async def plan_search_node(state: ScoutState) -> dict:
    """Draft a structured SearchPlan incorporating any clarifying answers."""
    llm = _get_llm().with_structured_output(SearchPlan)
    context_lines = [
        f"Original request: {state['raw_request']}",
        f"Parsed role: {state.get('role')}",
        f"Parsed location: {state.get('location')}",
    ]
    if state.get("seniority"):
        context_lines.append(f"Seniority: {state['seniority']}")
    if state.get("remote_preference"):
        context_lines.append(f"Work mode: {state['remote_preference']}")
    if state.get("preferred_currency"):
        context_lines.append(f"Preferred currency: {state['preferred_currency']}")
    if state.get("clarifying_questions") and state.get("clarifying_answers"):
        context_lines.append(f"Clarifying questions asked: {state['clarifying_questions']}")
        context_lines.append(f"User answers: {state['clarifying_answers']}")

    plan: SearchPlan = await llm.ainvoke(
        [
            SystemMessage(content=SEARCH_PLAN_SYSTEM_PROMPT),
            HumanMessage(content="\n".join(context_lines)),
        ]
    )
    if state.get("preferred_currency"):
        plan.target_currency = state["preferred_currency"].upper()

    return {"search_plan": plan}


async def agent_fetch_node(state: ScoutState) -> dict:
    """Ask the tool-bound LLM to invoke `search_jobs_tool` for the current SearchPlan."""
    plan = state["search_plan"]
    assert plan is not None, "SearchPlan must exist before calling agent_fetch_node"

    llm_with_tools = _get_llm().bind_tools([search_jobs_tool])
    prompt = (
        f"Execute job search for:\n"
        f"- Primary title: {plan.primary_title}\n"
        f"- Title variants: {plan.title_variants}\n"
        f"- Location: {plan.location}\n"
        f"- Country code: {plan.country_code}\n"
        f"- Max days old: {plan.max_days_old}\n"
        f"- Target postings: {plan.target_postings}\n"
        f"Retry attempt: {state.get('retry_count', 0)}"
    )
    response = await llm_with_tools.ainvoke(
        [
            SystemMessage(content=TOOL_CALL_SYSTEM_PROMPT),
            HumanMessage(content=prompt),
        ]
    )
    return {"messages": [response]}


def collect_tool_results_node(state: ScoutState) -> dict:
    """Extract NormalizedJob records from the latest ToolMessages and update counts/errors."""
    messages = state.get("messages") or []
    new_jobs: list[NormalizedJob] = []
    errors = list(state.get("api_errors") or [])
    raw_count = state.get("raw_fetched_count", 0)

    # Walk backwards over the contiguous tail of ToolMessages from the most recent tool execution
    for msg in reversed(messages):
        if not isinstance(msg, ToolMessage):
            break
        content = msg.content
        if isinstance(content, str):
            try:
                content = json.loads(content)
            except json.JSONDecodeError:
                continue
        if isinstance(content, dict):
            if content.get("error"):
                errors.append(str(content["error"]))
            raw_items = content.get("jobs") or []
            raw_count += len(raw_items)
            for item in raw_items:
                try:
                    new_jobs.append(NormalizedJob.model_validate(item))
                except Exception:
                    continue

    return {
        "postings": new_jobs,  # Merged & deduplicated by ScoutState `merge_jobs` reducer
        "raw_fetched_count": raw_count,
        "api_errors": errors,
    }


def broaden_search_node(state: ScoutState) -> dict:
    """Widen search parameters when postings are below threshold (at most 2 retries)."""
    plan = state["search_plan"]
    assert plan is not None
    retry_num = state.get("retry_count", 0) + 1
    history = list(state.get("broadening_history") or [])

    updated_plan = plan.model_copy(deep=True)
    if retry_num == 1:
        # Retry 1: Extend recency window to 60 days and add broader role keyword
        updated_plan.max_days_old = max(updated_plan.max_days_old, 60)
        base_word = updated_plan.primary_title.split()[-1]
        if base_word not in updated_plan.title_variants:
            updated_plan.title_variants.append(base_word)
        history.append(
            f"Retry 1: Expanded recency to {updated_plan.max_days_old} days and added broader keyword '{base_word}'."
        )
    else:
        # Retry 2: Extend recency to 90 days and widen geographic scope to country/region
        updated_plan.max_days_old = 90
        if "," in updated_plan.location:
            # e.g., "Austin, Texas" -> "Texas"
            updated_plan.location = updated_plan.location.split(",")[-1].strip()
        else:
            # Widen city to country-level search
            updated_plan.location = ""
        history.append(
            f"Retry 2: Expanded recency to 90 days and widened location to '{updated_plan.location or updated_plan.country_code.upper()}'."
        )

    return {
        "search_plan": updated_plan,
        "retry_count": retry_num,
        "broadening_history": history,
    }

from src.analysis.metrics import compute_deterministic_market_stats
from src.analysis.renderer import render_brief_markdown
from src.schemas.brief import CompensationSummary, MarketBrief, RunNotes, SkillFrequency


class BatchTakeaway(BaseModel):
    notable_skills: list[str] = Field(default_factory=list, max_length=8)
    qualitative_notes: str = Field(description="2-sentence summary of role patterns in this batch.")


def _chunk_list(items: list, chunk_size: int) -> list[list]:
    return [items[i : i + chunk_size] for i in range(0, len(items), chunk_size)]


async def analyze_market_node(state: ScoutState) -> dict:
    """Compute deterministic stats across all postings and run batched LLM analysis for >200 items."""
    settings = get_settings()
    postings = state.get("postings") or []
    plan = state.get("search_plan")
    currency = plan.target_currency if plan else (state.get("preferred_currency") or "INR")

    deterministic_stats = compute_deterministic_market_stats(
        postings=postings,
        target_currency=currency,
    )

    batch_summaries: list[str] = []
    if postings:
        llm = _get_llm().with_structured_output(BatchTakeaway)
        chunks = _chunk_list(postings, settings.analysis_batch_size)
        for idx, chunk in enumerate(chunks, start=1):
            compact_lines = [
                f"- {j.title} | {j.company} | {j.location} | {j.description_snippet[:240]}"
                for j in chunk
            ]
            prompt = (
                f"Batch {idx}/{len(chunks)} ({len(chunk)} postings):\n"
                + "\n".join(compact_lines)
            )
            try:
                takeaway: BatchTakeaway = await llm.ainvoke(
                    [
                        SystemMessage(content=BATCH_ANALYSIS_SYSTEM_PROMPT),
                        HumanMessage(content=prompt),
                    ]
                )
                batch_summaries.append(
                    f"Batch {idx} ({len(chunk)} postings): {takeaway.qualitative_notes} "
                    f"(Observed skills: {', '.join(takeaway.notable_skills)})"
                )
            except Exception as exc:
                batch_summaries.append(f"Batch {idx} qualitative summary skipped due to LLM error: {exc}")

    return {
        "deterministic_stats": deterministic_stats,
        "batch_summaries": batch_summaries,
    }


async def write_brief_node(state: ScoutState) -> dict:
    """Synthesize the final Pydantic MarketBrief and render Markdown output."""
    stats = state.get("deterministic_stats") or {}
    postings = state.get("postings") or []
    role = state.get("role") or "Target Role"
    location = state.get("location") or "Target Location"

    caveats: list[str] = []
    if state.get("retry_count", 0) > 0:
        caveats.append(
            f"Initial search returned fewer than minimum postings; broadened search "
            f"{state['retry_count']} time(s): {'; '.join(state.get('broadening_history') or [])}"
        )
    if len(postings) < 10:
        caveats.append(
            f"Small sample warning: only {len(postings)} unique postings were available; treat conclusions as directional."
        )
    if state.get("api_errors"):
        caveats.append(f"API notices encountered during collection: {'; '.join(state['api_errors'])}")

    llm = _get_llm(temperature=0.1).with_structured_output(MarketBrief)
    payload = {
        "role": role,
        "location": location,
        "deterministic_stats": stats,
        "batch_summaries": state.get("batch_summaries") or [],
        "clarifying_questions_asked": state.get("clarifying_questions") or [],
        "user_answers": state.get("clarifying_answers") or [],
        "total_raw_fetched": state.get("raw_fetched_count", len(postings)),
        "total_deduplicated_analyzed": len(postings),
        "search_retries_used": state.get("retry_count", 0),
        "required_caveats": caveats,
    }

    brief: MarketBrief = await llm.ainvoke(
        [
            SystemMessage(content=BRIEF_WRITER_SYSTEM_PROMPT),
            HumanMessage(content=json.dumps(payload, indent=2)),
        ]
    )

    # Enforce deterministic integrity on exact numeric fields even if LLM drifts
    brief.role = role
    brief.location = location
    if stats.get("compensation"):
        brief.compensation = CompensationSummary.model_validate(stats["compensation"])
    if stats.get("top_skills") is not None:
        brief.top_skills = [SkillFrequency.model_validate(s) for s in stats["top_skills"]]
    brief.run_notes = RunNotes(
        clarifying_questions_asked=state.get("clarifying_questions") or [],
        user_answers=state.get("clarifying_answers") or [],
        total_raw_fetched=state.get("raw_fetched_count", len(postings)),
        total_deduplicated_analyzed=len(postings),
        search_retries_used=state.get("retry_count", 0),
        assumptions_and_caveats=list(dict.fromkeys(caveats + brief.run_notes.assumptions_and_caveats)),
    )

    markdown = render_brief_markdown(brief)
    return {
        "market_brief": brief,
        "brief_markdown": markdown,
    }