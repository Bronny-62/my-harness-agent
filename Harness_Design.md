# Harness Design

本文档用于描述当前仓库中已经实现的 Harness 系统设计，重点说明系统边界、运行流程、模块职责、日志产物、交付门控和后续优化方向。

当前系统目标不是重新实现一个 agent，而是在 Harbor `Terminus-2` 之上增加一层默认启用的 Harness 策略，使 agent 在 Terminal-Bench 2.0 任务中具备更好的上下文准备、轨迹记录、交付前自审查、精准修复和可信交付能力。

## 1. 总体定位

当前系统可以概括为：

```text
Terminus-2 runtime + 增强上下文编排 + 持久化 trace + pre-verifier review + bounded fix subagent
```

核心原则：

- 不改写 Harbor / Terminus-2 的主执行内核。
- 不读取 Harbor verifier 的 `result.json` 来决定任务运行中的修复。
- 不针对某个 Terminal-Bench 具体题目写特例规则。
- Harness 策略默认启用，不提供运行时开关。
- 自审查与修复发生在主 agent 完成之后、Harbor verifier 之前。
- fix subagent 只处理 review 明确指出的可修复问题，不做宽泛探索。

## 2. 系统架构图

```mermaid
flowchart TD
    CLI["harness-eval / Harbor CLI"] --> Harbor["Harbor runner"]
    Harbor --> AgentHarness["agent.py: AgentHarness"]

    AgentHarness --> ModelConfig["model_config.py<br/>GLM-5.2 model_info<br/>per-call max_tokens"]
    AgentHarness --> Snapshot["snapshot.py<br/>Task Contract<br/>Environment Snapshot<br/>Project Snapshot"]
    Snapshot --> Brain["brain.py<br/>CodeBrain-lite hints"]
    Snapshot --> Completion["completion.py<br/>Completion Policy<br/>Recovery Policy"]

    AgentHarness --> Terminus["Harbor Terminus-2<br/>main agent runtime"]
    Terminus --> Sandbox["Terminal-Bench sandbox<br/>Docker / tmux / shell"]

    Terminus --> Tracer["tracer.py<br/>PersistentTracer"]
    Tracer --> TraceLogs["logs/tracer/run_id/task/<br/>snapshot.md<br/>trace.jsonl<br/>commands.jsonl<br/>summary.md<br/>workspace_manifest.md<br/>raw/"]

    TraceLogs --> Review["review.py<br/>Pre-verifier Review"]
    Review --> ReviewLogs["logs/review/run_id/task/<br/>review.md<br/>review.json<br/>fix_plan.md if needed"]

    Review --> Decision{"recommended_decision"}
    Decision -->|deliver| Verifier["Harbor verifier"]
    Decision -->|human_review| Verifier
    Decision -->|run_fix_subagent| FixRunner["fix.py<br/>FixSubagentRunner"]

    FixRunner --> FixAgent["FixTerminus2<br/>max 4 turns"]
    FixAgent --> Sandbox
    FixAgent --> FixTrace["logs/tracer/run_id/task/fix_pass_1/"]
    FixTrace --> Review2["review.py<br/>post-fix review"]
    Review2 --> Verifier
```

## 3. 运行时序图

```mermaid
sequenceDiagram
    participant User as User / CLI
    participant Harbor as Harbor
    participant AH as AgentHarness
    participant Snap as Snapshot + Brain + Completion
    participant T2 as Terminus-2 Main Agent
    participant Tracer as PersistentTracer
    participant Review as Pre-verifier Review
    participant Fix as Fix Subagent
    participant Verifier as Harbor Verifier

    User->>Harbor: harbor run / harness-eval
    Harbor->>AH: import agent:AgentHarness
    AH->>Snap: build_enhanced_instruction()
    Snap-->>AH: original task + harness prompt sections
    AH->>Tracer: write snapshot.md
    AH->>T2: run(enhanced_instruction)
    T2->>Harbor: execute shell commands in sandbox
    T2-->>AH: complete or error
    AH->>Tracer: write workspace_manifest.md
    AH->>Tracer: write trace.jsonl / commands.jsonl / summary.md
    AH->>Review: review_task_trace()
    Review-->>AH: review.md / review.json / decision
    alt decision = run_fix_subagent
        AH->>Fix: generate fix_plan.md and run bounded repair
        Fix->>Harbor: execute minimal repair in same sandbox
        Fix->>Tracer: write fix_pass_1 trace
        Fix->>Review: post-fix review
    else decision = deliver or human_review
        AH-->>Harbor: return current workspace
    end
    Harbor->>Verifier: run official verifier
    Verifier-->>User: reward / result.json
```

