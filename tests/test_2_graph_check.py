from unittest.mock import AsyncMock, patch
import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from src.agent.graph import build_scout_graph
from src.agent.nodes import IntakeAssessment
from src.schemas.job import NormalizedJob, SearchPlan


@pytest.mark.asyncio
async def test_interrupt_and_resume_on_ambiguous_request() -> None:
    checkpointer = MemorySaver()
    graph = build_scout_graph(checkpointer=checkpointer)
    config = {"configurable": {"thread_id": "test-thread-ambiguous"}}

    fake_intake = IntakeAssessment(
        role="Engineer",
        location="Texas",
        is_clear=False,
        clarifying_questions=[
            "Which engineering discipline (e.g., Software, Mechanical, Civil)?",
            "Do you want Austin, Dallas, Houston, or statewide Texas?",
        ],
    )
    fake_plan = SearchPlan(
        primary_title="Software Engineer",
        title_variants=["Backend Engineer"],
        location="Austin, Texas",
        country_code="us",
        target_currency="USD",
    )
    fake_ai_msg = AIMessage(
        content="",
        tool_calls=[
            {
                "name": "search_jobs_tool",
                "args": {"query": "Software Engineer", "location": "Austin, Texas", "country_code": "us"},
                "id": "call_1",
            }
        ],
    )
    fake_jobs = [
        NormalizedJob(
            job_id=f"adzuna:us:{i}",
            source="adzuna",
            title="Software Engineer",
            company=f"Company {i}",
            location="Austin, TX",
            currency="USD",
            salary_disclosed=False,
        )
        for i in range(15)
    ]

    with (
        patch("src.agent.nodes.intake_node", new=AsyncMock(return_value={
            "role": fake_intake.role,
            "location": fake_intake.location,
            "is_clear": False,
            "clarifying_questions": fake_intake.clarifying_questions,
            "retry_count": 0,
            "broadening_history": [],
            "api_errors": [],
            "raw_fetched_count": 0,
        })),
        patch("src.agent.nodes.plan_search_node", new=AsyncMock(return_value={"search_plan": fake_plan})),
        patch("src.agent.nodes.agent_fetch_node", new=AsyncMock(return_value={"messages": [fake_ai_msg]})),
        patch("src.tools.jobs_api.fetch_adzuna_jobs", new=AsyncMock(return_value=(fake_jobs, None))),
    ):
        first_result = await graph.ainvoke({"raw_request": "Engineer, Texas"}, config=config)
        assert "__interrupt__" in first_result
        interrupt_payload = first_result["__interrupt__"][0].value
        assert interrupt_payload["type"] == "clarification_needed"
        assert len(interrupt_payload["questions"]) == 2

        resumed = await graph.ainvoke(
            Command(resume=["Software Engineer", "Austin, Texas"]),
            config=config,
        )
        assert "__interrupt__" not in resumed
        assert resumed["clarification_completed"] is True
        assert len(resumed["postings"]) == 15
        assert resumed["retry_count"] == 0


@pytest.mark.asyncio
async def test_retry_cap_at_most_two_broadening_attempts() -> None:
    checkpointer = MemorySaver()
    graph = build_scout_graph(checkpointer=checkpointer)
    config = {"configurable": {"thread_id": "test-thread-sparse"}}

    fake_plan = SearchPlan(
        primary_title="Quantum Rust Compiler Architect",
        title_variants=[],
        location="Shimla",
        country_code="in",
    )
    fake_ai_msg = AIMessage(
        content="",
        tool_calls=[
            {
                "name": "search_jobs_tool",
                "args": {"query": "Quantum Rust Compiler Architect", "location": "Shimla", "country_code": "in"},
                "id": "call_sparse",
            }
        ],
    )
    sparse_jobs = [
        NormalizedJob(job_id="adzuna:in:1", source="adzuna", title="Rust Dev", company="A", location="Shimla"),
        NormalizedJob(job_id="adzuna:in:2", source="adzuna", title="Systems Eng", company="B", location="Shimla"),
    ]

    with (
        patch("src.agent.nodes.intake_node", new=AsyncMock(return_value={
            "role": "Quantum Rust Compiler Architect",
            "location": "Shimla",
            "is_clear": True,
            "clarifying_questions": [],
            "retry_count": 0,
            "broadening_history": [],
            "api_errors": [],
            "raw_fetched_count": 0,
        })),
        patch("src.agent.nodes.plan_search_node", new=AsyncMock(return_value={"search_plan": fake_plan})),
        patch("src.agent.nodes.agent_fetch_node", new=AsyncMock(return_value={"messages": [fake_ai_msg]})),
        patch("src.tools.jobs_api.fetch_adzuna_jobs", new=AsyncMock(return_value=(sparse_jobs, None))),
    ):
        final_state = await graph.ainvoke({"raw_request": "Quantum Rust Compiler Architect, Shimla"}, config=config)
        assert final_state["retry_count"] == 2
        assert len(final_state["broadening_history"]) == 2
        assert len(final_state["postings"]) == 2