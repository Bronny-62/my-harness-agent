# Vibe Coding 日志

本项目使用 AI 编程工具完成从 Harness 设计、代码实现、评测执行到交付文档整理的闭环。整体方式不是一次性让 AI 生成完整系统，而是采用 HITL（Human-in-the-loop）控制节奏：先讨论技术路线，再拆成可验证的小改动，最后用 Harbor/Terminal-Bench 结果反向检查 Harness 机制是否真的有效。

## 使用工具

- Codex：主力开发与实验编排工具，用于代码实现、测试补充、Harbor 评测运行、结果归档、失败分析和中文交付文档撰写。
- Cursor：用于代码 review、局部代码修改、上下文跳转和对复杂改动进行二次检查，重点覆盖 Harness 主流程、review/fix 逻辑和文档可读性。
- Harbor：Terminal-Bench 2.0 任务执行、agent 对接、Docker sandbox 管理和 verifier 评分。
- Terminal-Bench 2.0：核心评测数据集，用于验证 Harness 在真实终端任务中的表现。
- Git：版本管理、提交历史回溯、分支合并记录整理和 Vibe Coding 过程复盘。
- Git Worktree / 功能分支：适合并行推进 Harness 机制实验，例如 GLM 长上下文策略、review/fix loop、LSP 工具链等互不阻塞的改动。

## 关键 Prompt

以下 5 条 Prompt 中，第 5 条来自本次可见的 `/goal` 用户指令；第 1-4 条根据早期需求、commit 历史和设计文档还原为工程 Prompt，用于表达当时的开发意图，不伪装成逐字聊天原文。

1. **初始系统设计与开发计划**

   Prompt：

   > 我有一个基本思路：在 Harbor + Terminal-Bench 2.0 的环境下，选用 Terminus-2 作为 agent 内核，外加一层 harness 策略，做成一个轻量化的 harness 系统。这层 harness 主要负责 prompt 组织、上下文策略、环境/项目快照，以及产物的审查与修复，目标是在不换模型的前提下提高任务通过率。请先不要急着写代码，先帮我把这个思路落地：评估 Terminus-2 的能力边界和 Harbor 的 agent 接入方式，分析哪些能力直接复用 Terminus-2、哪些交给 harness 增强；说明 prompt、上下文、快照、执行策略、审查/修复和终止判断各自怎么组织；最后给出按优先级拆分的实现步骤和验证方式。

   产出：

   - 确认思路可行：以 Terminus-2 为 agent 内核，只在其上叠加一层轻量 harness 策略，而不重写终端 Agent。
   - 把 harness 层拆成可独立验证的模块：prompt 组织、上下文策略、环境/项目快照、完成策略、tracer，以及产物审查与修复的 review/fix loop。
   - 明确 Harbor 交付入口使用 `agent:AgentHarness`，让 harness 直接复用 Terminus-2 的执行能力，降低评审运行成本。

2. **实施前的工程约束与基础设施搭建**

   Prompt：

   在正式开发各项机制之前，我想先把工程底座和基本约束确定下来，避免后面边写边返工。这一阶段不追求功能完整，目标是把接入方式、技术栈、模型配置和评测入口固定成一个稳定、可复跑的骨架。请满足以下细节：
   1. 接入方式要稳定。Harbor 自定义 agent 的导入路径统一用 `agent:AgentHarness` 暴露，后续所有机制迭代都不改这个入口。
   2. 技术栈保持克制。用 Python 实现，依赖管理走 `uv`，不要引入过重的框架，也不要改动 Terminal-Bench 的任务语义。
   3. 模型配置集中管理。GLM-5.2 的 endpoint、token、推理预算等都放到 `.env` 里，并提供一份 `.env.example` 方便复现。
   4. 评测要能低成本跑。搭一个 `harness-eval` CLI 和几个评测 preset，先做一个小的 smoke 级 `light2`，再做一个 10 题的 `mixed10`。

   最后强调一条红线：review 阶段绝对不能读取 Harbor 的打分或 verifier 结果，自审查必须保持独立。希望这一步完成后，我能用一条命令稳定跑通评测，后面每次机制改动都能单独验证、互不干扰。

   产出：

   - 建立 `harness-eval` CLI、`light2` / `mixed10` preset、`.env.example` 和 `scripts/smoke_import.py`。
   - 补齐 GLM-5.2 endpoint、token budget、reasoning effort、LiteLLM metadata 等配置，并多轮校正：`fix: consolidate zai coding endpoint config`、`fix: align glm max tokens with official defaults`、`fix: restore glm official token budget`。
   - 通过 `pytest`、`compileall`、`scripts/smoke_import.py` 守住基础工程健康，确保后续迭代都能独立验证。

