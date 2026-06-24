# my-harness-agent

Python-only enhanced Meta-Harness for Terminal-Bench 2.0.

The agent keeps Harbor Terminus-2 as the runtime kernel and adds an additive
harness policy layer:

- Environment Snapshot and Project Snapshot context orchestration.
- CodeBrain-lite diagnostics, plus an optional sandbox `harness-lsp` tool for
  structured code navigation when language servers exist.
- Persistent tracer logs under `logs/tracer/`.
- Compact evidence packets, anti-hack guard signals, verifier-proxy precheck
  suggestions, and a bounded review/fix loop.
- Completion and recovery policy injected into the task prompt.

## Quickstart

Prerequisites:

- `uv`
- Docker
- tmux
- Python 3.13 managed by `uv`

Install dependencies:

```bash
uv sync
```

Configure secrets:

```bash
cp .env.example .env
```

Edit `.env` and fill:

```dotenv
ZAI_API_KEY=your_key_here
HARBOR_MODEL=zai/glm-5.2
ZAI_API_BASE=https://open.bigmodel.cn/api/coding/paas/v4
```

`AgentHarness` automatically supplies LiteLLM metadata for `zai/glm-5.2`
when the caller has not provided `model_info`: 1M input context, 128K maximum
output, and Z.AI's published input/cache-read/output token costs. The runtime
still uses the Terminus-2 + LiteLLM call chain. Runtime calls use
`HARNESS_LLM_MAX_TOKENS=65536` by default, matching Z.AI's official GLM-5.2
default output budget while staying below the 131072 maximum.
`HARNESS_REASONING_EFFORT` defaults to `none` so the main agent stays responsive
and uses tools quickly. Task-shape policy no longer escalates main reasoning for
long-horizon work. Review uses `high`/`max`; fix uses `medium`/`high` based on
issue severity and task risk. Main agent LLM calls are bounded by
`HARNESS_MAIN_LLM_TIMEOUT_SEC=180` and capped by the conservative outer deadline
guard `HARNESS_AGENT_BUDGET_SEC=750` with
`HARNESS_AGENT_DEADLINE_RESERVE_SEC=90`. If a main call times out, Harness
records a runtime event and retries once with reasoning lowered by one step
(`none` remains `none`) while keeping `HARNESS_LLM_MAX_TOKENS=65536`. If the
fallback also times out, the main loop finalizes early so trace/review/fix can
proceed before Harbor's outer agent timeout.

Smoke test the Harbor import path:

```bash
uv run python scripts/smoke_import.py
```

Dry-run the lightweight validation preset:

```bash
uv run harness-eval --preset light2 --dry-run
```

Run the required mixed 10-task evaluation:

```bash
uv run harness-eval --preset mixed10
```

Direct Harbor command:

```bash
uv run harbor run \
  --dataset terminal-bench@2.0 \
  --agent-import-path agent:AgentHarness \
  --model "$HARBOR_MODEL" \
  --env docker
```

## Evaluation Preset

`light2` runs the current lightweight validation pair:

```text
polyglot-rust-c
write-compressor
```

`mixed10` runs:

```text
fix-git
overfull-hbox
build-cython-ext
nginx-request-logging
sqlite-db-truncate
pypi-server
break-filter-js-from-html
configure-git-webserver
fix-code-vulnerability
cancel-async-tasks
```

The CLI runs tasks sequentially so each task gets a stable `HARNESS_TASK_NAME`
and tracer directory.

## Logs

Generated files are ignored by git:

- Harbor jobs: `jobs/terminal-bench/`
- Tracer logs: `logs/tracer/<run_id>/<task_name>/`
- Review reports: `logs/review/<run_id>/`

Tracer files include:

- `prompts/system.md`
- `prompts/user.md`
- `turns.jsonl`
- `workspace_manifest.json`
- `evidence_packet.json`
- `evidence_packet.md`
- `runtime_events.jsonl`
- `summary.md`
- `raw/` for large raw trajectory fields

Review files include:

- `review.md`
- `review.json`
- `review_agent.json` or `review_agent_error.txt`
- `review_fix_loop.jsonl`
- `change_manifest.json`

The review stage runs before Harbor verifier output exists. It does not read
`result.json`, reward, or verifier output. Deterministic logic extracts risk
signals only; the GLM review agent is the final decision gate for `passed`,
`fix_required`, or `deliver_with_risk`. Review uses the compact evidence packet
by default instead of full raw trace. The packet includes subtrace compaction,
validation evidence, changed files, anti-hack guard findings, and verifier-proxy
precheck suggestions.

Review agent calls are bounded by `HARNESS_REVIEW_TIMEOUT_SEC=45` and fall back
to deterministic risk delivery on timeout. When the review agent identifies
specific high/medium fixable delivery risks, the fix subagent may run up to 2
passes by default, or 3 passes for long-horizon/high-risk tasks. The fix
subagent does not inherit the main agent chat history; it receives only a basic
fix system prompt, the review issue packet, allowed scope, required fix, and
required verification.

## Development

Run tests:

```bash
uv run pytest
```

Run static import/compile checks:

```bash
uv run python scripts/smoke_import.py
uv run python -m compileall agent.py harness scripts
```

Commit convention:

```text
init: configure python project dependencies
feat: add environment and project snapshots
fix: handle truncation edge case
test: cover snapshot brain tracer and completion
docs: add runbook design doc and vibe coding log template
```

## Design Docs

- [Design](docs/DESIGN.md)
- [Evaluation Results Template](docs/EVALUATION_RESULTS_TEMPLATE.md)
- [Failure Analysis Template](docs/FAILURE_ANALYSIS_TEMPLATE.md)
- [Vibe Coding Log Template](docs/VIBE_CODING_LOG_TEMPLATE.md)
