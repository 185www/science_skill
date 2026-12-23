# 学术 PPT 模板迁移（academic-template-transfer）

## 好任务

科研汇报更换学院、会议或期刊模板时，常见问题是只改了外观却没有真正继承目标模板：只修封面和前三页、其余页仍是旧版式；源稿的字号、颜色、位置覆盖压过模板；图片被拉伸、表格越出画布；备注或媒体在复制中丢失；导出 PDF 后才发现字体替换或文字被裁掉，而交付目录里既没有逐页来源也没有可复核的 `result.json`。本题要求把已有演示稿整册迁入真实目标 `.pptx` 模板，同时保持母版/版式/主题的真实继承、对象可编辑、证据可追溯、导出可复核。

## 好作品

按 `SKILL.md` 运行单条命令（最短路径）：

```sh
python -B /skills/weekly-skill/scripts/verify.py --case /input/case.json --out /app/output
```

默认无需手写 `plan.json`：脚本按内容结构自动发现工单与两份 `.pptx`（键名、文件名、状态措辞、版式、秒数支持中英文变体），**也支持「论文 PDF/MD/TXT + 目标模板」且没有起始稿**（按模板版式生成纯文本 `starting-draft.pptx` 再迁移），依次写出占位 `result.json`、`template_spec.json`、`plan.json`、可编辑 `presentation.pptx`，再导出 `presentation.pdf` 与逐页 PNG、校验 OOXML 并回写 `result.json`；可选 `--plan`/`--workorder`/`--source`/`--template`/`--verify`。脚本失败时结果仍有 `exceptions`/`limitations`，不必改手工重排；`partial` 保留已产出的可编辑 PPTX。

