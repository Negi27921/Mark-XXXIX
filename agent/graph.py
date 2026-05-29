"""LangGraph ReAct agent — brain of JARVIS."""
from __future__ import annotations

import logging
import re
from functools import lru_cache
from typing import Annotated, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

from agent.prompts import SYSTEM_PROMPT
from agent.tools import ALL_TOOLS
from settings import get_settings

log = logging.getLogger(__name__)


class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]


def _make_llm():
    s = get_settings()
    if s.gemini_api_key:
        return ChatGoogleGenerativeAI(
            model=s.gemini_model,
            google_api_key=s.gemini_api_key,
            temperature=0.3,
        ).bind_tools(ALL_TOOLS)
    # Groq fallback (OpenAI-compatible)
    from langchain_groq import ChatGroq
    return ChatGroq(
        model=s.groq_model,
        api_key=s.groq_api_key,
        temperature=0.3,
    ).bind_tools(ALL_TOOLS)


def _should_continue(state: AgentState) -> str:
    last = state["messages"][-1]
    if isinstance(last, AIMessage) and last.tool_calls:
        return "tools"
    return END


async def _call_model(state: AgentState) -> dict:
    llm = _make_llm()
    system = SystemMessage(content=SYSTEM_PROMPT)
    response = await llm.ainvoke([system, *state["messages"]])
    return {"messages": [response]}


@lru_cache(maxsize=1)
def build_graph():
    tool_node = ToolNode(ALL_TOOLS)

    g = StateGraph(AgentState)
    g.add_node("agent", _call_model)
    g.add_node("tools", tool_node)

    g.set_entry_point("agent")
    g.add_conditional_edges("agent", _should_continue, {"tools": "tools", END: END})
    g.add_edge("tools", "agent")

    return g.compile()


# ── Parse navigation action from response ─────────────────────────────────────

_NAV_RE = re.compile(r"\[NAV:([a-z\-]+)\]", re.IGNORECASE)


def extract_nav_action(text: str) -> tuple[str, str | None]:
    """Return (clean_text, nav_page | None)."""
    m = _NAV_RE.search(text)
    if m:
        nav = m.group(1).lower()
        clean = _NAV_RE.sub("", text).strip()
        return clean, nav
    return text, None


# ── Public API ─────────────────────────────────────────────────────────────────

async def ask_jarvis(user_message: str, history: list[dict] | None = None) -> tuple[str, str | None]:
    """
    Send a message to JARVIS. Returns (response_text, nav_action | None).
    history: list of {"role": "user"|"assistant", "content": "..."}
    """
    graph = build_graph()
    messages: list[BaseMessage] = []

    for h in (history or [])[-6:]:  # keep last 6 turns as context
        if h["role"] == "user":
            messages.append(HumanMessage(content=h["content"]))
        else:
            messages.append(AIMessage(content=h["content"]))

    messages.append(HumanMessage(content=user_message))

    try:
        result = await graph.ainvoke({"messages": messages})
        last = result["messages"][-1]
        response_text = last.content if hasattr(last, "content") else str(last)
        return extract_nav_action(response_text)
    except Exception as e:
        log.exception("LangGraph error: %s", e)
        return f"My apologies, sir. I encountered an issue: {type(e).__name__}. Please try again.", None