## 4. 代码结构

| 路径 | 当前职责 |
|---|---|
| `agent.py` | Harbor 入口，定义 `AgentHarness`，继承 `Terminus2`，接入增强 prompt、tracer、review、fix subagent。 |
| `harness/model_config.py` | 为 `zai/glm-5.2` 注入 LiteLLM `model_info`，并设置默认 per-call `max_tokens`。 |
| `harness/snapshot.py` | 生成增强 instruction，包含 Task Contract、Environment Snapshot、Project Snapshot。 |
| `harness/brain.py` | CodeBrain-lite，识别项目栈、工具可用性、搜索建议和候选验证入口。 |
| `harness/completion.py` | 生成完成策略、验证 checklist、恢复策略和非交互式命令约束。 |
| `harness/tracer.py` | 非侵入式持久化 trace，写入 `trace.jsonl`、`commands.jsonl`、`summary.md`、`workspace_manifest.md` 等。 |
| `harness/review.py` | 基于 trace 和 workspace manifest 做 pre-verifier 自审查，输出结构化风险和交付决策。 |
| `harness/fix.py` | 根据 review 结果运行一次 bounded fix subagent，最多 4 turns。 |
| `harness/report.py` | review/report 辅助读写函数。 |
| `harness/text.py` | 文本截断工具。 |
| `harness/cli.py` | `harness-eval` CLI，支持 `mixed10`、单题和 dry-run。 |
| `scripts/smoke_import.py` | 验证 Harbor 可导入 `AgentHarness`。 |
| `tests/` | 覆盖 snapshot、brain、tracer、review、fix、completion、model config、CLI。 |

## 5. 主入口设计

`AgentHarness` 是当前系统唯一 Harbor agent 入口：

```text
uv run harbor run \
  --dataset terminal-bench@2.0 \
  --agent-import-path agent:AgentHarness \
  --model zai/glm-5.2 \
  --env docker
```

`AgentHarness.run()` 的核心流程：

1. 调用 `build_enhanced_instruction()` 生成增强 prompt。
2. 创建 `PersistentTracer`，写入 `snapshot.md`。
3. 调用 `super().run()`，将实际任务交给 Harbor `Terminus-2`。
4. 主 agent 完成后写入 workspace manifest、trajectory、summary。
5. 调用 `review_task_trace()` 做交付前自审查。
6. 如 review 建议 `run_fix_subagent`，调用 `FixSubagentRunner` 做一次精准修复。
7. 返回 Harbor，由官方 verifier 检验最终 workspace。

边界处理：

- 如果主 agent 抛异常，Harness 会尽量先落盘 trace summary，然后继续抛出异常，让 Harbor 记录失败。
- 如果 review 或 fix subagent 自身异常，系统会记录错误，但不让 Harness 辅助层把主 agent 已完成的任务直接变成异常。

## 6. 模型配置设计

当前默认模型是：

```dotenv
HARBOR_MODEL=zai/glm-5.2
ZAI_API_KEY=...
```

`harness/model_config.py` 做了两件事。

### 6.1 LiteLLM model_info

当调用方没有显式传入 `model_info` 时，为 `zai/glm-5.2` 注入：

```python
{
    "max_input_tokens": 1_000_000,
    "max_output_tokens": 131_072,
    "input_cost_per_token": 1.4 / 1_000_000,
    "cache_read_input_token_cost": 0.26 / 1_000_000,
    "output_cost_per_token": 4.4 / 1_000_000,
}
```

目的：

- 让 LiteLLM 正确认知 GLM-5.2 的上下文窗口和输出上限。
- 避免 unknown model fallback warning。
- 让 cost 和 token metadata 更接近真实情况。

### 6.2 Runtime per-call max_tokens

系统同时默认设置：

```dotenv
HARNESS_LLM_MAX_TOKENS=8192
```

这不是修改 GLM-5.2 的官方最大输出能力，而是限制每次 agent 调用的实际输出预算。这样做是因为 GLM-5.2 会消耗 reasoning tokens，如果让单次调用接近 128K，真实评测中可能出现长 reasoning 拖慢甚至卡住任务的问题。

当前设计是：

- `model_info.max_output_tokens = 131072`：描述模型能力。
- `llm_call_kwargs.max_tokens = 8192`：约束单次运行预算。
- 如果调用方显式传入 `llm_call_kwargs`，Harness 不覆盖。

