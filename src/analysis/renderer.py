from src.schemas.brief import MarketBrief


def render_brief_markdown(brief: MarketBrief) -> str:
    """Render a validated MarketBrief Pydantic object into clean, client-ready Markdown."""
    comp = brief.compensation
    lines: list[str] = [
        f"# Talent Market Brief: {brief.role} ({brief.location})",
        "",
        f"**Hiring Outlook:** `{brief.hiring_outlook}` — {brief.hiring_outlook_reason}",
        "",
        "## Executive Summary",
        brief.summary,
        "",
        "## Key Market Insights",
    ]

    for ins in brief.insights:
        lines.append(
            f"- **[{ins.confidence} Confidence | {ins.supporting_postings_count} postings]** "
            f"{ins.claim} *({ins.evidence_note})*"
        )

    lines.extend(
        [
            "",
            "## Demand & Compensation Snapshot",
            f"- **Analyzed Postings:** {brief.run_notes.total_deduplicated_analyzed} unique "
            f"(from {brief.run_notes.total_raw_fetched} raw fetched)",
        ]
    )

    top_emp = brief.demand_metrics.get("top_employers")
    if isinstance(top_emp, list) and top_emp:
        lines.append(f"- **Top Hiring Employers:** {', '.join(str(e) for e in top_emp)}")

    if comp.disclosed_count > 0 and comp.median_salary is not None:
        lines.extend(
            [
                f"- **Salary Disclosure Rate:** {comp.disclosure_rate_pct}% "
                f"({comp.disclosed_count}/{comp.total_postings} postings)",
                f"- **Median Annual Pay:** {comp.currency} {comp.median_salary:,.0f}",
                f"- **Middle 50% (IQR):** {comp.currency} {comp.p25_salary:,.0f} – "
                f"{comp.currency} {comp.p75_salary:,.0f}",
                f"- **Observed Range:** {comp.currency} {comp.min_salary:,.0f} – "
                f"{comp.currency} {comp.max_salary:,.0f}",
            ]
        )
    else:
        lines.append(f"- **Compensation:** {comp.note or 'No salary data disclosed.'}")

    lines.extend(["", "## Top Requested Skills"])
    if brief.top_skills:
        lines.append("| Skill | Postings | Share |")
        lines.append("| :--- | :---: | :---: |")
        for s in brief.top_skills:
            lines.append(f"| {s.skill} | {s.posting_count} | {s.share_pct}% |")
    else:
        lines.append("_No recurring technical skills extracted from retrieved descriptions._")

    rec = brief.recommendations
    lines.extend(
        [
            "",
            "## Actionable Hiring Recommendations",
            f"- **Suggested Job Title:** {rec.suggested_job_title}",
            f"- **Recommended Salary Band:** {rec.recommended_salary_band}",
            f"- **Lead JD Skills:** {', '.join(rec.top_skills_to_lead_with)}",
            f"- **Sourcing Strategy:** {rec.sourcing_advice}",
            "",
            "## Run Notes & Methodology",
            f"- **Search Retries Used:** {brief.run_notes.search_retries_used}",
        ]
    )

    if brief.run_notes.clarifying_questions_asked:
        lines.append("- **Clarification Dialogue:**")
        for q, a in zip(
            brief.run_notes.clarifying_questions_asked,
            brief.run_notes.user_answers,
            strict=False,
        ):
            lines.append(f"  - Q: _{q}_ → A: **{a}**")

    if brief.run_notes.assumptions_and_caveats:
        lines.append("- **Assumptions & Caveats:**")
        for note in brief.run_notes.assumptions_and_caveats:
            lines.append(f"  - {note}")

    return "\n".join(lines) + "\n"