# 验证记录（本地合成样例）

所有数字来自本机真实运行（2026-12-17），样例全部由 `selftest.py` 在 `tempfile` 目录内合成，
**不向 skill 目录写入任何产物**，也不含任何平台固定案例、白板或正式测试输出。
这些是本地合成验证，不代表平台分数。

## 环境

| 项 | 实测值 |
|-|-|
| OS / shell | Windows，Git Bash；脚本用 `os.path` / `tempfile` |
| Python | 3.13.14 |
| PyMuPDF | 2.2（`pymupdf`，`find_tables()` 可用） |
| python-pptx | 1.0.2 |
| Pillow / lxml | 13.0.0 / 6.2.1 |
| 渲染器 | **无** `soffice` / `libreoffice`（`shutil.which` 均为 None） |
| 真实论文语料 / 平台案例 | **无** |

## 合成样例

- `paper.pdf`（EN，2 页文本层）：标题行、`Abstract`、`1 Introduction`、`2 Methods`、`3 Results`、
  `Table 1. ...` + 表头行 `Run Removal` + `Run 1..8 <值> %` 8 行、`Figure 1. ...` + 矢量柱状图、
  `4 Limitations` 两句。
- `paper.pdf`（ZH，2 页）：`摘要`、`1 引言`、`2 方法`、`3 结果`、`表 1 ...` + `样品 去除率` +
  `样品 S1..S4 <值> %`、`图 1 ...`、`4 局限`。
- `paper.pdf`（grid，1 页）：`find_tables()` 可识别的画线网格表（`Loading/Conversion` + 3 行），
  3 列版式（含 1 个全空列）。
- `paper.pdf`（supp 变体）：EN 基础 + 第 3 页 `Supplementary Table S1` / `Supplementary Figure S1` /
  句中引用 `As shown in Table 2. ...` + 第 4 页空页（无文本层）。
- `template.pptx`：python-pptx 默认模板，9 个版式全部改名为 `Cover X1 / Body X2 / Divider X3 /
  Duo X4 / Versus X5 / Head Only X6 / Empty X7 / Cap X8 / Pic X9`（验证按占位符形状选版式）。
- 工单：`slide_count` 5/4/3/7、`total_seconds` 300/240、`language` en/zh、
  `output_contract` 含 `deck_file`/`export_pdf`/`page_count`（数值字面量）/中文文件名、
  `success_status=done`。

## 命令

```bash
SKILL=<repo>/science_skill/research_paper_to_academic_presentation
PYTHONDONTWRITEBYTECODE=1 python $SKILL/selftest.py          # 全量回归，tempfile 内合成
# 主路径（selftest 内部同样调用）:
python $SKILL/scripts/paper_ppt.py --pdf OUT/paper.pdf --template OUT/template.pptx \
       --workorder OUT/case.json --outdir OUT --case-id ID --workdir WORK [--plan plan.json]
python $SKILL/scripts/render.py --pptx OUT/presentation.pptx --outdir OUT --png-dir OUT/png
python $SKILL/scripts/deck_to_json.py OUT/presentation.pptx --result OUT/result.json --pretty
```

## selftest 结果

- R7 基线（2026-12-17，带/不带 `PYTHONDONTWRITEBYTECODE` 各跑一次）：**exit 0，
  111 checks, 111 passed, 0 failed**，单次墙钟约 **60 s**（含 25+ 次子进程调用）。R8 增补见文末
  「R8 验证记录」。
- 结束时 `dir.skill-tree-unchanged-by-runs` 通过：skill 目录文件哈希前后一致，无 `__pycache__`/`.pyc`。

## 主路径实测

