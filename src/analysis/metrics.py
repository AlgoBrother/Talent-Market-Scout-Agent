import re
import statistics
from collections import Counter
from src.schemas.brief import CompensationSummary, ConfidenceLevel, SkillFrequency
from src.schemas.job import NormalizedJob

# Canonical skill map: maps lowercase aliases/variants -> canonical display name
SKILL_ALIASES: dict[str, str] = {
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "mysql": "MySQL",
    "sql": "SQL",
    "nosql": "NoSQL",
    "mongodb": "MongoDB",
    "redis": "Redis",
    "python": "Python",
    "r": "R",
    "java": "Java",
    "c++": "C++",
    "c#": "C#",
    "golang": "Go",
    "go": "Go",
    "rust": "Rust",
    "typescript": "TypeScript",
    "ts": "TypeScript",
    "javascript": "JavaScript",
    "js": "JavaScript",
    "react": "React",
    "reactjs": "React",
    "react.js": "React",
    "node": "Node.js",
    "nodejs": "Node.js",
    "node.js": "Node.js",
    "fastapi": "FastAPI",
    "django": "Django",
    "flask": "Flask",
    "aws": "AWS",
    "amazon web services": "AWS",
    "gcp": "GCP",
    "google cloud": "GCP",
    "azure": "Azure",
    "docker": "Docker",
    "kubernetes": "Kubernetes",
    "k8s": "Kubernetes",
    "terraform": "Terraform",
    "git": "Git",
    "linux": "Linux",
    "spark": "Apache Spark",
    "pyspark": "Apache Spark",
    "kafka": "Apache Kafka",
    "airflow": "Apache Airflow",
    "dbt": "dbt",
    "snowflake": "Snowflake",
    "bigquery": "BigQuery",
    "tableau": "Tableau",
    "power bi": "Power BI",
    "powerbi": "Power BI",
    "excel": "Excel",
    "pandas": "Pandas",
    "numpy": "NumPy",
    "scikit-learn": "Scikit-learn",
    "sklearn": "Scikit-learn",
    "pytorch": "PyTorch",
    "tensorflow": "TensorFlow",
    "langchain": "LangChain",
    "langgraph": "LangGraph",
    "llm": "LLMs",
    "llms": "LLMs",
    "rag": "RAG",
    "machine learning": "Machine Learning",
    "deep learning": "Deep Learning",
    "nlp": "NLP",
    "ci/cd": "CI/CD",
    "graphql": "GraphQL",
    "rest api": "REST APIs",
    "restful": "REST APIs",
}

# Precompile whole-word/symbol boundary regexes for deterministic extraction
_SKILL_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(rf"(?<![A-Za-z0-9_]){re.escape(alias)}(?![A-Za-z0-9_])", re.IGNORECASE),
        canonical,
    )
    for alias, canonical in sorted(SKILL_ALIASES.items(), key=lambda kv: -len(kv[0]))
]


def canonicalize_skill(raw_skill: str) -> str:
    cleaned = raw_skill.strip()
    lower = cleaned.lower()
    if lower in SKILL_ALIASES:
        return SKILL_ALIASES[lower]
    return cleaned


def extract_skills_from_text(text: str) -> set[str]:
    """Return a deduplicated set of canonical skills found in a single posting."""
    found: set[str] = set()
    for pattern, canonical in _SKILL_PATTERNS:
        if pattern.search(text):
            found.add(canonical)
    return found


