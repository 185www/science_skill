# VALIDATION — 学术汇报生成与局部编辑（`academic-slides-editor`）

本文件记录两轮本地真实运行：
- **完整依赖环境（R7 基线）**：Windows 11, Python 3.13.14, python-pptx 1.0.2, PyMuPDF / `import pymupdf`, lxml 6.2.1, reportlab 5.1.3, Pillow 13.0.0；**无 LibreOffice / `soffice`**；102 条核心断言全过（30–40 s）。
- **R8 最终复核（Linux 沙箱，2026-12-23，主对话）**：Python 3.12.4，python-pptx 1.0.2，PyMuPDF 1.24.14，lxml 6.1.0，reportlab 5.2.0，Pillow 13.0.0，LibreOffice 24.2；`passed=113 failed=0 skipped=4`，约 56 s（4 条 SKIP 是因为 LibreOffice 可用，回退分支不适用，属预期）。

样例全部为本地合成，**不代表平台分数**，也未在官方固定案例上运行。

## 1. 一键自测

```sh
cd science_skill/academic_presentation_generation_and_editing
PYTHONDONTWRITEBYTECODE=1 python -B selftest.py
```

R7 完整依赖环境实测：退出码 `0`，`passed=102 failed=0 skipped=0`，耗时约 30–40 s；连续两次运行的标准输出逐行一致。

R8 最终复核（完整依赖 + LibreOffice）：退出码 `0`，`passed=113 failed=0 skipped=4`，耗时约 56 s；`skipped=4` 是 LibreOffice 可用时跳过的回退分支（`edit/create/fallback-only exception`、`ooxml-schematic preview`、`render/check fallback subcommands`），不是缺依赖。原有 102 条核心断言全部执行通过，R8 新增段亦通过。自测只用标准库驱动真实 CLI（`scripts/ppt_edit.py`、`note_claims.py`、`read_source.py`），全部输入/输出在 `tempfile.mkdtemp(prefix='p2-selftest-')` 中生成与销毁，运行前后对技能目录做 sha256 指纹比对（含一次**不带** `-B` 的运行）零差异。

| 段 | 通过断言数 | 覆盖内容 |
|-|-|-|
| edit | 19 | 4 页合成起始稿单命令编辑、契约字段、逐部件 diff、未授权页字节不变、备注与限制、OOXML 预检、复跑字节一致 |
| fallback | 6 | 无 LibreOffice → `ooxml-schematic`、示意 PDF/PNG、`renderer_fallback` 留痕、无伪 PDF |
| create | 12 | 模板生成 4 页、原生表格 6×2/16 pt、`Table 2` 题注不误判、模板部件一致、python-pptx 独立复核、复跑一致 |
| 伪造拦截 | 20 | 伪造数值、单位冲突、表头单位继承冲突、备注/槽位伪造、伪引文：输出 `export_artifact=null` 与 `offending_strings` |
| no-lxml | 5 | 缺 lxml 时 `run`/`inspect`/`edit`/`layouts` 干净退出 2、完整 schema |
| cn / explicit ops / opt-out | 6 | 中文标题指令+为原无备注授权页新建备注、显式 `--ops` 权威性、`Leave the notes untouched` |
| bad-input | 10 | 缺 case 目录、无工单、损坏 PPTX、锚点不匹配、页号越界、缺锚点、非法 target、坏 JSON、`--out` 在 case 内、40 行表格过密 |
| inspect / layouts / render / check / read_source / note_claims | 19 | 子命令输出与退出码、千分位/CSV/单位/术语规则 |
| R8 编辑范围/差异证据/结构/ghost/verify | 23 | `edit_scope.json`、`diff_report.json`、未授权部件字节不变、结构校验与扣留、ghost 警告、`--verify`、越界拒绝、契约别名 |
| skill dir / package | 3 | 零写入、无 `__pycache__`/`.pyc`、≤50 文件/≤500KB/≤2MB/纯 UTF-8 文本 |

## 2. 合成样例

