# R7 改版任务简报（所有子智能体先读这一份）

工作区根：`C:/Users/admin/WorkBuddy/2026-12-17-16-43-01`
基线（只读，不许改）：`.work/gh/zongson/R6/<你的目录>`（我们改版的蓝本），原仓库评审见 `docs/repo_review_zongson.md`。
你的产出目录：`science_skill/<题目英文目录>/`（已从 R6 拷好，只改你自己的这一个目录）。

## 背景
Bohrium「玻尔 × 北化第二期」共 10 道"写 Agent Skill 参赛"的产品题；本题组做 9 道（`challenge-aa714625` 评分有问题，不做）。
官方机制：评审把你的 Skill 装到 `/skills/weekly-skill`，用固定案例分别跑「基础 Agent」与「加载你 Skill 的 Agent」打分；评分维度：实际效果 40（完成度/正确性/完整性/可核验性）、使用增益 25（质量增益/效率增益/增益可验证性）、创新增益 15、可靠体验 10、生态贡献 10，另有 GitHub 公开链接 +5。
官方硬约束（每个 challenge JSON 末尾 `# Runtime contract`）：
- 提交包只收 **UTF-8 文本文件**：≤ 50 个文件、单文件 ≤ 500KB、总计 ≤ 2MB、无符号链接；不得含判分答案或正式测试输出。
- 执行时输入在 `/input/case.json`、`/input/task.md`；工作目录 `/app/work`；交付到 `/app/output`（含 `result.json`，保留原 `output_contract` 全部字段与 `case_id`）。预算 64 次模型请求 / 900 秒。
- 题面全文：`.work/gh/<challenge-id>.json` 的 `content` 字段（含评分表与 runtime contract），必读。

## 你的任务（在 `science_skill/<题目英文目录>/` 内）
1. **读题与审基线**：读题面 JSON；通读自己的 `SKILL.md`、`SUBMISSION.md`、`scripts/`。对照官方评分表与 `docs/repo_review_zongson.md` 找真实问题（不是改文风，是改会丢分的东西）。
2. **改 SKILL.md**：
   - frontmatter `name` 改为**无题号前缀的通用名**（见主对话给你的名字）；`description` 改写成"做什么 + 何时触发"的简洁英文（建议 220–420 字符，别堆功能清单；保留关键触发词，如 case.json / task.md / output_contract / result.json / 具体产物）。
   - 正文保持"最短成功路径在最前"，控制信息密度：路径约定（`/skills/weekly-skill/...`、`/input`、`/app/output`）、输入自动发现、输出契约与状态、失败边界与退出码、依赖与降级、已知限制；删掉与脚本行为不符或重复的内容；改完必须与脚本实际行为一致。
3. **代码审计与修复**：真跑主路径，找 bug（崩溃、状态不一致、声明了却没写盘的文件、非确定性、绝对路径泄漏、往 skill 目录写 `__pycache__`、缺依赖时裸 traceback、退出码与文档不符、对契约键名/形态的容错过窄）。修为准，不搞大重写；保持"标准库优先、缺依赖诚实降级"。改动后在 `SUBMISSION.md` 末尾"版本变更"里逐条写清修了什么。
4. **补本地验证与证据（最关键）**：
   - 在 skill 目录内新增 `selftest.py`（纯标准库、可独立运行、只用 `tempfile` 造合成样例，**不**向仓库写任何二进制产物）；断言覆盖：正常路径产物与契约字段、边界/失败路径退出码与 `result.json` 状态、复跑确定性（字节一致或声明范围内）、skill 目录零写入。跑通并记录输出。
   - 新增 `VALIDATION.md`：列出"自建合成样例 → 命令 → 实测结果（退出码、关键计数/数值、复跑哈希一致与否）→ 未验证的限制"。所有数字必须来自你真实运行，禁止编造。
   - 更新 `SUBMISSION.md` 的"好效果"：把本地实测数字写进去，并明确"本地合成验证，不代表平台分数"；如需对照，用"朴素做法/未加载 vs 加载本 Skill"的描述并注明是本地自建样例。
5. **目录体检**：`science_skill/<题目英文目录>/` 内只允许 UTF-8 文本（.md/.py/.txt/.json/.csv/.tsv/.svg 等）；删掉 `__pycache__`、`.pyc`、任何二进制；确认 ≤50 文件、≤500KB/文件、≤2MB 总计。可保留 `GITHUB_URL.txt`。
6. **不要做的事**：不改 `R6/`、`.work/gh/zongson/`、`docs/`、`AGENTS.md`、`.workbuddy/`、别的 `science_skill/<其他题目>` 目录；不调用平台提交接口；不装系统软件；不提交任何正式测试输出/答案。

## 环境提示（Windows + Git Bash）
- `python` 是 3.13；需要装包时：`env -u HTTPS_PROXY -u HTTP_PROXY -u https_proxy -u http_proxy python -m pip install -i https://mirrors.aliyun.com/pypi/simple/ <包>`（主对话已预装 python-pptx / PyMuPDF(fitz) / lxml / reportlab；Pillow、fontTools、matplotlib 原本就有；没有 LibreOffice / rsvg / inkscape）。
- 跑脚本前设 `PYTHONDONTWRITEBYTECODE=1`（或 `python -B`）；临时输入输出放 `tempfile.mkdtemp()` 或 `.work/tmp_<题号>/`（不要放 skill 目录里）。
- 没有 LibreOffice 时，PPT 类的真实 PDF/PNG 渲染只能走脚本里的降级路径（诚实 `partial`），不要伪造渲染。

## 交回主对话的报告（最后一条消息，≤ 25 行）
1. 改了哪些文件（新增/修改，一句话一条）；2. 修的真实问题（按影响排序）；3. 实测结果关键数字（selftest 通过/失败、退出码、确定性、文件数/大小）；4. 仍然没验证、有风险的点。
