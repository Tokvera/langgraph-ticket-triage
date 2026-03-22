# langgraph-ticket-triage

A Python + LangGraph starter that triages inbound support tickets, captures branch decisions, and traces the workflow with Tokvera.

## Why this repo is useful

- practical example for Python AI engineers building multi-step workflows
- shows LangGraph orchestration, branch reasoning, and support triage in one small app
- Tokvera traces the workflow root plus individual graph nodes
- mock mode works locally without live model credentials

## Stack

- Python
- FastAPI
- LangGraph
- OpenAI
- Tokvera Python SDK

## Endpoints

- `GET /health`
- `GET /api/demo-ticket`
- `POST /api/triage`

## Quick start

```bash
python -m venv .venv
. .venv/Scripts/activate
pip install -e .
copy .env.example .env
uvicorn app.main:app --reload --port 3200
```

To use a live provider:

- set `MOCK_MODE=false`
- provide `OPENAI_API_KEY`
- provide `TOKVERA_API_KEY`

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

## Workflow

- classify the ticket
- decide destination queue
- generate a triage summary
- return queue, escalation, and Tokvera trace IDs

## Suggested article angles

- How to trace LangGraph workflows end to end
- LangGraph observability for AI support systems
- How to debug branch decisions in LangGraph with Tokvera
