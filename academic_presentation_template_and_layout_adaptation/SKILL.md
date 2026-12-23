---
name: academic-template-transfer
description: "Adapt a research deck, or paper/material+template, onto a target PPTX template: parse template_spec.json (layouts, placeholder roles, geometry, fonts), preserve master/layout/theme bytes, keep text/notes/objects editable, fit overflowing text on a readability floor ladder, validate OOXML, export PDF, and write result.json matching output_contract. Use for template transfer/adaptation or paper+template; not for drafting talks or rewriting science."
---

# 学术 PPT 模板迁移（academic-template-transfer）

把已有起始演示稿整册迁入真实目标模板；**没有起始稿时**，用论文/材料文本 + 目标模板生成纯文本起始草稿再套用。以目标模板包为底，逐字节保留母版、版式与主题，占位符继承目标版式与主题样式，保留可见文字、演讲者备注、图片/表格/图表等可编辑对象，导出真实 PDF、校验 OOXML 并生成 `result.json`。不补写科学结论、不从零起草演讲、不把位图反推成数据。

## 最短路径（先跑这一条）

```sh
python -B /skills/weekly-skill/scripts/verify.py --case /input/case.json --out /app/output
```

脚本自动发现 `case.json`、工单/页规格、起始稿或材料、目标模板，依次写出 `result.json`（先落 `partial` 占位）→ `template_spec.json` → `plan.json` → 可编辑 `presentation.pptx` → 导出并核验 `presentation.pdf`/逐页 PNG → 回写最终 `result.json`。加 `--verify` 会重放适配并要求两次 `presentation.pptx` 的 SHA-256 一致。

**输入形态（两条都走同一入口，不需要换命令）：**

| 场景 | 输入 | 行为 |
|---|---|---|
| A 起始稿迁移 | 起始演示稿 `.pptx` + 目标模板 `.pptx`（+ 可选论文 PDF） | 逐页版式迁移，保留文字/备注/媒体/表格/图表/分组。 |
| B 论文/材料生成 | 论文 PDF/`.md`/`.txt` + 目标模板 `.pptx`（无起始稿） | 把材料按页切成标题+要点写入模板占位符，生成 `starting-draft.pptx` 再适配；`plan.starting_deck_generated=true`，限制写入 `limitations`。 |

**失败时不要放弃脚本改手工逐页复制**：`result.json` 总会写出。`exit 2` 看 `exceptions`（缺输入/缺 `lxml`/契约必填键未映射）；`exit 3` 已有 `presentation.pptx`，看 `exceptions`+`limitations`（缺版式回退、占位符降级、无渲染器、字号降到下限仍溢出）。修原因后重跑同一条命令即可，脚本不会把已有产物当失败丢掉。

可选参数：`--plan plan.json`、`--workorder file.json`、`--source deck.pptx`、`--template template.pptx`、`--verify`；`--out` 必填。也可单跑 `scripts/adapt.py --source ... --template ... --out ...` 或 `scripts/export.py --pptx ... --pdf ...`。

**输入发现（与键名、语言无关）**：工单按内容结构自动发现（值指向 `.pptx`、含页/版式列表、文件名含 workorder/工单 等），优先级 `--plan` > 独立工单 > `case.json` 内嵌页规格；版式名、秒数、总时长、成功状态值、来源接受中英文别名；两份 `.pptx` 先按键名与文件名配对，无提示按页数（少者为模板）；只有一份模板 + 材料时进入场景 B。文件名如 `起始演示稿.pptx`/`目标模板.pptx`/`工单.json`/`paper.pdf` 直接可用。

## 模板契约 `template_spec.json`

每次运行都解析目标模板写出机器可读填充契约（映射按类型/角色，不靠形状 id 或硬编码 index）：

- `layouts[].placeholders[]`：`type`、`idx`、`role`（title/ctrTitle/subTitle/body/pic）、`geometry`（有效 xfrm，EMU）与 `geometry_origin`（layout/master 继承来源）、`font`（主题 major/minor、`size_pt`、族）。
- `layouts[].shapes[]`：非占位符形状的角色分类（logo/title/body/figure/table/chart/decoration）与几何。
- `theme`：`major_font`/`minor_font`、`scheme_colors`、`color_map`。
- `recommended_layouts`：cover/section/content/figure/title_only 推荐版式；场景 B 用它选版式，场景 A 仍按占位符角色相似度选。

`result.json.template_spec` 记录文件、schema、版式列表与推荐映射；`content_map[].objects[].destination.role` 记录每个占位符落点的角色。

## 输出目录（示意）

```text
presentation.pptx    可编辑演示稿（适配后立即落盘）
presentation.pdf     真实导出件（无可用转换器时为 null，不伪造）
page-001.png ...     PDF 逐页预览（仅当 PDF 存在）
template_spec.json   目标模板填充契约
plan.json            实际逐页计划（版式、秒数、来源、输入哈希所需路径）
result.json          结构化结果（入口先写 partial 占位，分阶段更新）
starting-draft.pptx  仅场景 B：由材料文本生成的起始草稿
```