- **模板契约 `template_spec.json`**：每次解析目标模板输出机器可读填充契约——各版式占位符的 `type/idx/role/geometry/geometry_origin/font(size_pt, 主题族)`、非占位符形状角色（logo/title/body/figure/table/chart/decoration）、主题字体与配色、`recommended_layouts`（cover/section/content/figure/title_only）；后续映射按占位符类型/角色组进行，不靠硬编码 shape index，`content_map.objects[].destination.role` 记录落点角色。
- **模板继承**：以目标模板包为底，逐字节保留母版、版式、主题（含 `.rels`）与画布尺寸；同步 `sldSz type` 与 `app.xml` 的 `Slides/Notes/PresentationFormat/Words/Paragraphs`；`presentation.xml` 新建的 `notesMasterIdLst`/`sldIdLst` 按 schema 子元素顺序插入，因此 0 页模板也能正常打开与导出。目标模板自带示例页、备注与媒体被移除不泄漏。
- **对象与版式**：占位符按类型/角色一对一匹配目标版式槽位（同类型优先，其次兼容角色），保留 `<p:ph>`、清除显式几何、`p:style` 与直接字号/粗体/字体/填充/颜色，使版式与主题生效；目标缺槽位时降级为自由对象并记录 `demoted_shape`、写入 `changes`/`exceptions`（`partial`），不静默丢字。自由对象（含 `graphicFrame` 表格/图表的 `p:xfrm`、分组、文本框、图片）按 `min(sx,sy)` 等比缩放并居中，不新增裁切；递归复制图片/图表/嵌入关系并重映射 rId，核对媒体字节与 `srcRect`。可见文字与演讲者备注逐字保留；目标缺备注母版时随源稿复制。
- **版式选择**：显式版式名精确匹配 → 空白/大小写归一匹配 → 结构回退（源/目标占位符键一对一贪心匹配，Jaccard 覆盖率为主、同类型匹配为小权重平局项）；缺版式时回退但该页 `checks.layout=false`、`status=partial`（退出码 3）并指明页码/请求版式/回退版式。校验端使用同一归一化，避免误判。
- **字号/间距阶梯**：按盒宽/盒高估算文本高度（CJK 1em、拉丁 0.52em、行高 1.2em），溢出时按 `100→90→80→70%` 递减；占位符写 `a:normAutofit fontScale/lnSpcReduction`（保留版式/主题继承，不写直接字号），自由形状改 run 字号与行距；下限正文 12pt/标题 20pt/副标题 14pt；`fit_actions` 记录 from/to、scale、spacing、floor 与估算高度；降到下限仍溢出则 `overflow_remains`、`checks.text_fit=false` 并记 `text_overflow_unresolved`（`partial`），不把字压到不可读也不删字。
- **改后 OOXML 校验与渲染回核**：`ooxml_validation` 校验每个 slide XML 可解析、`p:sld`/`spTree`、cNvPr id 唯一、slide 内容类型与 layout 关系、`sldIdLst` id 唯一、`presentation.xml` 子元素顺序、全部内部关系目标存在；`compliance_checks.ooxml_valid` 为真才可能 `success`。`render_check` 记录导出页数、逐页文本核验数与字体缺失；`pdf_pages`/`rendered_text`/`pdf_fonts` 仍逐项检查。
- **可核验性与契约别名**：`result.json` 保留 `case.json` 的 `output_contract` 全部字段（中英文容器与字段名，别名如 `editable_pptx/page_map/checks/evidence_sources/template_contract` 镜像），规范字段含 `case_id/status/editable_source/export_artifact/sources/content_map/compliance_checks/exceptions/limitations/hashes/plan/inputs/export_log/template_spec/ooxml_validation/render_check/verify_replay` 等；**必填契约键未映射 → `status=failed`、退出码 2**，并写 `unmapped_contract_fields` 与异常，不静默当成功。`--verify` 重放适配并比对 `presentation.pptx` SHA-256 与 `plan.json`，不一致改 `failed`/exit 2。每页记录版式、秒数、来源、变更、`checks`（含 `text_fit`/`rendered_text`）、`fit_actions`/`fit_summary` 与对象级角色/几何；声明 `*.pdf#p.N` 来源时用页文本做保守互证（不确定即标 `false`/`unverified` 并写限制，不臆造页码）。
- **导出与降级**：导出前做 OPC 包体检（`[Content_Types].xml` 损坏自动重建），LibreOffice 三级回退（独立 profile → HOME → ASCII 副本），Windows 用 PowerPoint COM（`ExportAsFixedFormat`，失败回退 `SaveAs`）；每次尝试写入 `export_log`（转换器输出中的绝对宿主路径已脱敏为 basename）。无可用转换器时保留可编辑 PPTX，`export_artifact=null`、4 页 `rendered_text=not_applicable`、仅 1 条 `renderer_unavailable` 异常、退出码 3，不伪造 PDF。PDF 核验优先 PyMuPDF（段落连续匹配 → 词元全覆盖，含科学数值），缺失回退 Poppler。
- **依赖与边界**：技能本体仅需 Python 3.10+ 与 `lxml`（`pip install "lxml>=5,<7"`；缺失时先写结构化失败 `result.json` 再退出 2，无 traceback），不需要 `python-pptx`；所有脚本禁用字节码写入，不往只读部署目录写 `__pycache__`。仅处理可信、无宏的标准 PPTX；适用于整册迁入真实模板（含 4:3↔16:9 画布变化）。场景 B 生成的草稿仅含材料文本（不生成图表/图片/备注）；不用于从零撰写科学结论、把位图反推为数据或重建复杂动画/交互；自动检查与字号估算不能替代人工对科学内容与视觉可读性的复核。
- **自测**：`python -B /skills/weekly-skill/selftest.py`，纯标准库、只用 `tempfile` 合成样例，不向技能目录写任何二进制；**R8 实测 `passed=326 failed=0 skipped=0`，40.5–41.1 秒**；详见 `VALIDATION.md`。

## 好效果

