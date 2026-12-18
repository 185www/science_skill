# VALIDATION — P3 学术 PPT 模板迁移（academic-template-transfer）

本文只记录**真实运行**得到的命令、数字与截图级结论；所有样例均为本地合成，**不代表平台分数**，也未在组织方 3 个固定案例上运行。未验证项集中列在末尾。

## 1. 实测环境

| 项 | 实测值 |
|-|-|
| 系统 / Python | win32，Python 3.13.14 |
| 必需依赖 | lxml 6.2.1.0（libxml2 2.11.9）；技能本体不需要 python-pptx（仅本地探索脚本用它造样例） |
| PDF 核验 | PyMuPDF 1.28.6（`pymupdf`） |
| PDF 导出 | **无** LibreOffice / `soffice` / `libreoffice`；Windows PowerPoint COM 可用（真实导出，`export_engine=powerpoint-com`） |
| Poppler | 无 `pdfinfo` / `pdftotext` / `pdftoppm`（回退路径未触发） |
| 复跑隔离 | 每次运行设 `PYTHONDONTWRITEBYTECODE=1` 并以 `python -B` 启动 |

## 2. 仓库内自测：`selftest.py`（纯标准库，可独立运行）

```sh
cd science_skill/academic_presentation_template_and_layout_adaptation && PYTHONDONTWRITEBYTECODE=1 python -B selftest.py
```

实测结果：**`passed=288 failed=0 skipped=0`，退出码 0，耗时约 78 秒**。自测用 `zipfile` + `ElementTree` 在 `tempfile.mkdtemp()` 中合成 4 页 4:3 起始稿与 16:9 目标模板（母版/4 版式/自定义主题字体与主色/备注母版/图片/表格/分组），黑盒调用 `scripts/verify.py` 子进程并解析产出的 `.pptx`/`result.json`；结束时删除临时目录，技能目录快照前后哈希完全一致（无 `__pycache__`/`.pyc`/新文件）。

| 场景 | 实测断言要点 |
|-|-|
| 正常路径（4:3 → 16:9，0 页模板） | 退出码 0、`status=success`、`export_engine=powerpoint-com`、4 张预览 PNG；`plan.json == result.plan`，`total_seconds=105`（15/30/35/25），每页 `checks` 10 项全真；`sources` 顶层字段 4 条 |
| 模板部件字节 | 模板 11 个 `slideMasters`/`slideLayouts`/`theme` 部件（含 `.rels`）在输出中逐字节相同，未新增母版/版式 |
| 原文 / 备注 | 4 页 `a:t` 序列 2/3/13/2 条与源稿逐字相同；4 条备注逐字相同（含 `σ = 1.25 mS/cm`、`η = 91.5%`、`±0.05 °C`、`82%`、`4.5 V`） |
| 继承与清理 | 占位符无 `p:style`、无 `spPr` 显式几何、无 `rPr@sz/b/i/u`、无直接填充/字体；图片字节与 `srcRect`（`l=10000 r=10000`）与源稿一致；两页 `cNvPr` id 唯一 |
| 画布与元数据 | `sldSz=(12192000, 6858000) type=screen16x9`；`app.xml Slides=4 Notes=4 PresentationFormat=Widescreen`；`presentation.xml` 子元素顺序 `sldMasterIdLst → notesMasterIdLst → sldIdLst → sldSz → notesSz` |
| 几何缩放 | 自由表格（`graphicFrame` 的 `p:xfrm`）x 由 457200 → 1981200（+dx 1524000）；分组 x 由 5303520 → 6827520；尺寸不变（等比 1.0 + 居中） |
| 确定性 | 同一输入复跑：`presentation.pptx` SHA-256 完全一致（`56ade7203b0bea7705ce45a19e137b29f67ca4f291e9831b4711c9d34c853b2a`），`plan.json` 字节一致，`result.json` 去掉 `hashes.pdf`/`export_log` 后完全一致 |
| 带示例页模板 | 模板示例页（`MUST NOT APPEAR`）及其备注不出现在输出任何部件；仍为 4 页 + 4 条源备注 |
| 无工单结构化选择 | 无 `workorder.json`/无 `--plan`：4 页选中 `Opening / Findings / Title Only / Picture with Caption`，`how=structural-similarity`，`score=1.001`，退出码 0、无异常；`total_seconds` 缺省时每页 `seconds=null`（不臆造） |
| 版式名仅大小写/空白不同 | `"  title   only "` 解析到 `Title Only`，该页 `checks.layout=true`，退出码 0 |
| 请求版式不存在 | 退出码 3、`status=partial`；第 2 页回退 `Findings`（`how=recipe-missing-fallback`），仅该页 `checks.layout=false`；异常 `Check page 2: layout (requested=NoSuchLayout fallback=Findings)`；可编辑 PPTX 保留 |
| 占位符降级 | 第 2 页强制 `Title Only`：退出码 3、`partial`；`objects` 记录 `demoted_shape` 与映射后几何，`changes`/`exceptions` 记 `placeholder_demoted: page 2`；降级后的正文文字仍逐字出现在第 2 页 |
| 中文键名/文件名 | `case.json` 用 `案例ID/任务/输入文件/评标{必填字段}`，文件名 `起始演示稿.pptx/目标模板.pptx/工单.json`，工单键 `起始演示稿/目标模板/总秒数/成功状态值=completed_ok/页[{页码,版式,秒数,来源}]`：退出码 0、`status=completed_ok`、`required_status_source=workorder.成功状态值`，别名 `案例ID/状态/可编辑文件/导出文件/来源` 全部镜像 |
| 未知契约字段 | 契约要求 `mystery_field`：退出码 3、`partial`，字段保留为 `null`，异常 `Additional contract field requires explicit mapping: mystery_field` |
| 无渲染器降级 | 置空 `PATH`（找不到 `powershell`/`soffice`）：退出码 3、`partial`，保留 `presentation.pptx`（与有渲染器时字节相同），`export_artifact=null`、`export_engine=null`，4 页 `checks.rendered_text=not_applicable`，仅 1 条 `renderer_unavailable:` 异常，不产生 PDF/PNG；`export_log` 记录 `soffice: not found in PATH` 与 `powerpoint: no powershell to drive PowerPoint COM` |
| 截断损坏 PPTX | 退出码 2、`failed`、`case_id` 保留、`editable_source/export_artifact=null`，无 traceback，无残余 `presentation.pptx` |
| 缺起始稿 | 退出码 2、`failed`，异常含 `starting_deck=missing, target_template=found` |
| `case.json` 非法 JSON | 退出码 2、`failed`、`case_id=unknown`、`editable_source=null` |
| 空案件且无任何 `.pptx` | 退出码 2、`failed`、`case_id=unknown`、无 traceback |
| 模拟缺 `lxml`（shadow 包抛 `ImportError`） | 退出码 2、`failed`、`editable_source=null`，`exceptions` 含 `Missing required dependency: lxml; install with pip install "lxml>=5,<7"`，`dependency_check.lxml=missing`，无 traceback |
| 素材 PDF 页码互证（仅本机有 PyMuPDF 时） | 声明 `paper.pdf#p.1/3/4/5` 四页均 `verified=true`（覆盖率 1.0） |

