# Harness Design

本文档用于快速掌控当前仓库中的 Harness 系统实现。它只保留核心设计：系统定位、架构图、代码结构、主流程和关键边界。

## 1. 总体定位

当前系统不是重新实现一个 agent，而是在 Harbor `Terminus-2` 之上增加一层默认启用的 Harness 策略。

整体目标：

```text
Terminus-2 runtime
  + 增强上下文编排
  + 持久化 trace
  + pre-verifier review
  + bounded fix subagent
```

核心原则：

- 主执行内核仍然是 Harbor `Terminus-2`。
- Harness 不读取 Harbor verifier 的 `result.json` 来决定运行中修复。
- Harness 不针对具体 Terminal-Bench 题目写特例规则。
- Environment Snapshot、Project Snapshot、CodeBrain-lite、Tracer、Review、Fix Subagent 默认启用。
- 自审查和修复发生在主 agent 完成之后、Harbor verifier 之前。
- Fix Subagent 只处理 review 明确指出的可修复问题。

## 2. 系统架构图

```text
harness-eval / harbor run
  |
  v
Harbor Runner
  |
  v
agent.py: AgentHarness
  |
  v
harness/model_config.py
GLM-5.2 model_info + per-call max_tokens
  |
  v
harness/snapshot.py
Task Contract + Environment Snapshot + Project Snapshot
  |
  v
harness/brain.py + harness/completion.py
CodeBrain-lite hints + Completion Policy
  |
  v
Harbor Terminus-2 Main Agent
terminal execution in Docker / tmux sandbox
  |
  v
harness/tracer.py
snapshot.md + trace.jsonl + commands.jsonl + workspace_manifest.md
  |
  v
harness/review.py
Pre-verifier Review: delivery_risk + issues + recommended_decision
  |
  v
Decision Gate
  |
  +--> deliver / human_review
  |      |
  |      v
  |    Harbor Verifier
  |
  +--> run_fix_subagent
         |
         v
       harness/fix.py
       Bounded Fix Subagent, max 4 turns
         |
         v
       post-fix review
         |
         v
       Harbor Verifier
```

核心 Harness Design 模块：

- `AgentHarness`：统一入口和流程编排。
- `model_config`：GLM-5.2 模型元数据和单次输出预算。
- `snapshot`：任务前上下文注入。
- `brain`：轻量代码理解和验证入口建议。
- `completion`：完成前验证、恢复策略、非交互式命令纪律。
- `tracer`：任务后轨迹和 workspace 状态持久化。
- `review`：Harbor verifier 前的交付风险判断。
- `fix`：根据 review issue 执行一次精准修复。

## 3. 代码结构

| 路径 | 当前职责 |
|---|---|
| `agent.py` | Harbor agent 入口，定义 `AgentHarness`，继承 `Terminus2`，串联增强 prompt、tracer、review、fix subagent。 |
| `harness/model_config.py` | 为 `zai/glm-5.2` 注入 LiteLLM `model_info`，并设置默认 per-call `max_tokens=8192`。 |
| `harness/snapshot.py` | 生成增强 instruction，包含 Task Contract、Environment Snapshot、Project Snapshot。 |
| `harness/brain.py` | CodeBrain-lite，识别项目栈、工具可用性、搜索方式和候选验证入口。 |
| `harness/completion.py` | 注入完成策略、验证 checklist、恢复策略和非交互式命令约束。 |
| `harness/tracer.py` | 写入持久化轨迹：`trace.jsonl`、`commands.jsonl`、`summary.md`、`workspace_manifest.md`。 |
| `harness/review.py` | 基于 trace 和 workspace manifest 做 pre-verifier review，输出风险、issue 和交付决策。 |
| `harness/fix.py` | 根据 review 结果运行一次 bounded fix subagent，最多 4 turns。 |
| `harness/cli.py` | `harness-eval` CLI，支持 `mixed10`、单题和 dry-run。 |
| `tests/` | 单元测试，覆盖 snapshot、brain、completion、tracer、review、fix、model config、CLI。 |

## 4. 主运行流程

`AgentHarness.run()` 是核心流程：

```text
原始任务 instruction
  |
  v
build_enhanced_instruction()
  |
  v
写入 logs/tracer/<run_id>/<task>/snapshot.md
  |
  v
调用 Terminus-2 执行主任务
  |
  v
主 agent 完成或异常
  |
  v
写入 workspace_manifest.md、trace.jsonl、commands.jsonl、summary.md
  |
  v
review_task_trace()
  |
  v
根据 recommended_decision 判断：
  |
  +--> deliver：直接交给 Harbor verifier
  |
  +--> human_review：记录风险后交给 Harbor verifier
  |
  +--> run_fix_subagent：生成 fix_plan.md，运行一次 fix subagent，再 review
```

主 agent 收到的增强 instruction 结构：

```text
<original benchmark instruction>

[Task Contract]
[Environment Snapshot]
[Project Snapshot]
[Code Intelligence Hints]
[Completion Policy]
```

## 5. 关键设计边界

### 5.1 Review 与 Harbor verifier 分离

Review 是 Harness 自己的交付前审查，不依赖 Harbor `result.json`、reward 或 verifier 输出。

Review 只读取：

- `snapshot.md`
- `trace.jsonl`
- `commands.jsonl`
- `workspace_manifest.md`
- agent 自己执行的验证证据

Review 输出：

```text
logs/review/<run_id>/<task>/review.md
logs/review/<run_id>/<task>/review.json
```

### 5.2 Fix Subagent 是精准修复，不是无限自进化

触发条件：

```text
recommended_decision == run_fix_subagent
AND 存在 high/medium severity
AND issue.fixable == true
```

约束：

- v1 只允许一次 fix pass。
- 最多 4 turns。
- 修复前生成 `fix_plan.md`。
- 只修 review 指定 issue。
- 不做无关重构、宽泛探索或题目特化捷径。

### 5.3 上下文管理边界

Terminus-2 负责：

- 主循环上下文维护。
- summarization。
- terminal execution。

Harness 负责：

- 任务前上下文编排。
- 任务后 trace 摘要。
- review 所需日志结构化。
- fix subagent 的触发和边界控制。

### 5.4 当前已验证状态

当前已跑通：

```bash
uv run ruff check .
uv run pytest
uv run python scripts/smoke_import.py
uv run harness-eval --task-name fix-git --dry-run
uv run harness-eval --task-name fix-git
```

最近一次真实 `fix-git`：

```text
reward: 1.0
exceptions: 0
review decision: deliver
fix subagent: not triggered
```
