# IncidentForge — Handoff for New Session

## Project
- Repo: https://github.com/jdr136/IncidentForge.git
- Working directory: `/Users/jadon.routley/kovar-workspace/Personal Projects/incidentforge/worktrees/phase-2` (branch `phase-2`)
- The project is a "verified incident-response gym": inject real faults into Kubernetes and AWS Emulator, let an AI diagnose using read-only tools, then apply its typed remediation and verify it against real infrastructure.

## Current status (verified 2027-01-01)
- `make lint`: clean
- `make test`: 242 passing
- Integration tests: 6/6 passing against the real kind cluster
- Both provider adapters complete real runs: OpenAI (`gpt-4o`, `gpt-4o-mini`) and Anthropic (`claude-sonnet-5-6`, `claude-haiku-5-5`, `claude-opus-5-5`)
- `/compare` is served by the dev server; the production Next.js build was not re-run
- The work described under "Changes on 2027-01-01" is committed on branch `phase-2`. It had not been merged to `main` or pushed when this file was written.
- `.env` and `data/` in this worktree are copies from `worktrees/first-plan` (gitignored). The kubeconfig tokens in `first-plan` have expired; the ones here were regenerated on 2027-01-01 and expire 24h later.
- Docker Desktop, the kind cluster `incidentforge` and the container `incidentforge-aws-emulator` were running. The emulator container mounts `first-plan/data/emulator`.

## Benchmark results (2027-01-01, 3 trials per scenario, all real mode)
| Scenario | gpt-4o root cause | gpt-4o verified fix | claude-sonnet-5-6 root cause | claude-sonnet-5-6 verified fix |
|---|---|---|---|---|
| aws-s3-missing-object | 3/3 | 3/3 | 3/3 | 3/3 |
| k8s-crashloop-configmap | 3/3 | 3/3 | 3/3 | 3/3 |
| k8s-readiness-path | 3/3 | 2/3 | 3/3 | 3/3 |
| k8s-service-selector | 3/3 | 3/3 | 3/3 | 3/3 |
| **Overall** | **12/12** | **11/12** | **12/12** | **12/12** |

- Raw data: `data/benchmark_20270101T091611.json` (local). The runs are in `data/incidentforge.db` in this worktree.
- The failed fix: gpt-4o run `run_01MB87XKNM80B3GH8P0DZM5MAX` named the right root cause at confidence 1.0 and submitted the unfilled placeholder `<HTTP path>` as the fix. Verification failed with 0 available replicas.
- Three trials per cell is a small sample. Do not present 11/12 against 12/12 as a ranking.
- OpenAI runs use temperature 0. The Anthropic API no longer accepts a temperature, so Claude runs use the provider default.
- Results from before 2027-01-01 (gpt-4o 9/12 and 8/12 root cause, 100% verified fixes) are not comparable and should not be cited: see the first change below.

## Changes on 2027-01-01
1. **Answers removed from the investigator prompt.** The action catalogue used to give the correct fix parameters as examples, and the `submit_diagnosis` schema used one scenario's accepted root-cause id as its example. Examples are now `<placeholders>`. `tests/unit/test_prompt_ground_truth.py` fails if any scenario or fixture value appears in the prompt or tool schemas.
2. **Root-cause ids are a public closed catalogue** (`ROOT_CAUSE_CATALOGUE` in `services/api/app/investigator/prompt.py`): 16 ids, the same for every incident, in alphabetical order. Each scenario must accept exactly one of them. Free-text ids and alias tuning are no longer how models are scored.
3. **The model requested for a run is the model called.** Adapters are built per provider and model (`services/api/app/api/dependencies.py`). Previously the model picker only changed the label.
4. **Model catalogue updated.** Anthropic: `claude-sonnet-5-6` (default), `claude-haiku-5-5`, `claude-opus-5-5`. OpenAI: `gpt-4o` (default), `gpt-4o-mini`. Retired models were removed after they returned 404. A configured provider rejects an unlisted model with `400 UNSUPPORTED_MODEL`.
5. **`seed` and `temperature` from `POST /runs` reach the provider adapter.**
6. **`GET /api/v1/labs/health` makes a live authenticated call** with each adapter's own client, and reports a `reason` when a lab is unavailable.