| 场景 | 退出码 | status | 关键实测 |
|-|-|-|-|
| EN auto（5 页，300 s） | 0 | `success`，`exceptions=[]`，`notices=[]` | 页角色 `opening/findings/result_table/figure/closing`；秒数 `[65, 60, 79, 38, 58]` 合计 300；引用页 `[1,1,2,2,2]`，全部 `quote_on_cited_page=true`；表头 `[Run, Removal]`、8 行逐格 `rows_verified` 全真（`pair_rows`）；claim 文本为原句（如 "Films were tested under a 450 nm LED at 0.72 W."）；模板部件全同（`template_parts_identical=true`），新增部件仅 `ppt/theme/theme2.xml`；`layouts_used=['Cover X1','Body X2','Head Only X6','Head Only X6','Body X2']`；契约 `deck_file='presentation.pptx'`、`export_pdf=''`、`page_count=0`；`editable_source_sha256=86b7ed9e9338fb9b…`；单次进程内 `elapsed_seconds=1.84`，子进程墙钟 3.49 s；`presentation.pptx` 42,388 B，`result.json` 14,029 B；result.json 原始文本不含临时目录绝对路径 |
| ZH auto（4 页，240 s，`done`） | 0 | `done`，`exceptions=[]` | 产物名 `汇报幻灯片.pptx`（契约中文文件名），`final_status='done'`；秒数 `[45, 45, 99, 51]` 合计 240；表标签保留印刷词 `表 1`、表头 `['样品','去除率']`、4 行逐格校验通过；备注全部为 `讲解（N 秒）：…来源：第 N 页。`；`deck_to_json` 回读 4 页、`result_status='done'` |
| grid 表（4 页，240 s） | 0 | `success`，`exceptions=[]` | `table_pair_method='find_tables'`，表头 `['Loading','Conversion']`，3 行数据，`table_cells_verified=true`；`find_tables` 全空列被剔除，无幽灵列 |
| --plan 正常（5 页，300 s） | 0 | `success`，`exceptions=[]` | 秒数按 plan 逐字保留 `[40, 50, 80, 60, 70]`；`pictures=1`、`native_tables=1`；`figure_kind='experimental'`、`figure_page=2`；图页版式：引导 bullets 文本框 1508760–2091680 EMU、图片 2319345–5330174、题注 5390174–5887374（均不重叠且在图页内容区 1508760–6035040 内）；`text_overflow=[]`、`overflow=[]` |

## 负向 / 反例（plan 模式 = 同一套检查也作用于 agent 自写内容）

| 注入 | status | 命中 |
|-|-|-|
| 引文真实但引到错页（第 2 页句子标 page=1） | `partial` | `QUOTE_NOT_ON_CITED_PAGE`，`found_on_page=2`，`sources[0].quote_on_cited_page=false` |
| 表格改一个数：`Run 1 79.9 %` | `partial` | `TABLE_VALUE_NOT_ON_CITED_PAGE`，`rows_verified=[false,true×7]`，`table_cells_verified=false` |
| bullets: `["Long-term stability was not tested", "Doping significantly improves removal."]` | `partial` | `SIGNIFICANCE_NOT_IN_SOURCE`（上一条 bullet 里的 not 不再误当否定域） |
| bullets 含 `caused` 与 `proves` | `partial` | `SIGNIFICANCE_NOT_IN_SOURCE` ×2 |
| 图页删掉 `sources` | `partial` | `NO_SOURCE_CLAIM` + `QUOTE_NOT_ON_CITED_PAGE`，`content_map[3].sources=[]` |
| `figure_crop.bbox=[900,900,950,950]`（出页） | `partial` | `FIGURE_CROP_FAILED`，`pictures=0` |
| plan 秒数全写 20（合计 100 ≠ 300） | `success` | 重标定为 `[60,60,60,60,60]`，合计 300，无 `SECONDS_TOTAL` |
| plan 秒数 `[400, 其余缺省]` | `success` | `[260, 8, 16, 8, 8]`，合计 300，无负秒，`SECONDS_TOTAL`/`NOTES_SECONDS_MISMATCH` 均未触发 |

## 自动模式变体

| 场景 | 退出码 | status | 实测 |
|-|-|-|-|
| supp 变体（补充材料 + 句内 Table 2. + 空页） | 0 | `partial` | `PDF_PAGE_EMPTY`（p4）；notices `SUPPLEMENTARY_EXCLUDED`（Supplementary Table S1 / Figure S1, p3）、`CAPTION_INLINE_UNPARSED`（p3）；所有 `sources[]` 的页 ≠ 3；`uncertainty.scanned_pages` 含 p4 |
| `slide_count=3`（预算收紧） | 0 | `partial` | 页角色 `opening/result_table/closing`；`FIGURE_DROPPED`；`dropped_items=[figure@2, method@1]`；`native_tables=1`；秒数 `[97,118,85]`=300 |
| `slide_count=7`（超出素材） | 0 | `partial` | 7 页；2 个无主张页标题 `No source-backed claim`、秒数 0；`NO_SOURCE_CLAIM`×2；秒数合计 300 |

