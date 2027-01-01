# IncidentForge — Handoff for New Session

## Project
- Repo: https://github.com/jdr136/IncidentForge.git (branch: `main`)
- Working directory: `/Users/jadon.routley/kovar-workspace/Personal Projects/incidentforge/worktrees/first-plan`
- The project is a "verified incident-response gym": inject real faults into Kubernetes and AWS Emulator, let an AI diagnose using read-only tools, then apply its typed remediation and verify it against real infrastructure.

## Current status (verified)
- `make lint`: clean
- `make test`: 203 passing
- Integration tests: 6/6 passing against the real kind cluster
- AWS Emulator: built and running; full S3 scenario adapter verified end-to-end
- Next.js build passes, including `/compare`
- Git working tree clean, latest commit: `0a0d252`
- Docker Desktop is running; kind cluster `incidentforge` exists; AWS Emulator container `incidentforge-aws-emulator` is running
- `.env` has real OpenAI and Anthropic keys and correct kubeconfig/emulator paths

## Real benchmark results (gpt-4o, 3 trials/scenario)
| Scenario | Root cause | Verified fix |
|---|---|---|
| aws-s3-missing-object | 3/3 | 3/3 |
| k8s-crashloop-configmap | 3/3 | 3/3 |
| k8s-service-selector | 2/3 | 2/2 |
| k8s-readiness-path | 1/3 | 1/1 |
| **Overall** | **9/12 (75%)** | **9/9 (100%)** |

A second independent run scored 8/12 (67%) root cause with 8/8 verified fixes. The stable result: every model-proposed fix that passed typed policy was verified. `not_evaluated` means the model returned UNKNOWN and proposed no remediation.

## Most recent fixes (last two commits)
1. `5cbcc39` — Added provider SDK signature smoke tests (catches Anthropic `temperature` bug class in CI) and a Copy Markdown run-report feature:
   - `GET /api/v1/runs/{id}/report.md` returns run metadata, diagnosis, evaluation scores, events, tool calls, and evidence payloads.
   - UI buttons on `/runs/[id]` and both `/compare` panels copy the report to clipboard.
   - Private scenario fields are excluded.
2. `0a0d252` — Both provider adapters now force a structured `submit_diagnosis` call when the model answers with prose, fixing the `UNKNOWN / "Could not parse diagnosis"` failure mode.

## Immediate next task
Run a clean OpenAI vs Claude comparison now that both adapters work:
1. Ensure `make dev-api` and `make dev-web` are running (restart API after the latest fixes).
2. Open http://localhost:3000/compare.
3. Click Reset (clears localStorage), pick scenario + gpt-4o vs claude-3-5-sonnet-20241022, Start comparison.
4. Click "Verify fix in sandbox" in each panel when it reaches AWAITING_VERIFICATION.
5. Use "Copy Markdown" on each panel to capture/paste results.

## Known caveats / watch-outs
- Kubeconfig service-account tokens expire after 24h. If real mode drops, run `make kind-kubeconfig` and restart the API.
- The API caches adapters via lru_cache. After any backend fix, restart `make dev-api` or runs will use stale code.
- Never report STUB runs as real. The benchmark skips labs not in real mode, labels STUB runs, and excludes them from accuracy totals.
- `make benchmark` requires `make dev-api` running in another terminal. The Makefile now preflight-checks this.
- The benchmark supports `--trials`, `--provider`, `--scenario`. Default is 3 trials, all real-mode scenarios.
- `.env` is local and gitignored. `data/emulator/`, `data/kubeconfigs/`, `data/benchmark_*.json`, and `*.db` are gitignored. Never commit secrets.
- Benchmark summary counts: root-cause accuracy is computed over non-STUB completed runs; verified-fix rate only over runs where the model proposed a remediation.

## Key architecture rules
- The AI only gets read-only tools. It proposes a typed remediation; the trusted controller applies it and checks postconditions.
- Ground truth (`private_expected`, setup, fault, fixture) must never appear in public API responses, prompts, logs, or UI. Regression tests enforce this.
- AWS emulator client fails closed on 5 preconditions (local endpoint opt-in, HTTPS, region, emulator profile, existing CA bundle).
- Typed remediations only: anything not in `private_expected.allowed_remediations` returns POLICY_DENIED.
- Scenario aliases are explicit in `allowed_root_cause_ids`; adding aliases is preferred over free-text model ids.
- `contracts/` is tech-lead-only; changes require review.

## Useful files
- Benchmark results tables: `README.md` (Benchmark section)
- Run report generator: `services/api/app/api/run_report.py`
- Provider adapters: `services/api/app/investigator/providers/{openai_adapter,anthropic_adapter}.py`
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

## What remains / good next work
- Run the OpenAI vs Claude comparison and capture the side-by-side as the README/LinkedIn demo asset.
- Consider a confidence-calibration view across benchmark runs (already discussed as a high-impact feature).
- Add more adversarial scenarios that make models fail confidently; current set has one red-herring scenario.
- Record a short GIF/video of `/compare` for the README.
- Optionally write the LinkedIn post: "A fluent AI diagnosis is not a verified fix — here's what I found testing GPT-4o and Claude on real infrastructure."