> 以下均为**本地合成验证，不代表平台分数**。平台 3 个固定案例不可见，未做加载/不加载 Skill 的同输入对照跑分；“相比朴素做法”只作定性说明。

**仓库内自测（R8，Linux + LibreOffice 24.2.7.2 + PyMuPDF 1.24.14，`python -B selftest.py`）**：`passed=326 failed=0 skipped=0`，退出码 0，40.5–41.1 秒（R7 为 288 条、约 78 秒）。自建 4 页 4:3 源稿（标题/正文/备注/表格/裁切图片/分组，含 `σ/η/±/°` 与 `82%`、`500 cycles`、`4.5 V` 等原文）与 16:9 目标模板（自定义主题字体/主色、4 个版式、0 页与带示例页两种，Opening 版式含 `University Logo`）经 `verify.py` 端到端产出：退出码 0、`status=success`、`export_engine=libreoffice-soffice`、真实 PDF（24,088 字节）+ 4 张 PNG；模板 11 个母版/版式/主题部件逐字节一致；4 页文字（2/3/13/2 个文本 run）与 4 条备注逐字一致；占位符无显式几何/样式/字号/颜色覆盖；自由表格与分组随 `dx=1524000` 居中；同输入复跑 `presentation.pptx` SHA-256 完全一致、`plan.json` 字节一致；`ooxml_validation.ok=true`、`render_check` 4/4 页文本覆盖。

**R8 新增能力实测**：
- `template_spec.json` 6,009 字节：4 个版式、每个占位符 `type/idx/role/geometry/font(size_pt)`，`recommended_layouts={cover:Opening, section:Opening, content:Findings, figure:Picture with Caption, title_only:Title Only}`，主题 major=Times New Roman/minor=Arial/accent1=0B6E4F，`University Logo` 判为 `logo`。
- 溢出源稿（正文占位符 26 段 + 18pt 长句自由文本框）：退出码 0、`success`；第 2 页正文 `18.0→12.1pt`（`font_scale_pct=67, spacing_pct=90, floor_pt=12`，写 `normAutofit fontScale=67000`，runs 无直接 `sz`）；第 3 页自由文本框 `18.0→12.6pt`（`70%, floor=12`）；两页 `checks.text_fit=true`。降到下限仍溢出的分支会写 `overflow_remains` + `text_overflow_unresolved`。
- 场景 B（只给 4 页 `paper.pdf` + 模板，无起始稿）：退出码 0、`success`；生成 `starting-draft.pptx` 11,849 字节 → `presentation.pptx` 11,786 字节 + PDF 16,898 字节；4 个请求版式命中；来源 `paper.pdf#p.1..4` 词元互证 4/4 `verified=true`；页面文字逐字来自论文；`plan.starting_deck_generated=true`、`limitations` 标明 text-only draft；模板部件逐字节一致；无绝对宿主路径。
- `--verify`：重放 `presentation.pptx` SHA-256 与首跑一致（`5ba3fde6…`），`plan_equal=true`；故意传入不同哈希/计划时 `replay_compare` 返回 `equal=false`。
- OOXML 校验负例：删除产物中的 `ppt/slides/slide1.xml` 后 `validate_ooxml` 报 `dangling internal relationships`；正例 4 页通过。
- 契约别名扩展（`editable_pptx/page_map/checks/evidence_sources/template_contract`）镜像成功；未知必填键 `mystery_field` 现为 `failed`/exit 2 并写 `unmapped_contract_fields`（旧版为 `partial`/exit 3）。
- 修复导出日志泄绝对路径：R8 基线自测曾 `passed=287 failed=1`（`result.json carries no absolute host path`，`export_log` 含 `/tmp/…`）；脱敏后 326/0 全过。

