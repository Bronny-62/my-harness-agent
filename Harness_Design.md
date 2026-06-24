# Harness Design

本文档用于快速掌控当前仓库中的 Harness 系统实现。它只保留核心设计：总体定位、系统架构图、代码结构、主流程和关键边界。

## 1. 总体定位

当前系统不是重新实现一个 agent，而是在 Harbor `Terminus-2` 之上增加默认启用的 Harness 策略层。

核心目标：

- 主 agent 仍使用 Harbor `Terminus-2` 执行 Terminal-Bench 任务。
- Harness 在任务前注入精简任务契约、环境快照、项目快照、代码理解提示和完成策略。
- Harness 在主 agent 候选完成后生成 compact evidence packet，并在 Harbor verifier 前执行 GLM review agent 自审查与 bounded 精准修复。
- Review/Fix 不读取 Harbor `result.json`、reward 或 verifier 输出。
- 不针对具体 Terminal-Bench 题目写特例规则。

## 2. 系统架构图

```text
harness-eval / harbor run
  |
  v
agent.py: AgentHarness
  |
  v
harness/model_config.py
GLM-5.2 + adaptive reasoning + ZAI Coding endpoint + LiteLLM model_info
  |
  v
harness/prompts.py
system role: Terminus-2 稳定行为规范
user role: 任务 + snapshots + 当前终端状态
  |
  v
harness/snapshot.py
Task Contract + Environment Snapshot + Project Snapshot
  |
  v
harness/brain.py + harness/lsp_tool.py + harness/completion.py
CodeBrain-lite hints + conditional harness-lsp guidance + Completion Policy
  |
  v
Harbor Terminus-2 Main Agent
terminal execution in Docker / tmux sandbox
  |
  v
harness/tracer.py
prompts/ + turns.jsonl + workspace_manifest.json + runtime_events.jsonl
  |
  v
harness/evidence.py + harness/guard.py + harness/precheck.py
compact evidence packet + anti-hack findings + verifier-proxy precheck
  |
  v
harness/review.py
deterministic signal extraction + GLM review agent final gate
  |
  v
Decision Gate
  |
  +--> passed
  |      |
  |      v
  |    return to Harbor verifier
  |
  +--> fix_required
         |
       v
       harness/fix.py
       isolated bounded fix subagent, 2 passes default / 3 for long-horizon risk, 4 turns/pass
         |
         v
       "修复完成，请再次审查"
         |
         v
       review agent continues same review loop context
         |
         v
       passed or deliver_with_risk -> Harbor verifier
```

## 3. 代码结构

| 路径 | 当前职责 |
|---|---|
| `agent.py` | Harbor agent 入口，定义 `AgentHarness`，串联 prompt 拆分、主 agent、tracer、review-fix loop。 |
| `harness/model_config.py` | 为 `zai/glm-5.2` 注入 LiteLLM `model_info`，默认使用 `ZAI_API_BASE=https://open.bigmodel.cn/api/coding/paas/v4` 和 `HARNESS_LLM_MAX_TOKENS=65536`。 |
| `harness/reasoning.py` | 基于任务类型和 horizon 生成 adaptive reasoning、snapshot 长度、LSP 详细注入和 fix budget 策略；主 agent 默认不再是 `reasoning_effort=none`。 |
| `agent.py` | 在主 LLM call 外层加入 `HARNESS_MAIN_LLM_TIMEOUT_SEC=180` 保护；首轮/任意主调用超时后记录 runtime event，并用 fallback reasoning profile 重试一次。 |
| `harness/prompts.py` | 将 Terminus-2 稳定行为规范放入 system role，将任务、snapshot 和 terminal state 放入 user role。 |
| `harness/snapshot.py` | 生成精简 Task Contract、Environment Snapshot、Project Snapshot，并安装 sandbox 内 `harness-lsp` helper。 |
| `harness/brain.py` | CodeBrain-lite，输出项目栈识别、搜索建议、任务相关验证入口建议；仅在代码/复杂工程任务详细注入 LSP tool 使用说明。 |
| `harness/lsp_tool.py` | 在 sandbox 写入 `/tmp/harness-tools/harness-lsp`，提供 diagnostics/symbols/definition/references/hover；缺 language server 时降级。 |
| `harness/completion.py` | 注入完成前验证 checklist、恢复策略和非交互式命令纪律。 |
| `harness/tracer.py` | 写入 trace v2：`prompts/`、`turns.jsonl`、`workspace_manifest.json`、`evidence_packet.json`、`runtime_events.jsonl`、`summary.md`、`raw/`。 |
| `harness/evidence.py` | 生成 compact evidence packet，汇总 validation evidence、changed files、guard findings、precheck suggestions 和 subtrace compaction。 |
| `harness/guard.py` | Anti-Hack Guard，扫描 verifier/reward/result 访问、隐藏答案、密钥访问和评测脚本修改风险；只提供 review 信号，不中断主 agent。 |
| `harness/precheck.py` | Verifier-Proxy Precheck，不读取 Harbor verifier 产物，仅基于任务类型和项目状态给出候选验证路线。 |
| `harness/session.py` | 为 main/review/fix 生成稳定但隔离的 `session_id`，用于 provider-side cache/routing affinity。 |
| `harness/review.py` | deterministic 逻辑只做 signal extraction；GLM review agent 是最终裁判，输出 `review_status`、issues 和风险判断。 |
| `harness/fix.py` | 根据 review issue packet 直接运行隔离 fix subagent；默认最多 2 pass，长程/高风险任务最多 3 pass，每 pass 最多 4 turns，无单独 planner 步骤。 |
| `harness/cli.py` | `harness-eval` CLI，支持 `mixed10`、`light2`、单题和 dry-run。 |

