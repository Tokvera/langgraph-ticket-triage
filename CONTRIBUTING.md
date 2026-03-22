# Contributing

Thanks for contributing to `langgraph-ticket-triage`.

## What this repo is for

This project is a small LangGraph + FastAPI starter built to show multi-step support triage, graph execution, and Tokvera tracing in one practical example.

Good contributions include:

- improving graph logic or node behavior
- adding realistic escalation or review steps
- improving local developer experience
- strengthening examples and documentation
- fixing bugs in mock mode or live mode

## Local development

```bash
python -m venv .venv
. .venv/Scripts/activate
pip install -e .
copy .env.example .env
uvicorn app.main:app --reload --port 3200
```

Default local server:

- `http://localhost:3200`

## Before opening a pull request

Please try to keep changes:

- focused and easy to review
- aligned with the repo's starter-template purpose
- compatible with both mock mode and live provider mode
- reflected in the README when workflow or response shapes change

## Pull request checklist

- explain the workflow or user impact
- include any API or README updates needed
- mention how you tested the change
- keep sample payloads and demo routes working

## Reporting bugs and requesting features

Please use the GitHub issue templates when possible so reproduction steps and expected behavior are clear.