## 7. 增强 Prompt 设计

主 agent 收到的最终 instruction 由以下部分组成：

```text
<original benchmark instruction>

[Task Contract]
[Environment Snapshot]
[Project Snapshot]
[Code Intelligence Hints]
[Completion Policy]
```

### 7.1 Task Contract

位置：`harness/snapshot.py`

作用：

- 保留原始任务目标，不让 agent 优化到其他目标。
- 要求先识别交付物、文件变更、服务行为或输出。
- 要求最小、可逆修改，并在完成前验证。

### 7.2 Environment Snapshot

位置：`harness/snapshot.py`

采集内容：

- 当前工作目录。
- `/app` 目录概览。
- Python、Node、Go、Rust、Java、C/C++ 等语言版本。
- pip、apt、apk、yum 等包管理器。
- `uname`、内存、磁盘。
- `rg`、`git`、`make`、`pytest`、`curl`、`tmux` 等工具可用性。

设计原则：

- 只做快速、稳定、低风险的环境探测。
- 探测失败时降级，不阻塞主 agent。
- 输出会被 `HARNESS_MAX_SNAPSHOT_CHARS` 控制长度。

### 7.3 Project Snapshot

位置：`harness/snapshot.py`

项目根发现策略：

1. 优先使用当前工作目录。
2. 如果在 git repo 中，使用 `git rev-parse --show-toplevel`。
3. 如果不在 repo 中，在 `/app` 下寻找 `.git`。
4. 如果没有 `.git`，寻找常见项目 marker。
5. 最后 fallback 到 `/app`。

识别 marker：

- Python：`pyproject.toml`、`requirements.txt`、`setup.py`、`pytest.ini`。
- Node/TS：`package.json`、`tsconfig.json`。
- Go：`go.mod`。
- Rust：`Cargo.toml`。
- C/C++/Make：`Makefile`、`CMakeLists.txt`。
- Java：`pom.xml`、`build.gradle`。
- Ruby/PHP：`Gemfile`、`composer.json`。
- 容器：`Dockerfile`、`docker-compose.yml`。
- 文档/数据：`README.md`、`*.tex`、`*.sql`、`*.csv`、`*.json`。

### 7.4 CodeBrain-lite

位置：`harness/brain.py`

当前不是完整 CodeBrain，也没有默认启动 LSP server。它提供轻量结构化代码理解：

- 识别项目栈。
- 识别工具可用性。
- 建议搜索工作流，例如优先 `rg` / `rg --files`。
- 建议候选验证入口，例如 `pytest`、`tsc --noEmit`、`go test ./...`、`cargo check`、`make` target、服务端口检查等。
- 工具缺失时给出 degraded 替代方案。

设计重点：

- 给 agent 结构化 affordance，而不是替 agent 直接做任务。
- 输出通用建议，不写具体题目答案。

### 7.5 Completion Policy

位置：`harness/completion.py`

按任务关键词粗分为：

- `service`
- `security`
- `data`
- `code`
- `media`
- `repository`
- `unknown`

每类任务会注入不同完成前 checklist。

通用策略：

- 先明确验收证据，再编辑。
- 完成前必须同时具备 artifact/state evidence 和 narrow validation evidence。
- 命令失败时检查 stderr/log，不重复撞同一命令。
- 多个快速诊断命令应合并为带 marker 的单条命令，减少 shell/tmux 排队歧义。
- 默认使用非交互式命令，避免 pager/editor/prompt：
  - `PAGER=cat`
  - `GIT_PAGER=cat`
  - `git --no-pager`
  - `--no-color`
  - bounded output
- 输出过大时切换到 `rg`、`head`、`tail`、`wc` 或过滤命令。

## 8. 上下文管理设计

当前系统有两层上下文管理。

### 8.1 Terminus-2 内置上下文管理

Terminus-2 负责主循环中的上下文维护、summarization 和 trajectory dumping。Harness 没有重写这部分。

### 8.2 Harness 外挂上下文编排

Harness 在任务开始前做 context orchestration：

- 注入环境信息。
- 注入项目结构信息。
- 注入 CodeBrain-lite hints。
- 注入完成/恢复策略。

Harness 还在任务完成后做 trace summarization：

- `trace.jsonl` 保存每步摘要。
- 大字段超过阈值时写入 `raw/`。
- review 默认读取摘要和 manifest，而不是把所有原始输出塞回模型上下文。

