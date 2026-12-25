# science_skill — BUCT 分站赛第二期科研 Skill

本仓库收录 Bohrium Playground「高校挑战赛 · 北京化工大学分站赛 · 第二期」的 9 道题参赛 Skill（第 10 题 `challenge-aa714625` 评分异常，未做）。

作品基于公开仓库 `zongson/buct-p2-science-skills` 的 R6 版本改版：重写触发描述、修复真实 bug、补齐可复跑的本地验证证据。每个目录都是一个独立的单题提交包，直接包含 `SKILL.md` + 文本资源，符合官方「≤50 个 UTF-8 文本文件、单文件 ≤500KB、总计 ≤2MB、无符号链接」的约束。

仓库地址：https://github.com/185www/science_skill

## 题目与目录对照

| 目录（题目英文名） | challenge_id | 题目 | Skill name | 自测 |
|---|---|---|---|---|
| `research_data_cleaning_and_processing/` | `challenge-a0e888fa` | 科研数据清洗与处理 | `scientific-data-cleaning` | 125 断言，rc 0 |
| `statistical_analysis_and_interpretation/` | `challenge-c0e1e220` | 统计分析与结果解读 | `auditable-statistical-analysis` | 159 断言，rc 0 |
| `research_data_visualization/` | `challenge-9562cc8d` | 科研数据可视化 | `scientific-figure-pipeline` | 88 断言，rc 0 |
| `multistep_scientific_data_analysis/` | `agent-6aefb2fd` | 科研多步骤数据分析 Skill | `multistep-data-analysis` | 103 断言，rc 0 |
| `series_figures_asset_and_style_unification/` | `challenge-c6011c12` | 科研绘图·系列图素材与风格统一 | `scientific-series-unify` | 261 断言，rc 0 |
| `figure_text_repair_and_bilingual_layout/` | `challenge-f2630d48` | 科研绘图·文字修正与中英双语排版 | `scientific-label-repair` | 153 断言，rc 0 |
| `research_paper_to_academic_presentation/` | `ppt-c7b80f0d` | 论文转学术 PPT | `paper-to-academic-deck` | 156 断言，rc 0 |
| `academic_presentation_generation_and_editing/` | `ppt-6ad93034` | 学术 PPT 生成与编辑 | `academic-slides-editor` | 102 断言（无 LibreOffice 基线），rc 0 |
| `academic_presentation_template_and_layout_adaptation/` | `ppt-710fbc72` | 学术 PPT 模板与格式适配 | `academic-template-transfer` | 326 断言，rc 0 |

各目录基线记录合计 **1473 条自测断言**，环境与结果见各自 `VALIDATION.md`。清洗（125 条）、多步骤（103 条）、PPT 生成编辑（102 条）保留 R7；其余 6 题保留 R8。清洗 R8 的硬失败路径在平台评分中出现 75.0→5.0 回归，已回退；多步骤与 PPT 生成编辑的 R8 增量未提高平台分（73.33 对 74.0、70.0 对 72.67），也回退到 R7。每个目录的 `VALIDATION.md` 记录了本地合成样例、命令、实测数字和未验证边界；`GITHUB_URL.txt` 指向本仓库中对应题目的目录，满足 GitHub 公开链接的加分项。

## R8 第二轮改版要点（历史记录）

> 注：当前保留 R8 的是统计、可视化、系列图、文字修正、论文转 PPT、模板适配 6 题；清洗、多步骤、PPT 生成编辑 3 题已回退到 R7。以下 R8 要点是第二轮改动内容，具体行为以当前目录为准。

R8 当时按 `docs/github_research_round2.md` 的借鉴点在 8 个 Skill 中补充：`--verify` 重放与哈希比对、契约别名与未映射必填键失败、早期 `partial` 骨架、单源数字/审计账本（清洗 change_log/quality_report、统计 analysis_plan/assumptions、多步骤 steps.jsonl、可视化 qa.json/glyph_coverage）、模板填充契约 `template_spec.json`、action title/ghost-deck 检查、编辑范围 `edit_scope.json`/差异报告、样式 lint 与复用治理。每题细节见各自 `SUBMISSION.md` 的「版本变更（R8）」与 `VALIDATION.md`。