- **起始稿** `artifacts/starting_deck.pptx`：python-pptx 默认模板 4 页（`Title and Content`），标题/正文含 `25 °C`、`8.4 mJ/cm²`、`0.80`、`30 min`、`0.74`–`0.86`、`0.3 dB`；第 1/2/3 页有备注（第 3 页是占位旧备注 `Old note placeholder that should be replaced.`），**第 4 页无备注**。
- **源材料** `artifacts/report.pdf`：reportlab 生成的 2 页 A4 PDF。第 1 页 `Question/Methods`（`triplicate (n = 3)`、`shared water bath at 25 °C`、`8.4 mJ/cm²`）；第 2 页 `Results/Limitations`（`0.80 after 30 min`、`95% confidence interval … 0.74 to 0.86 across 3 paired runs`、`0.3 dB`、`120 mg/L`）。另有 `artifacts/table.csv`（`8.4,0.3,3 / 8.4,0.25,3`）。
- **模板** `artifacts/template.pptx`：python-pptx 默认模板 + 1 页示例页（生成时在内存副本中移除）。
- **工单** `artifacts/slide-workorder.json`：`mode=edit`、`starting_deck`、`target_template`、`total_seconds=300`、`slide_count=4`、`status_on_completion=completed`，`request='Replace slide 3 title with "Results: catalyst X degradation kinetics" and update slide 3 notes from the source; do not infer statistical significance.'`。
- **case.json**：`case_id=SYN-P2-001`，`output_contract.required` 含 `case_id/status/editable_source/export_artifact/content_map/compliance_checks/exceptions/limitations/preview_mode`。

## 3. 编辑模式（只授权第 3 页标题 + 备注）

```sh
python -B scripts/ppt_edit.py run --case <case_edit> --out <out_edit>
```

- 退出码 `2`；`status="partial"`；`exceptions=["renderer_unavailable: real renderer unavailable: LibreOffice not found; OOXML schematic preview generated"]`；`exception_categories=["renderer_unavailable"]`；`preview_mode="ooxml-schematic"`；`export_artifact=null`；`editable_source="presentation.pptx"`。工单的完成词 `completed` **没有**被宣称。
- 逐部件 diff（selftest 用 `zipfile` 独立复核，不只看脚本自报）：起始稿与交付稿各 53 个 ZIP 部件，增删均为 0，内容变化**只有** `ppt/slides/slide3.xml` 与 `ppt/notesSlides/notesSlide3.xml`。`compliance_checks.changed_parts` 与之一致；`changed_parts_authorized=true`。
- 未授权页 `untouched_pages=[1,2,4]`，`untouched_pages_byte_identical=true`，`untouched_pages_drifted_parts=[]`；`untouched_page_sha256` 与 selftest 独立计算的 slide/notes 部件哈希逐项相等，第 4 页 `notes=null` 且输出包中仍不存在 `notesSlide4.xml`。第 1、2 页备注保持 `Opening frame: …` / `Methods summary …`。
- `content_map` 4 页，字段 `slide/title/claim/notes/seconds/sources/changes/checks/tables/layout/limitations/offending_strings/preview/preview_kind` 齐全；`seconds=[75,75,75,75]`、`total_seconds=300`；4 页 `checks.quote_matched=true`（每页 2 条引文，1 条来自 PDF、1 条为起始稿标题）。
- 第 3 页标题变为 `Results: catalyst X degradation kinetics`；备注长 517 字符，含 `8.4 mJ/cm²`、`0.80`、`0.3 dB`、`120 mg/L`，末尾含 `Do not infer statistical significance from this descriptive comparison.`（工单里的 `do not infer statistical significance` 触发）。
- 第 4 页：`checks.notes_present=false`、`notes_untouched_preexisting=true`、`notes_supported=false`；仅出现在 `limitations`（`slide 4 has no pre-existing notes; the page is not authorized for edits and was left byte-identical`），`exceptions` 中无 `missing_notes`。
- `compliance_checks.ooxml.status="pass"`，`issues=[]`，`warnings=[]`，`native_editability={"text_shapes":7,"tables":0,"pictures":0,"full_slide_bitmap":false}`（7 个文本形状全部计入边界/拟合检查）。`template_parts_match=true`，`template_added_parts=["ppt/theme/theme2.xml"]`。
- 输出目录：`presentation.pptx` 37994 B、`result.json` 13695 B、`edit_scope.json`、`diff_report.json`（R8 新增）、`ooxml-preview.pdf` 99287 B、`page-01..04.png` 12688/14473/15636/8917 B、`work/plan.json`；**没有** `presentation.pdf`。
- 哈希：`input_sha256=1b98b1a8…4813c`、`pptx_sha256=58d2da6a…8d5c4`、`pptx_content_sha256=5859c7f491918310a570c2faa6d04fd197d3f5a10e82c86323823f6178e5bff4`、`pdf_sha256=null`。
- 复跑：两次运行 `presentation.pptx` 字节相同、`result.json` 完全相同、4 张 PNG 字节相同。

