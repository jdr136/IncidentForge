---
id: "20270101-092656-incidentforge-openai-vs-claude-comparison-after-removing-ans"
title: "IncidentForge: OpenAI vs Claude comparison after removing answers from the prompt — root cause 12/12 each; verified fixes 11/12 and 12/12"
category: "evaluation"
date: "2027-01-01T09:26:56.885211+00:00"
tags: ["benchmark", "comparison", "gpt-4o", "claude-sonnet-5-6", "incidentforge"]
---

## Decision
Record the comparison of `openai/gpt-4o` and `anthropic/claude-sonnet-5-6` run on 2027-01-01 after the answers were removed from the investigator prompt: 4 scenarios (version 1), 3 trials each, 24 runs, all in real mode (kind + AWS Emulator), none STUB, none errored. This is the result to cite.

| Scenario | gpt-4o root cause | gpt-4o verified fix | claude-sonnet-5-6 root cause | claude-sonnet-5-6 verified fix |
|---|---|---|---|---|
| aws-s3-missing-object | 3/3 | 3/3 | 3/3 | 3/3 |
| k8s-crashloop-configmap | 3/3 | 3/3 | 3/3 | 3/3 |
| k8s-readiness-path | 3/3 | 2/3 | 3/3 | 3/3 |
| k8s-service-selector | 3/3 | 3/3 | 3/3 | 3/3 |
| **Overall** | **12/12** | **11/12** | **12/12** | **12/12** |

Mean stated confidence: gpt-4o 0.97, claude-sonnet-5-6 0.94. Tool calls across the 12 runs: gpt-4o 56, claude-sonnet-5-6 47.

## Rationale
- The one failed fix is the finding. gpt-4o run `run_01MB87XKNM80B3GH8P0DZM5MAX` (`k8s-readiness-path`) named the correct root cause at confidence 1.0 and submitted the unfilled placeholder `<HTTP path>` as the fix parameter, stating that the correct path "is not specified in the available evidence". The `k8s.get_deployment` evidence it had collected showed the liveness probe configured with the working path. Verification failed: the Deployment had 0 available replicas.
- The structural rubric gave that remediation 25/25, because an action, a target and parameters were present. Only applying the fix to the cluster showed it did not work.
- Under the previous prompt the model could copy the example value and pass. Removing the answers is what made this failure visible.

## Context
- Three trials per cell. 11/12 against 12/12 is one run and is not a ranking of the two models.
- Sampling differs by provider: OpenAI runs use temperature 0; the Anthropic API no longer accepts a temperature, so Claude runs use the provider default. No seed.
- Root cause is a choice from a public catalogue of 16 ids; fixes are one of four typed actions with parameters supplied from evidence.
- Both models now score 12/12 on root cause, so these four scenarios no longer separate them on diagnosis. Harder scenarios are needed for that.
- Raw data: `data/benchmark_20270101T091611.json` and the run records in `data/incidentforge.db`, both local to the `phase-2` worktree and not committed.
- Supersedes the 1-trial comparison recorded earlier the same day and the gpt-4o-only results of 2026-12-31 (75% and 67% root cause, 100% verified fixes), which were measured with the answers in the prompt.
