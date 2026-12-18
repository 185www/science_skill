---
name: academic-template-transfer
description: Transfer an existing research deck onto a real target PPTX template, preserving template master/layout/theme bytes, keeping text, notes and objects editable, handling 4:3 to 16:9 canvas changes, and writing page-level sources plus result.json matching output_contract. Use for template transfer or template adaptation from case.json, workorder or task.md; not for drafting talks or rewriting science.
---

# 学术 PPT 模板迁移（academic-template-transfer）

把已有起始演示稿整册迁入真实目标模板：以目标模板包为底，逐字节保留母版、版式与主题，占位符继承目标版式与主题样式，保留可见文字、演讲者备注、图片/表格/图表等可编辑对象，导出真实 PDF 并生成 `result.json`。不负责补写科学结论、从零起草演讲或把位图反推成数据。

## 最短路径

读取 `/input/case.json`、旁边的工单与真实输入文件，只向输出目录（默认 `/app/output`）写入。无需手写 `plan.json`：脚本按内容自动发现工单和两份 `.pptx`，解析版式名、时长与来源，依次写入 `result.json`（占位）→ `plan.json` → 可编辑 `presentation.pptx` → 导出并核验 `presentation.pdf`/逐页 PNG → 回写最终 `result.json`。

```sh
python -B /skills/weekly-skill/scripts/verify.py --case /input/case.json --out /app/output
```

可选参数：`--plan plan.json`（显式逐页版式、秒数、来源）、`--workorder file.json`、`--source deck.pptx`、`--template template.pptx`；`--out` 必填。也可单独运行 `scripts/adapt.py --source ... --template ... --out ...` 或 `scripts/export.py --pptx ... --pdf ...`。

**输入发现（与键名、语言无关）**：工单按内容结构自动发现（值指向 `.pptx`、含页/版式列表、文件名含 workorder/工单 等，排除 `case.json`/`material.json`），优先级 `--plan` > 独立工单文件 > `case.json` 内嵌页规格（`pages`/`page_layouts`/`页` 等，`output_contract`/`评标` 等契约容器不参与页解析）。版式名、秒数、总时长、成功状态值、来源等键接受中英文别名；文件名如 `起始演示稿.pptx`/`目标模板.pptx`/`工单.json` 直接可用；两份 `.pptx` 先按键名与文件名关键词配对，无提示时按页数（少者为模板）配对并在 `plan.json`/`limitations` 记录。起始稿页面 `sources` 缺省为 `起始稿.pptx#slide=N`，发现 PDF 素材时按页文本保守匹配追加 `素材.pdf#p.N` 或只到文档级。

示意输入（`case.json` 或其工单中的页规格，非正式案例）：

```json
{
  "starting_deck": "artifacts/starting-deck.pptx",
  "target_template": "artifacts/target-template.pptx",
  "slide_count": 2,
  "total_seconds": 70,
  "pages": [
    {"page": 1, "layout": "Opening", "seconds": 20, "sources": ["artifacts/paper.pdf#p.1"]},
    {"page": 2, "layout": "Findings", "seconds": 50, "sources": ["artifacts/paper.pdf#p.3 Fig.2"]}
  ]
}
```

运行后输出目录（示意）：

```text
/app/output/presentation.pptx   可编辑演示稿（适配后立即落盘）
/app/output/presentation.pdf    真实导出件（无可用转换器时为 null，不伪造）
/app/output/page-001.png ...    PDF 逐页预览（仅当 PDF 存在）
/app/output/plan.json           实际采用的逐页计划（版式、秒数、来源）
/app/output/result.json         结构化结果（入口先写占位，分阶段更新）
```

## 契约与 result.json