## 失败 / 降级路径

| 场景 | 退出码 | result.json |
|-|-|-|
| 缺工单文件 | 1 | `failed` + `RUN_FAILED`（`case_id` 保留），无 pptx |
| 工单 JSON 损坏 | 1 | `failed` + `RUN_FAILED`，无 pptx |
| 模板不存在（工单可读） | 1 | `failed` + `RUN_FAILED`，输出目录只有 `result.json`；契约键 `deck_file=''`、`export_pdf=''`、`page_count=0`、`editable_source=''` 仍存在，`case_id` 保留 |
| 0 字节 PDF | 1 | `failed` + `RUN_FAILED`，仅 `result.json` |
| 非 PDF 垃圾文件 | 1 | `failed` + `RUN_FAILED`，仅 `result.json` |
| 口令加密 PDF（AES-256） | 1 | `failed` + `RUN_FAILED`，detail `PDF is encrypted and needs a password; no page was read` |
| plan 非 JSON / `{"slides": []}` / 无 `slides` | 1 | 均 `failed` + `RUN_FAILED`，无 pptx，仅 `result.json` |
| `--case case.json`（含 `case_id`） | 0 | `case_id='harness-77'`（成功路径也生效） |
| 缺依赖（PYTHONPATH 影子模块让 4 个包 ImportError） | 1 | `failed` + `MISSING_DEPENDENCY`，detail 含 `python -m pip install "pymupdf>=1.24" …`；`dependency_report.missing` 4 项；stderr 为空（无裸 traceback）；契约键仍在（`deck_file=''`、`page_count=0`） |
| `render.py` 无 soffice | 1 | `status` success→`partial`，`export_artifact=''`，`RENDER_UNAVAILABLE`，写出 `render.json`（`backend=render_unavailable`，`error=soffice not on PATH`）与 `limitations` 追加 `PDF/PNG previews unavailable: soffice not on PATH`；目录内无任何 `.pdf/.png`；`checks.pdf_page_text`/`preview_present` 不写入 |
| `render.py` 传入不存在的 pptx | 1 | stdout 单行 JSON `backend=render_unavailable, error=missing deck: ...` |
| `paper_ppt.py inspect` 传垃圾 PDF / 不存在文件 | 1 | stdout 单行 JSON `status=failed, code=INSPECT_FAILED`，无 traceback；正常 PDF：`status=success, pages=2`，每行 `bbox` 4 元组，含 `tables`/`images` |
| `deck_to_json.py` 传不存在文件 | 1 | stdout JSON `{"error":"DECK_UNREADABLE", ...}`，无 traceback |

## 复跑确定性

- 同一输入跑两次（不同 outdir）：`editable_source_sha256` 相同（`86b7ed9e9338fb9b…`）；
  PPTX 包内全部 part 的 sha256 逐一相同（59 个 part 全等）；`result.json` 除
  `elapsed_seconds`、`runtime.time` 外逐键相等。
- 两个 `presentation.pptx` 的**原始文件 sha256 不同**：python-pptx 写入的 zip entry
  `date_time` 是墙钟时间；因此声明的确定性哈希是 `editable_source_sha256`
  （对排序后的 `part: sha256(bytes)` 求 sha256，排除 zip 时间戳），不是原始字节哈希。

## skill 目录体检（含本文档与 selftest.py）

- 文件 11 个（`SKILL.md`、`SUBMISSION.md`、`VALIDATION.md`、`GITHUB_URL.txt`、`selftest.py`、
  `scripts/` 6 个脚本，含 R8 新增 `deck_check.py`），全部 UTF-8 文本（.md/.py/.txt），无
  `__pycache__`/`.pyc`/二进制；单文件最大 69,104 B / 67.5 KB（`selftest.py`），总计约
  296 KB / 0.29 MB（303,408 B）
  （实测值随文档文字略有浮动；限制：≤50 个、单文件 ≤500 KB、总计 ≤2 MB）。
