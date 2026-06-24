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
           - autonomous harness-lsp tool guidance
           - Completion Policy
           - Persistent Tracer
           - Compact Evidence Packet
           - Anti-Hack Guard + Verifier-Proxy Precheck
           - Pre-verifier GLM Review Agent as final gate
           - Bounded Review-Fix Loop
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
- **Concise snapshot context**: many Terminal-Bench failures waste early turns
  on `pwd`, version checks, and project-root probing. The harness injects those
  facts up front without flooding the prompt with full directory listings.
- **LSP as tool + guidance**: the harness installs `/tmp/harness-tools/harness-lsp`
  in the sandbox. The model can call it for diagnostics, symbols, definitions,
  references, and hover. Missing language servers produce degraded fallback
  hints instead of blocking the task.
- **Non-intrusive tracing**: tracer mirrors Harbor trajectory data to
  `logs/tracer/` after execution. It does not steer the main model loop.
- **Evidence-first review**: deterministic code only extracts risk signals,
  guard findings, precheck suggestions, and compact subtraces. The GLM review
  agent is the final pre-verifier decision gate. It never reads `result.json` or
  reward data.
- **Bounded repair**: up to 2 fix passes may run by default, or 3 for
  long-horizon/high-risk tasks, only when the GLM review agent identifies
  concrete high/medium fixable issues. Each pass receives bounded turns and an
  isolated issue packet; there is no separate planner step.
- **Session affinity**: main, review, and fix calls use stable but isolated
  `session_id` values so provider-side cache/routing can remain consistent
  without sharing chat history.
- **GLM-5.2 metadata**: the harness injects LiteLLM `model_info` for
  `zai/glm-5.2` when the caller has not supplied one, preserving the
  Terminus-2 + LiteLLM runtime while avoiding unknown-model context/cost
  fallbacks.
- **Main-call timeout fallback**: main agent LLM calls are bounded by
  `HARNESS_MAIN_LLM_TIMEOUT_SEC` (default 180s). If a call times out, Harness
  records `main_llm_timeout`, retries once with a lower fallback reasoning
  effort, and preserves the 65536 output budget.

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

LSP details are injected only for code-oriented medium/long tasks. Simpler tasks
receive a concise note that `harness-lsp` exists if complex navigation becomes
necessary.

## Review And Fix Flow

```text
main Terminus-2 run
  -> tracer writes prompts, turns, runtime events, workspace manifest
  -> compact evidence packet writes validation evidence, guard findings,
     precheck suggestions, and subtrace summaries
  -> review emits review.md, review.json, review_agent.json
  -> if review_status is passed: return to Harbor
  -> if review_status is fix_required:
       -> run isolated Terminus-2 fix subagent pass, max 4 turns
       -> write fix_pass_N trace
       -> inject "修复完成，请再次审查"
       -> review agent continues in the same review loop context
       -> stop after passed or bounded fix budget
       -> return to Harbor with recorded risk evidence
```

Review schema:

```text
delivery_risk: low | medium | high
review_status: passed | fix_required | deliver_with_risk
issues[]: id, severity, evidence, root_cause, fixable, required_fix, allowed_scope, verification
completion_evidence[]
missing_evidence[]
```

Deterministic review no longer auto-triggers fix. It supplies evidence and risk
signals only. The GLM review agent decides `passed`, `fix_required`, or
`deliver_with_risk`. If LLM review times out, Harness falls back to deterministic
risk delivery rather than running blind fixes.

The fix subagent is deliberately narrow. It does not inherit the main agent chat
history and is not allowed to perform broad search, unrelated refactors, or
task-specific benchmark shortcuts. If 2 passes still do not satisfy review, the
system records `deliver_with_risk` and returns the final workspace to Harbor.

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

The pre-verifier review module uses deterministic heuristics as signal
extraction and GLM-5.2 as the final review judge. Post-verifier analysis can
later compare review predictions with Harbor results after scoring.

## If Given 10 More Hours

- Add richer language-specific LSP adapters and cache symbol indexes across turns.
- Add optional post-verifier analysis that can compare review predictions with
  Harbor `result.json` after scoring.
- Add command-level stuck detection from live trajectory callbacks if Harbor
  exposes a stable hook.
- Run full 89-task evaluation and compare against base Terminus-2.
