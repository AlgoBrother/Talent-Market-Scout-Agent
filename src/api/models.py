from typing import Literal
from pydantic import BaseModel, Field
from src.schemas.brief import MarketBrief


class StartRunRequest(BaseModel):
    request: str = Field(
        min_length=3,
        max_length=1000,
        description="Natural-language hiring request, e.g. 'Data Analyst, Bangalore' or 'Engineer, Texas'.",
    )
    thread_id: str | None = Field(
        default=None,
        description="Optional custom thread identifier; auto-generated UUID if omitted.",
    )


class ResumeRunRequest(BaseModel):
    answers: list[str] = Field(
        min_length=1,
        description="Answers corresponding to the clarifying questions raised during interrupt().",
    )


class RunResponse(BaseModel):
    thread_id: str
    status: Literal["interrupted", "completed", "in_progress"]
    role: str | None = None
    location: str | None = None
    clarifying_questions: list[str] = Field(default_factory=list)
    market_brief: MarketBrief | None = None
    brief_markdown: str | None = None