# Agent Harness 设计 Take-home Assignment

> **智谱AI · AutoClaw 团队 · Agent 算法实习生**

---

## 任务

设计并实现一个 Agent Harness，在 [Terminal-Bench 2.0](https://tbench.ai/) 上取得尽可能高的任务通过率。

Terminal-Bench 2.0 是业界主流的 Agent 能力评测基准，包含 89 道真实世界任务（系统运维、DevOps、安全、数据处理等），使用 [Harbor](https://github.com/harbor-framework/harbor) 框架进行评测。

> 我们评估的不是模型能力，而是你的 Harness 设计。同一个模型，不同的 Harness 可以产生截然不同的通过率。

---

## 要求

### 1. 实现你的 Agent Harness

构建你自己的 Agent，能在 Terminal-Bench 的 Docker 沙箱环境中自主完成任务。你需要设计：

- **Prompt 构造**：怎么组织任务描述、环境信息、历史操作？
- **执行策略**：先 plan 再 act？还是边做边调整？
- **错误恢复**：命令失败、输出异常时怎么处理？
- **上下文管理**：对话太长时怎么压缩或裁剪？
- **终止判断**：怎么知道任务完成了？

### 2. 运行评测

使用 Harbor 框架评测你的 Agent：

```bash
pip install harbor

harbor run \
  --dataset terminal-bench@2.0 \
  --agent-import-path your_agent:YourAgent \
  --model <你选择的模型>
```

- 至少运行 **10 道题**（建议覆盖 easy / medium / hard）
- 模型不限（GPT-4o、Claude、DeepSeek、GLM 等均可）

### 3. 必须使用 Vibe Coding

使用 Cursor、Claude Code、Copilot、Windsurf 等 AI 编程工具辅助开发，并记录使用过程。

---

## 交付物

### 代码
- GitHub 仓库，包含完整的 Agent Harness 代码
- README：安装方式、运行命令

### 评测结果
- 每道题 pass/fail
- 总通过率

### 设计文档（≥800 字）

- **Harness 架构**：整体设计 + 流程图
- **关键设计决策**：你做了哪些选择？为什么？尝试过但放弃的方案？
- **失败分析**：挑 2-3 道没过的题，分析原因——是模型能力不够还是 Harness 设计的问题？你会怎么改进？
- **如果再给你 10 小时**，你会优先做什么？

### Vibe Coding 日志
- 用了哪些工具？
- 3-5 个关键 prompt
- AI 帮了你什么？坑了你什么？

---

## 评分

| 维度 | 权重 |
|------|------|
| Harness 设计质量 | 40% |
| 任务通过率 | 25% |
| 失败分析深度 | 15% |
| Vibe Coding 能力 | 10% |
| 文档表达 | 10% |

> **失败分析比通过率更重要。** 我们更想看你对问题的理解深度，而不是单纯的高分。

---

## 参考资料

- [Harbor 文档](https://harborframework.com/docs) — 评测框架
- [Terminal-Bench 2.0](https://github.com/harbor-framework/terminal-bench-2) — 任务集
- [Meta-Harness](https://github.com/stanford-iris-lab/meta-harness-tbench2-artifact) — 当前 SOTA（76.4%），核心技巧：environment bootstrapping
- [WolfBench](https://wolfbench.ai/) — 五指标评估方法论
- [Anthropic: Building Effective Agents](https://www.anthropic.com/engineering/building-effective-agents) — Agent 设计最佳实践

---

## 时间

- **预算**：5-10 小时
- **截止**：收到题目后 7 天内
- **提交**：创建 **私密 GitHub 仓库**，添加 [`Starrylyn`](https://github.com/Starrylyn) 为 Collaborator，并将仓库链接发送至 `hanlin.zhao@aminer.cn`

---

*智谱AI · AutoClaw 团队*