## 4. 生成模式（真实模板 → 原生占位符 + 表格 + 备注）

`ops.json`：4 页，版式 `Title Slide` / `Two Content` / `Title and Content` / `Title Only`，第 3 页原生表格 `Table 2`（6 行 × 2 列，`font_pt=16,min_font_pt=11`），`total_seconds=240`；从别的工作目录以 `--ops ops.json`（相对 `--case`）调用。

- 退出码 `2`；唯一异常 `renderer_unavailable: …`；`blocked_fabrication=null`；`preview_mode="ooxml-schematic"`。
- `compliance_checks`：`layout_names_match=true`（实际版式名 `['Title Slide','Two Content','Title and Content','Title Only']`）、`slide_count=4`、`total_seconds=240`、`structural_pass=true`、`template_parts_match=true`、`template_added_parts=["ppt/theme/theme2.xml"]`（模板 13 个 master/layout/theme 部件独立 zip 比对逐字节一致）。
- `build_reports[2].tables[0]`：`{"name":"Table 2","rows":6,"cols":2,"requested_font_pt":16.0,"effective_font_pt":16.0,"autofit_scaled":false,"row_heights":[375920×6],"height":2255520,"role_bbox":[457200,1600200,8229600,4525963]}`。
- python-pptx 独立打开交付稿：4 页、图片形状 `0` 个、第 3 页 1 个原生表格（`len(rows)=6, len(columns)=2, cell(1,1)="0.80"`，shape 名 `Table 2`），4 页均有非空备注；`ooxml.native_editability={"text_shapes":7,"tables":1,"pictures":0,"full_slide_bitmap":false}`、`ooxml.status="pass"`。
- 数字/单位逐项溯源：`25 °C`、`8.4 mJ/cm²`、`0.80`、`30`（表头 `Run duration (min)` 继承 `min`）、`0.3`（表头 `Drift (dB)` 继承 `dB`）、`0.74`、`0.86`、`95%` 均通过；第 3 页标题 `Results: Table 2 degradation summary` 中的题注编号 `2` 不再被当作数值断言（见第 8 节对照）。4 页 `slide_text_supported/table_cells_supported/table_matches_plan/notes_supported/quote_matched` 全为 `true`。
- 复跑：`presentation.pptx` 字节、`result.json`、PNG 全部相同；`pptx_content_sha256=2971f268f5c189f8064d75a8e1ba57c30b1e67e68044ecffadcec04703b55361`、`pptx_sha256=d2516724…2119d`（模板 `input_sha256=96ccd1e6…455f1`）。

## 5. 伪造数值 / 单位冲突 / 伪引文拦截

每个用例都断言：退出码 `2`、`status="partial"`（绝不是 `completed`）、`export_artifact=null`、`preview_mode=null`、`compliance_checks.renderer="withheld-fabrication"`、输出目录**不存在** `presentation.pdf` 与 `ooxml-preview.pdf`、`exception_categories=["unsupported_content"]` 且全部 `exceptions` 带 `unsupported_content:` 前缀、诊断用 `presentation.pptx` 仍落盘且各页 `checks.content_blocked=true`、`did_not_export_invalid=true`、`preview_present=false`。

