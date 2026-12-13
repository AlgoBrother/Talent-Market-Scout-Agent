# Talent Market Scout Agent

An agentic talent intelligence system that transforms natural-language hiring requests into structured, evidence-backed talent market briefs.

Built with **LangGraph, LangChain, FastAPI, and Pydantic v2**, the system combines autonomous tool calling, human-in-the-loop clarification, persistent workflow execution, and deterministic market analytics to generate actionable recruitment intelligence.

## Overview

Hiring requests often contain ambiguous job titles, incomplete geographic constraints, and unclear experience requirements. Traditional job searches require recruiters to manually resolve these ambiguities, collect market data, and consolidate findings.

Talent Market Scout automates this workflow through a stateful AI agent that:

- Interprets and validates natural-language hiring requirements.
- Requests human clarification when critical information is missing.
- Constructs targeted market research strategies.
- Retrieves real-world job postings through the Adzuna API.
- Dynamically broadens searches when insufficient evidence is available.
- Computes salary distributions and skill-demand statistics.
- Generates structured JSON and client-ready Markdown reports.

## Technology Stack

| Technology | Responsibility |
|---|---|
| Python | Core application and analytics |
| LangGraph | Stateful agent orchestration |
| LangChain | LLM integration and tool calling |
| FastAPI | REST API and workflow interface |
| Pydantic v2 | Structured outputs and schema validation |
| SQLite | Persistent workflow checkpoints |
| Adzuna API | External labour market data |

## System Architecture

```text
                  ┌──────────────────────┐
                  │   Web UI / FastAPI   │
                  └──────────┬───────────┘
                             │
                             ▼
              ┌────────────────────────────┐
              │    LangGraph StateGraph    │
              │                            │◄──────► SQLite
              │    Workflow Orchestrator   │         Checkpointer
              └──────────────┬─────────────┘
                             │
                             ▼
                    ┌─────────────────┐
                    │     Intake      │
                    └────────┬────────┘
                             │
                     Ambiguity detected?
                       /            \
                     Yes             No
                      │               │
                      ▼               │
              ┌───────────────┐       │
              │ Human Review  │       │
              │   Interrupt   │       │
              └───────┬───────┘       │
                      │ Resume        │
                      └───────┬───────┘
                              ▼
                    ┌─────────────────┐
                    │   Plan Search   │
                    └────────┬────────┘
                             ▼
                    ┌─────────────────┐
                    │   Agent Fetch   │◄────► Adzuna API
                    └────────┬────────┘
                             ▼
                    ┌─────────────────┐
                    │ Collect Results │
                    └────────┬────────┘
                             │
                     Sufficient data?
                       /            \
                     No             Yes
                      │               │
                      ▼               │
              ┌───────────────┐       │
              │ Broaden Search│       │
              │ Max 2 retries │       │
              └───────┬───────┘       │
                      │               │
                 Agent Fetch          │
                                      ▼
                            ┌─────────────────┐
                            │ Analyze Market  │
                            └────────┬────────┘
                                     ▼
                            ┌─────────────────┐
                            │   Write Brief   │
                            └────────┬────────┘
                                     ▼
                              JSON + Markdown
```

### 1. `.env.example`

```env
# LLM Provider (Google AI Studio Free Tier: https://aistudio.google.com/)
GOOGLE_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-3.5-flash-lite

# Jobs Data Provider (Adzuna Free Developer Tier: https://developer.adzuna.com/)
ADZUNA_APP_ID=your_adzuna_app_id_here
ADZUNA_APP_KEY=your_adzuna_app_key_here

# Runtime & SQLite Checkpointing
CHECKPOINT_DB_PATH=data/checkpoints.db
LOG_LEVEL=INFO

```

---

## Setup & Running Locally