## 4. 主运行流程

`AgentHarness.run()` 的核心流程：

```text
原始任务 instruction
  |
  v
build_enhanced_instruction()
  |
  v
split system/user prompt
  |
  v
写入 logs/tracer/<run_id>/<task>/prompts/system.md 和 user.md
  |
  v
调用 Terminus-2 主 agent 执行任务
  |
  +--> main LLM call timeout
         -> runtime_events.jsonl 记录 main_llm_timeout
         -> reasoning fallback 到 medium，再重试一次
  |
  v
主 agent candidate completion
  |
  v
写入 turns.jsonl、workspace_manifest.json、evidence_packet.json、runtime_events.jsonl、summary.md
  |
  v
review_task_trace_with_agent()
  |
  v
deterministic signal extraction + compact evidence packet
  |
  +--> review_status = passed
  |      -> 记录 review_passed 证据，交给 Harbor verifier
  |
  +--> review_status = fix_required
  |      -> fix subagent 只读取 review issue packet
  |      -> 修复后注入“修复完成，请再次审查”
  |      -> review agent 在同一 review loop context 中继续审查
  |
  +--> bounded fix 后仍未通过
         -> 记录 deliver_with_risk，交付最终 workspace 给 Harbor verifier
```

主 agent user prompt 的增强内容：

```text
<original benchmark instruction>

[Task Contract]
[Environment Snapshot]
[Project Snapshot]
[Code Intelligence Hints]
[Completion Policy]
Current terminal state
```

## 5. 关键设计边界

### 5.1 Review 与 Harbor verifier 分离

Review 只读取运行中可见信息：

- `prompts/user.md`
- `evidence_packet.json`
- `runtime_events.jsonl`
- `turns.jsonl` 的压缩摘要
- agent 自己执行的验证证据

Review 不读取 Harbor `result.json`、reward 或 verifier 输出。

### 5.2 Fix Subagent 上下文隔离

Fix subagent 不继承主 agent chat history，不读取完整主 trace，不读取完整 enhanced prompt。

Fix subagent 只看到：

- 基础 fix system prompt。
- review agent 生成的 issue packet。
- allowed scope。
- required fix。
- required verification。

### 5.3 LSP 是 tool + guidance

`harness-lsp` 是 sandbox 内 CLI tool，不是单纯 prompt skill。

模型可自主调用：

```bash
harness-lsp diagnostics [path]
harness-lsp symbols <file>
harness-lsp definition <file:line:col>
harness-lsp references <file:line:col>
harness-lsp hover <file:line:col>
```

缺少 language server 时返回 degraded，并提示 fallback 命令；不会在任务中自动安装重型 LSP 依赖。

### 5.4 上下文管理边界

Terminus-2 负责：

- terminal/tmux 主执行循环。
- 主 agent chat history。
- summarization。

Harness 负责：

- system/user prompt 拆分。
- 任务前 context 编排。
- 任务后 trace v2 结构化。
- pre-verifier review-fix loop。