| 用例 | 注入位置 | 实测 `blocked_fabrication` |
|-|-|-|
| 编辑标题 `Results: 15.0 dB noise floor` | 授权标题（伪造数值） | `{"pages":{"3":["15.0 dB"]},"offending_strings":["15.0 dB"]}` |
| 编辑标题 `Results: 8.4 dB degradation kinetics` | 授权标题（源里只有 `8.4 mJ/cm²`，单位冲突） | `{"pages":{"3":["8.4 dB"]},"offending_strings":["8.4 dB"]}` |
| 表头 `Fluence (mJ/cm²)` 列：`8.4`、`0.3` | 原生表格单元格（`0.3` 仅以 `0.3 dB` 有源） | `{"pages":{"3":["0.3"]},"offending_strings":["0.3"]}`；`8.4` 因源第 1 页有 `8.4 mJ/cm²` 未被误报 |
| 第 1 页备注 `… reached 0.95 after 30 min.`；第 2 页槽位 `n = 5` | 备注 / 幻灯片文字 | `{"pages":{"1":["0.95"],"2":["5"]},"offending_strings":["0.95","5"]}` |
| 第 2 页引文 `This sentence is not in the paper at all.` | `sources[].quote` | `{"pages":{"2":["source 1: quote not found on page 2"]},"offending_strings":["source 1: quote not found on page 2"]}` |

`note_claims.py` 独立核对：`Median was 0.80 after 30 min` → rc 0；`Median was 0.85 …` → rc 1 `["0.85"]`；`Drift was 0.3 mJ/cm²` → rc 1 `["0.3 mJ/cm²"]`；`See Table 2 for details` → rc 0；`Values were 0.80,0.30 in a CSV row` → rc 1 `["0.80,0.30"]`；`1,234.5 … 1,234` → rc 1 `["1,234.5","1,234"]`；源 `1,234 participants` 与 `2345.6 mg` 可按千分位等价匹配（rc 0）。

## 5A. R8 编辑范围、差异证据、结构校验、ghost deck 与 `--verify`

R8 段不依赖 python-pptx/reportlab/PyMuPDF：selftest 用 `zipfile` + XML 手工生成最小 4 页 PPTX（Title+Content 版式、shape id 2/3、24 pt、第 1–3 页含备注、第 4 页无备注），源材料为 `artifacts/source.txt`（Methods/Results/Limitations 原句），`case.json` 含 `output_contract.required` 别名（`final_state/deck/pdf/page_map/checks/errors/limits`）与未知 `custom_field`；`ops.json` 改第 3 页标题（`Results: catalyst X at 8.4 mJ/cm²`）与备注，`total_seconds=300`；运行时 `SLIDES_DISABLE_RENDERER=1` 固定渲染回退。

实测（`python -B selftest.py` 内的同一调用）：

- 退出码 `2`、`status="partial"`、唯一异常 `renderer_unavailable: real renderer unavailable: LibreOffice not found; OOXML schematic preview generated`；`preview_mode="ooxml-schematic"`、`export_artifact=null`。
- `edit_scope.json`（`schema=edit_scope/v1`）：`authorized_pages=[3]`、`authorized_fields=["notes","text"]`、`allowed_parts=["ppt/notesSlides/notesSlide3.xml","ppt/slides/slide3.xml"]`、`untouched_pages=[1,2,4]`、`edits` 2 条、`starting_deck_sha256 == result.input_sha256`、`declared_policy={"pages":null,"fields":null}`（未显式声明时）。
- `diff_report.json`（`schema=diff_report/v1`）：`status="pass"`、`changed_parts` 恰为 `ppt/notesSlides/notesSlide3.xml` 与 `ppt/slides/slide3.xml`（selftest 独立 `zipfile` diff 一致）、`unauthorized_changed_parts=[]`、`field_changes` 2 条（第 3 页 text 旧值 `Results: degradation kinetics` → 新值；notes 旧值占位 → 含 `0.80` 的新备注）、`unexpected_field_changes=[]`、`outside_scope_pages_byte_identical=true`、`in_scope_fields_only=true`；第 1/2/4 页 slide+notes 部件逐字节相同，输出包仍无 `notesSlide4.xml`。
- `compliance_checks.structure.status="pass"`（`issues=[]`、`parse_errors=[]`、`shape_id_duplicates=[]`、`missing_relationship_refs=[]`、`slides_missing_layout_rel=[]`、`sld_id_lst.order` 为 slide1→4）；`compliance_checks.ghost_deck.status="pass"`（`authored_pages=[3]`、`flags=[]`）。
- 契约别名：`final_state/status`、`deck/editable_source`、`pdf/export_artifact`、`page_map/content_map`、`checks/compliance_checks`、`errors/exceptions`、`limits/limitations` 逐项相等；`custom_field=null` 且 `limitations` 含 `Unmapped contract field left null: custom_field`。
- 复跑：`presentation.pptx`、`result.json`、`edit_scope.json`、`diff_report.json` 逐字节一致。R8 合成样例输出大小：`presentation.pptx` 10,326 B、`result.json` 24,572 B、`edit_scope.json` 1,314 B、`diff_report.json` 1,947 B、`ooxml-preview.pdf` 124,882 B、`page-01..04.png` 28,013/33,550/40,485/10,949 B。

