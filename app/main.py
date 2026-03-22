from __future__ import annotations

import json
import os
from typing import Any, Literal, TypedDict

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from langgraph.graph import END, START, StateGraph
from openai import OpenAI
from pydantic import BaseModel, EmailStr, Field
from tokvera import create_langgraph_tracer, finish_span, get_track_kwargs_from_trace_context, track_openai
from app.sample_tickets import sample_tickets

load_dotenv()

app = FastAPI(title="langgraph-ticket-triage")
mock_mode = os.getenv("MOCK_MODE", "true").lower() != "false"
openai_model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
tokvera_api_key = os.getenv("TOKVERA_API_KEY", "tkv_demo_key")
tokvera_ingest_url = os.getenv("TOKVERA_INGEST_URL")
tokvera_tenant_id = os.getenv("TOKVERA_TENANT_ID", "acme-langgraph")
openai_client = OpenAI(api_key=os.getenv("OPENAI_API_KEY")) if os.getenv("OPENAI_API_KEY") else None

tracer = create_langgraph_tracer(
    api_key=tokvera_api_key,
    ingest_url=tokvera_ingest_url,
    feature="langgraph_ticket_triage",
    tenant_id=tokvera_tenant_id,
    environment=os.getenv("ENVIRONMENT", "development"),
    emit_lifecycle_events=True,
)


class TicketPayload(BaseModel):
    subject: str = Field(min_length=5)
    message: str = Field(min_length=10)
    plan: Literal["free", "pro", "enterprise"] = "free"
    customer_name: str = Field(min_length=2)
    customer_email: EmailStr


class TriageState(TypedDict, total=False):
    subject: str
    message: str
    plan: str
    customer_name: str
    customer_email: str
    classification: str
    priority: str
    should_escalate: bool
    queue: str
    suggested_owner: str
    suggested_sla_hours: int
    tone: str
    short_reason: str
    summary: str
    next_actions: list[str]
    trace_id: str
    run_id: str
    graph_handle: Any


def parse_json_response(content: str, fallback: dict[str, Any]) -> dict[str, Any]:
    try:
        normalized = content.replace("```json", "").replace("```", "").strip()
        return json.loads(normalized)
    except json.JSONDecodeError:
        return fallback


def heuristic_classification(subject: str, message: str, plan: str) -> dict[str, Any]:
    text = f"{subject} {message}".lower()
    if any(word in text for word in ["bug", "error", "broken", "incident", "permission"]):
        return {
            "classification": "bug",
            "priority": "high",
            "should_escalate": True,
            "queue": "engineering",
            "suggested_owner": "support-engineering",
            "suggested_sla_hours": 2,
            "tone": "urgent",
            "short_reason": "incident language detected",
        }
    if any(word in text for word in ["invoice", "billing", "refund", "charge", "usage"]):
        return {
            "classification": "billing",
            "priority": "high" if plan == "enterprise" else "medium",
            "should_escalate": plan == "enterprise",
            "queue": "billing",
            "suggested_owner": "billing",
            "suggested_sla_hours": 4 if plan == "enterprise" else 8,
            "tone": "reassuring",
            "short_reason": "billing language detected",
        }
    if any(word in text for word in ["feature", "roadmap", "support for", "integrate"]):
        return {
            "classification": "feature",
            "priority": "low",
            "should_escalate": False,
            "queue": "product",
            "suggested_owner": "product-ops",
            "suggested_sla_hours": 24,
            "tone": "consultative",
            "short_reason": "feature request language detected",
        }
    return {
        "classification": "general",
        "priority": "medium" if plan == "enterprise" else "low",
        "should_escalate": False,
        "queue": "support",
        "suggested_owner": "support",
        "suggested_sla_hours": 6 if plan == "enterprise" else 12,
        "tone": "helpful",
        "short_reason": "default support route",
    }


def build_next_actions(state: TriageState) -> list[str]:
    actions = [
        f"Assign to {state['suggested_owner']}",
        f"Respond within {state['suggested_sla_hours']} hour{'s' if state['suggested_sla_hours'] != 1 else ''}",
    ]

    if state["classification"] == "billing":
        actions.append("Review invoice changes, included usage, and overages")

    if state["classification"] == "bug":
        actions.append("Collect reproduction details, timestamps, and failing trace IDs")

    if state["classification"] == "feature":
        actions.append("Log the feature request for product feedback review")

    if state["should_escalate"]:
        actions.append(f"Escalate because the {state['plan']} plan requires faster handling")

    return actions


