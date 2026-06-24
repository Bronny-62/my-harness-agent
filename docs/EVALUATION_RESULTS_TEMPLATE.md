# Evaluation Results

Model: `zai/glm-5.2`  
Dataset: `terminal-bench@2.0`  
Agent: `agent:AgentHarness`

| Task | Difficulty | Category | Result | Jobs Path | Trace Path | Review Path |
|---|---|---|---|---|---|---|
| polyglot-rust-c | TBD | TBD | TBD | TBD | TBD | TBD |
| write-compressor | TBD | TBD | TBD | TBD | TBD | TBD |

## Mixed10 Results

| Task | Difficulty | Category | Result | Jobs Path | Trace Path | Review Path |
|---|---|---|---|---|---|---|
| fix-git | easy | software-engineering | TBD | TBD | TBD | TBD |
| overfull-hbox | easy | debugging | TBD | TBD | TBD | TBD |
| build-cython-ext | medium | debugging | TBD | TBD | TBD | TBD |
| nginx-request-logging | medium | system-administration | TBD | TBD | TBD | TBD |
| sqlite-db-truncate | medium | debugging | TBD | TBD | TBD | TBD |
| pypi-server | medium | software-engineering | TBD | TBD | TBD | TBD |
| break-filter-js-from-html | medium | security | TBD | TBD | TBD | TBD |
| configure-git-webserver | hard | system-administration | TBD | TBD | TBD | TBD |
| fix-code-vulnerability | hard | security | TBD | TBD | TBD | TBD |
| cancel-async-tasks | hard | software-engineering | TBD | TBD | TBD | TBD |

Overall pass rate: TBD / 10

## Notes

- Commands used:
  - `uv run harness-eval --preset light2`
  - `uv run harness-eval --preset mixed10`
- Hardware / environment:
  - TBD
- Run date:
  - TBD