越界与失败路径：

| 场景 | 实测 |
|-|-|
| `edit_scope.pages=[4]` 却编辑第 3 页 | 退出 2，`invalid_input: ValueError: edit outside authorized scope: slide 3 not in authorized pages [4]`，`compliance_checks.edit_scope.status="refused"`，`limitations` 含 `Edit scope refused before writing the deck: ...`，**不写** `presentation.pptx` |
| `edit_scope.fields=["text"]` 却含 `set_notes` | 退出 2，`edit op set_notes (field notes) outside authorized scope fields ['text']`，不写 deck |
| 第 3 页标题改成泛化 `Results` | 退出 2、`status="partial"`、异常仅 `renderer_unavailable`；`ghost_deck.status="warn"`、flag `generic section title`（slide 3）、`limitations` 含 `Ghost-deck warning: slide 3 ...`；`blocked_fabrication=null`、`diff_report.status="pass"`（ghost 不阻断） |
| 起始稿第 1 页有两个 `id="2"` 形状 | 退出 2、`status="partial"`；`structure.status="fail"`、`issues=["duplicate shape ids: 1 part(s)"]`；异常 `corrupt_package: OOXML structure check failed: ...`；`renderer="withheld-structure"`、`export_artifact=null`、`preview_mode=null`、无 `ooxml-preview.pdf`；`limitations` 含 `Export withheld: OOXML structure check failed; fix the package and rerun.` |
| `validate` 正常/重复 shape id | 正常退出 0 `status="pass"`；重复 id 退出 2 `status="fail"`、`shape_id_duplicates=[{"part":"ppt/slides/slide1.xml","ids":["2"]}]` |
| `edit` 子命令写盘 | 退出 0、`status="ok"`、`structure.status="pass"`、`issues=[]`，输出文件存在 |
| `run --verify`（同一输入） | 退出 2（因回退 `partial`）、`stage="deliver"`、`verify.status="pass"`、`pptx_bytes_match=true`、`pptx_content_sha256_match=true`、`audit_match=true`、`contract_match=true`、`volatile_keys_ignored=["pdf_sha256","verify"]`，`p2-verify-*` 临时目录已清理 |
| `apply_verify_result` 收到 fail | `status` 由 `success` 变 `fail`、`stage="verify"`、`exceptions` 追加 `invalid_input: verify replay mismatch: ...`、类别含 `invalid_input`；收到 pass 时不改 `status/stage`（直接单元断言，因确定性流水线难以自然触发 CLI 不一致） |
| `edit_scope_policy` 别名 | `{"authorized_pages":[2,3],"allowed_fields":["title","notes"]}` → `{"pages":[2,3],"fields":["notes","text"]}` |
| `ghost_deck_check` 直接调用 | 泛化 `Results` → `generic section title`；两个相同 action title → 第二个 `duplicate title`；正常 action title 不报 |

此外，本沙箱用 LibreOffice 24.2 对同一 4 页最小稿试跑真实导出：生成了 `presentation.pdf`（19,208 B，4 页），但因缺 PyMuPDF 无法做页数/文字/字体/PNG 核验，`run_check` 记 `pdf_error: No module named 'pymupdf'`，整体 `status="partial"`、`preview_mode="rendered-pdf"`、无 `page-*.png`；未把无法核验的 PDF 宣称为通过。

## 6. 降级与依赖缺失

