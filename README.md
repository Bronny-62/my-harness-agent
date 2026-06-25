# my-harness-agent

![AgentHarness System Design](docs/assets/harness-system-design.png)

my-harness-agent 是一个基于 Harbor `Terminus-2` 的 Terminal-Bench 2.0 Agent Harness。它保留 Terminus-2 作为执行内核，在其上增加任务快照、完成策略、持久化 trace、证据包、review/fix loop 与 GLM-5.2 运行配置。

## 依赖与运行命令

### 安装

本地需要 `uv`、Docker/Colima、`tmux`，Python 版本由 `uv` 按项目配置管理。

```bash
uv sync
cp .env.example .env
```

在 `.env` 中填写 GLM-5.2 相关配置：

```dotenv
ZAI_API_KEY=<YOUR-KEY>
HARBOR_MODEL=zai/glm-5.2
ZAI_API_BASE=https://open.bigmodel.cn/api/coding/paas/v4
```

### 示例：运行 Terminal-Bench-2.0

使用本 Harness 运行 Mixed10：

```bash
uv run harness-eval --preset mixed10
```

直接通过 Harbor 运行：

```bash
uv run harbor run \
  --dataset terminal-bench@2.0 \
  --agent-import-path agent:AgentHarness \
  --model "$HARBOR_MODEL" \
  --env docker \
  --n-concurrent 1 \
  --yes \
  --env-file .env
```

运行裸 `terminus-2` 对照组：

```bash
uv run harbor run \
  --dataset terminal-bench@2.0 \
  --agent terminus-2 \
  --model "$HARBOR_MODEL" \
  --env docker \
  --n-concurrent 1 \
  --yes \
  --env-file .env
```

常用检查命令：

```bash
uv run python scripts/smoke_import.py
uv run harness-eval --task-name fix-git
uv run harbor run --help
```

## 交付物导航

- 代码入口：[`agent.py`](agent.py)
- Harness 主包：[`harness/`](harness/)
- 设计文档：[`docs/设计文档.md`](docs/设计文档.md)
- 评测与对照结果：[`docs/评测结果.md`](docs/评测结果.md)
- 失败分析：[`docs/失败分析.md`](docs/失败分析.md)
- Vibe Coding 日志：[`docs/Vibe-Coding日志.md`](docs/Vibe-Coding日志.md)
- 题目要求原文：[`题目A-Agent-Harness设计与实现.md`](题目A-Agent-Harness设计与实现.md)
