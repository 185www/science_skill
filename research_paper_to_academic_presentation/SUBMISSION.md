# paper-to-academic-deck

输入论文 PDF、固定目标 PPTX 模板与工单（`/input/case.json` + `/input/task.md`），输出可在模板里直接放映、
可逐页编辑的学术汇报 `presentation.pptx`、真实导出 PDF/PNG（需 LibreOffice）与逐页证据映射
`result.json`。`science_skill/research_paper_to_academic_presentation/` 内全部为 UTF-8 文本：`SKILL.md`、`SUBMISSION.md`、`VALIDATION.md`、
`GITHUB_URL.txt`、`selftest.py`、`scripts/` 五个脚本。

## 好任务

论文是连续叙述，学术汇报是离散的页级表达。常见失败不是“没有 PPT”，而是页面看起来像汇报却进不了科研流程：
主张无法回溯到具体页和原句、表格配对错位、备注复述页面、数字被改写或显著性被凭空添加、模板被覆盖、导出后
字体丢失、交付 JSON 缺契约字段。本题把“论文证据 → 可讲页面 → 模板约束 → 真实导出 → 逐页核验”做成可复用链路。

## 好作品

### 入口（最短成功路径）

```bash
SKILL=/skills/weekly-skill
python $SKILL/scripts/paper_ppt.py --pdf /input/PAPER.pdf --template /input/TEMPLATE.pptx \
     --workorder /input/case.json --outdir /app/output --case-id CASE_ID --workdir /app/work
python $SKILL/scripts/render.py --pptx /app/output/presentation.pptx \
     --outdir /app/output --png-dir /app/output/png
python $SKILL/scripts/deck_to_json.py /app/output/presentation.pptx --result /app/output/result.json --pretty
```

- `--template` 可省略（读工单 `target_template`，按工单目录解析）；`--case /input/case.json` 读 `case_id`
  （成功与失败路径都生效）。
- 复杂论文先 `paper_ppt.py inspect --pdf P --out idx.json`（每页文本、逐行 bbox、`find_tables()` 网格、
  图片 bbox），再用 `--plan plan.json` 精准注入逐页 title/bullets/多列表格/`figure_crop`（PyMuPDF 真实
  裁图，标 experimental/schematic）/notes/seconds/sources——两种模式过同一套核验。
- 依赖 Python 3.10+ 与 pymupdf、python-pptx、Pillow、lxml；渲染需 LibreOffice `soffice`。缺依赖时写出
  含安装指令的 `result.json`（`status=failed`、`MISSING_DEPENDENCY`、exit 1），不抛裸异常。

最小 plan 示例（合成示意，非正式案例）：

```json
{"slides": [
  {"title": "Opening claim", "bullets": ["..."], "seconds": 40, "notes": "opening cue",
   "sources": [{"quote": "verbatim sentence on page 1", "page": 1}]},
  {"title": "Table 1: ...", "table": {"label": "Table 1", "title": "printed caption title",
   "header": ["Run", "Removal"], "rows": [["Run 1", "71.6 %"]]},
   "sources": [{"quote": "printed caption text", "page": 2}]},
  {"title": "Figure 1: ...", "figure_crop": {"page": 2, "bbox": [55, 285, 330, 385],
   "caption": "Figure 1. ...", "kind": "experimental"}, "sources": [{"quote": "...", "page": 2}]}
]}
```

### 关键保证

1. **两模式同套证据闭环**：每页主张 → 原页 → 逐字引文；文本 claim 的 `claim` 就是印刷原句；表格 claim 的
   `quote` 是题注印刷原文；`sources[]` 只在“有引文且有引用页”时记录——plan 缺 `sources` 报 `NO_SOURCE_CLAIM`，
   引文不在所引页报 `QUOTE_NOT_ON_CITED_PAGE`（附 `found_on_page`），表格格子不在所引页报
   `TABLE_VALUE_NOT_ON_CITED_PAGE`，每格都有 `rows_verified`。