### Prerequisites
- **Python 3.12+**
- **[`uv`](https://docs.astral.sh/uv/)** package manager
- Free API keys from [Google AI Studio](https://aistudio.google.com/) (`GOOGLE_API_KEY`) and the [Adzuna Developer Portal](https://developer.adzuna.com/) (`ADZUNA_APP_ID`, `ADZUNA_APP_KEY`)

### 1. Install Dependencies & Configure Environment
```bash
git clone https://github.com/AlgoBrother/Talent-Market-Scout-Agent.git
cd Talent-Market-Scout-Agent

uv sync
cp .env.example .env
# Edit .env and add your GOOGLE_API_KEY, ADZUNA_APP_ID, and ADZUNA_APP_KEY

```

### 2. Start the Web UI & API Server

```bash
uv run uvicorn src.api.app:app --reload --port 8000

```

Open **`http://127.0.0.1:8000`** in your browser to submit hiring requests, answer human-in-the-loop clarifying questions, and download generated `.md` or `.json` market briefs.

### 3. Run Tests & Regenerate Sample Runs

```bash
# Run the full offline unit & edge-case test suite
uv run pytest -v

# Regenerate the two sample briefs in samples/
uv run python -m scripts.generate_samples

```







## Agent Workflow

| Node | Responsibility |
|---|---|
| `intake` | Extracts hiring requirements and detects ambiguities through structured model outputs. |
| `clarify` | Suspends execution using LangGraph interrupts and resumes after receiving human input. |
| `plan_search` | Generates job title variants, normalizes country codes, and establishes search recency constraints. |
| `agent_fetch` | Executes model-driven tool calls against the Adzuna API. |
| `collect_results` | Sanitizes retrieved records and deduplicates postings by `job_id` using state reducers. |
| `broaden_search` | Expands search parameters when evidence is insufficient, with a maximum of two retries. |
| `analyze_market` | Performs deterministic salary and skill analytics, with batched processing for datasets exceeding 200 postings. |
| `write_brief` | Produces a validated `MarketBrief` object and renders a client-ready Markdown report. |

## Engineering Highlights

### Human-in-the-Loop Execution

Rather than silently making assumptions about incomplete hiring requirements, the agent can suspend execution and request clarification.

LangGraph's `interrupt()` and `Command(resume=...)` mechanisms allow the workflow to continue from its persisted state after human input is received.

### Persistent Agent State

The system uses `AsyncSqliteSaver` to checkpoint workflow execution. Each research run is associated with a unique thread identifier, enabling interrupted workflows to resume without restarting the entire research pipeline.

### Controlled Agentic Search

The agent dynamically selects search parameters and invokes external tools based on the hiring requirements.

Conditional graph transitions allow the system to broaden its search when the initial dataset is insufficient. A bounded retry policy prevents uncontrolled search loops.

### Deterministic Market Analytics

Numerical calculations are separated from generative reasoning.

Salary statistics and skill-frequency calculations are performed programmatically rather than relying on an LLM to estimate numerical results.

This separation improves reproducibility and reduces numerical hallucinations.

### Structured Data Integrity

Pydantic v2 provides schema validation across structured model outputs and final report generation.

Retrieved postings are sanitized and deduplicated before analysis, reducing the risk of duplicate records distorting market statistics.

### Scalable Analysis Pipeline

Large collections of job postings are processed in batches when the dataset exceeds 200 records, helping manage model context consumption during market analysis.

## REST API

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/runs` | Initiate a talent market research workflow. |
| `POST` | `/runs/{thread_id}/resume` | Resume an interrupted workflow with clarification. |
| `GET` | `/runs/{thread_id}` | Retrieve workflow state and available results. |

## Example Use Case

**Hiring request**

> We are looking to hire a senior backend engineer with Python, FastAPI, and PostgreSQL experience in the United Kingdom.

The agent processes the request by:

1. Extracting the role, seniority, location, and technical requirements.
2. Requesting clarification if essential information is missing.
3. Generating relevant job title and search variants.
4. Retrieving comparable job postings.
5. Sanitizing and deduplicating market data.
6. Calculating salary and skill-demand statistics.
7. Generating a structured talent market brief.

## Output Formats

### Structured JSON

A schema-validated `MarketBrief` object suitable for downstream applications, programmatic consumption, and recruitment platform integrations.

### Markdown Report

A human-readable market intelligence brief suitable for recruiters, hiring managers, and talent acquisition teams.

## Design Principles

- **Evidence over assumptions:** Ground market analysis in retrieved job postings.
- **Determinism over estimation:** Compute numerical statistics programmatically.
- **Human oversight over blind autonomy:** Request clarification when necessary.
- **Bounded execution:** Prevent uncontrolled agent loops through explicit retry limits.
- **Stateful orchestration:** Preserve execution state across interruptions.
- **Separation of concerns:** Decouple retrieval, analytics, orchestration, and report generation.

## Limitations

- Market coverage depends on the availability and completeness of Adzuna data.
- Salary analysis is constrained by postings that disclose usable compensation information.
- Job posting frequency represents advertised demand rather than the entire labour market.
- SQLite persistence is suitable for local development and smaller deployments; distributed production workloads may require a different persistence backend.
- Generated interpretations remain dependent on the quality of retrieved evidence and model reasoning.

## Future Improvements

- Multi-source labour market data aggregation.
- Geographic and currency-normalized salary benchmarking.
- Historical hiring demand and skill trend analysis.
- Agent execution tracing and observability.
- Distributed checkpoint persistence.
- Automated evaluation of report accuracy and evidence grounding.