因此，当前系统的上下文压缩边界是：

- 在线主 agent 上下文压缩：Terminus-2 负责。
- 任务前上下文编排：Harness 负责。
- 任务后 trace 摘要与 raw 保存：Harness 负责。

## 9. Tracer 设计

位置：`harness/tracer.py`

Tracer 是非侵入式的：它不改变主 agent 的每一步决策，只在主 agent 完成后镜像 Harbor trajectory。

默认路径：

```text
logs/tracer/<run_id>/<task_name>/
```

主要产物：

| 文件 | 内容 |
|---|---|
| `snapshot.md` | 主 agent 实际收到的增强 instruction。 |
| `trace.jsonl` | 每个 trajectory step 的结构化摘要。 |
| `commands.jsonl` | 从 tool calls 中提取的命令记录。 |
| `summary.md` | run_id、状态、token、成本、trace 路径等摘要。 |
| `workspace_manifest.md` | 任务完成时的 workspace 状态。 |
| `files_changed.txt` | best-effort 变更文件列表。 |
| `raw/` | 大体积 raw/near-raw trajectory 字段。 |

`workspace_manifest.md` 包含：

- 当前目录。
- 项目根。
- git status。
- 最近提交。
- 变更或相关文件。

安全边界：

- manifest 排除 `.env`、`.git`、`__pycache__`、`node_modules`、`.venv`、`target`、`dist`、`build` 等。
- raw 日志用于人工审查，review 默认读取摘要。

## 10. Pre-verifier Review 设计

位置：`harness/review.py`

Review 的目标是在 Harbor verifier 之前判断当前交付是否可信，并决定是否需要 fix subagent。

Review 不读取：

- Harbor `result.json`
- verifier stdout/stderr
- reward

Review 读取：

- `snapshot.md`
- `trace.jsonl`
- `commands.jsonl`
- `workspace_manifest.md`
- agent 自己执行的验证证据

输出路径：

```text
logs/review/<run_id>/<task_name>/review.md
logs/review/<run_id>/<task_name>/review.json
```

结构化 schema：

```text
delivery_risk: low | medium | high
issues[]:
  id
  severity
  evidence
  why_it_matters
  fixable
  required_fix
  verification
completion_evidence[]
missing_evidence[]
recommended_decision: deliver | run_fix_subagent | human_review
```

当前 deterministic heuristics：

| 信号 | 风险 | 是否可修复 | 典型决策 |
|---|---|---|---|
| 未恢复的 error/failure/conflict | high | true | `run_fix_subagent` |
| 冲突标记仍存在 | high | true | `run_fix_subagent` |
| 没有 completion marker | high | true | `run_fix_subagent` |
| 没有验证证据 | medium | true | `run_fix_subagent` |
| 重复命令 | low | false | `deliver` |
| 大输出摘要截断 | low | false | `deliver` |

交付判定：

- 如果存在 high/medium 且 fixable 的 issue：`run_fix_subagent`。
- 如果存在 high 但不可精准修复：`human_review`。
- 否则：`deliver`。

## 11. Fix Subagent 设计

位置：`harness/fix.py`

fix subagent 是当前 Harness 中的“精准修复闭环”。

触发条件：

```text
recommended_decision == run_fix_subagent
AND 存在 severity in {high, medium}
AND issue.fixable == true
```

运行约束：

- 只允许 1 次 fix pass。
- `FIX_MAX_TURNS = 4`。
- 使用独立 `FixTerminus2`。
- 使用同一 sandbox environment。
- 使用独立日志目录：
  - Harbor agent log：`agent/fix_subagent/`
  - tracer：`logs/tracer/<run_id>/<task_name>/fix_pass_1/`
- fix subagent 异常不会直接让主 agent 已完成结果崩掉；异常会落盘到 fix trace summary。

运行前必须生成：

```text
logs/review/<run_id>/<task_name>/fix_plan.md
```

`fix_plan.md` 内容：

- 要解决的 issue id。
- required fix。
- verification。
- 边界约束：
  - 只做最小修复。
  - 不做无关重构。
  - 不做宽泛探索。
  - 不做 benchmark/task-specific shortcut。
  - 修复后必须执行指定或最接近的验证。

fix prompt 包含：

- 原始任务。
- review issues。
- fix plan。
- workspace manifest。
- 最近关键状态摘要。
- 明确要求：先确认目标状态，再做最小修复，再运行指定验证。

修复后：