**历史 R7 真实渲染实测（Windows + PowerPoint COM + PyMuPDF，python-pptx 造的更接近真实样稿，保留作跨渲染器记录）**：
- 4:3 4 页源稿（含显式 18pt 红字粗体标题、绿色正文、覆盖几何、裁切 PNG、表格、中文备注）→ 16:9 含示例页模板：退出码 0、`success`、`export_engine=powerpoint-com`，生成 107 KB 真实 PDF 与 4 张 960×540 预览；26 个模板部件逐字节一致、输出 57 个 zip 成员、示例页零泄漏；预览确认标题/正文改用模板主题字体，源稿覆盖已清除；声明的 `paper.pdf#p.3/#p.4/#p.5` 互证为 `true`（覆盖率 1.0/0.941/1.0），未覆盖数字的 `#p.1` 保守标 `false` 并注明原因。复跑 PPTX SHA 相同（`93772f0c…`），PDF 哈希因渲染器时间戳不同（已声明）。
- 16:9 源稿 → 4:3 模板：退出码 0、`success`，`scale=0.75`、`offset=[0, 857250]`，自由表格与分组按比例缩小并居中，标题占位符继承目标版式几何。
- 修复前实测（回归证据）：0 页模板适配后 PowerPoint COM 报 `EXPORT_ERR Presentation.SaveAs : PowerPoint 无法保存该文件`（`presentation.xml` 的 `sldIdLst` 被追加到 `defaultTextStyle` 之后，违反 schema 顺序）；16:9→4:3 时自由表格仍停在原始坐标导致越界；仅靠结构匹配时图片页被错配到 2 槽版式并降级。修复后三者分别变为导出成功、表格等比居中、4 页自动匹配到正确版式并以退出码 0 通过。

**与不加载本 Skill 的朴素做法相比（定性，未做同机对照跑分）**：朴素做法通常把源页复制进模板或用默认模板重排，外观覆盖、表格/图片越界、示例页残留与缺失逐页证据只能靠导出后逐页肉眼发现；本 Skill 把这些变成运行期断言（部件字节、逐字文本/备注、继承、几何、媒体与 PDF 文本）、可复核的 `result.json` 与诚实 `partial/failed` 退出码，并在无渲染器/缺依赖时仍给出结构化结果。

## 版本变更（R8）

- `scripts/tplmodel.py`：新增 `PlaceholderSpec.default_size`、`LayoutModel.placeholder_size()`（layout/master/txStyles 继承字号）、`classify_shape()` 与 `template_spec(pkg, pres)`，输出占位符/角色/几何/主题字体色/推荐版式契约；映射按类型/角色组，不靠 shape index。
- `scripts/verify.py`：新增 `template_spec.json` 落盘与 `result.template_spec`；新增 `validate_ooxml()`（slide XML/spTree/cNvPr id/内容类型/layout 关系/sldIdLst/presentation 子元素顺序/内部关系）并接入 `compliance_checks.ooxml_valid`、`ooxml_validation`；新增 `render_check`；新增场景 B `generate_draft()` + `material_page_texts()`（PDF/MD/TXT，无起始稿时生成 `starting-draft.pptx`，`plan.starting_deck_generated` 与限制记录）；`choose_decks(..., allow_missing_source=True)`；`--verify` 重放（`replay_compare`/`replay_verify`，SHA-256/plan 不一致 → `failed`/exit 2）；契约别名扩展与**未知必填键 exit 2 + `unmapped_contract_fields`**；`content_map` 增 `fit_actions`/`fit_summary`/`checks.text_fit`；`locate_material_pages`/`verify_source_pages` 支持非 PDF 文本材料。
- `scripts/adapt.py`：新增字号/间距可读下限阶梯（`FIT_STEP_LADDER=(100,90,80,70)`、`SPACING_LADDER=(100,90,80)`、按角色 floor）；占位符用 `a:normAutofit fontScale/lnSpcReduction` 保留继承，自由形状改 run 字号/`lnSpc`；每页/对象记录 `fit_actions`（from/to、scale、spacing、floor、estimated/box 高度、`overflow_remains`）与 `fit_summary`；`destination` 增 `role`。
- `scripts/export.py`：新增 `_redact_paths()`，转换器 stdout/stderr 与 COM 错误日志中的绝对宿主路径（`/tmp/...`、`C:\...`）替换为 basename，修复 `export_log` 写进 `result.json` 导致的绝对路径泄漏（基线失败断言）。
- `selftest.py`：断言 288 → **326**（仅增不减），新增 `template_spec`、OOXML 正/负例、字号阶梯（占位符 `normAutofit` 无直接 `sz` + 自由文本框）、`--verify` 重放、场景 B 论文 PDF+模板、契约别名、未知必填键 exit 2、绝对路径脱敏断言；`build_source_deck(overflow=)` 与模板 `University Logo` 形状用于新场景。
- `SKILL.md`：首屏只留一条自动发现命令，明确两种输入形态（起始稿+模板 / 论文材料+模板）与失败时不要改手工的处置；补 `template_spec.json` 契约、字号阶梯、OOXML/渲染回核、`--verify`、未知必填键 exit 2、场景 B 限制；与脚本行为逐条对齐。
- `VALIDATION.md`：改为本轮 Linux/LibreOffice 实测（命令、326 条断言、41.1 秒、场景数字、R8 修复回归、未验证限制）。