## 3. 真实渲染（Windows PowerPoint COM）实测

除自测外，另用 `python-pptx 1.0.2` 在临时目录造更接近真实演示稿的样例（中文/希腊字母、表格、裁切图片、备注、显式字号/粗体/红字/覆盖几何），跑 `verify.py`：

- **4:3 4 页源稿 → 16:9 模板（含 1 张示例页 + 合成 6 页 `paper.pdf`）**：退出码 0、`status=success`、`export_engine=powerpoint-com`；真实导出 PDF 107–112 KB 并由 PyMuPDF 生成 4 张 960×540 预览；`compliance_checks` 9 项全真；26 个模板母版/版式/主题部件（含 `.rels`）逐字节相同；输出 zip 57 个成员；示例页 `MUST NOT APPEAR` 无泄漏；`hashes.output=93772f0ca276188dd803cb47a946973ae9f66ec79df9491bf274d1a1b1ebb03a`；复跑 `presentation.pptx` SHA 相同，PDF 哈希不同（`2eb18259…`，PowerPoint 写入时间戳，已记入 `limitations`）；声明的 `paper.pdf#p.1` 因该页未覆盖数字 `2026` 保守判 `verified=false coverage=0.667` 并写入该页 `limitations`，`#p.3/#p.4/#p.5` 为 `true`（覆盖率 1.0 / 0.941 / 1.0）。
- **16:9 源稿 → 4:3 模板**（下采样）：退出码 0、`status=success`；`scale.uniform=0.75, sx=0.75, sy=1.0, offset=[0, 857250]`；自由表格 `box_to=[6000000, 1885950, 2194560, 822960]`，分组 `box_to=[5850000, 3188970, 2743200, 1234440]`，标题占位符继承目标版式几何。修复前该场景下自由表格 `p:xfrm` 不参与缩放（仍留在原始 EMU 坐标），会导致越出 4:3 画布。
- 预览目视核对（4:3 → 16:9 与 16:9 → 4:3）：标题/正文由目标主题字体渲染（源稿的 18pt 粗体红字、绿色正文覆盖已清除），表格、裁切图片、分组文本框整体居中；`Picture with Caption` 页的图片占位符按目标版式几何放大。

## 4. 修复回归证据

