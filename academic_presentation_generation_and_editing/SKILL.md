---
name: academic-slides-editor
description: Edit an existing PPTX with scoped title/notes changes or build one from a real template. Use when task.md or case.json asks for scoped slide edits, template-based generation, source-backed per-page citations, or a result.json keeping all output_contract fields. Numbers and units in slides, notes and table cells are checked against sources. Don't replace slides with images or rewrite unrequested pages.
---

# 学术汇报生成与局部编辑

第一步先读 `/input/task.md`、`/input/case.json` 与 `environment/resources.yaml` 核对可用依赖，再读原论文全文和工单，核对受众、时长、页数、语言、允许改动的对象及输出路径。证据只来自实际材料，不能按印象补数字、单位或显著性。已有起始稿且只授权局部修改时只做局部编辑，不重建整册。

## 最短路径

```sh
python -B /skills/weekly-skill/scripts/ppt_edit.py run --case /input --out /app/output
# 可选审计：尾部加 --verify，从同一输入重放并比对产物/审计表/契约字段
```

`run` 先写一份字段齐全的 `result.json`，再自动寻找 `--workorder` 或 `artifacts/slide-workorder.json`（或 `case` 目录内含 `mode`/`request`/`starting_deck`/`target_template` 的工单 JSON）。编辑模式默认无需手写计划：

1. 解析工单中带引号的标题修改指令（英文 `replace slide N title with "..."`，中文 `将第 N 页标题改为“...”`），用对象 id、占位符类型和旧值三重锚定只改目标标题；旧值不匹配即拒绝。
2. 工单提到备注/讲稿（且不是“不要改备注 / Leave the notes untouched”这类禁止语）时，从全部源材料抽取方法、结果、限制原句生成讲稿备注，保留原文数字、单位与精度；工单要求 `slide N notes` 覆盖的要点（配对次数、共享参考等，英/中）逐条核对，缺失时从原文补入对应句子。生成模式只允许源材料作为数值依据。
3. 为每页补齐 `claim`、等分或计划指定 `seconds`、可逐字核验的 `sources` 与 `limitations`，逐条验证引文确实存在于对应源文件/页。

需要自定义改写、从零生成或精确逐页计划时提供 `--ops plan.json`（可只写 `mode`、`edits` 或 `pages`；相对路径先按当前目录、再按 `--case` 目录解析）。**显式 `edits` 即最终编辑清单**：脚本不会再自动追加标题或备注改动。`--ops` 的 `set_text` 必须带 `old_text`，`set_notes` 必须带 `old_notes`。生成模式（`mode: create|generate`）必须提供 `--ops`，每页写明取自真实模板的 `layout`、`title`、`slots`/`table`、`notes`、`claim`、`seconds`、`sources`（`file`,`page`,`quote`）和 `limitations`。

局部编辑示例（字段示意，非正式答案）：

```json
{"mode": "edit", "edits": [
  {"op": "set_text", "slide": 3, "target": {"id": "2"}, "old_text": "Old title", "new_text": "Scoped new title"},
  {"op": "set_notes", "slide": 3, "mode": "replace", "old_notes": "Old note", "new_notes": "Evidence-backed note with exact source values."}],
 "pages": [{"claim": "Scoped new title", "seconds": 30,
            "sources": [{"file": "artifacts/report.pdf", "page": 2, "quote": "exact source words"}], "limitations": []}]}
```

其他子命令：`inspect <pptx>`（列出每页对象/表格/备注/几何框）、`validate <pptx>`（OOXML 结构：XML 可解析、rId 完整、shape id 唯一、`sldIdLst` 顺序；失败退出 2）、`layouts <pptx>`（列出模板版式与槽位，需 python-pptx）、`edit --in --out --ops`（单次应用 ops 并写盘，写盘前先做结构校验）、`render --in --pdf [--png-dir]`（导出 PDF/PNG，失败时只写示意预览）、`check --pptx --pdf [--ops]`（对既有 PPTX+PDF 复检）。附带工具：`scripts/read_source.py <file> [--json]` 抽取带页码的原文与 sha256；`scripts/note_claims.py --text "..." --source file.txt` 独立核对数字/单位/多词术语（退出码 0 通过、1 不通过）。

## 依赖与真实降级