def compute_compensation_summary(
    postings: list[NormalizedJob], target_currency: str
) -> CompensationSummary:
    """Compute annual salary distribution deterministically across disclosed postings."""
    total = len(postings)
    midpoints: list[float] = []

    for job in postings:
        if not job.salary_disclosed:
            continue
        low = job.salary_min_annual
        high = job.salary_max_annual
        if low is not None and high is not None and low > 0 and high > 0:
            midpoints.append((low + high) / 2.0)
        elif low is not None and low > 0:
            midpoints.append(low)
        elif high is not None and high > 0:
            midpoints.append(high)

    disclosed = len(midpoints)
    disclosure_rate = round((disclosed / total) * 100.0, 1) if total > 0 else 0.0

    if disclosed == 0:
        return CompensationSummary(
            currency=target_currency,
            disclosed_count=0,
            total_postings=total,
            disclosure_rate_pct=0.0,
            note="No salary figures were disclosed in the retrieved postings.",
        )

    midpoints.sort()
    median_val = round(statistics.median(midpoints), 2)
    min_val = round(midpoints[0], 2)
    max_val = round(midpoints[-1], 2)

    if disclosed >= 4:
        q1, _, q3 = statistics.quantiles(midpoints, n=4, method="inclusive")
        p25_val = round(q1, 2)
        p75_val = round(q3, 2)
        note = f"Computed from {disclosed} postings disclosing annual pay ({disclosure_rate}% of sample)."
    else:
        p25_val = min_val
        p75_val = max_val
        note = (
            f"Thin pay sample: only {disclosed} of {total} postings disclosed salary; "
            "quartiles fall back to observed min/max."
        )

    return CompensationSummary(
        currency=target_currency,
        disclosed_count=disclosed,
        total_postings=total,
        disclosure_rate_pct=disclosure_rate,
        min_salary=min_val,
        p25_salary=p25_val,
        median_salary=median_val,
        p75_salary=p75_val,
        max_salary=max_val,
        note=note,
    )


def determine_confidence_thresholds(total_postings: int, disclosed_pay_count: int) -> dict[str, ConfidenceLevel]:
    """Deterministic confidence rubric used to tag market insights."""
    if total_postings >= 25:
        demand_conf: ConfidenceLevel = "High"
    elif total_postings >= 10:
        demand_conf = "Medium"
    else:
        demand_conf = "Low"

    if disclosed_pay_count >= 12:
        pay_conf: ConfidenceLevel = "High"
    elif disclosed_pay_count >= 4:
        pay_conf = "Medium"
    else:
        pay_conf = "Low"

    return {
        "demand_confidence": demand_conf,
        "compensation_confidence": pay_conf,
        "skills_confidence": demand_conf,
    }


def compute_deterministic_market_stats(
    postings: list[NormalizedJob],
    target_currency: str,
    llm_extra_skills_per_job: dict[str, list[str]] | None = None,
) -> dict:
    """Aggregate demand, employers, recency, compensation, and per-posting skill frequencies."""
    total = len(postings)
    company_counts: Counter[str] = Counter()
    skill_posting_counts: Counter[str] = Counter()
    posted_last_7d = 0
    posted_last_30d = 0
    known_dates = 0

    for job in postings:
        if job.company and job.company.lower() != "undisclosed employer":
            company_counts[job.company] += 1

        if job.days_old is not None:
            known_dates += 1
            if job.days_old <= 7:
                posted_last_7d += 1
            if job.days_old <= 30:
                posted_last_30d += 1

        # Count each canonical skill at most ONCE per posting
        job_skills = extract_skills_from_text(f"{job.title} {job.description_snippet}")
        if llm_extra_skills_per_job and job.job_id in llm_extra_skills_per_job:
            for raw_s in llm_extra_skills_per_job[job.job_id]:
                canon = canonicalize_skill(raw_s)
                if canon:
                    job_skills.add(canon)

        for skill in job_skills:
            skill_posting_counts[skill] += 1

    top_employers = [
        {"company": comp, "openings": cnt}
        for comp, cnt in company_counts.most_common(6)
    ]

    top_skills = [
        SkillFrequency(
            skill=skill,
            posting_count=cnt,
            share_pct=round((cnt / total) * 100.0, 1) if total > 0 else 0.0,
        )
        for skill, cnt in skill_posting_counts.most_common(12)
    ]

    comp_summary = compute_compensation_summary(postings, target_currency)
    confidence_map = determine_confidence_thresholds(total, comp_summary.disclosed_count)

    return {
        "total_deduplicated_postings": total,
        "known_dates_count": known_dates,
        "posted_last_7_days": posted_last_7d,
        "posted_last_30_days": posted_last_30d,
        "top_employers": top_employers,
        "compensation": comp_summary.model_dump(mode="json"),
        "top_skills": [s.model_dump(mode="json") for s in top_skills],
        "confidence_rubric": confidence_map,
    }