| 修复 | 修复前实测 | 修复后实测 |
|-|-|-|
| `sldIdLst`/`notesMasterIdLst` 未按 schema 顺序插入（0 页模板时追加到 `defaultTextStyle` 之后） | 0 页 16:9 模板适配后 PowerPoint COM 报 `EXPORT_ERR Presentation.SaveAs : PowerPoint 无法保存该文件`，导出失败 | 顺序 `sldMasterIdLst → notesMasterIdLst → sldIdLst → sldSz → notesSz`，PowerPoint 导出成功，`result.json=success` |
| 自由表格 `graphicFrame` 的 `p:xfrm` 不随缩放/居中移动 | 4:3 → 16:9 预览中表格仍停在 x=0.5in，图片已居中（x≈7.27in）；16:9 → 4:3 时表格越界 | 表格 x 与分组同步偏移；自测与上面两场景断言通过 |
| 结构相似度版式选择按「源占位符命中目标键的个数」计分（非一对一） | 3 占位符的图片页给 2 槽 `Findings` 打出 1.5 分，高于精确 3 槽 `Picture with Caption` 的 1.0 分，导致正文占位符被降级并 `partial` | 一对一贪心 + 同类型平局项：4 页自动选中 `Opening/Findings/Title Only/Picture with Caption`（各 1.001），退出码 0 |
| 版式名大小写/空白归一后实际生效，但校验用大小写敏感比较 | 请求 `"  title   only "` 会被判 `checks.layout=false` → 误降 `partial` | 校验同样归一化，该页 `layout=true`、`success` |
| 契约要求 `sources` 时顶层 `sources` 恒为 `null` | `result.json.sources=null`（`content_map` 内来源齐全却未汇总） | 顶层 `sources=[{page,layout,sources}×4]`，`来源` 别名同步 |
| 未知必填契约字段静默为 `null` 且仍 `success` | 无异常、`status=success`、字段 `null` | `exceptions` 记 `Additional contract field requires explicit mapping: <name>` 并 `partial`（退出码 3） |
| 渲染失败异常写作 `(no renderer)`（即使转换器在场但失败） | 文档/异常措辞与 `export_log` 不一致 | 改为 `no PDF export engine succeeded; see export_log`，失败细节由 `export_log` 保留 |
| `verify.py` 模块导入失败时 `A_NS = P.A_NS` 会抛 `AttributeError` traceback | 仅理论路径（本机未触发） | 导入失败时回退内联命名空间常量，保留结构化 `result.json` 路径 |

## 5. 目录体检（收尾实测）

- 文件：`SKILL.md`、`SUBMISSION.md`、`VALIDATION.md`、`GITHUB_URL.txt`、`selftest.py`、`scripts/{verify,adapt,export,pptxlib,tplmodel}.py`，共 10 个，全部 UTF-8 文本，无二进制、无 `__pycache__`/`.pyc`、无符号链接；单文件 ≤ 62 KB（`verify.py` 最大），总计约 0.26 MB（限值 50 个 / 500 KB / 2 MB）。

## 6. 未验证的限制（诚实边界）

1. **LibreOffice 路径未实测**：本机没有 `soffice`，`export_soffice` 的三级重试（独立 profile → HOME 回退 → ASCII 副本）与 OPC 包体检/`[Content_Types].xml` 自动重建均未在真实 LibreOffice 上触发；Linux/macOS 行为未验证。
2. **Poppler 回退未实测**：本机无 `pdfinfo`/`pdftotext`/`pdftoppm`，`inspect_pdf` 的 Poppler 分支未执行。
3. **PowerPoint COM 以外的渲染差异**：本机用 PowerPoint COM 导出 PDF，与 LibreOffice 的字体替换、换行和嵌入字体会不同；跨机器字体缺失时的回退未验证。
4. **平台 3 个固定案例未运行**，无基础 Agent 同输入对照产物，无法给出相对增益数据；`SUBMISSION.md` 的“好效果”仅为本地合成样例实测。
5. **模板形态覆盖有限**：未测试多母版模板、模板版式内嵌图片/图表、SmartArt/图表/OLE、非等比分组变换（仅等比 `chOff/chExt` 等分）、母版有多个同名版式、带宏/加密/损坏的容器。
6. **PowerPoint 兼容性仅抽样**：用 PowerPoint COM 打开并导出验证了 0 页模板、带示例页模板和上述合成稿；未在 PowerPoint 桌面端人工逐页检查版式警告或修复提示，也未在 WPS/Keynote 中打开。
7. **规模/耗时**：仅测 4 页合成稿（单次运行约 3–13 秒，取决于 COM 启动）；未做 50+ 页大册或重复批量的性能测量。
8. **`source_verified`**：词元覆盖率启发式对短文本或改写标题会保守判未确认（如 `coverage=0.667`），不保证与人工页码一致；这是有意保守，避免臆造页码。