- **无 LibreOffice**（本机常态）：`preview_mode="ooxml-schematic"`，`export_artifact=null`，`compliance_checks.renderer="ooxml-schematic"`、`preview_only=true`、`preview_png=["page-01.png"…"page-04.png"]`，`ooxml-preview.pdf` 以 `%PDF-` 开头、4 张 PNG 以 PNG 魔数开头且 >1 KB；每页 `preview_kind="ooxml-schematic"`、`checks.pdf_page_text=false`、`checks.preview_present=true`；`limitations` 写明 `No real Office renderer was available; page PNGs are OOXML schematic previews, not PowerPoint/LibreOffice exports.`
- `SOFFICE=p2-selftest-no-such-soffice-binary` 时 `compliance_checks.renderer_fallback="SOFFICE=p2-selftest-no-such-soffice-binary does not exist; fell back to system PATH lookup"`。
- `render` 子命令无渲染器：退出码 `3`，`{"status":"preview-only","method":"ooxml-schematic","pages":4,"preview_only":true,…}`，请求的 `--pdf` 路径**不**创建，只在同目录写 `ooxml-preview.pdf`。`check` 对示意 PDF 返回退出码 `2`、`status="fail"`、`pdf_fonts=[]`（不会把非 Office PDF 判成通过）。
- **缺 lxml**（在临时目录放 `lxml/__init__.py` 抛 `ImportError` 并置于 `PYTHONPATH` 首位模拟）：`run` 退出码 `2`、stderr 为空、`result.json` 为 `status="failed"`、`exceptions=["missing_dependency: lxml>=5,<7 required for OOXML parsing; install with pip install \"lxml>=5,<7\""]`、`exception_categories=["missing_dependency"]`，顶层 17 个键齐全且保留 `case_id="SYN-P2-001"`；`inspect`/`edit`/`layouts` 打印 `missing_dependency` JSON 并退出 2，无 traceback。
- **未模拟**：缺 PyMuPDF / Pillow / python-pptx 的真实缺失（本机均已安装，只有代码路径审读）。

## 7. 坏输入与退出码（全部实测）

| 输入 | 退出码 | `result.json` / 输出 |
|-|-|-|
| case 目录不存在 | 2 | `invalid_input: ValueError: no workorder or --ops plan found`，`partial` |
| 有起始稿但无工单、无 `--ops` | 2 | 同上 |
| 起始稿不是 ZIP（`not a zip at all`） | 2 | `corrupt_package: BadZipFile: File is not a zip file` |
| `--ops` 里 `old_text` 写错 | 2 | `anchor_mismatch: LookupError: slide 3: old_text 'WRONG OLD' not found` |
| `--ops` 页号 9（共 4 页） | 2 | `invalid_input: LookupError: slide index 9 out of range 1..4` |
| `set_notes` 缺 `old_notes` | 2 | `anchor_mismatch: ValueError: set_notes on slide 4 requires the old_notes anchor` |
| `target` 含未知字段 `colour` | 2 | `invalid_input: ValueError: unsupported target field 'colour'` |
| `--ops` 是坏 JSON | 2 | `invalid_input: JSONDecodeError: Expecting property name …` |
| 40 行长文本表格，12→11 pt 仍放不下 | 2 | `invalid_input: ValueError: table too dense for slot even at 11.0 pt (need 27.79 in, slot 4.95 in); …`；不写 `presentation.pptx` |
| `--out` 在 `--case` 之内 | 2 | stderr 为空，stdout `{"status":"refused","result_json":null,"exceptions":["invalid_input: ValueError: keep output outside input: --out must not be inside --case"]}`；case 目录内不写任何文件 |
| `inspect` / `render` 指向不存在的文件 | 2 | `{"status":"failed","exceptions":["invalid_input: cannot read …"]}` |
| `read_source.py missing.pdf --json` | 2 | `invalid_input: cannot extract …`，无 traceback |
| `layouts template.pptx` | 0 | 11 个版式（含 `Title Slide`/`Title and Content`/`Two Content`/`Title Only`） |
| `inspect starting_deck.pptx` | 0 | 4 页；第 3 页标题对象 `bbox=[457200,274638,8229600,1143000]`（经 layout→master 继承链解析） |

## 8. 修前（R6 基线快照）与修后对照（同一合成输入、同一命令）

