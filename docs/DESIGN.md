# Harness Design

## Architecture

```text
Harbor
  -> agent:AgentHarness
      -> Terminus-2 runtime
      -> additive harness policy layer
           - Environment Snapshot
           - Project Snapshot
           - CodeBrain-lite hints
           - Completion Policy
           - Persistent Tracer
           - Pre-verifier Review
           - Bounded Fix Subagent
```

`AgentHarness` subclasses Harbor `Terminus2`. It transforms the benchmark
instruction before delegating to the base runtime. The transformation is
additive: if snapshot collection fails, the agent still falls back to normal
Terminus-2 behavior.

## Key Decisions

- **Python-only**: Harbor and Terminus-2 are Python-native, so a Python-only
  implementation avoids subprocess/IPC complexity.
- **Terminus-2 kernel**: terminal session control, summarization, and trajectory
  dumping stay with Harbor instead of being reimplemented.
- **Snapshot-first context**: many Terminal-Bench failures waste early turns on
  `pwd`, `ls`, version checks, and package-manager probing. The harness injects
  these facts up front.
- **CodeBrain-lite, not full CodeBrain**: the harness provides stack and
  validation hints with graceful degradation. Heavy LSP servers are intentionally
  optional for the first release.
- **Non-intrusive tracing**: tracer mirrors Harbor trajectory data to
  `logs/tracer/` after execution. It does not steer the main model loop.
- **Pre-verifier review**: review runs after the main agent returns and before
  Harbor verifier output exists. It never reads `result.json` or reward data.
- **Bounded repair**: one fix subagent pass may run only when review identifies
  concrete high/medium fixable issues. It receives a generated `fix_plan.md`,
  bounded turns, and a minimal-repair instruction.
- **GLM-5.2 metadata**: the harness injects LiteLLM `model_info` for
  `zai/glm-5.2` when the caller has not supplied one, preserving the
  Terminus-2 + LiteLLM runtime while avoiding unknown-model context/cost
  fallbacks.

## Prompt Sections

The final instruction passed to Terminus-2 contains:

```text
<original instruction>

[Task Contract]
[Environment Snapshot]
[Project Snapshot]
[Code Intelligence Hints]
[Completion Policy]
```

Long outputs are truncated only in model-facing summaries. Raw or near-raw
trajectory fields are retained under `logs/tracer/.../raw/` when large enough to
need separate review.

## Review And Fix Flow

```text
main Terminus-2 run
  -> tracer writes trace, summary, command log, workspace manifest
  -> review emits review.md and review.json
  -> if decision is deliver: return to Harbor
  -> if decision is human_review: record risk and return to Harbor
  -> if decision is run_fix_subagent:
       -> write fix_plan.md
       -> run one Terminus-2 fix subagent pass, max 4 turns
       -> write fix_pass_1 trace
       -> run review again on the fix trace
       -> return to Harbor with recorded risk evidence
```

Review schema:

```text
delivery_risk: low | medium | high
issues[]: id, severity, evidence, why_it_matters, fixable, required_fix, verification
completion_evidence[]
missing_evidence[]
recommended_decision: deliver | run_fix_subagent | human_review
```

The fix subagent is deliberately narrow. It is not allowed to perform broad
search, unrelated refactors, or task-specific benchmark shortcuts. If review
cannot name a precise fix, the system records `human_review` instead of making
blind edits.

## Failure Analysis Strategy

Each failed task should be classified into one or more categories:

- task misunderstanding
- environment exploration waste
- command/test failure
- dependency/path issue
- permission issue
- timeout or long-running command
- repeated-command loop
- large-output context risk
- premature completion

The pre-verifier review module uses deterministic heuristics first. A future
version can replace that with an LLM reviewer while preserving the same report
format.

## If Given 10 More Hours

- Add optional full CodeBrain MCP integration.
- Add optional post-verifier analysis that can compare review predictions with
  Harbor `result.json` after scoring.
- Add command-level stuck detection from live trajectory callbacks if Harbor
  exposes a stable hook.
- Run full 89-task evaluation and compare against base Terminus-2.