## 契约与 result.json

- 契约容器接受 `output_contract`/`输出契约`/`评标` 等，字段列表在 `required`/`fields`/`必填字段` 等键下；字段名支持规范名与常见别名（如 `editable_pptx`/`page_map`/`checks`/`evidence_sources`/`template_contract` 与中文 `可编辑文件`/`页级证据映射` 等），镜像写入。
- **必填键未映射 → `status=failed`、exit 2**，写 `unmapped_contract_fields` 与 `exceptions: Additional contract field requires explicit mapping: <name>`；可选键可缺省。不静默当成功。
- 规范字段：`case_id`、`status`、`editable_source`、`export_artifact`、`content_map`、`sources`、`compliance_checks`、`exceptions`、`limitations`、`required_status`、`required_status_source`、`hashes`、`plan`、`inputs`、`dependency_check`、`scale`、`app_props_synced`、`export_engine`、`export_log`、`template_spec`、`ooxml_validation`、`render_check`、`verify_replay`。
- `content_map` 每页含 `page`、`layout`、`layout_selection`、`sources`、`seconds`、`changes`、`checks`、`limitations`、`objects`（目标、角色与几何）、`fit_actions`、`fit_summary`、`layout_part`、`master`，PDF 存在时附 `preview`；`*.pdf#p.N` 来源做保守词元互证（`source_verified`），绝不臆造页码。

## 关键规则

1. **模板继承**：以目标模板包为底，逐字节保留母版、版式、主题与 `.rels`；保留画布尺寸并同步 `sldSz type` 与 `docProps/app.xml`；目标模板示例页不进入结果；`sldIdLst`/`notesMasterIdLst` 按 `p:presentation` schema 顺序插入，0 页模板也可打开与导出。
2. **占位符**：按角色/类型组（title/ctrTitle、subTitle、body/obj/pic/tbl/chart）一对一匹配，同类型同 index 优先，其次同类型/兼容角色；保留 `p:ph` 并改写目标 `type`/`idx`，删除显式几何、`p:style` 与直接字体/颜色覆盖，使版式与主题生效；无槽位时降级为自由对象并记录 `placeholder_demoted`（`partial`），不静默丢字。
3. **自由对象与媒体**：自由对象按 `min(sx,sy)` 等比缩放并居中；图片、表格/图表（`graphicFrame` `p:xfrm`）、分组、文本框同等处理；不新增裁切/拉伸/栅格化；递归复制关系并重映射 rId；核对图片字节与 `srcRect`；源备注逐字重建为 `notesSlide`。
4. **文字与字号阶梯**：逐字保留每页可见文字；不连写、不改数值单位。文本框按盒高估算溢出（CJK 1em、拉丁 0.52em、行高 1.2em），按 `100→90→80→70%` 递减字号；占位符用 `a:normAutofit fontScale/lnSpcReduction`（保留继承，不写直接字号），自由形状改 `rPr@sz`/`lnSpc`；正文下限 12pt、标题 20pt、副标题 14pt、其它 10pt。达标后记录 `fit_actions`（from/to、scale、spacing、floor、estimated/box 高度）；仍溢出则 `overflow_remains`、`checks.text_fit=false`、写 `text_overflow_unresolved` 并降 `partial`，不把字号压到不可读也不删字。
5. **版式选择**：显式版式名先精确、再归一匹配；不存在时回退结构最相似版式（占位符角色贪心匹配覆盖率 Jaccard），该页 `layout` 检查失败、`partial`（exit 3），记录请求/回退版式；未给版式名按同一相似度并记 `how=structural-similarity`。
6. **改后 OOXML 校验**：`ooxml_validation` 检查每个 slide XML 可解析且为 `p:sld`、有 `spTree`、cNvPr id 唯一、有 slide 内容类型与可解析的 layout 关系、`sldIdLst` id 唯一、`presentation.xml` 子元素顺序与 `sldSize/notesSz` 存在、所有内部关系目标存在；失败写 `ooxml_invalid:` 并降级。
7. **合规与渲染回核**：`compliance_checks` 含 `page_count`、`canvas`、`slide_size_type`、`template_parts`、`metadata`、`ooxml_valid`、`pdf_export`、`pdf_pages`、`pdf_fonts`、`render_text`、`timing`（给定总时长时）。`render_check` 记录导出页数、逐页文本核验页数与字体缺失；逐页 `checks` 含 `rendered_text`、`text_fit` 等。
8. **导出与降级**：LibreOffice → PowerPoint COM 顺序导出真实 PDF；导出前做 OPC 包体检并可重建 `[Content_Types].xml`；LibreOffice 三级重试；每次尝试命令、退出码与去绝对路径后的 stdout/stderr 尾部写入 `export_log`。转换器全缺时保留可编辑 `presentation.pptx`，`export_artifact=null`，`status=partial`（exit 3），`rendered_text=not_applicable`，只记一条 `renderer_unavailable:`；绝不伪造 PDF/PNG。
9. **确定性 + `--verify`**：`.pptx` ZIP 成员固定时间戳/顺序，同输入两次 `presentation.pptx` 字节一致；`--verify` 重放适配并比对 SHA-256 与 `plan.json`，不一致改 `status=failed` 并写 `verify_replay`（不保留旧 success）。
10. **场景 B 限制**：草稿仅由材料文本写入模板占位符，不生成图片/图表/备注；来源按材料页记录并做词元互证；`limitations` 明示 `text-only draft`。