- 始终写出 `result.json`，保留案件 `output_contract`（任意语言容器：`output_contract`/`输出契约`/`评标` 等，字段列表在 `required`/`fields`/`必填字段`/`字段列表` 等键下）要求的全部字段名，并映射到规范字段；语言变体字段名（如 `状态`/`可编辑文件`/`导出文件`/`案例ID`/`来源` 等）与规范字段同步镜像。契约字段若不在本脚本已知字段内且无法映射：保留为 `null`，在 `exceptions` 写明 `Additional contract field requires explicit mapping: <name>` 并降为 `partial`。
- 规范字段：`case_id`、`status`、`editable_source`（`presentation.pptx` 或 `null`）、`export_artifact`（`presentation.pdf` 或 `null`）、`content_map`、`sources`（逐页来源的顶层汇总 `[{page, layout, sources}]`）、`compliance_checks`、`exceptions`、`limitations`、`required_status`、`required_status_source`、`hashes`（source/template/output[/pdf] 的 SHA-256）、`plan`、`inputs`、`dependency_check`、`scale`、`app_props_synced`、`export_engine`、`export_log`。
- `required_status` 取工单中明示的完成状态值（`completion_status`/`成功状态值`/`完成状态` 等；未声明时取案件契约容器内同类键，否则默认 `success`），并记录来源键路径；无异常时 `status` 即该值（如 `success` 或 `completed_ok`）。
- `content_map` 每页记录 `page`、`layout`、`layout_selection`（`how`/`requested`/`score`）、`sources`、`seconds`、`changes`、`checks`、`limitations`、`objects`（逐对象目标与几何）、`layout_part`、`master`，PDF 存在时附 `preview`；工单声明 `*.pdf#p.N` 式来源时附 `source_verified` 保守互证（页文本词元覆盖不足或读不到 PDF 时 `verified=false`/`unverified`，并在该页 `limitations` 说明，绝不臆造页码）。

## 关键规则

