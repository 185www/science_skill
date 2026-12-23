# 学术汇报生成与局部编辑

## 好任务

科研汇报要把证据、受众与时长连起来；局部改稿还要保护原稿——未授权页面的文字、备注、母版与版式必须原样保留。常见失败包括：改一页却顺手改坏其他页；备注只有泛话或漏掉配对次数、共享参考等要点；关键数字抄错、按印象取整或单位张冠李戴；声称统计显著；改稿不可复现、说不清哪一版是交付版。学术演示稿件同时是"可编辑的原生对象"和"可被逐条核对的证据"，本题把它做成可复跑、可核验的 Skill。

## 好作品

最短路径为单条命令（其余子命令：`inspect`/`layouts`/`edit`/`render`/`check`）：

```sh
python -B /skills/weekly-skill/scripts/ppt_edit.py run --case /input --out /app/output
```

`run` 先落盘字段齐全的 `result.json`，自动发现 `artifacts/slide-workorder.json`（或 `--workorder`）。编辑模式按工单里的带引号标题指令（英文 `replace slide N title with "..."`、中文 `将第 N 页标题改为“...”`）用对象 id、占位符类型、旧值三重锚定只改目标标题，并从全部源材料抽取方法/结果/限制原句生成备注、补齐每页 `claim`/`seconds`/可逐字核验的 `sources`/`limitations`；自定义改写或模板生成用 `--ops plan.json`，此时 `edits` 即最终清单，脚本不再擅自追加改动。

- **局部编辑保护**：只重写被授权对象的 slide XML 与对应 notesSlide XML（授权页原本无备注时才新建 notesSlide 及其关系）。selftest 独立用 `zipfile` 逐部件比对：4 页合成稿只有 `ppt/slides/slide3.xml` 与 `ppt/notesSlides/notesSlide3.xml` 两个部件变化，其余 51 个部件字节不变；未授权页原始哈希写入 `compliance_checks.untouched_page_sha256`。未授权页原本空备注只记入非阻断 `limitations`（`notes_untouched_preexisting=true`），绝不擅自补写。
- **数值与引文红线**：CSV 行按逗号拆成独立数值；千分位（`1,234.5`）保持单一数值并与 `1234.5` 等价；表头声明单位（`Fluence (mJ/cm²)`）被纯数值单元格继承参与冲突检查；伪造数值（`15.0 dB`）、单位冲突（`8.4 dB` 对源 `8.4 mJ/cm²`）、表头继承冲突（`0.3` 对源 `0.3 dB`）、伪引文（`quote not found on page 2`）全部强制 `export_artifact=null`、不写 PDF/预览，并在 `blocked_fabrication.pages`/`offending_strings` 给出可读明细；`Table 2`/`Fig. 3`/`表 2`/`第 3 页` 这类题注、交叉引用编号视为结构性引用，不误判为数值断言。
- **模板生成**：内存副本移除示例页，按唯一同名版式写原生占位符、标题、备注与原生 `a:tbl` 表格（6×2、16 pt、行高按内容估算并受槽高约束，放不下就报 `table too dense for slot even at 11.0 pt (need 27.79 in, slot 4.95 in)` 而不是产出溢出表格）；整页位图会被预检拒绝；模板已有 master/layout/theme 部件逐字节一致，python-pptx 写备注派生的 `ppt/theme/theme2.xml` 记入 `template_added_parts`。
- **安全降级**：LibreOffice 以隔离 profile 导出 PDF+逐页 PNG 并核验页数/嵌入字体/越界/逐行文字与未改页像素；无渲染器时输出明确标注 `OOXML schematic preview - not an Office rendering` 的 `ooxml-preview.pdf` 与 PNG，`preview_mode=ooxml-schematic`、`export_artifact=null`、`status=partial`，`SOFFICE` 失效原因记入 `renderer_fallback`；缺 lxml 时 `result.json` 为 `status="failed"`、`missing_dependency:`、退出码 2，且 17 个顶层键与 `case_id` 完整。
- **确定性**：同一输入复跑，`presentation.pptx` 字节、`result.json`、`page-*.png`、`work/plan.json` 完全一致（ZIP 成员固定 1980-01-01 时间戳；`pptx_content_sha256` 为部件内容哈希）。唯一声明的非确定字节是 PDF 创建时间元数据。
- **结构化交付**：`result.json` 按案例 `output_contract` 补齐字段（常见别名 `final_state`/`deck`/`pdf`/`page_map`/`checks`/`errors`/`limits` 同步，未知字段置 `null` 并记入 `limitations`）；`exceptions` 带机器可分类前缀（`anchor_mismatch:`/`unsupported_content:`/`missing_notes:`/`renderer_unavailable:`/`missing_dependency:`/`corrupt_package:`/`invalid_input:`）。退出码：`run` 0 成功 / 2 partial、拒绝或校验失败；`render` 0 / 3（仅示意预览）/ 2（输入不可读）；`check` 0 / 2；`inspect`/`layouts`/`edit` 0 / 2；`read_source` 0 / 2；`note_claims` 0 / 1。

