from unittest.mock import AsyncMock
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from src.agent.state import ScoutState
from src.api.app import app
from src.schemas.brief import (
    CompensationSummary,
    HiringRecommendations,
    MarketBrief,
    MarketInsight,
    RunNotes,
    SkillFrequency,
)


def _build_stub_graph():
    """Minimal compiled graph with real interrupt()/Command(resume=...) for fast HTTP testing."""
    def stub_intake(state: ScoutState) -> dict:
        if "texas" in state["raw_request"].lower():
            return {"role": "Engineer", "location": "Texas", "is_clear": False, "clarifying_questions": ["Which engineering field?", "Which Texas city?"]}
        return {"role": "Data Analyst", "location": "Bangalore", "is_clear": True, "clarifying_questions": []}

    def route(state: ScoutState) -> str:
        return "clarify" if not state.get("is_clear") else "finish"

    def stub_clarify(state: ScoutState) -> dict:
        ans = interrupt({"questions": state["clarifying_questions"]})
        return {"clarifying_answers": ans, "is_clear": True}

    def stub_finish(state: ScoutState) -> dict:
        brief = MarketBrief(
            role=state.get("role", "Role"),
            location=state.get("location", "Location"),
            summary="Healthy market demand with competitive pay.",
            hiring_outlook="Competitive",
            hiring_outlook_reason="Multiple employers compete for experienced candidates.",
            demand_metrics={"total_postings": 20},
            compensation=CompensationSummary(currency="USD", disclosed_count=10, total_postings=20, disclosure_rate_pct=50.0, median_salary=120000.0),
            top_skills=[SkillFrequency(skill="Python", posting_count=15, share_pct=75.0)],
            insights=[
                MarketInsight(claim="Python appears in 75% of postings.", confidence="Medium", supporting_postings_count=15, evidence_note="15 of 20 postings."),
                MarketInsight(claim="Half of postings disclose compensation.", confidence="Medium", supporting_postings_count=10, evidence_note="10 of 20 postings."),
                MarketInsight(claim="Demand is steady across local tech firms.", confidence="Medium", supporting_postings_count=20, evidence_note="20 deduplicated listings."),
            ],
            recommendations=HiringRecommendations(
                suggested_job_title="Senior Software Engineer",
                recommended_salary_band="USD 110,000 – 135,000 / year",
                top_skills_to_lead_with=["Python", "SQL"],
                sourcing_advice="Include pay range upfront.",
            ),
            run_notes=RunNotes(
                clarifying_questions_asked=state.get("clarifying_questions") or [],
                user_answers=state.get("clarifying_answers") or [],
                total_raw_fetched=20,
                total_deduplicated_analyzed=20,
                search_retries_used=0,
            ),
        )
        return {"market_brief": brief, "brief_markdown": "# Market Brief\nCompleted."}

    g = StateGraph(ScoutState)
    g.add_node("intake", stub_intake)
    g.add_node("clarify", stub_clarify)
    g.add_node("finish", stub_finish)
    g.add_edge(START, "intake")
    g.add_conditional_edges("intake", route, {"clarify": "clarify", "finish": "finish"})
    g.add_edge("clarify", "finish")
    g.add_edge("finish", END)
    return g.compile(checkpointer=MemorySaver())


def test_api_interrupt_resume_and_status_lifecycle(monkeypatch) -> None:
    monkeypatch.setattr("src.api.app.build_scout_graph", lambda checkpointer=None: _build_stub_graph())

    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        # 1. Ambiguous request -> interrupted
        res1 = client.post("/runs", json={"request": "Engineer, Texas"})
        assert res1.status_code == 200
        body1 = res1.json()
        assert body1["status"] == "interrupted"
        assert len(body1["clarifying_questions"]) == 2
        tid = body1["thread_id"]

        # 2. Resume on same thread_id -> completed
        res2 = client.post(f"/runs/{tid}/resume", json={"answers": ["Software Engineer", "Austin"]})
        assert res2.status_code == 200
        body2 = res2.json()
        assert body2["status"] == "completed"
        assert body2["market_brief"]["hiring_outlook"] == "Competitive"

        # 3. Subsequent GET retrieves persisted completed report
        res3 = client.get(f"/runs/{tid}")
        assert res3.status_code == 200
        assert res3.json()["status"] == "completed"