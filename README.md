# langgraph-ticket-triage

[Quick start](#quick-start) · [Contributing](./CONTRIBUTING.md) · [License](./LICENSE)

A Python + LangGraph starter that triages inbound support tickets, captures workflow decisions, and traces the graph execution with Tokvera.

## Why this repo matters

Many LangGraph demos focus on graph mechanics but skip the part that teams care about in real systems: how to inspect classification, routing, escalation, and final summaries across the whole workflow.

This starter is built to help with:

- Python-first agent workflow examples
- LangGraph orchestration visibility
- support triage and queueing logic
- Tokvera workflow tracing for multi-step systems

## What it does

For each incoming support ticket, the app:

1. starts a LangGraph workflow run
2. classifies the ticket
3. chooses a destination queue
4. assigns SLA and suggested ownership
5. generates an internal summary
6. returns triage metadata, next actions, and Tokvera trace IDs

## Stack

- Python
- FastAPI
- LangGraph
- OpenAI
- Tokvera Python SDK

## Why Tokvera is useful here

LangGraph makes it easy to build workflows, but teams still need to understand what the graph actually did.

This starter uses Tokvera to make the workflow inspectable:

- graph root trace
- node-level execution visibility
- classification and routing metadata
- escalation decisions
- summary generation behavior
- mock vs live model execution

That makes it useful both as a technical reference and as an SEO/content repo for advanced agent builders.

## Endpoints

- `GET /health`
- `GET /api/demo-ticket`
- `GET /api/sample-tickets`
- `POST /api/triage`

## Quick start

```bash
python -m venv .venv
. .venv/Scripts/activate
pip install -e .
copy .env.example .env
uvicorn app.main:app --reload --port 3200
```

The API runs on `http://localhost:3200` by default.

## Environment

Mock mode is enabled by default, so you can run the project without provider credentials.

To use a live provider:

- set `MOCK_MODE=false`
- provide `OPENAI_API_KEY`
- provide `TOKVERA_API_KEY`

Main environment variables:

- `PORT`
- `MOCK_MODE`
- `TOKVERA_API_KEY`
- `TOKVERA_INGEST_URL`
- `TOKVERA_TENANT_ID`
- `OPENAI_API_KEY`
- `OPENAI_MODEL`

## Example request

```bash
curl -X POST http://localhost:3200/api/triage \
  -H "Content-Type: application/json" \
  -d '{
    "subject": "Bug: team members cannot open traces",
    "message": "Our support team sees a permissions error whenever they click a trace detail page.",
    "plan": "enterprise",
    "customer_name": "Ava",
    "customer_email": "ava@example.com"
  }'
```

## Example response shape

```json
{
  "trace_id": "trc_123",
  "run_id": "run_123",
  "ticket": {
    "subject": "Bug: team members cannot open traces",
    "plan": "enterprise",
    "customer_name": "Ava",
    "customer_email": "ava@example.com"
  },
  "triage": {
    "classification": "bug",
    "priority": "high",
    "queue": "engineering",
    "should_escalate": true,
    "suggested_owner": "support-engineering",
    "suggested_sla_hours": 2,
    "tone": "urgent",
    "short_reason": "incident language detected"
  },
  "next_actions": [
    "Assign to support-engineering",
    "Respond within 2 hours",
    "Collect reproduction details, timestamps, and failing trace IDs",
    "Escalate because the enterprise plan requires faster handling"
  ],
  "summary": "..."
}
```

## Workflow

```text
ticket input
  -> classify node
  -> summarize node
  -> triage response + Tokvera trace IDs
```

Tokvera traces the graph root and node-level execution so you can inspect what happened at each step of the workflow.

## Repo structure

```text
app/
  __init__.py
  main.py
  sample_tickets.py
```

## Useful local routes

- `GET /api/demo-ticket` for one default payload
- `GET /api/sample-tickets` for reusable article/demo inputs
- `POST /api/triage` to run the LangGraph workflow directly

## Extension ideas

- add more graph nodes for knowledge-base search or escalation review
- add human-in-the-loop approval before escalation
- add queue-specific summary formats
- persist workflow runs to a database
- attach payload references or screenshots to Tokvera traces
- add a small support console UI on top of the API

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](./CONTRIBUTING.md) for local setup, pull request expectations, and contribution scope.

## Suggested article angles

- How to trace LangGraph workflows end to end
- LangGraph observability for AI support systems
- How to debug branch decisions in LangGraph with Tokvera

## Related Tokvera concepts to highlight in content

- graph root runs vs node spans
- workflow observability beyond raw model calls
- debugging routing and escalation decisions
- using traces to understand agent workflow behavior