适用条件为可信、无宏的标准 PPTX。附带工具：`scripts/read_source.py`（带页码抽取原文+sha256）、`scripts/note_claims.py`（独立核对数字/单位/术语）。自测：`python -B selftest.py`；实测记录见 `VALIDATION.md`。

## 好效果

**以下全部为本地合成样例上的实测（Windows 11、Python 3.13.14、python-pptx 1.0.2、PyMuPDF、lxml 6.2.1、reportlab、Pillow；本机无 LibreOffice），不代表平台分数，也未与基础 Agent 做同输入对照。**

- `python -B selftest.py`：退出码 0。完整依赖环境此前实测 `passed=102 failed=0 skipped=0`，约 30–40 s，连续两次输出逐行一致；合成 4 页起始稿、真实模板、2 页 PDF 源、CSV 与工单全部在 `tempfile` 中生成，运行前后技能目录 10 个文件 sha256 指纹零变化、无 `__pycache__`/`.pyc`。本次 R8 在无 python-pptx/reportlab/PyMuPDF 的沙箱（Python 3.12.4、lxml 6.1.0、Pillow 12.2.0、LibreOffice 24.2）实跑：`passed=26 failed=0 skipped=4`，约 7–15 s（三次 15.4/9.2/7.1 s；4 个 SKIP 为依赖缺失的既有核心段；新增 R8 段 23 条全部执行并通过，另有 3 条目录体检）。完整依赖环境下原有 102 条不变，加上 R8 段预计 125 条。
- 编辑模式（只授权第 3 页标题+备注）：退出码 2、`status="partial"`、唯一异常 `renderer_unavailable:`；53 个部件中仅 `slides/slide3.xml` 与 `notesSlides/notesSlide3.xml` 变化（独立 zip diff 与 `changed_parts` 一致，`changed_parts_authorized=true`、`untouched_pages=[1,2,4]`、`untouched_pages_byte_identical=true`）；4 页 `seconds=75`、总 300 s、每页引文 `quote_matched=true`；备注 517 字符含 `8.4 mJ/cm²`、`0.80`、`0.3 dB`、`120 mg/L` 与"不作显著性推断"说明；第 4 页空备注只进 `limitations`；`ooxml.status="pass"`、`native_editability.text_shapes=7`；两次复跑 `presentation.pptx` 与 `result.json` 字节一致。
- 生成模式（真实模板→4 页，原生表格 `Table 2` 6×2、16 pt、高 2255520 EMU）：唯一异常 `renderer_unavailable:`，`blocked_fabrication=null`，`layout_names_match=true`、`template_parts_match=true`、`template_added_parts=["ppt/theme/theme2.xml"]`；python-pptx 独立打开：4 页、0 张图片、1 个原生表格且 `cell(1,1)="0.80"`、4 页均有备注；表头单位继承（`Run duration (min)`/`30`、`Drift (dB)`/`0.3`）通过、标题里的 `Table 2` 不误报；两次复跑字节一致，`pptx_content_sha256=2971f268…3b55361`。
- 伪造拦截 5 组：`15.0 dB`→`{"3":["15.0 dB"]}`、`8.4 dB`→`{"3":["8.4 dB"]}`、表头继承冲突→`{"3":["0.3"]}`、备注/槽位→`{"1":["0.95"],"2":["5"]}`、伪引文→`{"2":["source 1: quote not found on page 2"]}`；均为退出码 2、`export_artifact=null`、`preview_mode=null`、`renderer="withheld-fabrication"`、无 PDF/预览、异常类别仅 `unsupported_content`。
- 降级与坏输入：无 LibreOffice → `preview_mode="ooxml-schematic"`、`export="null"`、示意 PDF 4 页 + 4 PNG、`SOFFICE` 失效留痕；缺 lxml → `status="failed"`、`missing_dependency:`、17 键完整、退出码 2；缺 case 目录/无工单/坏 ZIP/锚点不匹配/页号越界/缺锚点/坏 JSON/表格过密/`--out` 落在 case 内共 10 组坏输入均退出码 2、stderr 无 traceback、`result.json` 保持 schema。
- **R8 编辑证据与审计（纯 XML 合成最小 4 页稿 + TXT 源，`SLIDES_DISABLE_RENDERER=1`）**：`edit_scope.json` 授权页 `[3]`、字段 `["notes","text"]`、允许部件 2 个、未改页 `[1,2,4]`；`diff_report.json` `status=pass`、`changed_parts` 恰为 `ppt/slides/slide3.xml` 与 `ppt/notesSlides/notesSlide3.xml`（selftest 独立 zip diff 一致）、`field_changes=2`、`unexpected_field_changes=0`、`outside_scope_pages_byte_identical=true`、`in_scope_fields_only=true`；`compliance_checks.structure.status=pass`（XML/rId/shape id/`sldIdLst` 均过）；`ghost_deck.status=pass`（仅查被改第 3 页）；`--verify` 重放 `status=pass`（pptx 字节/内容哈希、审计字段、契约字段全匹配，临时重放目录无残留）。越界页（授权 `[4]` 却改第 3 页）与越界字段（只许 `text` 却改 notes）均在写盘前拒绝（退出 2、无 `presentation.pptx`、`edit_scope.status=refused`）；重复 shape id 的包 `structure=fail`、`renderer=withheld-structure`、无预览/PDF；泛化标题 `Results` 触发 `ghost_deck=warn` 且只进 `limitations`；契约别名 `final_state/deck/pdf/page_map/checks/errors/limits` 同步，未映射 `custom_field` 保持 `null` 并记入 `limitations`。本沙箱用 LibreOffice 24.2 对同一 4 页稿真实导出过 PDF，但缺 PyMuPDF 无法做逐页文字/字体核验，脚本按既有规则记为 `partial`，未伪造预览 PNG。
- 修前（R6 基线）对照：同一"标题含 `Table 2`"生成稿在基线被判 `blocked_fabrication={"3":["2"]}` 整稿无法导出，修后正常；同一伪引文在基线照常生成示意预览且 `blocked_fabrication` 键缺失，修后扣留导出；基线 `do not infer statistical significance` 措辞下备注无否定说明，修后有；基线两次编辑运行间隔 2 s 以上时 `.pptx` 字节与 `result.json` 不同，修后一致；基线 `--out` 指向 case 内是裸 traceback（退出码 1），修后为退出码 2 的 JSON 拒绝。

