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
    summary: str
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
        }
    if any(word in text for word in ["invoice", "billing", "refund", "charge", "usage"]):
        return {
            "classification": "billing",
            "priority": "high" if plan == "enterprise" else "medium",
            "should_escalate": plan == "enterprise",
            "queue": "billing",
        }
    if any(word in text for word in ["feature", "roadmap", "support for", "integrate"]):
        return {
            "classification": "feature",
            "priority": "low",
            "should_escalate": False,
            "queue": "product",
        }
    return {
        "classification": "general",
        "priority": "medium" if plan == "enterprise" else "low",
        "should_escalate": False,
        "queue": "support",
    }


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
                "content": "Classify the support ticket. Return minified JSON with keys classification, priority, should_escalate, queue. classification must be billing, bug, feature, or general. priority must be low, medium, or high. queue must be billing, engineering, product, or support.",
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
    }


def summarize_node(state: TriageState) -> TriageState:
    handle = tracer.start_node(state["graph_handle"], step_name="summarize_triage")
    fallback_summary = (
        f"Route this ticket to {state['queue']}. Priority is {state['priority']}. "
        f"Escalation required: {'yes' if state['should_escalate'] else 'no'}."
    )

    if mock_mode or openai_client is None:
        finish_span(handle, response={"summary": fallback_summary})
        return {"summary": fallback_summary}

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
                    }
                ),
            },
        ],
    )
    summary = completion.choices[0].message.content.strip() if completion.choices and completion.choices[0].message.content else fallback_summary
    finish_span(handle, response=completion, model=openai_model)
    return {"summary": summary}


def build_graph():
    graph = StateGraph(TriageState)
    graph.add_node("classify", classify_node)
    graph.add_node("summarize", summarize_node)
    graph.add_edge(START, "classify")
    graph.add_edge("classify", "summarize")
    graph.add_edge("summarize", END)
    return graph.compile()


compiled_graph = build_graph()

demo_ticket = TicketPayload(
    subject="Bug: team members cannot open traces",
    message="Our support team sees a permissions error whenever they click a trace detail page.",
    plan="enterprise",
    customer_name="Ava",
    customer_email="ava@example.com",
)


@app.get("/health")
def health() -> dict[str, Any]:
    return {"ok": True, "mock_mode": mock_mode}


@app.get("/api/demo-ticket")
def get_demo_ticket() -> dict[str, Any]:
    return demo_ticket.model_dump()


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
            },
        )
        return {
            "trace_id": graph_handle.trace_id,
            "run_id": graph_handle.run_id,
            "classification": result["classification"],
            "priority": result["priority"],
            "queue": result["queue"],
            "should_escalate": result["should_escalate"],
            "summary": result["summary"],
        }
    except Exception as exc:
        finish_span(graph_handle, response={"status": "error", "message": str(exc)}, outcome="failure")
        raise HTTPException(status_code=500, detail={"error": str(exc), "trace_id": graph_handle.trace_id, "run_id": graph_handle.run_id}) from exc
