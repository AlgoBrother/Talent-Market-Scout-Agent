from src.analysis.metrics import compute_deterministic_market_stats
from src.schemas.job import NormalizedJob


def test_skill_variant_deduplication_per_posting() -> None:
    jobs = [
        NormalizedJob(
            job_id="1",
            source="adzuna",
            title="Backend Engineer",
            company="Alpha",
            location="Bangalore",
            salary_min_annual=1200000,
            salary_max_annual=1600000,
            salary_disclosed=True,
            # Mentions Postgres AND PostgreSQL in same job -> must count ONCE
            description_snippet="Need Postgres, PostgreSQL, Python, and k8s experience.",
        ),
        NormalizedJob(
            job_id="2",
            source="adzuna",
            title="Data Engineer",
            company="Beta",
            location="Bangalore",
            salary_min_annual=1800000,
            salary_max_annual=2200000,
            salary_disclosed=True,
            description_snippet="Strong PostgreSQL, SQL, and Docker skills required.",
        ),
        NormalizedJob(
            job_id="3",
            source="adzuna",
            title="Software Engineer",
            company="Alpha",
            location="Bangalore",
            salary_disclosed=False,
            description_snippet="Looking for Python and AWS.",
        ),
    ]

    stats = compute_deterministic_market_stats(jobs, target_currency="INR")
    skills_by_name = {s["skill"]: s for s in stats["top_skills"]}

    assert skills_by_name["PostgreSQL"]["posting_count"] == 2
    assert skills_by_name["PostgreSQL"]["share_pct"] == 66.7
    assert skills_by_name["Python"]["posting_count"] == 2
    assert skills_by_name["Kubernetes"]["posting_count"] == 1
    assert stats["compensation"]["disclosed_count"] == 2
    assert stats["compensation"]["disclosure_rate_pct"] == 66.7
    assert stats["compensation"]["median_salary"] == 1700000.0
    assert stats["top_employers"][0] == {"company": "Alpha", "openings": 2}


def test_handles_zero_disclosed_salaries_gracefully() -> None:
    jobs = [
        NormalizedJob(
            job_id="10",
            source="arbeitnow",
            title="Rust Developer",
            company="Gamma",
            location="Remote",
            salary_disclosed=False,
            description_snippet="Rust and Linux systems programming.",
        )
    ]
    stats = compute_deterministic_market_stats(jobs, target_currency="EUR")
    assert stats["compensation"]["disclosed_count"] == 0
    assert stats["compensation"]["median_salary"] is None
    assert stats["confidence_rubric"]["compensation_confidence"] == "Low"