朴素做法（未加载本 Skill 的通用 Agent 直接改 PPTX）通常会整册重存或凭记忆写数字；本 Skill 的增益体现在"只动授权部件 + 未授权部件字节可证不变 + 数字/单位/引文逐条溯源并可拦截 + 复跑字节一致"，这些都有上列实测断言支撑，但**收益幅度需在平台固定案例上由官方对照评定**。自动检查不替代在真实 PowerPoint/LibreOffice 中逐页人工视觉审阅；真实渲染导出路径与逐页 PNG 复核在本机未执行（见 `VALIDATION.md` 第 11 节）。

## 版本变更（R8）

1. **编辑范围契约与差异证据**：`scripts/deliver.py` 接入既有辅助函数 `edit_scope_policy`/`check_edit_scope`/`field_changes_between`/`edit_scope_document`/`diff_report_document`；`run` 在写盘前校验 `edit_scope`（越界页/字段拒绝），编辑模式写出 `edit_scope.json` 与 `diff_report.json`，并把摘要写入 `compliance_checks.edit_scope`/`diff_report`。未声明字段变化报 `invalid_input: unexpected field changes beyond declared edits`。
2. **改后即 OOXML 结构校验**：`run` 调 `ppt_edit.structure_check` 写入 `compliance_checks.structure`；失败报 `corrupt_package: OOXML structure check failed: ...`，置 `renderer="withheld-structure"` 并扣留预览/PDF；新增 `validate <pptx>` 子命令（通过 0 / 失败 2），`edit` 子命令写盘前同样校验。
3. **Ghost deck / action title**：`run` 调 `ghost_deck_check` 写入 `compliance_checks.ghost_deck`；生成模式检查全部页，编辑模式只检查被改页；空标题、纯主题标签、过短、重复标题只记非阻断 warning 并进 `limitations`。
4. **`--verify` 重放**：`run --verify` 调 `verify_replay`/`compare_verify`/`apply_verify_result`，从同一输入重放到临时目录并比对 `presentation.pptx` 字节/内容哈希、`result.json` 审计字段与契约字段（忽略 `pdf_sha256`/`verify`）；写 `verify`；不一致时 `status="fail"`、`stage="verify"`、追加 `invalid_input: verify replay mismatch: ...`，退出 2。
5. **契约别名与单源数字**：既有别名同步与数字/引文溯源保持不变；R8 新增覆盖测试（`final_state`/`deck`/`pdf`/`page_map`/`checks`/`errors`/`limits` 与未知 `custom_field`）。
6. **预览与如实降级**：无渲染器继续 `ooxml-schematic` + `partial`；本沙箱有 LibreOffice 24.2，真实导出路径能产出 PDF，但缺 PyMuPDF 时 PDF/PNG 核验失败并记为 `partial`，不伪造预览；有完整依赖时走原有 `rendered-pdf` 的页数/嵌入字体/越界/逐行文字/未改页像素比对。
7. **自测与文档**：`selftest.py` 新增 `section_r8`（源码 24 条断言：正常路径执行 23 条，另 1 条为 helper 导入失败兜底；纯 XML 最小 4 页稿 + TXT 源，不依赖 python-pptx/PyMuPDF/reportlab），原有 102 条未删改；`SKILL.md`、`VALIDATION.md`、`SUBMISSION.md` 同步 R8 行为与实测数字；`run` 启动清理新增 `edit_scope.json`/`diff_report.json`，避免旧证据冒充本轮。