3. **CodeBrain-lite：任务前上下文快照与代码智能注入**

   Prompt：

   现在想给主 Agent 补一层任务前的上下文能力。请参考 CodeBrain 的思路，实现一套轻量的环境快照机制，让模型不必在任务早期把回合浪费在反复探索环境上（比如查路径、查版本、找测试入口、判断项目类型）。这里不用照搬成完整的 MCP 系统，做成一个轻量的 CodeBrain-lite 即可。请满足以下细节：
   1. 任务开始前注入「够用就行」的事实，包括环境快照、项目快照和任务约定，让模型不必从零摸索。
   2. 对代码类任务额外给一份可选的 `harness-lsp` 工具指引和搜索方向，但只给方向，不要把整棵文件树和大段源码塞进 prompt。
   3. 整套能力要可降级，当 `rg`、language server 之类的工具不可用时，不能卡住主 Agent，自动退回到替代的搜索和验证建议即可。

   产出：

   - 实现环境快照、项目快照、CodeBrain-lite hints 和 `harness-lsp` 工具接口（`feat: add autonomous lsp tool interface`、`feat: improve project root and generic validation discovery`）。
   - 在 prompt 中加入任务类型相关的验证建议与非交互式命令纪律（`fix: discourage interactive pager commands`）。

4. **Verifier 前的 Review/Fix 自审查闭环**

   Prompt：

   主 Agent 经常自认为做完了，实际还留着越界修改或验证缺口。我想在 Harbor 跑 verifier 之前，加一道独立的审查与修复闭环，作为交付前的最后一道门。请满足以下细节：
   1. 证据要先压缩。主 Agent 完成后，把轨迹、改动文件、验证证据和风险信号整理成一份精简的证据包，而不是把完整原始轨迹直接丢给审查，避免又长又吵。
   2. 审查要保持独立。由一个独立的审查 agent 基于证据包给出「通过」「需要修复」或「带风险交付」的判断，确定性的逻辑只负责抽取信号，最终结论交给它来下；并且审查阶段不能读取 Harbor 的 verifier 结果。
   3. 修复要有边界。一旦判为需要修复，就起一个隔离的修复 subagent，它不继承主 Agent 的聊天历史，只拿到要改的范围和要做的验证，限制轮数和改动范围，修完再回到同一个审查环节复查。
   4. 产物要可追踪。审查和修复的所有产物都按 run 和任务分层保存，方便后面复盘。

   另外，如果 GLM 调用太慢或推理过深拖累执行，请补上超时、截止时间和兜底策略。我期望这道闭环能在不读取官方打分的前提下，尽量逼近真实提交前的自检水平，把「已知会挂」的交付提前拦下来。

   产出：

   - 实现 compact evidence packet、anti-hack guard、verifier-proxy precheck、review 三态决策门与有界 fix subagent（`feat: add glm review fix loop`、`feat: add compact evidence packet`、`feat: add anti hack guard`、`feat: add verifier proxy precheck`、`feat: make review agent final decision gate`）。
   - 控制修复边界与隔离上下文：`fix: bound review fix loop and isolate fix sessions`、`feat: add adaptive fix budget`、`fix: nest fix pass review outputs by run`。
   - 补齐长调用与超时防护：`fix: bound main glm calls with timeout fallback`、`fix: keep glm main agent within deadline`，降低 timeout 长尾风险。

5. **/goal 模式下的自动对照评测实验**

   Prompt：

   请帮我设计并自动跑一组对照实验，用来验证 Harness 相对裸 Terminus-2 是否真有正向作用。先从 Terminal-Bench 2.0 里挑选大约 10 个有代表性、难度有梯度的任务作为评测集，并把任务设计记录到 `docs/EVALUATION_RESULTS_TEMPLATE.md`。然后做两组对照：实验组用我们的 Harness 依次运行这 10 个任务，对照组用同样模型 `zai/glm-5.2` 的裸 `--agent terminus-2` 跑同一批任务，两组都要保证模型、任务和环境一致，只有 Harness 这一个变量不同。每个任务的 Harbor 结果、tracer、review/fix 记录和 verifier 产物分别归档到 `result/by_harness/<任务名>` 和 `result/by_terminus2/<任务名>`，跑完后逐题对照通过率，并分析 Harness 在哪些任务上起了作用、是否有反作用。如果两组通过率几乎一致、区分度不够，就再追加 5 个难度为 hard 的任务拉开差距。

   请围绕一个明确的目标循环推进：让我们设计的 Harness 在这组任务上的通过数量比裸 Terminus-2 至少多 2 个。只要还没达到这个差距，就持续分析失败任务，能定位到明确系统缺陷的就直接修复、commit、再重跑评测；如果差距已经达到或超过 2 个，就视为目标达成，可以结束；如果反复优化后确实难以再靠修缺陷拉开差距，就停下来，生成一份审查报告说明当前结果和瓶颈。

   产出：

   - 形成 `result/by_harness` 与 `result/by_terminus2` 两套完整产物。
   - 得到 my-harness-agent `8/10`、裸 `terminus-2` `6/10` 的对照结果，差距达到 2 个任务。
   - 更新设计文档、评测结果、失败分析和 Vibe Coding 日志，使交付材料和真实实验结果一致。

## AI 帮到的地方

AI 的主要价值不是替代工程判断，而是把 Harness 开发中大量重复但必须严谨的工作压缩到可控周期内：阅读 Harbor/Terminus-2 接口、提出可实现的增量架构、生成代码骨架、补测试、批量运行评测、抽取结果并把失败模式整理成下一轮设计输入。人的角色是控制边界、确认技术取舍、判断哪些结果能作为交付证据。