| 场景 | R6 基线 | 修后 |
|-|-|-|
| 生成稿标题 `Results: Table 2 degradation summary` | `blocked_fabrication={"pages":{"3":["2"]},"offending_strings":["2"]}`，整稿被当成伪造、不产出预览 | `blocked_fabrication=null`，唯一异常 `renderer_unavailable` |
| 伪引文（标题改为 `Results: degradation summary` 以排除 `Table 2` 干扰） | **未拦截**：`blocked_fabrication` 键缺失，`renderer="ooxml-schematic"`，仍写出 `ooxml-preview.pdf` 与 4 张 PNG（有渲染器时会照常导出 PDF） | 拦截：`{"pages":{"2":["source 1: quote not found on page 2"]}}`，`renderer="withheld-fabrication"`，`preview_mode=null`，无预览文件 |
| 工单措辞 `do not infer statistical significance` | 备注无否定说明；各页 `limitations` 无描述性限制（第 1 页仅 `The probe concentration was 120 mg/L in all vials.`） | 备注尾部追加 `Do not infer statistical significance from this descriptive comparison.`；每页 `limitations` 增加 `Descriptive comparison only; statistical significance is not established.`；整稿 `limitations` 增加 `Descriptive results only; do not infer statistical significance.` |
| 显式 `--ops` 只给 1 条标题编辑、而工单 request 提到 notes | 自动追加 `set_notes`：`plan.edits=['set_text','set_notes']`，改动 `slide3.xml` + `notesSlide3.xml` | 尊重显式清单：`plan.edits=['set_text']`，只改 `slides/slide3.xml`，备注保持原样 |
| 两次编辑运行，间隔 2.3 s（DOS ZIP 时间戳最小粒度 2 s） | `presentation.pptx` 字节不同、`pptx_sha256` 不同、`result.json` 不同（`pptx_content_sha256` 相同） | `presentation.pptx` 字节相同、`pptx_sha256` 相同、`result.json` 相同 |
| `--ops ops.json`（文件在 case 目录，cwd 在外） | `invalid_input: FileNotFoundError … 'ops.json'` | 正常执行（先 cwd 后 case 目录解析） |
| `--out` 指向 case 内 | 裸 Python traceback，退出码 1，无 `result.json` | 退出码 2，stdout JSON `refused`，无 traceback |
| 缺 lxml 时 `result.json` | 12 个顶层键（缺 `blocked_fabrication`、`input_sha256`、`pptx_sha256`、`pptx_content_sha256`、`pdf_sha256`） | 17 个顶层键齐全 |
| `inspect starting_deck.pptx` 的占位符几何 | 标题与正文 `bbox` 均为 `null`（版面占位符在 layout 无 `a:xfrm`，未继续查 master） | `Title 1 [457200,274638,8229600,1143000]`、`Content Placeholder 2 [457200,1600200,8229600,4525963]` |
| 生成稿的 OOXML 示意预览 `page-03.png` | 只画表格，**标题未绘制**（同上原因，`ooxml_preview` 跳过无几何框的标题） | 画出标题 `Results: Table 2 degradation summary` 与 6×2 表格（页脚 `OOXML schematic preview - not an Office rendering`） |

## 9. 确定性、目录零写入与体检

- 编辑/生成各自复跑两次：`presentation.pptx`、`result.json`、`page-*.png`、`work/plan.json` 逐字节一致（`Pkg.save` 对每个 ZIP 成员固定 `date_time=(1980,1,1,0,0,0)`；生成模式在 python-pptx 保存后同样重打包）。
- 唯一确认的非确定字节：`ooxml-preview.pdf`（Pillow 写入 `CreationDate`），两次运行 sha256 不同；已在 `SKILL.md` 声明，且回退模式下 `pdf_sha256=null`、`export_artifact=null`。真实 LibreOffice PDF 也带创建时间，同样只承诺 `pptx_content_sha256` 与 PPTX 文件字节一致。
- 技能目录零写入：一次 `python selftest.py`（不带 `-B`、不设 `PYTHONDONTWRITEBYTECODE`）运行前后 10 个文件的 sha256 指纹集合完全相同；目录内无 `__pycache__`、无 `.pyc`。
- 体检：`science_skill/academic_presentation_generation_and_editing/` 共 10 个文件、全部 UTF-8 文本（`.md`/`.py`/`.txt`，无二进制、无 `__pycache__`/`.pyc`），最大 `scripts/deliver.py` 104,051 B，总计 312,932 B（约 0.30 MB），远低于 50 文件 / 500 KB / 2 MB 限制。