2. **数字/措辞不越界**：数值连同单位逐字搬运；`VALUE_TOKEN_RE` 单位收紧为真实科学单位集合，`1 Introduction`
   等章节标题先于数值行判定；幻灯片出现 PDF 未陈述的 `significant(ly)`/`significance`/`cause(d)`/`prove(s)`
   报 `SIGNIFICANCE_NOT_IN_SOURCE`（否定词只在同一句/同一 bullet 内才算，之前 bullet 的 `not` 不再误放行）。
3. **表格**：`find_tables()` 网格优先（全空合并列自动剔除，不留幽灵列），否则 value-first 配对（`Run 1`、
   `样品 S1`、范围、`±`、多空格列）；题注下的表头行识别为列标题；`find_tables()` 后端异常记入
   `TABLE_GRID_BACKEND_FALLBACK`，不静默。
4. **图表编号保真**：中文题注保留印刷词 `表 1`/`图 1`（不再被改写成 `Table 1`）；图页占位与真实裁图都带
   experimental/schematic 标注；`figure_crop` 的题注框按文本行数计算高度，不出框。
5. **plan 版式**：图/表页若同时给了 bullets，bullets 放在图形上方的独立引导条（不再写进图的位置或丢字）；
   非法 `--plan`（非 JSON、无 `slides`、空 `slides`）直接 `failed` + `RUN_FAILED`、exit 1、不产出半成品。
6. **时间预算**：plan 的整数秒数若合计恰等于 `total_seconds` 逐字保留；否则按给定秒数作相对权重重标定，
   整数、合计严格等于预算、绝不负秒（旧实现会把差额全压到最后一页甚至算出负秒）。自动模式按内容权重分配，
   非空内容页保底 10 s，整页为空才给 0 s。
7. **预算裁剪透明**：超预算先裁空页、再裁方法/主张文本页、再裁自动模式的题注指针图页，保留数据表；
   表/图被裁报 `TABLE_DROPPED`/`FIGURE_DROPPED`，所有被裁内容写入 `dropped_items`（含类型、页码）。
8. **模板保真**：按占位符形状选版式（版式全部改名仍可用）；模板既有 master/layout/theme 部件逐字节相同；
   python-pptx 为备注母版新增的 `theme2.xml` 只记入 `template_added_parts`，不降级 `success`。
9. **契约字段全程在场**：`output_contract` 的字段名（list/dict/str/`{"type":"path"}`/数值字面量）回填到
   result.json 顶层；`status`/`case_id` 等核心键不被覆盖；`failed` 结果也带可读工单的契约键（产物路径为
   空串，不虚报文件）；`--case` 的 `case_id` 在成功路径同样生效；完成词支持 `success_status` 等键。
10. **确定性与诚实降级**：`editable_source_sha256` 是对排序后 `part: sha256(bytes)` 的内容哈希（排除 zip
    时间戳），复跑相同；无 `soffice` 时 `render.py` exit 1、`render_unavailable`、`status=partial`、
    `export_artifact=""`，不伪造 PDF；损坏/空/加密 PDF、坏工单、坏 plan、缺失模板、缺依赖、`inspect` 坏文件
    都以 JSON 说明 + 非零退出码返回，不抛 traceback。

### 输出

| 文件 | 内容 |
|-|-|
| `OUT/presentation.pptx`（或契约名） | 模板自有版式/占位符构建，原生 `a:tbl` 表格，真实裁图，逐页讲稿备注 |
| `OUT/presentation.pdf` + `OUT/png/slide-NN.png` | LibreOffice 导出（有 soffice 时），逐页 PNG，字体嵌入回读 |
| `OUT/result.json` | 契约字段 + `editable_source_sha256` + `content_map`（逐页 claims/sources/checks/seconds）+ `notices` + `dropped_items` + `template`/`source_pdf` sha256 |

### 条件与限制

文本层 PDF、题注独立成行；双栏/合并表格用 `--plan`；扫描页标 `PDF_PAGE_EMPTY`；源文未说明不添加显著性/因果；
页级字符串命中只证明引文存在于该页，不等于语义完整；渲染依赖 LibreOffice 与模板字体，嵌入状态如实报告不修复。
完整限制与未验证项见 `VALIDATION.md`。