- 通过 HITL 探讨技术选型与开发计划：先明确“不重写 agent 内核，而是增强 Terminus-2”的路线，再把工作拆成快照、prompt、tracer、review、fix、timeout、评测脚本和文档。这样每一步都有明确验收点，避免大而散的生成式改动。
- 高级编程能力和版本管理：AI 辅助实现了 `AgentHarness`、模型配置、证据包、guard、review/fix loop、CLI preset 和超时保护；Git 历史中保留了 `feat:`、`fix:`、`test:`、`docs:` 等清晰提交，便于回溯每次机制变化的意图。
- 利用派生工作树/功能分支并行开发：GLM 长上下文策略、LSP/review loop、fix budget 等改动可以通过功能分支或 worktree 独立推进，降低互相污染的风险。合并前再用 smoke test 和单元测试确认主干状态。
- 基于 `/goal` 模式有监督地自动跑对照评测实验：AI 按任务顺序运行 Harness 组和裸 `terminus-2` 组，把 Harbor jobs、tracer、review、verifier 输出分别归档到 `result/by_harness` 和 `result/by_terminus2`，并统计 8/10 vs 6/10 的对照结果。
- 结果抽取和失败归因效率高：AI 能从多层产物中快速定位 reward、AgentTimeoutError、review status、verifier stdout 和任务耗时，形成 `build-cython-ext`、`configure-git-webserver` 等关键差异样本。
- 文档交付能力稳定：AI 能把代码设计、实验数据、失败分析和 Vibe Coding 过程整理成中文文档，并保持和题目交付项对应，减少最后整理阶段的遗漏。

## AI 出错或不足

AI 在本项目中的问题主要集中在两个方面：一是早期容易低估模型运行时和 provider 兼容细节，二是容易把“本地证据看起来足够”误判成“官方 verifier 一定通过”。这些问题不是单次 prompt 能完全避免的，必须通过测试、评测和提交历史中的修复记录逐步收紧。

- 模型配置需要多轮纠偏：提交历史中出现了 `fix: consolidate zai coding endpoint config`、`fix: align glm max tokens with official defaults`、`fix: restore glm official token budget`，说明 AI 初期对 GLM-5.2 的 endpoint、token budget 和 LiteLLM metadata 处理不够稳，需要用官方配置和运行结果反复校正。
- reasoning 策略一开始偏重：`fix: disable glm deep thinking by default`、`fix: pass glm reasoning effort through call kwargs`、`fix: bound main glm calls with timeout fallback` 说明深推理并不总是收益，Terminal-Bench 中过长思考会直接挤压执行和 verifier 时间。
- review/fix loop 需要边界控制：`fix: bound review fix loop and isolate fix sessions`、`feat: add adaptive fix budget` 反映早期 fix 机制如果不隔离上下文、不限制轮数，容易从“交付前修补”变成“第二个无界 agent”。
- prompt 与快照容易过量：`fix: slim snapshot completion and lsp prompt injection` 说明 AI 倾向把更多信息塞进 prompt，但 Harness 的有效性依赖短而准的上下文，不是信息越多越好。
- 结果路径和记录结构需要工程化整理：`fix: nest fix pass review outputs by run`、`fix: create runtime events trace file` 说明日志产物如果没有稳定目录结构，后续分析和交付会变得困难。
- review 对任务形态的判断仍有盲区：`cancel-async-tasks` 的 Harness review 给出 passed，但官方 verifier 发现 `n_tasks > max_concurrent` 的取消清理场景失败。这说明 AI 生成的自测不一定覆盖官方关键边界。
- 安全/浏览器类任务需要更保守策略：`break-filter-js-from-html` 中 AI 能识别 payload 经过 filter 后保留，但无法本地启动 Chrome 时没有强制恢复支持文件并构造多 payload 备选，最终仍失败。

## 总结

这次 Vibe Coding 的核心经验是：Agent Harness 开发不能只看“代码能跑”，必须把模型行为、评测环境、日志证据和失败归因当成同一个系统来设计。可复用的经验主要有以下几点。

- 先定 Harness 边界，再写代码。继承 Terminus-2、只做增量策略层，是本项目能快速闭环的关键。如果一开始重写终端 agent，风险和时间成本都会明显上升。
- 每个机制都要有可观察产物。tracer、runtime events、evidence packet、review JSON、fix loop 记录不是附属品，而是后续判断 Harness 是否有效的证据基础。
- timeout 是 Harness 质量问题，不只是模型问题。对照组多个失败来自 AgentTimeoutError，说明完成策略、非交互命令、分页器规避、长命令处理和及时停止都能直接影响通过率。
- review 不能只看“做过测试”，还要看“测试是否贴近任务形态”。异步取消、服务端到端、浏览器安全 payload 这类任务都需要专门的 review/precheck 模板。
- 文档应在实验后更新，而不是凭设计预期写。最终交付文档必须引用真实 result、trace、review 和 verifier 结果，否则无法说明 Harness 机制是否有正向作用。
