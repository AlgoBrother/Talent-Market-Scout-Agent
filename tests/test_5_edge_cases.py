from unittest.mock import AsyncMock, MagicMock, patch
import httpx
import pytest
import respx

from src.agent.nodes import analyze_market_node, clarify_node
from src.schemas.job import NormalizedJob, SearchPlan
from src.tools.jobs_api import _parse_adzuna_item, fetch_adzuna_jobs


def test_hourly_salary_normalized_to_annual() -> None:
    raw_item = {
        "id": "999",
        "title": "Contract Python Developer",
        "company": {"display_name": "Acme Staffing"},
        "location": {"display_name": "Austin, TX"},
        "salary_min": 50.0,   # $50/hr -> $104,000/yr
        "salary_max": 65.0,   # $65/hr -> $135,200/yr
        "description": "Python and FastAPI contract role.",
    }
    job = _parse_adzuna_item(raw_item, country_code="us")
    assert job.salary_disclosed is True
    assert job.salary_min_annual == 104000.0
    assert job.salary_max_annual == 135200.0
    assert job.currency == "USD"


@pytest.mark.asyncio
@respx.mock
async def test_adzuna_rate_limit_and_timeout_handled_gracefully(monkeypatch) -> None:
    monkeypatch.setenv("ADZUNA_APP_ID", "demo_id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "demo_key")
    from src.config import get_settings
    get_settings.cache_clear()

    # 1. Simulate HTTP 429 Rate Limit
    respx.get("https://api.adzuna.com/v1/api/jobs/in/search/1").mock(
        return_value=httpx.Response(429, json={"error": "rate limit"})
    )
    jobs_429, err_429 = await fetch_adzuna_jobs("Data Analyst", "Bangalore", "in")
    assert jobs_429 == []
    assert err_429 is not None and "429" in err_429

    # 2. Simulate Network Timeout
    respx.get("https://api.adzuna.com/v1/api/jobs/in/search/1").mock(
        side_effect=httpx.ReadTimeout("timed out")
    )
    jobs_to, err_to = await fetch_adzuna_jobs("Data Analyst", "Bangalore", "in")
    assert jobs_to == []
    assert err_to is not None and "timed out" in err_to.lower()

    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_over_200_postings_splits_into_batches_and_survives_malformed_llm_batch() -> None:
    # Create 240 unique postings -> with batch_size=150, expects 2 batches (150 + 90)
    postings = [
        NormalizedJob(
            job_id=f"adzuna:in:{i}",
            source="adzuna",
            title="Data Analyst",
            company=f"Firm {i % 15}",
            location="Bangalore",
            salary_min_annual=900000.0 + (i * 1000),
            salary_max_annual=1300000.0 + (i * 1000),
            currency="INR",
            salary_disclosed=True,
            description_snippet="SQL, Python, and Tableau experience required.",
        )
        for i in range(240)
    ]

    state = {
        "postings": postings,
        "search_plan": SearchPlan(
            primary_title="Data Analyst",
            location="Bangalore",
            country_code="in",
            target_currency="INR",
        ),
    }

    # First batch succeeds, second batch simulates malformed LLM output exception
    mock_takeaway = MagicMock(notable_skills=["Looker", "BigQuery"], qualitative_notes="Strong fintech hiring.")
    mock_structured_llm = MagicMock()
    mock_structured_llm.ainvoke = AsyncMock(
        side_effect=[mock_takeaway, ValueError("Malformed JSON from model")]
    )
    mock_base_llm = MagicMock()
    mock_base_llm.with_structured_output.return_value = mock_structured_llm

    with patch("src.agent.nodes._get_llm", return_value=mock_base_llm):
        result = await analyze_market_node(state)

    assert result["deterministic_stats"]["total_deduplicated_postings"] == 240
    assert len(result["batch_summaries"]) == 2
    assert "Batch 1 (150 postings)" in result["batch_summaries"][0]
    assert "skipped due to LLM error" in result["batch_summaries"][1]


def test_vague_clarification_answer_still_marks_completed() -> None:
    state = {
        "role": "Engineer",
        "location": "Texas",
        "clarifying_questions": ["Which engineering discipline?", "Which city in Texas?"],
    }
    with patch(
        "src.agent.nodes.interrupt",
        return_value=["Any engineering role, anywhere in Texas"],
    ):
        out = clarify_node(state)

    assert out["clarification_completed"] is True
    assert out["is_clear"] is True
    assert out["clarifying_answers"] == ["Any engineering role, anywhere in Texas"]