## 10. 人工查看的示意预览（仅示意，不是 Office 渲染）

用图像查看器打开过生成稿的 `page-02.png`、`page-03.png`：可见标题、两栏正文、6×2 表格（表头浅蓝、数值居中）与页脚声明；编辑稿 `page-03.png` 可见改后标题。渲染器在本机找不到 `/usr/share/fonts` 字体，Pillow 退回内置位图字体，`²` 等字形显示不全——这正是需要在真实 PowerPoint/LibreOffice 中做逐页视觉复核的原因。

## 11. 未验证的限制与风险

0. **R8 本次沙箱缺 python-pptx / reportlab / PyMuPDF**：原有 102 条核心断言未在本沙箱重跑（只实跑新增 R8 段 23 条 + 目录体检 3 条）；完整环境数字（102 条）引自 R7 实测，不代表本次复跑。真实 LibreOffice 导出仅确认能产出 4 页 PDF，页数/文字/字体/PNG 核验因缺 PyMuPDF 未能执行。
1. **真实 LibreOffice 导出路径未执行**：`render` 成功分支、`run_check` 对真实 PDF 的逐行文字/嵌入字体/越界核验（`compliance_checks.pdf`）、编辑模式 `before.pdf` 与成稿的 72 dpi 像素比对（`untouched_pages_render_identical`）、`preview_mode="rendered-pdf"`、真实 PDF 下的 `pdf_sha256`，以及**全部通过时的退出码 0 与完成词 `status`**，在本机均无法实测，仅有代码审读。
2. **逐页 PNG 视觉复核未做**：本机无 Office/LibreOffice，只有 OOXML 示意预览；字体替换、文字溢出、图片裁切、中文字形只能在真实渲染器中人工确认。
3. 未实测的依赖缺失路径：PyMuPDF / Pillow / python-pptx 真缺失；未实测 `python-pptx` 写备注在其它模板上派生的部件集合是否仍只有 `theme2.xml`。
4. 未实测的输入形态：DOCX 源、CSV/TSV 作为 `sources[].file`（仅生成了 CSV 文件但未引用）、中文 PDF 源抽取与 CJK 紧凑匹配的真实 PDF、多母版同名版式、加密/带宏 PPTX、标题含 `a:fld` 或超链接（`safe_set_text` 会拒绝）、表格自动缩字号（本样例 16 pt 直接放得下，`autofit_scaled=false`）、大表筛选。
5. 启发式边界：显著性措辞识别、备注意图/禁止语识别、`TERM` 多词术语规则、表格/文本拟合估算均为正则或估算模型，未在真实论文与平台固定案例上校准；可能出现漏报或误报。
6. **R8 新增检查的边界**：`structure_check` 是包级静态检查（XML/rId/shape id/`sldIdLst`），不等价于 PowerPoint 打开时的修复提示；ghost-deck 规则是启发式（主题词、词数、重复标题），可能误报/漏报；`--verify` 的重放比对覆盖结果 JSON 与 PPTX 哈希，不重做人工视觉复核，且本次只直接单元测试了失败翻转逻辑，未构造自然的 CLI 重放不一致。
7. **未在平台固定 3 个案例上运行，也未与基础 Agent 做同输入对照**；本文件全部数字来自本地合成样例，不代表平台分数。

## 主对话最终复核（2026-12-23）

- 环境：Linux 沙箱，Python 3.12.4；numpy/scipy/matplotlib/pandas/sympy/python-pptx 1.0.2/PyMuPDF 1.24.14/lxml/reportlab/Pillow/fontTools 已装，LibreOffice 24.2 可用；无网络。
- 命令：`PYTHONDONTWRITEBYTECODE=1 python -B selftest.py`（在本题目录），退出码 0。
- 实测：**113 passed, 0 failed, 4 skipped（LibreOffice 可用时的回退分支，属预期）**，耗时约 56 s。
- 本文件前文如出现「缺依赖/跳过/待复跑」字样，均为子任务沙箱当时的中间状态，以本节完整依赖复核为准。
