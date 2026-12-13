from src.agent.state import merge_jobs
from src.schemas.brief import (
    CompensationSummary,
    HiringRecommendations,
    MarketBrief,
    MarketInsight,
    RunNotes,
    SkillFrequency,
)
from src.schemas.job import NormalizedJob, SearchPlan


def test_merge_jobs_deduplicates_by_job_id() -> None:
    j1 = NormalizedJob(job_id="adzuna:1", source="adzuna", title="Data Analyst", company="Acme", location="Bangalore")
    j2 = NormalizedJob(job_id="adzuna:1", source="adzuna", title="Data Analyst", company="Acme", location="Bangalore")
    j3 = NormalizedJob(job_id="adzuna:2", source="adzuna", title="BI Analyst", company="Beta", location="Bangalore")

    merged = merge_jobs([j1], [j2, j3])
    assert len(merged) == 2
    assert [j.job_id for j in merged] == ["adzuna:1", "adzuna:2"]


def test_market_brief_roundtrip_json() -> None:
    brief = MarketBrief(
        role="Data Analyst",
        location="Bangalore",
        summary="Strong demand across fintech and SaaS firms in Bangalore. Salaries cluster around 8–14 LPA.",
        hiring_outlook="Competitive",
        hiring_outlook_reason="High employer demand for SQL and Python analysts creates fierce competition for mid-level talent.",
        demand_metrics={"total_postings": 42, "top_employers": ["Acme", "Beta"]},
        compensation=CompensationSummary(
            currency="INR",
            disclosed_count=15,
            total_postings=42,
            disclosure_rate_pct=35.7,
            median_salary=1100000.0,
        ),
        top_skills=[SkillFrequency(skill="SQL", posting_count=36, share_pct=85.7)],
        insights=[
            MarketInsight(
                claim="SQL is required in over 85% of postings.",
                confidence="High",
                supporting_postings_count=36,
                evidence_note="36 of 42 deduplicated postings explicitly mention SQL.",
            ),
            MarketInsight(
                claim="Salary transparency is moderate at 35.7%.",
                confidence="Medium",
                supporting_postings_count=15,
                evidence_note="15 of 42 postings included compensation figures.",
            ),
            MarketInsight(
                claim="Hybrid work arrangements appear in roughly a third of listings.",
                confidence="Medium",
                supporting_postings_count=14,
                evidence_note="14 of 42 postings mention hybrid scheduling.",
            ),
        ],
        recommendations=HiringRecommendations(
            suggested_job_title="Senior Data Analyst (SQL & Python)",
            recommended_salary_band="INR 9,50,000 – 14,50,000 / year",
            top_skills_to_lead_with=["SQL", "Python", "Power BI"],
            sourcing_advice="Lead with compensation range to stand out among the 64% of listings hiding pay.",
        ),
        run_notes=RunNotes(
            total_raw_fetched=50,
            total_deduplicated_analyzed=42,
            search_retries_used=0,
        ),
    )
    payload = brief.model_dump_json()
    restored = MarketBrief.model_validate_json(payload)
    assert restored.hiring_outlook == "Competitive"
    assert restored.insights[0].confidence == "High"