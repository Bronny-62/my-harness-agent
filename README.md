# my-harness-agent

Python-only enhanced Meta-Harness for Terminal-Bench 2.0.

The agent keeps Harbor Terminus-2 as the runtime kernel and adds an additive
harness policy layer:

- Environment Snapshot and Project Snapshot context orchestration.
- CodeBrain-lite diagnostics for stack detection and validation hints.
- Persistent tracer logs under `logs/tracer/`.
- Pre-verifier review reports and bounded fix-subagent repair.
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
```

`AgentHarness` automatically supplies LiteLLM metadata for `zai/glm-5.2`
when the caller has not provided `model_info`: 1M input context, 128K maximum
output, and Z.AI's published input/cache-read/output token costs. The runtime
still uses the Terminus-2 + LiteLLM call chain. Runtime calls are additionally
bounded by `HARNESS_LLM_MAX_TOKENS=4096` by default so GLM reasoning cannot
consume the full official output cap during one turn. `HARNESS_REASONING_EFFORT`
defaults to `minimal` for responsive benchmark agent turns; set it to `high` or
`max` if you want deeper GLM thinking.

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

- `snapshot.md`
- `trace.jsonl`
- `commands.jsonl`
- `summary.md`
- `files_changed.txt`
- `workspace_manifest.md`
- `raw/` for large raw trajectory fields

Review files include:

- `review.md`
- `review.json`
- `fix_plan.md` when a bounded fix pass is triggered
- `change_manifest.json`

The review stage runs before Harbor verifier output exists. It only uses the
enhanced instruction, trace summaries, commands, terminal observations,
workspace manifest, and the agent's own validation evidence. When review finds
specific high/medium fixable delivery risks, one fix subagent pass is allowed.
The fix subagent receives the original task, the review issue ids, a precise
fix plan, recent evidence, and a hard instruction to make only the smallest
targeted repair before rerunning narrow validation.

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