| 依赖 | 用途 | 缺失/不可用时的实际行为 |
|-|-|-|
| `lxml>=5,<7` | 部件级 XML 解析、OOXML 预检、逐字节 diff | `run` 退出码 2，`result.json` 为 `status="failed"`、`exception_categories=["missing_dependency"]`、完整保留字段与 `case_id`；其他子命令打印 `missing_dependency:` JSON 并退出 2，无裸 traceback |
| `PyMuPDF>=1.24` | PDF 源抽取、PDF 文字/字体/越界核验、逐页 PNG | PDF 源无法抽取（引文校验报 `page N out of range`，结果 partial）；真实导出后无法核验/出 PNG |
| `python-pptx>=1.0` | 生成模式写原生占位符、表格、备注；`layouts` | 生成模式报 `invalid_input: ... python-pptx required for create mode`；`layouts` 报 `missing_dependency:` |
| `Pillow>=10` | OOXML 示意预览位图与 PDF | 无预览图；PPTX 仍落盘，`preview_mode=null`、`status=partial`、异常以 `renderer_unavailable:` 开头 |
| LibreOffice (`soffice`) | 隔离 profile 真实导出 PDF 与逐页 PNG | 回退 `ooxml-preview.pdf`+PNG：`preview_mode=ooxml-schematic`、`export_artifact=null`、`status=partial`；`compliance_checks.renderer_fallback` 记录 `SOFFICE` 失效原因 |

依赖可装在隔离路径，运行前 `PYTHONPATH` 指向该路径；脚本不写全局环境。缺包或渲染器不可用时按上表降级，绝不宣称已验证真实导出。

## 多来源与数值溯源

- `material.json` 可用 `source`/`path`/`file`，也可用 `sources`/`materials`/`files` 列表提供多来源；支持 PDF、TXT、CSV、TSV、PPTX、DOCX 文本（PPTX 连同原生表格单元格抽取）。每页 `sources` 可分别指向不同文件与页码。
- 引文匹配做 NFKC、空白与中文排版归一化；`mJ/cm²`、`mg/mL`、`次/例/组` 等中英单位按整体 token 比较。
- **数字/单位溯源规则**：逗号链仅当匹配千分位模式（`\d{1,3}(,\d{3})+`）才视为单一数值，CSV/列表行（如 `200,1,0.25,8.1`）按逗号拆分为独立数值；无单位数值与源中同值 token（含带单位形态）等价匹配；带单位数值要求值与单位同时匹配，单位冲突（`8.4 dB` vs 源 `8.4 mJ/cm²`）与伪造数值（`15.0 dB`）坚决拦截并强制 `export_artifact=null`。表格表头声明单位（如 `Fluence (mJ/cm²)`）时，纯数值单元格继承表头单位参与冲突检查。
- 题注/交叉引用编号（`Table 2`、`Fig. 3`、`Table S2`、`Slide 2`、`表 2`、`图 3`、`第 3 页`）是结构性引用，不作为数值断言核对；其余数字一律核对。
- 生成模式只允许源材料作为数值依据，不把计划自身文本当白名单；幻灯片可见文字、备注与原生表格单元格中的数字/单位逐项核对（表格按单元格 token 化）。编辑模式允许“源材料 + 起始稿既有文字”作为依据。
- 自动备注验证数字/单位有源、多词大写术语有依据（忽略 `See Table` 这类句首通用词）、工单要点已覆盖、未否定的显著性断言被拦截；工单用 `do not infer statistical significance` / `不得推断统计显著性` 等措辞时，备注会追加“不作显著性推断”的说明并进入 `limitations`。自动备注是抽取式初稿，不替代完整科学解释。

## 输出与复核

输出位于 `/app/output`：`presentation.pptx`、`presentation.pdf`（仅真实导出且内容通过校验时存在）、`page-01.png ...`、`result.json`，以及 `work/plan.json`（供复跑）；编辑模式另有 `edit_scope.json`（授权范围与允许部件）与 `diff_report.json`（逐部件/逐字段差异证据）。`result.json` 从第一次落盘起就包含全部字段：`case_id`、`status`、`stage`、`editable_source`、`export_artifact`、`content_map`、`compliance_checks`、`exceptions`、`exception_categories`、`blocked_fabrication`、`limitations`、`changes`、`uncertainty`、`preview_mode`、`verify`、`input_sha256`、`pptx_sha256`、`pptx_content_sha256`、`pdf_sha256`，并按案例 `output_contract` 补齐字段（常见别名 `final_state`/`deck`/`pdf`/`page_map`/`checks`/`errors`/`limits` 与同义字段同步；无法映射的字段置 `null` 并在 `limitations` 注明）。`case.json` 缺失或无法解析时 `case_id="unknown"`。`--verify` 的结果写入 `verify`；不一致时 `status="fail"`、`stage="verify"` 并追加 `invalid_input: verify replay mismatch: ...`。