1. **模板继承**：以目标模板包为底，逐字节保留全部母版、版式、主题（含 `.rels`）；保留目标画布尺寸，同步 `presentation.xml` 的 `sldSz type`（`screen16x9`/`screen4x3`）与 `docProps/app.xml` 的 `Slides`、`Notes`、`PresentationFormat`、`Words`、`Paragraphs`。目标模板自带的示例页及其备注、媒体被移除，不进入结果。新建的 `sldIdLst`/`notesMasterIdLst` 按 `p:presentation` 的 schema 子元素顺序插入（`sldMasterIdLst` → `notesMasterIdLst` → `sldIdLst` → `sldSz` → `notesSz` → `defaultTextStyle`），因此 0 页模板也能被 PowerPoint 正常打开与导出。
2. **占位符**：源占位符按角色与索引一对一匹配目标版式占位符（标题/居中标题、副标题、正文/图片/表格/图表/通用内容兼容），同类型同索引优先，其次同类型、再其次兼容角色；保留 `<p:ph>` 并改写为目标 `type`/`idx`。`p:sp` 占位符删除显式几何、`p:style`、直接字号/粗体/斜体/下划线、字体、填充、颜色与段落视觉覆盖，使版式与主题样式生效；`p:pic`/`p:graphicFrame` 占位符删除显式 `xfrm`（其余内容保留）。目标版式没有可匹配槽位时，占位符降级为自由对象（移除 `p:ph`，按源页或源版式有效几何映射），在 `objects[].destination.kind=demoted_shape`、`changes`、`exceptions`（`placeholder_demoted: page N`）记录并降为 `partial`，不静默丢字。
3. **自由对象与媒体**：自由对象按 `min(sx,sy)` 等比缩放并在目标画布居中（`dx/dy` 偏移），图片、表格/图表（`graphicFrame` 的 `p:xfrm`）、分组（`grpSp` 外层框缩放、子空间不变）与文本框同等处理；不新增裁切、拉伸或整页栅格化；递归复制图片、图表、嵌入表等关系并重映射 rId；核对源/目标图片字节与 `srcRect` 裁切属性一致。源页背景、颜色映射覆盖、动画/切换在模板冲突时移除并写入限制记录。源备注逐页重建为 `notesSlide` 并逐字保留；目标缺备注母版时从源稿复制备注母版及其主题。
4. **文字**：逐字保留每页全部可见文字（中文、希腊字母、上下标、数字、单位与范围）；只清理直接视觉格式，不改写事实、数值、单位或结论。
5. **版式选择**：显式版式名先精确匹配、再按空白/大小写归一匹配；不存在时回退到结构最相似版式（对源/目标占位符键做一对一贪心匹配，覆盖率 Jaccard 为主，同类型匹配为小权重平局项，少占位符偏好），该页 `layout` 检查记为失败、`status=partial`（退出码 3），并在 `exceptions` 指明页码、请求版式与回退版式。未提供版式名时按同一结构相似度选择并记录 `how=structural-similarity`。
6. **合规检查**：`compliance_checks` 含 `page_count`、`canvas`、`slide_size_type`、`template_parts`（母版/版式/主题逐字节一致）、`metadata`、`pdf_export`、`pdf_pages`、`pdf_fonts`（当 PDF 可读）、`timing`（逐页 `seconds` 之和等于 `total_seconds`，仅在给定总时长时检查）。逐页 `checks` 含 `layout`、`notes`、`source_text`、`unique_ids`、`slide_relationships`、`object_types`、`placeholder_inheritance`、`no_crop`、`media_bytes`，以及 `rendered_text`（PDF 文本核验：段落连续匹配优先，否则段落内全部数字/拉丁词/CJK 词元必须出现在该页，表格与多栏交错不产生假阴性；缺失数值或文字仍判失败）。任何为假或存在 `exceptions` 即 `status=partial`。
7. **导出与降级**：按 "LibreOffice（`soffice`）→ Windows PowerPoint COM（`ExportAsFixedFormat`，失败回退 `SaveAs`）" 顺序导出真实 PDF；Linux/macOS 不尝试 PowerPoint COM。导出前对 PPTX 做 OPC 包体检（`[Content_Types].xml` 缺失/损坏/命名空间错误会导致 `source file could not be loaded`），必要时重建该部件再导出；LibreOffice 按「独立 profile → HOME 回退 → ASCII 副本」三级重试。每次尝试的命令摘要、退出码与 stdout/stderr 尾部写入 `result.json.export_log`。所有转换器均不可用时保留可编辑 `presentation.pptx`，`export_artifact=null`、`export_engine=null`、`status=partial`（退出码 3），每页 `checks.rendered_text="not_applicable"` 且只记一条 `renderer_unavailable:` 异常，绝不伪造 PDF/PNG。PDF 已生成但无法用 PyMuPDF/Poppler 核验、页数不符或字体未嵌入同样记 `partial` 并保留文件。
8. **确定性**：输出 `.pptx` 的 ZIP 成员使用固定时间戳、成员顺序固定，同一输入重复运行的 `presentation.pptx` 字节与 SHA-256 完全一致（`plan.json` 同步确定）；PDF 可能因转换器写入创建时间而跨次不同（已记入 `limitations`），复核以 `presentation.pptx` 哈希与 PDF 逐页文本为准。

## 依赖与降级

运行前读取 `environment/resources.yaml` 确认本机实际可用的转换器、PDF 工具与字体。技能本体只依赖 Python 3.10+ 标准库与 `lxml`，不需要 `python-pptx`；所有脚本设置 `sys.dont_write_bytecode = True`，import 时不会往只读部署目录写 `__pycache__`/`.pyc`。

| 依赖 | 要求 | 缺失时的行为 |
|-|-|-|
| Python | 3.10+ | `verify.py` 无法运行（语法/版本错误）。 |
| `lxml` | 必需，`pip install "lxml>=5,<7"` | `failed`（退出码 2）：先写出结构化 `result.json`，`exceptions`/`limitations`/`dependency_check` 给出安装命令，`editable_source=null`，不吐 raw traceback。 |
| PDF 导出 | Linux/macOS：PATH 中有 `soffice`/`libreoffice`；Windows：`soffice` 或 PowerShell + PowerPoint | 两者皆无或均失败：保留可编辑 `presentation.pptx`，`export_artifact=null`，`status=partial`（退出码 3），详见 `export_log`。 |
| PDF 核验/预览 | 优先 PyMuPDF（`pymupdf`/`fitz`）；缺失回退 Poppler（`pdfinfo`/`pdftotext`/`pdftoppm`） | 两者全缺时 PDF 无法核验，保留文件并记 `partial`。 |
| PDF 素材页码匹配 | PyMuPDF 或 `pdftotext` | 无法读取素材页文本时来源只标到文档级并写明限制。 |