1. 写入 fix trace。
2. 重新 review fix trace。
3. 返回 Harbor verifier。

## 12. CLI 与评测入口

位置：`harness/cli.py`

主要命令：

```bash
uv run harness-eval --preset mixed10
uv run harness-eval --task-name fix-git
uv run harness-eval --task-name fix-git --dry-run
uv run harness-eval --all
```

`mixed10` 当前包含：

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

CLI 会：

- 读取 `.env`。
- 检查必要 API key。
- 为每个任务设置 `HARNESS_TASK_NAME`。
- 顺序执行任务，降低日志目录混淆和并发不确定性。

## 13. 环境变量

| 变量 | 作用 | 默认值 |
|---|---|---|
| `HARBOR_MODEL` | Harbor 模型名 | `zai/glm-5.2` |
| `ZAI_API_KEY` | Z.AI API key | 无，用户手动写入 |
| `ZAI_API_BASE` | 可选自定义 Z.AI-compatible endpoint | 空 |
| `HARBOR_DATASET` | Harbor dataset | `terminal-bench@2.0` |
| `HARBOR_ENV` | Harbor environment | `docker` |
| `HARBOR_JOBS_DIR` | Harbor job 输出目录 | `jobs/terminal-bench` |
| `HARBOR_N_CONCURRENT` | 并发数 | `1` |
| `HARNESS_LOG_DIR` | Harness 基础日志目录 | `logs` |
| `HARNESS_TRACE_DIR` | tracer 目录 | `logs/tracer` |
| `HARNESS_REVIEW_DIR` | review 目录 | `logs/review` |
| `HARNESS_RUN_ID` | 手动指定 run id | 当前 UTC 时间 |
| `HARNESS_TASK_NAME` | 手动指定 task name | 从 instruction 推断 |
| `HARNESS_MAX_SNAPSHOT_CHARS` | snapshot 最大字符数 | `12000` |
| `HARNESS_LLM_MAX_TOKENS` | 每次 LLM 调用输出预算 | `8192` |

## 14. 当前验证状态

当前已验证：

```bash
uv run ruff check .
uv run pytest
uv run python scripts/smoke_import.py
uv run harness-eval --task-name fix-git --dry-run
uv run harness-eval --task-name fix-git
```

最近一次真实 `fix-git` 结果：

```text
reward: 1.0
exceptions: 0
runtime: about 3m06s
```

对应关键产物：

```text
jobs/terminal-bench/2026-06-24__16-35-11/result.json
logs/tracer/20260624T083555Z/fix-git/summary.md
logs/tracer/20260624T083555Z/fix-git/workspace_manifest.md
logs/review/20260624T083555Z/fix-git/review.md
```

该次 review 结果：

```text
delivery_risk: low
recommended_decision: deliver
fix subagent: not triggered
```

这说明当前闭环在一个简单任务上符合预期：主 agent 完成任务，tracer 记录轨迹，review 判断交付风险低，不触发不必要修复，最后 Harbor verifier 通过。

## 15. 当前优势

### 15.1 对 Terminus-2 的侵入低

系统继承 `Terminus2`，不重写终端控制、模型调用、summarization、trajectory dump 等复杂逻辑，因此工程风险相对可控。

### 15.2 评测前自审查闭环已经成型

当前已经不是单纯“离线分析日志”，而是在 Harbor verifier 前完成：

```text
main agent -> trace -> review -> optional fix -> verifier
```

### 15.3 日志可审查性较好

每次任务保留：

- 增强 prompt。
- 命令轨迹。
- 大输出 raw 文件。
- workspace manifest。
- review schema。
- fix plan。

这有利于人工复盘和后续自动优化。

### 15.4 通用性优先

Project Snapshot、CodeBrain-lite、Completion Policy、Review 都没有对某个具体 Terminal-Bench 任务写死规则。

## 16. 当前局限

### 16.1 Review 仍是 deterministic heuristic

当前 review 不调用 LLM reviewer。优点是稳定、便宜、透明；缺点是对复杂任务语义理解有限。

例如：

- 可能识别出“有验证命令”，但不理解验证是否真正覆盖任务要求。
- 可能看到工作区 clean，却不理解变更是否符合题意。
- 对服务类任务、数据类任务的正确性判断仍偏浅。

### 16.2 Fix subagent 只做一轮

当前 v1 固定最多 1 pass、4 turns。这能避免 runaway loop，但复杂任务可能需要更多有监督迭代。

