import html
import re
from datetime import datetime, timezone
import httpx
from langchain_core.tools import tool
from src.config import get_settings
from src.schemas.job import NormalizedJob

_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")

COUNTRY_CURRENCY_MAP = {
    "in": "INR",
    "us": "USD",
    "gb": "GBP",
    "ca": "CAD",
    "au": "AUD",
    "de": "EUR",
    "sg": "SGD",
}


def sanitize_text(raw: str | None, max_len: int = 800) -> str:
    """Strip HTML tags and collapse whitespace from untrusted external descriptions."""
    if not raw:
        return ""
    unescaped = html.unescape(raw)
    no_tags = _TAG_RE.sub(" ", unescaped)
    cleaned = _WHITESPACE_RE.sub(" ", no_tags).strip()
    return cleaned[:max_len]


def _parse_adzuna_item(item: dict, country_code: str) -> NormalizedJob:
    raw_id = str(item.get("id") or hash(item.get("redirect_url", "")))
    created_str = item.get("created")
    posted_at: datetime | None = None
    days_old: int | None = None
    if created_str:
        try:
            posted_at = datetime.fromisoformat(created_str.replace("Z", "+00:00"))
            days_old = max(0, (datetime.now(timezone.utc) - posted_at).days)
        except ValueError:
            posted_at = None

    sal_min = item.get("salary_min")
    sal_max = item.get("salary_max")
    sal_min_f = float(sal_min) if sal_min is not None else None
    sal_max_f = float(sal_max) if sal_max is not None else None

    # Adzuna returns annual figures; guard against accidental hourly values (< 500)
    if sal_min_f is not None and sal_min_f < 500:
        sal_min_f = round(sal_min_f * 2080, 2)
    if sal_max_f is not None and sal_max_f < 500:
        sal_max_f = round(sal_max_f * 2080, 2)

    disclosed = (sal_min_f is not None and sal_min_f > 0) or (
        sal_max_f is not None and sal_max_f > 0
    )

    company_obj = item.get("company") or {}
    loc_obj = item.get("location") or {}

    return NormalizedJob(
        job_id=f"adzuna:{country_code}:{raw_id}",
        source="adzuna",
        title=sanitize_text(item.get("title"), max_len=160) or "Untitled Role",
        company=sanitize_text(company_obj.get("display_name"), max_len=120) or "Undisclosed Employer",
        location=sanitize_text(loc_obj.get("display_name"), max_len=120) or country_code.upper(),
        posted_at=posted_at,
        days_old=days_old,
        salary_min_annual=sal_min_f if disclosed else None,
        salary_max_annual=sal_max_f if disclosed else None,
        currency=COUNTRY_CURRENCY_MAP.get(country_code, "USD"),
        salary_disclosed=disclosed,
        description_snippet=sanitize_text(item.get("description"), max_len=900),
        redirect_url=str(item.get("redirect_url") or ""),
    )


async def fetch_adzuna_jobs(
    query: str,
    location: str,
    country_code: str = "in",
    max_days_old: int = 30,
    results_per_page: int = 50,
    page: int = 1,
) -> tuple[list[NormalizedJob], str | None]:
    """Fetch postings from Adzuna API with explicit timeout and error capture."""
    settings = get_settings()
    if not settings.adzuna_app_id or not settings.adzuna_app_key:
        return [], "ADZUNA_APP_ID or ADZUNA_APP_KEY is not configured."

    url = f"https://api.adzuna.com/v1/api/jobs/{country_code.lower()}/search/{page}"
    params = {
        "app_id": settings.adzuna_app_id,
        "app_key": settings.adzuna_app_key,
        "what": query,
        "where": location,
        "max_days_old": max_days_old,
        "results_per_page": min(max(results_per_page, 1), 50),
        "content-type": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(url, params=params)
            if resp.status_code == 429:
                return [], "Adzuna rate limit (HTTP 429) exceeded."
            resp.raise_for_status()
            payload = resp.json()
    except httpx.TimeoutException:
        return [], f"Adzuna API timed out for query='{query}', location='{location}'."
    except httpx.HTTPError as exc:
        return [], f"Adzuna HTTP error: {exc}"

    results = payload.get("results") or []
    jobs = [_parse_adzuna_item(item, country_code.lower()) for item in results]
    return jobs, None


async def fetch_arbeitnow_fallback(query: str, location: str) -> tuple[list[NormalizedJob], str | None]:
    """Unauthenticated fallback source for European/remote tech roles when Adzuna is unavailable."""
    url = "https://www.arbeitnow.com/api/job-board-api"
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            data = resp.json().get("data") or []
    except httpx.HTTPError as exc:
        return [], f"Fallback API error: {exc}"

    q_tokens = {t.lower() for t in query.split() if len(t) > 2}
    loc_lower = location.lower()
    matched: list[NormalizedJob] = []
    for item in data:
        title = str(item.get("title") or "")
        item_loc = str(item.get("location") or "")
        if q_tokens and not any(tok in title.lower() for tok in q_tokens):
            continue
        if loc_lower and loc_lower not in {"remote", "any"} and loc_lower not in item_loc.lower():
            if not item.get("remote"):
                continue
        slug = str(item.get("slug") or hash(title))
        matched.append(
            NormalizedJob(
                job_id=f"arbeitnow:{slug}",
                source="arbeitnow",
                title=sanitize_text(title, 160),
                company=sanitize_text(item.get("company_name"), 120) or "Undisclosed",
                location=sanitize_text(item_loc, 120) or "Remote",
                currency="EUR",
                salary_disclosed=False,
                description_snippet=sanitize_text(item.get("description"), 900),
                redirect_url=str(item.get("url") or ""),
            )
        )
    return matched[:50], None


@tool
async def search_jobs_tool(
    query: str,
    location: str,
    country_code: str = "in",
    max_days_old: int = 30,
    max_results: int = 50,
) -> dict:
    """Search live job postings for a given role title and location.

    Args:
        query: Job title or role keywords (e.g., "Data Analyst").
        location: City, state, or region (e.g., "Bangalore" or "Austin, Texas").
        country_code: Two-letter Adzuna country code ("in", "us", "gb", "ca", "au", "de", "sg").
        max_days_old: Maximum age of postings in days (default 30).
        max_results: Number of postings to request (up to 50 per call).
    """
    jobs, error = await fetch_adzuna_jobs(
        query=query,
        location=location,
        country_code=country_code,
        max_days_old=max_days_old,
        results_per_page=max_results,
    )
    if error and not jobs:
        fallback_jobs, fb_err = await fetch_arbeitnow_fallback(query=query, location=location)
        if fallback_jobs:
            jobs = fallback_jobs
            error = f"{error} (Used Arbeitnow fallback: {len(fallback_jobs)} postings)"
        elif fb_err:
            error = f"{error} | {fb_err}"

    return {
        "fetched_count": len(jobs),
        "error": error,
        "jobs": [job.model_dump(mode="json") for job in jobs],
    }