## 退出码语义

| 退出码 | `status` | 含义 |
|-|-|-|
| `0` | `success`（或工单明示值，如 `completed_ok`） | 已产出可编辑 `presentation.pptx`；全部合规检查通过且 `exceptions` 为空（有可用转换器时含真实 PDF 与逐页文本核验）。 |
| `3` | `partial` | 可编辑 `presentation.pptx` 已产出，但存在非致命异常：请求版式缺失已回退、占位符降级、无可用 PDF 转换器/核验器、`pdf_export`/`pdf_pages`/`pdf_fonts`/`metadata`/`timing` 等检查失败、契约字段无法映射等；文件与原因均保留。 |
| `2` | `failed` | 致命输入/环境错误且未产出 `presentation.pptx`：缺 `lxml`、`.pptx` 不存在/截断损坏、缺起始稿或目标模板、`case.json` 空或无法解析且找不到起始稿/模板；`editable_source=null`、`export_artifact=null`，仍写出含 `case_id`（无法获知时为 `unknown`）与原因的结构化 `result.json`。 |

## 自检

```sh
python -B /skills/weekly-skill/selftest.py
```

纯标准库，仅在 `tempfile` 临时目录里合成 4 页 4:3 起始稿与 16:9 目标模板并调用 `verify.py`，覆盖正常路径、确定性、版式缺失回退、占位符降级、中文键名/文件名、未知契约字段、无渲染器降级、坏输入、缺 `lxml` 与目录只读性；不向技能目录写任何二进制。

## 示意输出（非正式案例结果）

以下片段仅说明 `result.json` 的字段形状，**不是**任何正式案例的结果：

```json
{
  "case_id": "example-not-a-real-case",
  "status": "success",
  "editable_source": "presentation.pptx",
  "export_artifact": "presentation.pdf",
  "export_engine": "libreoffice-soffice",
  "export_log": ["soffice[isolated-profile]: cmd=soffice --convert-to pdf:impress_pdf_Export (src=presentation.pptx, outdir=*) exit=0 pdf=yes"],
  "required_status": "success",
  "required_status_source": "workorder.completion_status",
  "dependency_check": {"lxml": "6.2.1", "required": "lxml>=5,<7", "libxml2": "2.11.9", "python": "3.13.14", "import_error": null},
  "sources": [{"page": 1, "layout": "Opening", "sources": ["starting-deck.pptx#slide=1", "paper.pdf#p.1"]}],
  "content_map": [
    {"page": 1, "layout": "Opening", "sources": ["starting-deck.pptx#slide=1"], "seconds": 20,
     "changes": ["Rebound to Opening", "Inherited template styling on 2 placeholder(s); removed direct visual overrides"],
     "checks": {"layout": true, "notes": true, "source_text": true, "rendered_text": true},
     "limitations": ["示意数据，非真实案例。"]}
  ],
  "compliance_checks": {"page_count": true, "canvas": true, "slide_size_type": true,
                        "template_parts": true, "metadata": true, "pdf_export": true,
                        "pdf_pages": true, "pdf_fonts": true, "timing": true},
  "exceptions": [],
  "hashes": {"source": "…", "template": "…", "output": "…", "pdf": "…"},
  "limitations": ["示意输出，仅说明字段结构；PDF 字节可能因转换器时间戳跨次不同。"]
}
```

仅处理可信、无宏的标准 PPTX。自动检查（文字/备注逐字一致、部件字节、占位符继承、几何缩放、PDF 文本覆盖）不能替代科学内容审阅；请查看逐页 PNG/PDF 与 PowerPoint/WPS 中人工复核长标题换行、图表可读性与字体替换。