## 每个目录里有什么

- `SKILL.md`：给执行 Agent 的说明（frontmatter `name` / `description` + 最短成功路径 + 输入发现 + 契约/状态/退出码 + 依赖与降级 + 限制）。
- `scripts/`（统计分析题的脚本在顶层）：实际执行脚本；改动在 `SUBMISSION.md` 的「版本变更」中逐条列明。
- `SUBMISSION.md`：按官方「好任务 / 好作品 / 好效果」评分表写的提交说明 + 版本变更。
- `VALIDATION.md`：本地自建合成样例 → 命令 → 实测数字 → 未验证限制。
- `selftest.py`：可复跑的本地回归测试，只用 `tempfile`，不往仓库写产物。
- `GITHUB_URL.txt`：本题在本仓库的公开链接。

## 主要改版点

1. **触发描述重写、去题号**：`description` 改为「做什么 + 何时触发」的英文短描述；`name` 去掉 `d1-` / `ppt-` 等题号前缀。
2. **修复真实 bug（每题 6–10 处，均有实测证据）**，例如：
   - 数据清洗：契约值含 URL 时崩溃、Latin-1 被误解码、Decimal 精度丢失、失败版 `result.json` 字段缺失。
   - 统计分析：`%10g` 把格式宽度当精度、ragged CSV 触发 `IndexError`、显式 `--design` 被忽略、回归误选 `id` 列。
   - 数据可视化：GBK 终端打印 `✓` 把成功运行写成 `failed`、契约被误读、小画布标签裁切。
   - 多步骤分析：模式 A 忽略命令行参数、空矩阵 `IndexError`、契约路径声明未落盘。
   - 系列图统一：像素校验恒真、PyMuPDF 日志污染 stdout、`--reuse` 优先级反转。
   - 文字修正：掩膜可写区排版、单个标签失败不再拖垮整图、`--verify` 失败后仍写 `success`。
   - 论文转 PPT：负秒数预算、跨句否定词漏报、缺 `sources` 时伪造空页、几何重叠。
   - PPT 生成编辑：题注编号被当伪造数字、伪引文未拦截、ZIP 时间戳导致字节不一致、未授权页「字节不变」原为硬编码。
   - 模板适配：0 页模板导出的 `sldIdLst` 顺序违反 schema、`graphicFrame` 不随画布缩放、顶层 `sources` 恒为 `null`。
3. **新增本地验证证据**：每题 `selftest.py` + `VALIDATION.md`，补上基线最缺的可复跑证据；数字均注明「本地合成验证，不代表平台分数」。
4. **标准库优先、诚实降级**：数据分析与绘图题主路径只用标准库；PPT 线在缺少渲染器时输出 `partial` 并说明限制，不伪造渲染结果。

## 复跑自测

```bash
cd science_skill/<题目英文目录>
PYTHONDONTWRITEBYTECODE=1 python -B selftest.py
```

需要 matplotlib / PyMuPDF / python-pptx / lxml / reportlab；缺少 LibreOffice 时 PPT 题走 OOXML 示意降级（预期行为）。

## 已知边界

- 自测基于本地合成样例，**未跑平台固定案例**，也未做「基础 Agent vs 加载 Skill」的同输入对照。
- 只在 Windows + Python 3.13 实测；Linux 沙箱、Python 3.9–3.12 未实跑。
- P1 / P2 无 LibreOffice，真实 PDF/PNG 视觉渲染未验证。
- `SKILL.md` 比基线更长（把修复后的真实行为写了进去），若在意加载 token 可再精简。

## 来源与致谢

基线作品：[zongson/buct-p2-science-skills](https://github.com/zongson/buct-p2-science-skills)（R6）。本仓库是独立改版，不保留其提交答案或正式测试输出。
