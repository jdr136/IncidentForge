---
id: "20270101-092656-incidentforge-no-scenario-answers-in-the-investigator-prompt"
title: "IncidentForge: no scenario answers in the investigator prompt; root-cause ids are a public closed catalogue"
category: "architecture"
date: "2027-01-01T09:26:56.884992+00:00"
tags: ["ground-truth", "prompt", "root-cause", "evaluation", "incidentforge"]
---

## Decision
- Nothing sent to the investigator may contain a scenario's answer. The system prompt and tool schemas are identical for every incident apart from the public title, objective and tool budget. Examples are `<placeholders>`, never usable values.
- Root-cause ids are a public closed catalogue (`ROOT_CAUSE_CATALOGUE` in `services/api/app/investigator/prompt.py`): 16 ids with one-line definitions, shown for every incident in alphabetical order, and offered as the `enum` of `submit_diagnosis.root_cause_id` for every provider.
- Each scenario must accept exactly one catalogue id, and that id must sit among at least three wrong ids for the same platform.
- `tests/unit/test_prompt_ground_truth.py` enforces all of this. It reads every scenario and fixture and fails if a fault value, fixture name, probe path, ConfigMap key, label pair, bucket, object key or private alias appears in the prompt or tool schemas.
- Approved by the user on 2027-01-01 ("Fix both, then re-run").

## Rationale
- The action catalogue gave the correct fix parameters as its examples (the readiness path, the Service selector labels and the ConfigMap key), with one action per scenario. A model could pass verification by copying the example, so the 100% verified-fix rate did not show that models derive fixes from evidence.
- The `submit_diagnosis` schema used `K8S_READINESS_PATH_MISMATCH` as its example id. That is the accepted answer for `k8s-readiness-path`, and `tests/unit/test_security.py` already treats it as ground truth that must not appear in public API responses.
- Free-text ids were exact-matched against a hidden alias list built from gpt-4o's outputs. Claude's only miss in the first comparison was a label (`K8S_CONFIGMAP_CORRUPT`) for a diagnosis identical to gpt-4o's accepted one. Adding aliases after seeing each model's answers biases the score toward models already tested.
- A closed public list follows the pattern already used for typed remediations: every option is shown for every incident, so being listed says nothing about being correct.

## Context
- This replaces the earlier convention "adding aliases is preferred over free-text model ids" as the way models are scored. Existing aliases in `allowed_root_cause_ids` are still accepted by the evaluator but are no longer needed, and they never reach the model.
- No `contracts/` or `scenarios/` change. `Diagnosis.root_cause_id` is still a string; a model that returns an id outside the catalogue is scored wrong.
- The fixes remain discoverable from tool output. For example `k8s.get_deployment` returns the liveness probe, which still uses the working path.
- Known limit: there is one typed action per fault class, so choosing the action is easy once the diagnosis is right. The parameters and the verification are what is tested. Adding wrong-but-plausible actions is future work.
- Benchmark results from before this change are not comparable and should not be cited.