- `SKILL.md` frontmatter 经 PyYAML `safe_load` 校验：`name=paper-to-academic-deck`，
  `description` 399 字符、单行、不含 `: ` 等破坏 YAML 的序列。

## 未验证的限制

1. **成功渲染路径未跑**：本机无 LibreOffice，`render.py` 只验证了降级分支（exit 1、
   `render_unavailable`、`partial`、无 PDF/PNG）。PDF/PNG 生成、`PDF_FONT_NOT_EMBEDDED`、
   `PDF_PAGE_COUNT_MISMATCH`、`preview_present/preview` 回填、以及 render 成功后
   `partial → completion` 的升级逻辑均**未经真实运行验证**。
2. **无真实论文/平台固定案例/基础 Agent 对照**：全部样例是合成文本层 PDF；双栏复杂版式、
   合并单元格表、扫描件、字体嵌入异常的真实 PDF 未验证。grid 表仅在 PyMuPDF 自绘网格上验证，
   依赖 PyMuPDF ≥ 1.24 的 `find_tables()` 行为。
3. **未在 PowerPoint / WPS / Keynote 中打开验证**：版式只做了几何不重叠与启发式字宽估算
   （`verify_deck`），没有像素级渲染；实际换行/字体替换下的观感未验证。
4. **中文 PDF 文本层**依赖 PyMuPDF 内置 CJK 字体映射生成（`china-s`）；真实中文期刊 PDF 的嵌入
   CID 字体抽取与 `表 1`/`图 1` 标注变体未验证。
5. `TABLE_GRID_BACKEND_FALLBACK`（`find_tables()` 后端抛异常的记录路径）未实际触发，仅代码审阅。
6. `role_order` 缺省时从 `request` 关键词推断角色、`status X on completion` 句式、`--pdf-name`、
   一次 `render.py` 传多个 `--pptx` 未单独测试。
7. 只在 Windows 上跑过；Linux 容器路径/权限未在本机复现（代码仅用 `os.path`/`pathlib`/`tempfile`）。
8. `editable_source_sha256` 证明包内容一致，不证明 Office 应用打开后表现一致；原始 `.pptx`
   字节因 zip 时间戳每次不同。

---

# R8 验证记录（2026-12-23，无 PyMuPDF/python-pptx 容器）

本轮容器实测环境：Linux，Python 3.12.4；`numpy`/`pandas`/`lxml`/`Pillow` 可用，但
**没有 `pymupdf` 与 `python-pptx`**，且无网络（`pip` 与 `curl` 均超时），也没有 `soffice`。
因此集成用例（需要合成 PDF/PPTX 的 9 组）本轮**没有复跑**；R7 的 111 项结果仍是最近一次完整
集成基线（2026-12-17，Windows，111 passed / 0 failed，约 60 s）。

## 命令与实测

```bash
cd science_skill/research_paper_to_academic_presentation
PYTHONDONTWRITEBYTECODE=1 python -B selftest.py
# rc=0
# INFO python=3.12.4 pymupdf=absent python-pptx=absent soffice=absent
# SKIPPED integration groups: fixtures need PyMuPDF + python-pptx (No module named 'pymupdf');
#   running dependency-free groups only
# SUMMARY: 47 checks, 47 passed, 0 failed, 9 skipped-groups
#   (auto-en, auto-zh, deck-to-json, determinism, render, plan, failures, variants, inspect)
# wall clock: ~1.4–1.9 s (3 runs: 1.89 s / 1.36 s / 1.33 s)
```

- 无依赖组（本轮实测 47/47）：OOXML 结构校验 8 项（最小 OOXML 包合法/重复 shape id/缺 rel 目标/
  缺 content type/坏 XML/缺必需部件/非 zip/`sldIdLst` 顺序）；action title + ghost deck 8 项；
  字号/拆页 6 项（fits、缩到下限、12 pt 仍溢出、chunk 拆分、有/无空位的 plan 拆分）；契约 8 项
  （四种输入形态、必填未映射 exit 2 语义、必填缺键、映射报告、可选未映射填空+limitation、完成词）；
  early partial / evidence map / replay compare / version record / sidecars 7 项；目录体检与
  frontmatter 9 项；`dir.skill-tree-unchanged-by-runs` 1 项。