- `status`：无任何异常时用工单完成词（支持 `status_on_completion`/`completion_status`/`success_status` 键与 `status X on completion` 短语，默认 `success`），否则 `partial`；缺 lxml 为 `failed`。
- `content_map`：每页含 `slide`、`title`、`claim`、`notes`、`seconds`、`sources`、`changes`、`checks`（引文匹配、版式解析、备注存在/支持、生成模式幻灯片文字/表格溯源与计划一致性、PDF 该页文字、预览存在、`preview_present`）、`tables`、`layout`、`limitations`、`offending_strings`，有预览时另有 `preview`/`preview_kind`（`rendered-pdf` 或 `ooxml-schematic`）。
- `compliance_checks`：`changed_parts`、`changed_parts_authorized`、`edited_pages`、`untouched_pages`、`untouched_pages_byte_identical`、`untouched_pages_drifted_parts`、`untouched_page_sha256`、`structural_pass`、`structure`（XML 可解析、rId 完整、shape id 唯一、`sldIdLst` 顺序）、`ghost_deck`（标题主线检查）、`edit_scope`/`diff_report`（编辑范围与差异证据摘要）、模板一致性（`template_parts_match`、`template_added_parts`）、`layout_names_match`、`build_reports`、`slide_count`、`total_seconds`、`source_files`、`ooxml` 预检（XML 合法、关系完整、越界、文本拟合、整页位图、中文字体回退）、`renderer`、`renderer_fallback`、`preview_only`、`preview_png`/`preview_warnings`，真实渲染时另有 `pdf`（页数/嵌入字体/越界/逐行文字）与 `untouched_pages_render_identical`。
- 确定性：同一输入复跑，`presentation.pptx`、`result.json`、`page-*.png`、`work/plan.json` 逐字节一致（`Pkg.save` 固定 ZIP 时间戳）；`pptx_content_sha256` 为按部件名排序的内容哈希。唯一允许的非确定字节是 PDF 的创建时间元数据（真实 LibreOffice 导出与示意预览 PDF 均如此），比对 PDF 请用内容或页面像素。
- `limitations`：源文献限制原句、逐页计划限制、未授权页空备注/预存备注说明、表格缩放说明、渲染/字体边界与人工复核边界。

## 模板生成

在内存副本中移除模板示例页，按 `layout` 名匹配**唯一**同名版式（缺失或重名即报错，不猜），写入原生占位符、标题、备注与原生 `a:tbl` 表格，不把整页做成图片。表格规格示例（示意）：

```json
{"idx": 1, "rows": [["Metric", "Unit"], ["Time", "s"]], "font_pt": 16, "min_font_pt": 12, "label": "Table 2"}
```

`rows` 首行即表头，表格独占非标题槽；`None`/空值保留空白单元格；数值逐格核对来源；内部形状名与描述属性按 `label` 或标题题注（如 `Table 2`/`表 2`）设置。行高按内容估算并受槽高约束，字号从 `font_pt` 以 0.5 pt 步长缩小到不低于 `min_font_pt`，仍放不下时报 `table too dense for slot`，不生成溢出表格。模板缺少 `normAutofit` 且文本确实放不下时补充。长表只选支撑主张的原始行并记录筛选条件。

模板一致性要求原模板既有的 master/layout/theme 部件逐字节一致；python-pptx 写备注时派生的新部件（如 `ppt/theme/theme2.xml`）记入 `template_added_parts`，不判失败。输出目录已有旧产物时只清理本管线拥有的文件（`presentation.*`、`ooxml-preview.pdf`、`page-*.png`、`work/before.pdf` 等），避免过期结果冒充。

## 局部编辑边界与失败处理