## Suggested next steps
- Merge `phase-2` to `main` and push, so the public repo matches what the article describes.
- Publish the LinkedIn article. A draft was written in the session that made these changes; it is not stored in the repo.
- Record a short GIF or video of `/compare` for the README.
- Add harder and more adversarial scenarios. With four beginner-to-intermediate scenarios both models score 12/12 on root cause, so the benchmark no longer separates them on diagnosis.
- Add wrong-but-plausible actions to the action catalogue. Today there is one action per fault class.
- Consider a confidence-calibration view across benchmark runs.

## Known caveats / watch-outs
- Kubeconfig service-account tokens expire after 24h. `GET /api/v1/labs/health` then reports the Kubernetes lab as `unavailable`. Run `make kind-kubeconfig` and restart the API: the running API keeps the tokens it started with.
- The API caches adapters via `lru_cache`. `make dev-api` runs with `--reload`, so editing a file under `services/api/` or `contracts/` restarts it. Do not edit those while a run or benchmark is in progress.
- Never report STUB runs as real. The benchmark skips labs not in real mode, labels STUB runs, and excludes them from accuracy totals.
- `make benchmark` requires `make dev-api` running in another terminal. The Makefile preflight-checks this.
- The benchmark supports `--trials`, `--provider`, `--scenario`. Default is 3 trials, all real-mode scenarios, and the first model listed for each provider.
- `.env` is local and gitignored. `data/emulator/`, `data/kubeconfigs/`, `data/benchmark_*.json`, and `*.db` are gitignored. Never commit secrets.
- Benchmark summary counts: root-cause accuracy is computed over non-STUB completed runs; verified-fix rate only over runs where the model proposed a remediation.
- The structural remediation score only checks that an action, a target and parameters are present. It gave full marks to the placeholder fix above. Verification is the source of truth for whether a fix works.

## Key architecture rules
- The AI only gets read-only tools. It proposes a typed remediation; the trusted controller applies it and checks postconditions.
- Ground truth (`private_expected`, setup, fault, fixture) must never appear in public API responses, prompts, logs, or UI. Regression tests enforce this, including for the prompt.
- The root-cause catalogue and the action catalogue are public and identical for every incident. Never add an example value that is a scenario's answer.
- AWS emulator client fails closed on 5 preconditions (local endpoint opt-in, HTTPS, region, emulator profile, existing CA bundle).
- Typed remediations only: anything not in `private_expected.allowed_remediations` returns POLICY_DENIED.
- A new scenario must accept exactly one id from the root-cause catalogue. Add the id, and some wrong neighbours, to the catalogue if needed.
- `contracts/` is tech-lead-only; changes require review.

## Useful files
- Benchmark results tables: `README.md` (Benchmark section)
- Investigator prompt and root-cause catalogue: `services/api/app/investigator/prompt.py`
- Provider catalogue and adapter construction: `services/api/app/api/dependencies.py`
- Provider adapters: `services/api/app/investigator/providers/{openai_adapter,anthropic_adapter}.py`
- Run report generator: `services/api/app/api/run_report.py`
- Orchestrator real/stub paths: `services/api/app/domain/orchestrator.py`
- Scenario definitions: `scenarios/*/v1/scenario.yaml`
- ADRs: `.agents/decisions/` (includes benchmark ADRs)
- Session collaboration rules: `AGENTS.md`

## Useful commands
```bash
make dev-api          # terminal 1
make dev-web          # terminal 2
make test             # unit tests
make test-integration # real kind integration tests
make lint             # ruff
make benchmark TRIALS=3
make compare          # opens /compare
make emulator-smoke   # AWS emulator S3 smoke test
make emulator-up      # start emulator container
make emulator-down    # stop emulator container
make kind-kubeconfig  # refresh service account tokens
```