- 测试合成物只写入 `tempfile`；skill 目录哈希前后一致，无 `__pycache__`/`.pyc`。
- 本轮新增集成断言（已在完整依赖环境通过：156/156，0 skipped-groups）：`en.ooxml-ok`、`en.deck-check-ghost-story`、
  `en.evidence-map-all-verified`、`en.fit-actions-recorded`、`en.sidecar-files`、`en.version-record`、
  `zh.ooxml-and-ghost-deck`、`plan.ooxml-ok`、`plan.topic-titles-flagged`、
  `plan.evidence-map-all-verified`、`plan.fit-actions-recorded`、`plan.strict-titles-rejected`、
  `plan.verify-replay-ok`、`plan.overflow-at-floor-flagged`、`plan.overflow-split-uses-free-slot`、
  `checkdeck.cli-ok`、`checkdeck.cli-missing-deck`。原 111 项断言未删除。
- 静态检查：`python -m py_compile scripts/*.py selftest.py` 通过；`grep -o "check('" selftest.py | wc -l`
  显示 162 个 check 调用点（两个循环使其展开为 165 项；其中 37 个在 `t_pure`、10 个在目录体检/树不变检查中本轮实跑 = 47）。

## 本轮新增能力的验证边界

| 能力 | 本轮已验证 | 未验证 |
|-|-|-|
| OOXML 结构校验 | 最小手造 OOXML 包 8 类错误/正常路径全部命中 | 真实 python-pptx 产物是否 8 项全过未在本容器跑（R8 首次集成运行会验证） |
| action title / ghost deck | 分类矩阵、story_ok/strict_ok、topic/topic_prefixed 判定 | 真实模板生成标题的分布未在本容器跑 |
| 证据映射 | 合成 content_map 的 verified/unverified/summary | 真实 PDF 引文回查路径未变（R7 已覆盖 quote_on_cited_page） |
| 溢出拆分 | `fit_size_report` / `split_text_chunks` / `split_overflow_specs` 纯函数 + 秒数守恒 | 真实模板占位框尺寸下的拆分阈值未实测 |
| 契约必填 | 必填未映射/缺键/映射成功/别名解析 | 主流程 exit 2 分支需依赖环境跑（`ContractError` 在 `run()` 内） |
| `--verify` | `replay_compare` 相等/不等/忽略 timing | 完整重放需依赖环境跑（`verify_replay` 调 `run()`） |
| `check-deck` | 无（需 PPTX 文件） | CLI 读取真实 deck 的标题需依赖环境跑 |
| 目录体检 | 文件数/大小/UTF-8/无 __pycache__/frontmatter | — |

## 未验证的限制（R8 增补）

9. **完整依赖复核（2026-12-23，Linux）**：主对话在安装 PyMuPDF 1.24.14 / python-pptx 1.0.2 / reportlab 5.2.0 后重跑 `selftest.py`，`156 checks, 156 passed, 0 failed, 0 skipped-groups`，退出码 0（约 27 s）；先前“缺依赖跳过”的记录仅代表子任务沙箱。
10. OOXML 校验只证明包结构与关系完整，不证明 PowerPoint/WPS 打开后的版面；`sldId` 关系修复后
    的真实 python-pptx 产物仍需首跑确认。
11. `deck_check` 是标题字符串启发式（主题词表 + 动词/数字），不是语义判定；`story_titles` 需人工/评审
    复核故事是否真的完整。
12. `split_overflow_specs` 只在工单 `slide_count` 大于 plan 页数时使用空位；无空位时按
    `overflow_at_min_pt_needs_split` 如实降级，不压缩到 12 pt 以下。

## 主对话最终复核（2026-12-23）

- 环境：Linux 沙箱，Python 3.12.4；numpy/scipy/matplotlib/pandas/sympy/python-pptx 1.0.2/PyMuPDF 1.24.14/lxml/reportlab/Pillow/fontTools 已装，LibreOffice 24.2 可用；无网络。
- 命令：`PYTHONDONTWRITEBYTECODE=1 python -B selftest.py`（在本题目录），退出码 0。
- 实测：**156 checks, 156 passed, 0 failed, 0 skipped-groups**，耗时约 27 s。
- 本文件前文如出现「缺依赖/跳过/待复跑」字样，均为子任务沙箱当时的中间状态，以本节完整依赖复核为准。