- 编辑模式严格遵守“仅改授权页”：只重写被授权对象的 slide XML 与对应 notesSlide XML（授权页原本无备注而工单要求写备注时，才新建 notesSlide 及其关系与 `[Content_Types].xml` 登记）。未授权页（含原本空备注的页）XML 逐字节不变、绝不擅自补写。
- **编辑范围契约**：workorder 或 `--ops` 可写 `edit_scope`（`pages`/`authorized_pages`/`editable_pages`、`fields`/`allowed_fields`，字段别名 `text`/`title`/`body`/`slide_text` 与 `notes`/`speaker_notes`）。越界页或越界字段在写盘前拒绝（退出 2，`compliance_checks.edit_scope.status="refused"`，原因写入 `limitations`，不产出 `presentation.pptx`）。
- **差异证据**：编辑模式固定写出 `edit_scope.json`（`schema=edit_scope/v1`：授权页、字段、允许部件、未改页；有显式范围时另记 `declared_policy`）与 `diff_report.json`（`schema=diff_report/v1`：`changed_parts`、`unauthorized_changed_parts`、`field_changes`、`unexpected_field_changes`、`outside_scope_pages_byte_identical`、`in_scope_fields_only`）。未声明的字段变化报 `invalid_input: unexpected field changes beyond declared edits: ...`。
- **改后即结构校验**：每次编辑/生成后运行包级校验并写入 `compliance_checks.structure`；失败报 `corrupt_package: OOXML structure check failed: ...`，`renderer="withheld-structure"`，不导出预览/PDF。
- **Ghost deck / action title**：`compliance_checks.ghost_deck` 检查标题主线；生成模式检查全部页，编辑模式只检查被改页；空标题、纯主题标签（如 `Results`）、过短或重复标题记非阻断 warning 并写入 `limitations`。
- **未授权页原本无备注记入非阻断 `limitations`**（该页 `checks.notes_present=false`、`notes_untouched_preexisting=true`），不写入阻断 `exceptions`，整稿仍可达成功状态；仅授权编辑页缺备注或 create 模式任一页缺备注才报 `missing_notes:`。未授权页既有的空/短/越界备注同样只记录为非阻断说明。
- 一旦发现伪造内容（未支持数字/单位、不可核验引文 `quote not found on page P`、未否定显著性断言），强制 `export_artifact=null`、`preview_mode=null`、不导出 PDF/预览，并在 `blocked_fabrication.pages` / `offending_strings` 记录明细；诊断用 `presentation.pptx` 仍落盘，各页 `checks.content_blocked=true`、`did_not_export_invalid=true`。
- `exceptions` 分类前缀：`anchor_mismatch:`（旧值/锚点不匹配、缺 `old_text`/`old_notes`）、`unsupported_content:`（未支持数字/单位/术语、引文不成立、导出被拦截）、`missing_notes:`（授权页备注缺失或漏要点）、`renderer_unavailable:`（无真实渲染器或 PDF 校验失败）、`missing_dependency:`（缺 lxml / layouts 缺 python-pptx）、`corrupt_package:`（起始稿或模板不是合法 PPTX）、`invalid_input:`（缺工单、路径越界、越界页号、ops 无法解析、表格过密等）。
- `--verify`：从同一 `--case`/`--ops` 重放到临时目录，比对 `presentation.pptx` 字节/内容哈希、`result.json` 审计字段与契约字段（忽略 `pdf_sha256` 与 `verify` 自身）。通过写 `verify.status="pass"`；不一致写 `verify.status="fail"`、`status="fail"`、`stage="verify"` 并追加 `invalid_input: verify replay mismatch: ...`，退出 2。
- 退出码：`run` 0（全部通过）、2（partial/拒绝/校验失败/verify 失败，含仅因缺渲染器降级或 `status="failed"`）；`render` 0（真实导出并出 PNG）、3（仅示意预览或渲染失败）、2（输入不可读）；`check` 0（通过）、2（不通过或输入不可读）；`validate` 0（通过）或 2（结构失败/输入不可读）；`edit`/`inspect`/`layouts` 0（成功）或 2；`read_source` 0 或 2；`note_claims` 0（通过）或 1（不通过）。`--out`/`--work` 位于 `--case` 之内会被拒绝（退出 2，打印 `{"status": "refused"}`，不写盘）。

## 已知限制

- 只面向可信、无宏的标准 PPTX；加密或损坏包报 `corrupt_package:`。
- 多个母版存在同名版式时会报版式歧义并拒绝生成，不猜版式。
- 备注替换按整文本框保留首段样式，不保留字符级多样式、超链接或动态域（`safe_set_text` 遇 `a:fld`/超链接会报错）。
- 自动布局估算（越界、文本拟合、表格缩放）是启发式；无 LibreOffice 时 `ooxml-preview.pdf` 与 `page-*.png` 只是几何示意（缺字体时字形可能不全），不是 Office 渲染结果，必须用真实 PowerPoint/LibreOffice 打开做逐页视觉复核。
- 中文字体只在主题未声明 Hans 字体时给 `cjk_font_fallback` 提示；实际字形仍需人工核对。
- 抽取式自动备注只覆盖方法/结果/限制原句，不构成完整科学解释。
- 结构校验是包级静态检查，不替代 PowerPoint/LibreOffice 打开时的修复提示；ghost-deck 与标题长度规则是启发式；`--verify` 重放不替代人工视觉复核。

## 自测

`python -B /skills/weekly-skill/selftest.py` 只用标准库驱动真实 CLI，在临时目录合成 4 页起始稿、真实模板、2 页 PDF、纯 XML 最小 4 页稿与工单，覆盖编辑/生成/伪造拦截/缺失 lxml/缺渲染器降级/坏输入/复跑确定性/编辑范围与差异证据/结构校验/ghost deck/`--verify`/目录零写入；实测记录见 `VALIDATION.md`。
