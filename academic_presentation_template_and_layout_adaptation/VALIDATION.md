# VALIDATION — P3 学术 PPT 模板迁移（academic-template-transfer）

本文只记录**真实运行**得到的命令、数字与结论；所有样例均为本地合成，**不代表平台分数**，也未在组织方 3 个固定案例上运行。未验证项集中列在末尾。本轮（R8）数字为 2026-12-23 在 Linux 沙箱实测。

## 1. 实测环境

| 项 | 实测值 |
|-|-|
| 系统 / Python | Linux，Python 3.12.4 |
| 必需依赖 | lxml 6.1.0.0（libxml2 2.14.6）；技能本体不需要 `python-pptx` |
| PDF 核验 | PyMuPDF 1.24.14（`pymupdf`）；PATH 中另有 Poppler `pdfinfo`/`pdftotext`/`pdftoppm`（回退未触发） |
| PDF 导出 | LibreOffice 24.2.7.2（`/usr/bin/soffice`），`export_engine=libreoffice-soffice`；无 PowerPoint COM（Linux 不尝试） |
| 复跑隔离 | 每次运行设 `PYTHONDONTWRITEBYTECODE=1` 并以 `python -B` 启动 |

## 2. 仓库内自测：`selftest.py`

```sh
cd science_skill/academic_presentation_template_and_layout_adaptation && PYTHONDONTWRITEBYTECODE=1 python -B selftest.py
```

**实测（R8）：`passed=326 failed=0 skipped=0`，退出码 0，耗时 40.5–41.1 秒（两次完整运行）**（R7 为 288 条、约 78 秒；本轮只增不减）。自测用 `zipfile` + `ElementTree` 在 `tempfile.mkdtemp()` 中合成 4 页 4:3 起始稿（含标题/正文/备注/表格/裁切图片/分组，以及可选的溢出文本）与 16:9 目标模板（母版/4 版式/主题/备注母版，Opening 版式含 1 个 `University Logo` 非占位符形状），黑盒调用 `scripts/verify.py` 子进程并解析 `.pptx`/`result.json`；结束时删除临时目录，技能目录快照前后一致（无 `__pycache__`/`.pyc`/新文件）。

| 场景 | 实测断言要点 |
|-|-|
| 正常迁移（4:3 → 16:9，0 页模板） | 退出码 0、`status=success`、`export_engine=libreoffice-soffice`、真实 PDF（24,088 字节）+ 4 张预览 PNG；11 个模板母版/版式/主题部件逐字节一致；4 页文字（2/3/13/2 runs）与备注逐字一致；占位符无显式几何/样式/字号/颜色；自由表格/分组 `+dx=1524000` 居中；`presentation.pptx`/`plan.json` 复跑字节一致；`ooxml_validation.ok=true`；`render_check` 4/4 页文本覆盖 |
| `template_spec.json` | 输出文件 6,009 字节、`schema=template_spec/1`、4 个版式；每个占位符有 `type/idx/role/geometry/font(size_pt)`；`recommended_layouts={cover: Opening, section: Opening, content: Findings, figure: Picture with Caption, title_only: Title Only}`；主题 `major=Times New Roman / minor=Arial / accent1=0B6E4F`；`Opening.shapes` 将 `University Logo` 分类为 `logo`；`content_map.objects[].destination.role` 记录角色 |
| OOXML 校验（正/负例） | 适配后 `validate_ooxml` 返回 `ok=true, slides=4`；复制产物并删除 `ppt/slides/slide1.xml` 后返回 `ok=false`，`issues` 含 `dangling internal relationships`；结果为 `compliance_checks.ooxml_valid` |
| 字号/间距阶梯 | 溢出源稿（正文占位符 26 段 + 自由文本框 18pt 长句）退出码 0、`status=success`：第 2 页正文占位符 `18.0→12.1pt`（`font_scale_pct=67, spacing_pct=90, floor_pt=12`，写 `a:normAutofit fontScale=67000 lnSpcReduction=10000`，runs 仍无直接 `sz`）；第 3 页 `Overflow Note` `18.0→12.6pt`（`70%`，`floor_pt=12`）；两页 `checks.text_fit=true`，`fit_actions`/`fit_summary` 落盘；若降到下限仍溢出则 `overflow_remains=true`、`checks.text_fit=false`、异常 `text_overflow_unresolved`（该分支由合成参数控制，本轮实测为全部可解） |
| 场景 B：论文 PDF + 模板（无起始稿） | 只给 `paper.pdf`（4 页）+ `target-template.pptx`：退出码 0、`status=success`；生成 `starting-draft.pptx`（11,849 字节，4 页）→ `presentation.pptx`（11,786 字节）+ PDF（16,898 字节）；请求版式 `Opening/Findings/Findings/Findings` 全部命中；来源 `paper.pdf#p.1..4`，词元互证 4/4 `verified=true`；页面文字逐字来自论文（含 `Li dendrites grow at 2.5 mA/cm2`、`Open questions remain at 4.5 V`）；模板部件逐字节一致；`plan.starting_deck_generated=true`、`limitations` 记录 `text-only draft`；无绝对宿主路径 |
| `--verify` 重放 | 同一输入加 `--verify`：`verify_replay={equal:true, stage:adapt, plan_equal:true}`，两次 `presentation.pptx` SHA-256 均为 `5ba3fde6…`（与 `hashes.output` 一致）；`replay_compare` 对哈希/计划不一致返回 `equal=false`（单元调用验证） |
| 契约别名扩展 | `editable_pptx / export_pdf / page_map / checks / evidence_sources / template_contract` 与规范字段同步镜像；`template_contract.schema=template_spec/1` |
| 未知必填契约键 | `mystery_field`：退出码 2、`status=failed`，`unmapped_contract_fields=['mystery_field']`，`exceptions` 含 `Additional contract field requires explicit mapping: mystery_field`；已产出的 `editable_source=presentation.pptx` 仍记录 |
| 既有回归场景（R7 起） | 请求版式缺失 → 第 2 页回退 `Findings`、仅该页 `layout=false`、`partial`/exit 3；强制降级 → `placeholder_demoted` 且文字保留；中文键名/文件名 → `completed_ok`；无渲染器（置空 PATH）→ `partial`、`rendered_text=not_applicable`、仅 1 条 `renderer_unavailable`、不伪造 PDF；截断 PPTX/缺起始稿/坏 JSON/空案件/缺 `lxml` → exit 2、`failed`、无 traceback；`paper.pdf#p.N` 互证；技能目录只读、无 `__pycache__` |
| 卫生限制 | 10 个文件 ≤ 50；单文件最大 `selftest.py` 91,889 字节 ≤ 500 KB；总计 320.2 KB ≤ 2 MB；全部 UTF-8 文本，无二进制/符号链接 |