def classify_node(state: TriageState) -> TriageState:
    handle = tracer.start_node(state["graph_handle"], step_name="classify_ticket")
    fallback = heuristic_classification(state["subject"], state["message"], state["plan"])

    if mock_mode or openai_client is None:
        finish_span(handle, response=fallback)
        return fallback

    tracked_client = track_openai(
        openai_client,
        **get_track_kwargs_from_trace_context(
            handle,
            step_name="classify_ticket_model",
            span_kind="model",
            capture_content=True,
        ),
    )
    completion = tracked_client.chat.completions.create(
        model=openai_model,
        temperature=0,
        messages=[
            {
                "role": "system",
                "content": "Classify the support ticket. Return minified JSON with keys classification, priority, should_escalate, queue, suggested_owner, suggested_sla_hours, tone, short_reason. classification must be billing, bug, feature, or general. priority must be low, medium, or high. queue must be billing, engineering, product, or support. tone must be reassuring, urgent, consultative, or helpful. suggested_sla_hours must be a number.",
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "subject": state["subject"],
                        "message": state["message"],
                        "plan": state["plan"],
                    }
                ),
            },
        ],
    )
    content = completion.choices[0].message.content if completion.choices else ""
    parsed = parse_json_response(content or "", fallback)
    finish_span(handle, response=completion, model=openai_model)
    return {
        "classification": parsed.get("classification", fallback["classification"]),
        "priority": parsed.get("priority", fallback["priority"]),
        "should_escalate": parsed.get("should_escalate", fallback["should_escalate"]),
        "queue": parsed.get("queue", fallback["queue"]),
        "suggested_owner": parsed.get("suggested_owner", fallback["suggested_owner"]),
        "suggested_sla_hours": parsed.get("suggested_sla_hours", fallback["suggested_sla_hours"]),
        "tone": parsed.get("tone", fallback["tone"]),
        "short_reason": parsed.get("short_reason", fallback["short_reason"]),
    }


def summarize_node(state: TriageState) -> TriageState:
    handle = tracer.start_node(state["graph_handle"], step_name="summarize_triage")
    next_actions = build_next_actions(state)
    fallback_summary = (
        f"Route this ticket to {state['queue']}. Priority is {state['priority']}. "
        f"Escalation required: {'yes' if state['should_escalate'] else 'no'}. "
        f"Owner: {state['suggested_owner']}."
    )

    if mock_mode or openai_client is None:
        finish_span(handle, response={"summary": fallback_summary, "next_actions": next_actions})
        return {"summary": fallback_summary, "next_actions": next_actions}

    tracked_client = track_openai(
        openai_client,
        **get_track_kwargs_from_trace_context(
            handle,
            step_name="summarize_triage_model",
            span_kind="model",
            capture_content=True,
        ),
    )
    completion = tracked_client.chat.completions.create(
        model=openai_model,
        temperature=0.2,
        messages=[
            {
                "role": "system",
                "content": "Write a short triage summary for an internal support team. Keep it under 60 words.",
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "subject": state["subject"],
                        "message": state["message"],
                        "classification": state["classification"],
                        "priority": state["priority"],
                        "queue": state["queue"],
                        "should_escalate": state["should_escalate"],
                        "suggested_owner": state["suggested_owner"],
                        "suggested_sla_hours": state["suggested_sla_hours"],
                        "tone": state["tone"],
                        "next_actions": next_actions,
                    }
                ),
            },
        ],
    )
    summary = completion.choices[0].message.content.strip() if completion.choices and completion.choices[0].message.content else fallback_summary
    finish_span(handle, response=completion, model=openai_model)
    return {"summary": summary, "next_actions": next_actions}


def build_graph():
    graph = StateGraph(TriageState)
    graph.add_node("classify", classify_node)
    graph.add_node("summarize", summarize_node)
    graph.add_edge(START, "classify")
    graph.add_edge("classify", "summarize")
    graph.add_edge("summarize", END)
    return graph.compile()


compiled_graph = build_graph()

demo_ticket = TicketPayload(**sample_tickets[0])


@app.get("/health")
def health() -> dict[str, Any]:
    return {"ok": True, "mock_mode": mock_mode}


@app.get("/api/demo-ticket")
def get_demo_ticket() -> dict[str, Any]:
    return demo_ticket.model_dump()


@app.get("/api/sample-tickets")
def get_sample_tickets() -> list[dict[str, Any]]:
    return sample_tickets


@app.post("/api/triage")
def triage_ticket(ticket: TicketPayload) -> dict[str, Any]:
    graph_handle = tracer.start_graph(step_name="ticket_triage_graph")
    initial_state: TriageState = {
        **ticket.model_dump(),
        "graph_handle": graph_handle,
        "trace_id": graph_handle.trace_id,
        "run_id": graph_handle.run_id,
    }

    try:
        result = compiled_graph.invoke(initial_state)
        finish_span(
            graph_handle,
            response={
                "classification": result["classification"],
                "priority": result["priority"],
                "queue": result["queue"],
                "should_escalate": result["should_escalate"],
                "suggested_owner": result["suggested_owner"],
                "suggested_sla_hours": result["suggested_sla_hours"],
            },
        )
        return {
            "trace_id": graph_handle.trace_id,
            "run_id": graph_handle.run_id,
            "ticket": {
                "subject": ticket.subject,
                "plan": ticket.plan,
                "customer_name": ticket.customer_name,
                "customer_email": ticket.customer_email,
            },
            "triage": {
                "classification": result["classification"],
                "priority": result["priority"],
                "queue": result["queue"],
                "should_escalate": result["should_escalate"],
                "suggested_owner": result["suggested_owner"],
                "suggested_sla_hours": result["suggested_sla_hours"],
                "tone": result["tone"],
                "short_reason": result["short_reason"],
            },
            "next_actions": result["next_actions"],
            "classification": result["classification"],
            "priority": result["priority"],
            "queue": result["queue"],
            "should_escalate": result["should_escalate"],
            "summary": result["summary"],
        }
    except Exception as exc:
        finish_span(graph_handle, response={"status": "error", "message": str(exc)}, outcome="failure")
        raise HTTPException(status_code=500, detail={"error": str(exc), "trace_id": graph_handle.trace_id, "run_id": graph_handle.run_id}) from exc
