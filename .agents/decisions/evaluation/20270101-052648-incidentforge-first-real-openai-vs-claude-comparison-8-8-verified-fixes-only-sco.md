---
id: "20270101-052648-incidentforge-first-real-openai-vs-claude-comparison-8-8-ver"
title: "IncidentForge: first real OpenAI vs Claude comparison — 8/8 verified fixes; only scored difference is a root-cause label"
category: "evaluation"
date: "2027-01-01T05:26:48.659180+00:00"
tags: ["benchmark", "comparison", "gpt-4o", "claude-sonnet-5-6", "incidentforge"]
---

> **Superseded on 2027-01-01.** Do not cite these results. They were measured
> with a prompt that contained the answers (example fix parameters matching
> the correct fix, and one scenario's root-cause id as the schema example) and
> with free-text root-cause ids. See the later ADR "OpenAI vs Claude
> comparison after removing answers from the prompt".

## Decision
Record the first real-mode comparison of `openai/gpt-4o` and `anthropic/claude-sonnet-5-6`: 4 scenarios, 1 trial each, run on 2027-01-01 via `scripts/benchmark.py --trials 1`. No STUB runs.

| Scenario | gpt-4o root cause | gpt-4o fix | claude-sonnet-5-6 root cause | claude-sonnet-5-6 fix |
|---|---|---|---|---|
| aws-s3-missing-object | correct | verified | correct | verified |
| k8s-crashloop-configmap | correct | verified | scored wrong | verified |
| k8s-readiness-path | correct | verified | correct | verified |
| k8s-service-selector | correct | verified | correct | verified |

As scored: gpt-4o 4/4 root cause, claude-sonnet-5-6 3/4 root cause, verified fixes 4/4 each.

## Rationale
- This is the first time the Anthropic adapter completed a run against the real API. Both earlier Anthropic runs failed (unsupported `temperature` argument, then a retired model).
- The one root-cause miss is a label mismatch, not a different diagnosis. On `k8s-crashloop-configmap` both models described the same fault and proposed the same typed remediation, and both fixes passed verification. Claude returned the id `K8S_CONFIGMAP_CORRUPT`, which is not in the scenario's alias list; gpt-4o returned an id that is.
- Do not publish "4/4 vs 3/4" as a capability difference without that caveat.

## Context
- n = 1 per cell. This says nothing about variance; the earlier gpt-4o benchmarks scored 9/12 and 8/12 over 3 trials.
- The alias lists were built up from gpt-4o outputs, so exact-id scoring can favour the model they were tuned on. Whether to add the alias is an open decision for the scenario owner.
- Run ids: gpt-4o `run_01MB7V63W19R3TZVQVP36A3RKC`, `run_01MB7V6CQR13X5C1TJ7A5TXDE0`, `run_01MB7V8GD4TYRDGJPNVTRFBAEN`, `run_01MB7V9KZYXQC38TW1XXZ2MBPJ`; claude-sonnet-5-6 `run_01MB7V0Y790BF7A76AGH364SB2`, `run_01MB7V1QB4HN00WD9J2CWT76RF`, `run_01MB7V3XXS2ZE6KFC5D1S8H6RF`, `run_01MB7V518X5CT0QDF260P2XTA2`. They are in the `phase-2` worktree's `data/incidentforge.db`.