## 3. 本轮修复与回归（R8）

| 修复 | 复现 | 修复后 |
|-|-|-|
| LibreOffice `stdout tail` 把 `/tmp/...` 绝对路径写进 `result.json.export_log` | R8 开始时跑基线 `selftest.py`：`passed=287 failed=1`，失败断言 `normal: result.json carries no absolute host path`；`result.json` 中出现 `convert /tmp/dbg-…/out/presentation.pptx …` | `export.py` 增加 `_redact_paths()`，把转换器 stdout/stderr 与 COM 错误中的绝对路径替换为 basename；同一断言与全量自测通过（326/0），`result.json` 无 `/tmp`、`C:\` 等宿主路径 |
| 无起始稿时直接失败、无入口处理论文+模板 | 旧 `choose_decks` 强制要求两份 `.pptx`，`paper.pdf + template` 场景退出 2 | 新增场景 B：自动生成 `starting-draft.pptx` 并记录限制；实测 exit 0/`success` |
| 未知必填契约键原为 `partial`/exit 3 | 旧断言 `exit 3 + partial` | 改为 `failed`/exit 2 + `unmapped_contract_fields`，与通用范式一致 |

## 4. 未验证的限制（诚实边界）

1. **平台 3 个固定案例未运行**，也没有基础 Agent 同输入对照产物，无法给出相对增益数字；`SUBMISSION.md` 的“好效果”仅为本地合成样例实测。
2. **PowerPoint COM / WPS / Keynote 未在本轮 Linux 环境验证**：本轮真实导出由 LibreOffice 24.2.7.2 完成；Windows 分支与跨渲染器字体替换差异未复测。
3. **Poppler 回退未触发**：环境里存在 Poppler，但 PyMuPDF 优先成功，`inspect_pdf` 的 Poppler 分支未执行。
4. **字体环境**：合成样例使用通用字体；跨机器缺字体时的回退、中文缺字与 PDF 字体嵌入失败未覆盖。
5. **字号/间距阶梯是估计而非像素测量**：按盒宽/盒高、CJK 1em/拉丁 0.52em、1.2em 行高估算；未测真实排版引擎的换行差异、表格单元格内溢出、分组内子文本（当前跳过分组内部）；极端字体宽度可能低估或高估。
6. **场景 B 只生成纯文本草稿**：不提取/不生成图片、图表与演讲者备注；论文多栏、图注、公式等复杂版式只按行/句切分，页码依赖工单声明或顺序页；无起始稿时的 `slide_count` 若未给出，最多按材料页数生成 10 页。
7. **模板形态覆盖有限**：未测试多母版、版式内嵌图片/图表、SmartArt/OLE、非等比分组变换、多个同名版式、带宏/加密容器；`template_spec` 对非占位符形状的角色分类基于形状名/标签启发式。
8. **`--verify` 不一致的端到端路径**：本轮用 `replay_compare` 单元调用验证了哈希/计划不一致的判定；未在真实运行中篡改产物触发整条失败路径。
9. **规模/耗时**：仅测 4 页合成稿（单次 `verify.py` 约 2–5 秒）；未做 50+ 页大册或批量重复的性能测量。
10. **`source_verified` 仍是保守词元覆盖率启发式**：短文本或改写标题可能判未确认，不保证等同人工页码。

## 主对话最终复核（2026-12-23）

- 环境：Linux 沙箱，Python 3.12.4；numpy/scipy/matplotlib/pandas/sympy/python-pptx 1.0.2/PyMuPDF 1.24.14/lxml/reportlab/Pillow/fontTools 已装，LibreOffice 24.2 可用；无网络。
- 命令：`PYTHONDONTWRITEBYTECODE=1 python -B selftest.py`（在本题目录），退出码 0。
- 实测：**326 passed, 0 failed, 0 skipped**，耗时约 41 s。
- 本文件前文如出现「缺依赖/跳过/待复跑」字样，均为子任务沙箱当时的中间状态，以本节完整依赖复核为准。
