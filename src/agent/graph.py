from typing import Literal
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from src.agent.nodes import (
    agent_fetch_node,
    broaden_search_node,
    clarify_node,
    collect_tool_results_node,
    intake_node,
    plan_search_node,
)
from src.agent.state import ScoutState
from src.config import get_settings
from src.tools.jobs_api import search_jobs_tool


def route_after_intake(state: ScoutState) -> Literal["clarify", "plan_search"]:
    if state.get("is_clear", False) or state.get("clarification_completed", False):
        return "plan_search"
    return "clarify"


def route_after_agent_fetch(state: ScoutState) -> Literal["tools", "collect_results"]:
    messages = state.get("messages") or []
    if messages and getattr(messages[-1], "tool_calls", None):
        return "tools"
    return "collect_results"


def route_after_collection(state: ScoutState) -> Literal["broaden_search", "done_collecting"]:
    settings = get_settings()
    postings_count = len(state.get("postings") or [])
    retries = state.get("retry_count", 0)
    if postings_count < settings.min_postings_threshold and retries < settings.max_search_retries:
        return "broaden_search"
    return "done_collecting"


def build_scout_graph(checkpointer: BaseCheckpointSaver | None = None):
    builder = StateGraph(ScoutState)

    builder.add_node("intake", intake_node)
    builder.add_node("clarify", clarify_node)
    builder.add_node("plan_search", plan_search_node)
    builder.add_node("agent_fetch", agent_fetch_node)
    builder.add_node("tools", ToolNode([search_jobs_tool]))
    builder.add_node("collect_results", collect_tool_results_node)
    builder.add_node("broaden_search", broaden_search_node)

    builder.add_edge(START, "intake")
    builder.add_conditional_edges(
        "intake",
        route_after_intake,
        {"clarify": "clarify", "plan_search": "plan_search"},
    )
    builder.add_edge("clarify", "plan_search")
    builder.add_edge("plan_search", "agent_fetch")
    builder.add_conditional_edges(
        "agent_fetch",
        route_after_agent_fetch,
        {"tools": "tools", "collect_results": "collect_results"},
    )
    builder.add_edge("tools", "collect_results")
    builder.add_conditional_edges(
        "collect_results",
        route_after_collection,
        {"broaden_search": "broaden_search", "done_collecting": END},
    )
    builder.add_edge("broaden_search", "agent_fetch")

    return builder.compile(checkpointer=checkpointer)

from typing import Literal
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from src.agent.nodes import (
    agent_fetch_node,
    analyze_market_node,
    broaden_search_node,
    clarify_node,
    collect_tool_results_node,
    intake_node,
    plan_search_node,
    write_brief_node,
)

def route_after_intake(state: ScoutState) -> Literal["clarify", "plan_search"]:
    if state.get("is_clear", False) or state.get("clarification_completed", False):
        return "plan_search"
    return "clarify"


def route_after_agent_fetch(state: ScoutState) -> Literal["tools", "collect_results"]:
    messages = state.get("messages") or []
    if messages and getattr(messages[-1], "tool_calls", None):
        return "tools"
    return "collect_results"


def route_after_collection(state: ScoutState) -> Literal["broaden_search", "analyze_market"]:
    settings = get_settings()
    postings_count = len(state.get("postings") or [])
    retries = state.get("retry_count", 0)
    if postings_count < settings.min_postings_threshold and retries < settings.max_search_retries:
        return "broaden_search"
    return "analyze_market"


def build_scout_graph(checkpointer: BaseCheckpointSaver | None = None):
    builder = StateGraph(ScoutState)

    builder.add_node("intake", intake_node)
    builder.add_node("clarify", clarify_node)
    builder.add_node("plan_search", plan_search_node)
    builder.add_node("agent_fetch", agent_fetch_node)
    builder.add_node("tools", ToolNode([search_jobs_tool]))
    builder.add_node("collect_results", collect_tool_results_node)
    builder.add_node("broaden_search", broaden_search_node)
    builder.add_node("analyze_market", analyze_market_node)
    builder.add_node("write_brief", write_brief_node)

    builder.add_edge(START, "intake")
    builder.add_conditional_edges(
        "intake",
        route_after_intake,
        {"clarify": "clarify", "plan_search": "plan_search"},
    )
    builder.add_edge("clarify", "plan_search")
    builder.add_edge("plan_search", "agent_fetch")
    builder.add_conditional_edges(
        "agent_fetch",
        route_after_agent_fetch,
        {"tools": "tools", "collect_results": "collect_results"},
    )
    builder.add_edge("tools", "collect_results")
    builder.add_conditional_edges(
        "collect_results",
        route_after_collection,
        {"broaden_search": "broaden_search", "analyze_market": "analyze_market"},
    )
    builder.add_edge("broaden_search", "agent_fetch")
    builder.add_edge("analyze_market", "write_brief")
    builder.add_edge("write_brief", END)

    return builder.compile(checkpointer=checkpointer)