## 好效果（本地合成验证，不代表平台分数）

以下全部来自本机真实运行（`PYTHONDONTWRITEBYTECODE=1 python science_skill/research_paper_to_academic_presentation/selftest.py`）：**111 项断言全部通过
（111 passed / 0 failed），exit 0，约 60 s**；样例全部由 `selftest.py` 在 `tempfile` 里合成（2 页英文论文
PDF、2 页中文论文 PDF、画线网格表 PDF、补充材料+空页变体、9 个版式全部改名的模板 PPTX），**skill 目录
零写入**（文件哈希前后一致、无 `__pycache__`）。细节表格见 `VALIDATION.md`。

- **英文自动模式**：exit 0，`status=success`，`exceptions=[]`；5 页角色 `opening/findings/result_table/
  figure/closing`；秒数 `[65,60,79,38,58]` 合计 300；来源页 `[1,1,2,2,2]` 全部 `quote_on_cited_page=true`；
  表头 `[Run, Removal]`、`Run 1..Run 8` 8 行逐字命中；模板部件全同、仅新增 `theme2.xml`；
  `editable_source_sha256=86b7ed9e9338fb9b…`；本地产物 42 KB pptx / 14 KB result.json。
- **中文 + 契约改名 + `done`**：exit 0，`status=done`，`exceptions=[]`；产物 `汇报幻灯片.pptx`，标签保留
  `表 1`、表头 `['样品','去除率']`、4 行逐格校验；备注全为 `讲解（N 秒）：…来源：第 N 页。`。
- **网格表**：`find_tables` 路径 `status=success`，表头 `[Loading, Conversion]`、3 行、幽灵列被剔除。
- **plan 模式**：正常 plan `success`，秒数逐字 `[40,50,80,60,70]`，1 张真实裁图 + 1 张原生表，图页引导条/
  图片/题注几何不重叠；反例全部被拦截并标 `partial`：错页引文、伪造表格数 `79.9 %`、`not tested` 后紧跟
  `significantly improves`、`caused/proves`、缺 `sources`、出页 bbox；秒数少给/多给都被重标定为合计 300。
- **降级与坏输入**：无 `soffice` 时 `render.py` exit 1、`render_unavailable`、`partial`、目录内无任何
  pdf/png；缺工单、坏工单、缺模板、空 PDF、垃圾 PDF、AES-256 加密 PDF、坏/空/无 `slides` 的 plan、
  缺 4 个依赖（影子模块模拟）、`inspect` 坏文件、`deck_to_json` 缺文件——全部非零退出 + 结构化 JSON，
  无 traceback，失败结果仍保留契约键。
- **复跑确定性**：两次运行 `editable_source_sha256` 与 PPTX 包内 59 个 part 的 sha256 逐一相同，
  `result.json` 仅 `elapsed_seconds` 与 `runtime.time` 不同（原始 .pptx 字节的 zip 时间戳每次不同，
  已在文档声明）。
- 与未加载 Skill 的通用做法相比，差异来自上述可核验机制（页级 quote/page、rows_verified、模板部件
  字节比对、契约回填、确定性哈希），而不是文案；**未做基础 Agent 对照实验，也没有平台固定案例的运行
  结果或分数**——这些由平台评测产生。

## 版本变更（R7，相对 R6/P1）

1. `SKILL.md` frontmatter：`name` 改为 `paper-to-academic-deck`；`description` 重写为 399 字符（PyYAML `safe_load` 通过）的
   “做什么 + 何时触发”英文短描述（保留 paper PDF / academic / editable / template / notes /
   output_contract / result.json / 学术 PPT 触发词）。正文按实测重写：三命令最短路径带 `$SKILL` 前缀、
   `/input` 与 `/app/output` 约定、plan 示例去掉不生效的 `table.page` 并说明首尾页/表格图规则、
   `audience` 标明仅信息性、删掉与脚本不符的描述、补 `--case`、`--plan` 校验、裁剪顺序、降级与限制、
   自测命令。