### 16.3 CodeBrain-lite 还不是 LSP 级代码理解

当前只做 marker、工具、脚本、验证入口建议，不做：

- symbol graph。
- reference search。
- type-aware diagnostics。
- call hierarchy。
- semantic patch planning。

### 16.4 缺少在线 stuck detector

当前 stuck 主要通过 prompt 约束和 post-run review 判断，没有在主 agent 运行中实时检测：

- 长时间无命令。
- 同一命令重复。
- pager/editor 状态。
- LLM reasoning 时间过长。

### 16.5 Review 与 fix 之间缺少 LLM 语义推理层

当前 fix plan 来自 deterministic issue schema。它能覆盖明显问题，如无验证、冲突标记、失败未恢复；但对复杂偏差的“为什么错、该怎么修”能力有限。

## 17. 建议优化路线

### P0：扩大真实任务覆盖

目标：确认当前 Harness 在 `mixed10` 上的真实表现。

建议：

```bash
uv run harness-eval --preset mixed10
```

重点审查：

- 哪些任务 review 判定为 low 但 verifier 失败。
- 哪些任务 review 判定为 run_fix_subagent 后修复成功。
- 哪些任务卡在 service、dependency、long-running command。

### P1：引入 LLM reviewer，但保持 deterministic schema

建议做法：

- 保留当前 `ReviewDocument` schema。
- deterministic review 先生成基础 issue。
- LLM reviewer 只补充或修正 issue，不直接自由发挥。
- LLM reviewer 不能读取 Harbor `result.json`。
- LLM reviewer 输入必须是 trace summary、commands、workspace manifest、原始任务和验证证据。

收益：

- 更好判断“验证是否真的覆盖任务”。
- 更好识别任务要求与实际变更之间的偏差。
- 更好生成 precise fix plan。

### P2：增强 Fix Subagent 的执行门控

可增加：

- fix 前 workspace diff 快照。
- fix 后 diff 对比。
- 限制允许修改路径。
- 强制执行 review 指定 verification。
- fix subagent 完成后，如果仍 high risk，写入 `needs_human_review.md`。

### P3：接入更强 CodeBrain

当前 CodeBrain-lite 可升级为：

- Python：`pyright` / `ruff` / `pytest --collect-only`。
- TypeScript：`tsc --noEmit` / package script parser。
- Go：`go list` / `go test`。
- Rust：`cargo metadata` / `cargo check`。
- 通用：基于 `rg --files`、AST parser 或 language-specific index 生成结构化 code map。

关键原则：

- 不要默认启动重型 LSP 导致评测变慢。
- 先做按需、轻量、可降级的 structured diagnostics。

### P4：在线 stuck detection

如果 Harbor 暴露稳定 hook，可在主循环中增加：

- pager/editor 检测。
- repeated command 检测。
- no-progress 检测。
- long LLM call 或 long shell command 告警。

当前可以先通过 prompt 和 review 间接覆盖，但在线检测会更强。

### P5：post-verifier 学习闭环

运行中 Harness 不能依赖 Harbor `result.json`，但评测结束后可以做离线分析：

```text
review prediction vs verifier reward
```

可生成：

- false positive：review 认为 high/medium，但 verifier pass。
- false negative：review 认为 low，但 verifier fail。
- prompt policy 改进建议。
- task family 失败模式统计。

这部分属于评测后自进化，不影响运行中公平性。

## 18. 当前设计边界总结

当前系统已经实现：

- Python-only。
- Harbor `Terminus-2` 内核。
- GLM-5.2 默认模型配置。
- Environment Snapshot。
- Project Snapshot。
- CodeBrain-lite。
- Completion Policy。
- Persistent Tracer。
- Workspace Manifest。
- Pre-verifier Review。
- Bounded Fix Subagent。
- `mixed10` CLI。
- 单题真实 smoke 验证。

当前系统尚未实现：

- 完整 LSP/CodeBrain。
- LLM reviewer。
- 多轮 fix 自进化。
- 在线 stuck detector。
- TUI / Web UI。
- 多 agent 并行搜索。
- 全量 89 题稳定性结论。

一句话总结：

```text
这是一个以 Terminus-2 为执行内核、以 Harness 为交付可信度增强层的通用评测 agent。
它当前最强的部分是“任务前上下文增强 + 任务后可审查 trace + verifier 前风险门控”；
下一阶段最值得投入的是“LLM reviewer + 更强验证语义 + mixed10/全量任务统计闭环”。
```