## 版本变更（R7）

- `SKILL.md`：frontmatter `name` 改为无题号前缀的通用名 `academic-template-transfer`；`description` 改写为 400 字符的英文触发导向描述（做什么 + 何时用 + 不适用）；正文与脚本实际行为对齐（最短路径、输入发现、契约字段与别名、未知契约字段处理、顶层 `sources`、schema 顺序、占位符/自由对象含 `graphicFrame` 与分组、版式选择与归一化校验、导出与降级、退出码、selftest、示意输出），删除过时/重复表述。
- `scripts/pptxlib.py`：新增 `PRES_CHILD_ORDER` 与 `ensure_pres_child()`，`set_slide_order()` 按 `CT_Presentation` 顺序创建/定位 `sldIdLst`（修复 0 页模板输出的 `presentation.xml` 子元素顺序非法、PowerPoint 拒绝保存/导出）。
- `scripts/adapt.py`：新增备注母版时改用 `ensure_pres_child` 插入 `notesMasterIdLst`；`set_xfrm()` 支持 `graphicFrame` 的直接 `p:xfrm`（修复自由表格/图表不随缩放居中而越界）；`_structural_layout()` 改为源/目标占位符键一对一贪心匹配（Jaccard 覆盖率 + 同类型平局权重 + 槽位数惩罚），修复多占位符页面被错配到少槽版式导致不必要降级的问题。
- `scripts/verify.py`：`check_deck()` 的版式名校验与 `choose_layout` 采用同样的空白/大小写归一化（修复归一命中却被判 `layout=false`）；顶层 `sources` 字段由 `content_map` 汇总填充并在别名 `来源` 镜像；未知必填契约字段记异常并降 `partial`；`A_NS/R_NS/P_NS` 增加 `P is None` 守卫（避免导入失败时 traceback）；`choose_decks` 报错指出缺失的是起始稿还是模板；渲染失败异常措辞改为不误报 “no renderer”（细节在 `export_log`）。
- `selftest.py`（新增）：纯标准库端到端自测（`tempfile` 合成 OOXML，黑盒调用 `verify.py`），覆盖正常路径、确定性、模板/示例页变体、结构匹配、版式大小写归一、版式缺失回退、占位符降级、中文键名/文件名、未知契约字段、无渲染器降级、坏输入与缺 `lxml`、技能目录零写入与卫生限制。
- `VALIDATION.md`（新增）：命令、实测数字、修复回归证据与未验证限制。
- `SUBMISSION.md`：更新“好作品”使其与实现一致；重写“好效果”为本地实测数字并标注“本地合成验证，不代表平台分数”；补本“版本变更”。
