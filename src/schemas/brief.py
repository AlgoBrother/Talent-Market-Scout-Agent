from typing import Literal
from pydantic import BaseModel, Field

ConfidenceLevel = Literal["High", "Medium", "Low"]
HiringOutlookLabel = Literal["Favourable", "Competitive", "Hard to fill"]


class MarketInsight(BaseModel):
    claim: str = Field(description="Specific, data-backed market finding.")
    confidence: ConfidenceLevel = Field(
        description="High, Medium, or Low based on deterministic evidence thresholds."
    )
    supporting_postings_count: int = Field(
        ge=0,
        description="Exact number of analyzed postings backing this claim.",
    )
    evidence_note: str = Field(
        description="Traceable provenance (e.g., '18 of 42 postings disclosed pay')."
    )


class CompensationSummary(BaseModel):
    currency: str
    period: Literal["annual"] = "annual"
    disclosed_count: int
    total_postings: int
    disclosure_rate_pct: float
    min_salary: float | None = None
    p25_salary: float | None = None
    median_salary: float | None = None
    p75_salary: float | None = None
    max_salary: float | None = None
    note: str = ""


class SkillFrequency(BaseModel):
    skill: str
    posting_count: int
    share_pct: float


class HiringRecommendations(BaseModel):
    suggested_job_title: str
    recommended_salary_band: str
    top_skills_to_lead_with: list[str] = Field(min_length=1, max_length=8)
    sourcing_advice: str


class RunNotes(BaseModel):
    clarifying_questions_asked: list[str] = Field(default_factory=list)
    user_answers: list[str] = Field(default_factory=list)
    total_raw_fetched: int
    total_deduplicated_analyzed: int
    search_retries_used: int
    assumptions_and_caveats: list[str] = Field(default_factory=list)


class MarketBrief(BaseModel):
    """Final structured deliverable produced by the Talent Market Scout Agent."""
    role: str
    location: str
    summary: str = Field(
        description="2-3 concise sentences summarizing demand, pay, and competition."
    )
    hiring_outlook: HiringOutlookLabel
    hiring_outlook_reason: str = Field(
        description="Exactly one clear sentence justifying the hiring outlook."
    )
    demand_metrics: dict[str, str | int | float | list[str]]
    compensation: CompensationSummary
    top_skills: list[SkillFrequency]
    insights: list[MarketInsight] = Field(min_length=3, max_length=7)
    recommendations: HiringRecommendations
    run_notes: RunNotes