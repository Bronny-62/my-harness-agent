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
           - Offline Review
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
  `logs/tracer/` after execution. It does not steer the live model loop.
- **Offline review**: review reports and `change_manifest.json` proposals are
  generated after runs for human inspection and future harness iteration.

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

The offline review module uses deterministic heuristics first. A future version
can replace that with an LLM reviewer while preserving the same report format.

## If Given 10 More Hours

- Add optional full CodeBrain MCP integration.
- Parse Harbor verifier outputs directly into review reports.
- Add command-level stuck detection from live trajectory callbacks if Harbor
  exposes a stable hook.
- Run full 89-task evaluation and compare against base Terminus-2.