## 依赖与降级

运行前读 `environment/resources.yaml` 确认转换器、PDF 工具与字体。本体只依赖 Python 3.10+ 标准库与 `lxml`（不用 `python-pptx`），全部脚本设置 `sys.dont_write_bytecode=True`。

| 依赖 | 要求 | 缺失时行为 |
|---|---|---|
| Python | 3.10+ | 无法运行。 |
| `lxml` | 必需，`pip install "lxml>=5,<7"` | `failed`/exit 2，先写结构化 `result.json` 与安装命令，不吐 traceback。 |
| PDF 导出 | Linux/macOS `soffice`；Windows `soffice` 或 PowerPoint COM | 保留 `presentation.pptx`，`partial`/exit 3。 |
| PDF 核验/预览 | PyMuPDF，回退 Poppler | 全缺时保留 PDF 并记 `partial`。 |
| 材料读取 | PyMuPDF 或 `pdftotext`（PDF）；纯文本直接读 | 读不到文本且无起始稿 → exit 2 并说明；有起始稿则来源只标到文档级。 |

## 退出码

| 退出码 | `status` | 含义 |
|---|---|---|
| `0` | 工单明示值（默认 `success`） | 已产出 `presentation.pptx`；检查全过、无 `exceptions`（有转换器时含真实 PDF 与逐页文本核验）。 |
| `3` | `partial` | 已有 `presentation.pptx`，但存在非致命异常：版式缺失回退、占位符降级、无渲染器/核验器、检查失败、字号降到下限仍溢出、场景 B 仅文本草稿等。 |
| `2` | `failed` | 无可用产物或结构错误：缺 `lxml`、输入 `.pptx` 损坏/缺失且无材料可生成、`case.json` 不可解析、契约必填键未映射、`--verify` 重放不一致。仍写结构化 `result.json`。 |

## 自检

```sh
python -B /skills/weekly-skill/selftest.py
```

纯标准库合成 4 页 4:3 起始稿与 16:9 模板（含一个 logo 形状），覆盖正常迁移、确定性、版式缺失回退、占位符降级、中文键名/文件名、契约别名与未知必填键、无渲染器降级、坏输入、缺 `lxml`、目录只读性，以及新增：`template_spec.json`、OOXML 校验（正/负例）、字号阶梯（占位符 `normAutofit` 与自由文本框）、`--verify` 重放、场景 B 论文 PDF+模板生成。只在 `tempfile` 临时目录写文件。

## 示意输出（非正式案例结果）

```json
{
  "case_id": "example-not-a-real-case",
  "status": "success",
  "editable_source": "presentation.pptx",
  "export_artifact": "presentation.pdf",
  "template_spec": {"file": "template_spec.json", "schema": "template_spec/1",
                    "recommended_layouts": {"cover": "Opening", "content": "Findings"}},
  "ooxml_validation": {"ok": true, "slides": 2, "issues": []},
  "render_check": {"pdf_exported": true, "pdf_pages": 2, "expected_pages": 2,
                   "text_pages_verified": 2, "text_coverage_complete": true},
  "content_map": [
    {"page": 1, "layout": "Opening", "sources": ["starting-deck.pptx#slide=1"],
     "checks": {"layout": true, "notes": true, "rendered_text": true, "text_fit": true},
     "fit_actions": [], "fit_summary": {"objects": 2, "adjusted": 0, "unresolved": 0},
     "objects": [{"destination": {"kind": "placeholder", "type": "ctrTitle", "role": "title"}}]}
  ],
  "exceptions": [], "limitations": ["示意输出，非真实案例。"]
}
```

自动检查（文字/备注逐字一致、部件字节、占位符继承与角色、几何缩放、字号/溢出估计、OOXML 结构、PDF 文本覆盖）不能替代科学内容审阅；估计的溢出不等于像素级排版测量。请查看逐页 PNG/PDF 并在 PowerPoint/WPS 中人工复核长标题换行、图表可读性与字体替换。