2. `paper_ppt.py`：
   - `_seconds_for` 重写（影响最大）：旧逻辑在 plan 秒数合计超预算时给最后一页 **-100 s**、少给时把差额
     全塞给最后一页（`[20,20,20,20,220]`）；现为按相对权重重标定，整数、合计恒等于 `total_seconds`、
     不负秒（实测 `[60,60,60,60,60]` / `[260,8,16,8,8]`）。
   - `apply_contract`/`main`：`failed` 结果现在也带可读工单的 `output_contract` 字段（产物路径为空串，
     不虚报；实测缺模板/加密 PDF/缺依赖 3 类均保留 `deck_file/export_pdf/page_count`）；数值字面量
     （如 `page_count: 0`）不再被标成“无法映射”；核心结果键不再可能被契约字面量覆盖；`ext=="json"`
     映射为 `result.json`。
   - `run`：`--case case.json` 的 `case_id` 在成功路径同样生效（旧代码只在失败路径使用）；新增顶层
     `editable_source_sha256` 内容哈希（声明式确定性证据）；`make_content_map` 的文本 claim 改用印刷原句
     （旧为 “How the study was run” 之类泛化标题）；plan 的 `sources` 缺 quote/page 时不再伪造
     `sources[]` 记录（旧代码在 plan 缺 `sources` 时仍伪造带空 page 的 `sources[]` 记录，导致文档声明的 `NO_SOURCE_CLAIM` 永不触发、只报 `QUOTE_NOT_ON_CITED_PAGE`）。
   - `_common_checks`：显著性否定域只看同一句/同一 bullet（旧逻辑 55 字符回看会跨换行，前一条
     “Long-term stability was not tested” 的 `not` 让下一条 “Doping significantly improves removal.”
     漏报）。
   - `plan_slides`：超预算时保留承载数字的数据表、先裁自动模式的题注指针图页（旧逻辑先丢表保留仅文字
     指针的图页，实测 `slide_count=3` 现在报 `FIGURE_DROPPED` 且 `native_tables=1`）；
     `dropped_items` 同时记录被裁的 method 文本页。
   - `inspect` 分支：坏/缺 PDF 返回单行 JSON `INSPECT_FAILED` + exit 1（旧为裸 traceback）。
   - `--plan` 结构校验：非对象/无 `slides` 列表给出明确错误。
3. `pdf_extract.py`：加密且需口令的 PDF 明确报 `PDF is encrypted and needs a password; no page was read`
   （旧为 PyMuPDF 的 `document closed or encrypted`）；`caption_match` 保留印刷题注词（中文 `表 1`/`图 1`
   不再被改写成 `Table 1`/`Figure 1`）；`find_tables()` 结果剔除全空列（消除合并单元格造成的幽灵列）；
   `SUPP_RE` 补中文 `表 S1`/`图 S1`。
4. `deck_build.py`：`_seconds_for` 重写（见上）；`add_figure_picture` 题注框高度按折行数计算（旧固定
   300000 EMU，2 行题注被 `verify_deck` 误报 `TEXT_OVERFLOW`）；新增 `lead_strip`，plan 的图/表页 bullets
   放在图形上方独立条带（旧代码 textbox 与图片占同一区域且表页 bullets 被静默丢弃）；
   `build_deck_from_plan` 空 `slides` 抛值错误（不产出 0 页 deck）；新增 `deck_content_sha256`。
5. `render.py`：多 deck/缺文件场景下缺 deck 也计入失败并返回 1（旧逻辑 `jobs` 为空才返回 1，混合场景可能
   误回 0）；其余渲染逻辑未改。
6. `deck_to_json.py`：缺 python-pptx 或文件不可读时输出单行 JSON 错误 + exit 1（旧为裸 traceback）。
7. 新增 `selftest.py`（111 项断言，tempfile 合成，skill 目录零写入）与 `VALIDATION.md`（命令、实测数字、
   未验证限制）；无 `__pycache__`/二进制进入提交目录（脚本自身 `sys.dont_write_bytecode = True` +
   子进程 `PYTHONDONTWRITEBYTECODE=1`，实测不带环境变量运行亦不产生字节码）。