## 版本变更（R7）

1. **题注编号被写成数值断言**：`scripts/note_claims.py` 新增 `_LABEL_BEFORE`/`_is_label_ordinal`，`Table 2`/`Fig. 3`/`Slide 2`/`表 2`/`图 3`/`第 3 页` 后的编号不再计入 `number_tokens`。基线对标题 `Results: Table 2 degradation summary` 报 `offending_strings=["2"]` 并扣留整稿导出，修后 `blocked_fabrication=null`。
2. **伪引文未进入伪造拦截**：`scripts/deliver.py` 的 `offenders` 现在合并 `source_issues`，`quote not found on page P` 会写进 `blocked_fabrication` 并强制 `export_artifact=null`；`fabrication_offenders` 对引文类失败保留整句（原先截取后只剩 "2"）。
3. **显著性护栏对自然措辞失效**：`_request_forbids_significance` 原正则只认 `do not infer significance`，不认 `do not infer statistical significance`/`do not claim…`/`no statistical significance` 等；改为共享正则 `_SIG_FORBID`，并让 `compose_notes`、`derive_page_limitations` 复用同一判定。
4. **占位符几何/自动缩放继承链只看 layout 首命中**：`scripts/ppt_edit.py` 新增 `_placeholder_chain`，`effective_placeholder_box`/`effective_placeholder_fit` 沿 layout→master 取第一个真实带 `a:xfrm`/`a:bodyPr` 的占位符。基线对 layout 未写 `a:xfrm` 的标题/正文返回 `bbox=None`，导致 OOXML 预检跳过这些形状的越界与文本拟合检查、OOXML 示意预览不画标题；修后 `inspect` 给出 `[457200,274638,8229600,1143000]` 等真实框，预览含标题。
5. **显式 `--ops` 被擅自追加备注**：`build_plan` 在 `ops.edits` 非空时不再自动生成/追加 `set_notes`；基线在只给 1 条标题编辑时会改写 `notesSlide3.xml`。
6. **文件级非确定性**：`Pkg.save` 用固定 `ZipInfo(date_time=(1980,1,1,0,0,0))` 写成员，生成模式在 python-pptx 保存后再用 `Pkg` 重打包；基线 `zipfile.writestr(str, …)` 取当前时间，两次运行跨 2 s 即字节不同。
7. **`result.json` 字段不全**：`initial_result` 改为由 `_RESULT_DEFAULTS` 生成（17 个顶层键恒定，含 `preview_mode`/`input_sha256`/`pptx_sha256`/`pptx_content_sha256`/`pdf_sha256`/`blocked_fabrication`/`exception_categories`），`case_id` 兼容 `caseId`/`id`；基线首写与缺 lxml 路径只有 12 键。
8. **未授权页"字节不变"是硬编码 `True`**：改为真实计算——对每个未授权页比较起始稿与交付稿的 slide/notes/rels 部件字节，输出 `untouched_pages`、`untouched_pages_drifted_parts`、`untouched_page_sha256`、`untouched_pages_byte_identical`，有漂移即报 `unauthorized slide/notes parts changed:`。新增 `ppt_edit.slide_owned_parts`。
9. **坏输入与 CLI 裸 traceback / 退出码**：`run` 把 `--out`/`--work` 落在 `--case` 内的检查移入受控分支（退出码 2 + `{"status":"refused"}` JSON，基线为 traceback、退出码 1）；`inspect`/`edit`/`render`/`check`/`layouts` 读取失败统一输出 `{"status":"failed","exceptions":["invalid_input: …"]}` 并退出 2（`layouts` 缺 python-pptx 报 `missing_dependency:`）；`read_source.py` 对缺文件/坏 PDF/缺 PyMuPDF 干净退出 2。`--ops` 相对路径先 cwd 后 `--case` 解析（基线 `FileNotFoundError: 'ops.json'`）。
10. **异常分类与明细**：`_EXC_PREFIXES` 把 `invalid_input` 提到 `unsupported_content` 之前（`source N: missing or external material: …` 不再被误归为溯源失败）；`export withheld …`、`missing sources` 归入 `unsupported_content:`；缺锚点报错改为 `set_text on slide 3 requires the old_text anchor`。
11. **术语与备注意图启发式**：`note_claims` 新增 `multiword_terms`/`unsupported_terms`，`See Table` 这类句首通用词不再被当成多词大写术语；`deliver.notes_requested` 识别中文"备注/讲稿"以及 `do not change the notes`、`Leave the notes untouched`、`备注保持不变` 等禁止语，并新增中文标题指令解析。
12. **文档与证据**：`SKILL.md` 重写（`description` 由 513 字符精简为 404 字符，保留触发词与"不替页成图、不改未授权页"边界；正文与脚本实际行为逐条对齐，补充退出码、降级、确定性、已知限制与 `selftest.py`）；新增 `selftest.py`（纯标准库驱动，102 条断言）与 `VALIDATION.md`（命令、实测数字、未验证限制）；`SUBMISSION.md` 本"好效果"改为真实实测并标注本地合成。
