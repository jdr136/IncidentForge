---
id: "20270101-052648-incidentforge-per-run-model-routing-single-provider-catalogu"
title: "IncidentForge: per-run model routing; single provider catalogue; Anthropic default claude-sonnet-5-6"
category: "architecture"
date: "2027-01-01T05:26:48.659327+00:00"
tags: ["provider", "model-routing", "anthropic", "api", "incidentforge"]
---

## Decision
- The `model` in `POST /api/v1/runs` selects the adapter. `get_provider_for_run(provider_id, model)` builds and caches one adapter per (provider, model) pair (`services/api/app/api/dependencies.py`).
- `PROVIDER_CATALOGUE` in `dependencies.py` is the single source of truth for providers and models. `GET /providers` advertises it, `POST /runs` validates against it, adapters are built from it.
- For a configured provider (API key set), `POST /runs` rejects a model that `GET /providers` does not list with `400 UNSUPPORTED_MODEL`, before any run record is created. Unknown or keyless providers are not validated and still fall back to STUB mode.
- `OPENAI_MODEL` / `ANTHROPIC_MODEL` set the default (first) model and are the way to add a model without a code change.
- Anthropic default is `claude-sonnet-5-6` (chosen by the user on 2027-01-01). Extras: `claude-haiku-5-5`, `claude-opus-5-5`.
- OpenAI default is `gpt-4o`. Extra: `gpt-4o-mini`. `o1` and `o1-mini` were removed on 2027-01-01 after both returned 404 from the OpenAI API.

## Rationale
- Adapters were previously built once per provider from the environment, so the model picker only changed the label on the run record: choosing `gpt-4o-mini` ran `gpt-4o` and reported it under the other name. That would mislabel any cross-model comparison.
- All three Anthropic models in the old catalogue (`claude-3-5-sonnet-20241022`, `claude-3-5-haiku-20241022`, `claude-3-opus-20240229`) are retired on the Claude API and return 404. Every Anthropic run before this change failed.
- Rejecting an unlisted model up front avoids preparing the lab and injecting a fault for a run that can only fail at the first LLM call.

## Context
- Refines the earlier ADR "Model selector is a runtime UI control; GET /providers lists configured providers".
- No `contracts/` change: the `ProviderAdapter` protocol is unchanged.
- Every listed model has completed a real run: `gpt-4o` and `claude-sonnet-5-6` in the 24-run benchmark, and `gpt-4o-mini`, `claude-haiku-5-5` and `claude-opus-5-5` in one `aws-s3-missing-object` run each (2027-01-01).
- `.env.example` is copied to `.env`, where `*_MODEL` overrides the catalogue default; a unit test keeps the two in step.
- Tests: `tests/unit/test_provider_model_routing.py`, plus three `POST /runs` tests in `tests/unit/test_run_lifecycle.py`.
