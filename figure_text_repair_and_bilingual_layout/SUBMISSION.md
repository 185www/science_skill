# 科研图稿文字修正与中英双语排版（scientific-label-repair）

## 好任务

科研图上的数字、单位、负号和限定语必须原样保留；双语或更长的标签又容易挤占空间、遮住箭头。本题面向“给定准确文本后只改目标标签”的图稿：输入是原图、目标标签的位置、批准文字或已确认的中英对照表以及字体要求，期望产出是按工单指定语言修正后的整图、逐标签核对清单（`labels_check.json`）和契约约定的 `result.json`。明确的边界：不自行决定科学术语翻译，不删减科学限定语，不因工单用中文提问就把要求英文的图稿改成中文，也不增补未要求的语言版本；复杂二维公式、无法辨认或缺少授权译文的位置标为未决而不是猜测。之所以值得做，是因为这类改动高频且风险集中：一处单位或语言版本错误会直接改变科学含义，而文字变长后最容易遮住的正是箭头等关键图形。

## 好作品

- **入口 `SKILL.md`**：最短成功路径在最前（读工单 → 写 `/app/work/edits.json` → 编辑 → `--verify` → 看摘要与图）；随后是输入/输出契约（原图自动发现、契约键别名、`--extra-outputs` 文件与 inline 两种形态、状态取值）、操作表字段、字体规则、修补方式决策（生图底板 / 掩膜 / 离线纯色）、定位与排版（`--probe` 坐标网格、旧墨迹基线/中心/左右对齐、`rotation`、`mask`、`font_index` 与 TTC 字面、`background:"auto"`）、状态与退出码表、交付检查、依赖与限制。正文每条规则都与脚本实际行为一一对应。
- **`scripts/labels.py`**：离线合成与回放校验的唯一入口，只依赖 Pillow。读操作表和字体规则，按框裁剪；用原图与底板（或纯色底）之差定位旧字墨迹框，再由实际字形的 `getbbox/getlength` 决定字号（`size`→`min_size` 逐级试）、断行（保留精确空格跨度，不拆数字与单位，行首避开 `，。；：）】`）与位置（单行沿用旧基线、多行用旧字中心、左右对齐按旧墨迹边、放不下回框中心）；非矩形区域先取掩膜可写区包围框为排版区，再合成回原框。每个标签记录 `to`、`codepoints`、`lines`、`font_size`、`font_file/font_index`、`operation`（`replace`/`delete`/`kept`）、`ink_box`、`alignment`、`warnings`、`changed_pixels`。写盘前重新解码 PNG，逐框比对渲染结果，并断言**所有批准框之外 RGBA 差异为零**（`outside_changed_pixels: 0`）。`--verify` 从输入重放并比对图片哈希、核对表、契约键与来源；`--probe` 产出坐标网格与 OCR 候选（无 OCR 时如实记 `ocr_error`）。
- **状态机**：结构/配置错误（box 非法或重叠、重复 id、缺 `case_id`、未知字体、缺译文、缺掩膜文件、未映射的必填契约键、图片不可读、缺 Pillow）→ 退出 2、只写 `status:"fail"` 的 `result.json`，不产出伪造图件；单个标签放不下、缺字、掩膜裁字、`auto` 拒绝、文字不可见/溢出 → 默认保留原像素、记 `operation:"kept"` 与 `reason`、整图 `status:"partial"`，其余标签照常完成（`--strict` 或 `on_label_error:"fail"` 改为硬失败）；显式 `pending:true` 的未决标签同样保留原像素并列入 `pending_labels`。`--verify` 失败时把 `result.json` 改写为 `status:"fail", stage:"verify"`，不再保留 `success`。
- **`scripts/font_resolve.py`**：字体名解析（显式绝对路径必须存在、`--input` 相对路径、`$G04_FONT_DIR`、系统字体目录、matplotlib/reportlab 自带字体），TTC 简体字面判定与缺字覆盖检查。
- **`selftest.py` 与 `VALIDATION.md`**：只用 `tempfile` 合成图、掩膜、底板、操作表，覆盖正常路径、未决/partial、全部硬失败、探针、契约变体、确定性、篡改检测、缺 Pillow 降级与 skill 目录零写入；`VALIDATION.md` 记录环境、命令、实测数字与未验证限制。
- **复用方式**：新案例只需提供 `case.json`（+ 原图 + 工单），由 agent 把工单里的批准文本/位置/字体要求抄成 `edits.json`（和可选的 `rules.json`），其余交给脚本；生图工具产出的无字底板通过 `--clean/--model/--model-meta` 接入并记录回执。

## 好效果

**本地合成验证，不代表平台分数。** 以下数字全部来自本机真实运行（Windows + Python 3.13.14 + Pillow 13.0.0，字体 `DejaVuSans.ttf` 与 `msyh.ttc`，全程未联网、未调用任何在线生图服务），复跑命令：`PYTHONDONTWRITEBYTECODE=1 python -B selftest.py`，结果 `ok=127 fail=0 skip=0`，退出码 0，耗时约 54 秒；明细见 `VALIDATION.md`。

- **英文与科学符号**：`Scale (mm)→Scale (µm)`、`CO₂ flux (µmol m⁻² s⁻¹)`、`ΔT = −2.5 °C→−2.50 °C` 等替换全部成功，`font_size` 落在 `[min_size, size]`（实测 22/17/20/18 px），单行沿用旧基线，框外 RGB 差异 0，`--verify` 退出 0。
- **中英双语与删除**：`入口 / Inlet port` 两行排列（21 px）、`出口 (outlet)` 自动断成两行且拼回原文、授权删除项 `operation=delete` 且删除框 126×28 px 全部为背景色，框外差异 0。
- **非矩形区域**：框内有箭头竖线、`mask` 只允许改写左侧 114×40 的区域，`Inlet port` 以 22 px 排在可写区内，箭头列逐像素与原图相同；掩膜会裁字时保留原像素并记 `partial`。
- **竖排**：`rotation=90` 的 `Height (m)→Height (cm)` 在 30×170 框内排好，墨迹盒相对坐标 `[6,49,25,166]` 不越框，框外差异 0。
- **未决与降级**：4 个词条中 1 个替换 + 3 个 kept（未决、无法定位、放不下）→ `status=partial`、`pending_labels` 列出 3 个 id、kept 框内像素与原图逐像素相同、`--verify` 仍通过；`background:"auto"` 在均匀浅灰底取到 `(242,244,246)`，在纹理底保留原像素并在 `reason` 写明 non-uniform。
- **异常边界**：未知字体、双语缺 `en`、缺 `case_id`、box 越界/重叠/重复 id、未映射的必填契约键、`../evil.png`、截断 PNG、缺原图、in==out 等 21 项检查全部退出 2、`result.json.status="fail"` 且不产出 `figure.png`；失败原因已去掉本机绝对路径；缺 Pillow 时退出 2 并提示安装，不抛裸 traceback。
- **确定性**：同输入 3 次运行（两个不同输出目录 + 一次换 cwd）`figure.png`、`labels_check.json`、`result.json` 逐字节相同；原地复跑哈希不变；翻转 `figure.png` 一个字节后 `--verify` 退出 2 并把 `result.json` 改为 `fail`，不再声称成功。
- **与基线 R6/G04 同输入对照（本地自建样例，非平台成绩）**：R6 在“旧字紧框、等长替换”上把 22 px 的 `Scale (µm)` 压到 15 px 且识别不到旧墨迹框，修订后为 20 px 并沿用旧字中心；R6 在“框内含箭头 + mask”上退出 2（`mask would cut the approved text`）不出图，修订后以 22 px 正常产出且箭头逐像素不变；R6 对“完全落在框内的箭头”无任何警告就覆盖，修订后给出 2 个墨迹簇/间隔 74 px 的警告；R6 对一个标签放不下就整张图失败，修订后其余标签照常完成并标 `partial`。

仍会失败或受限的情况：真实生图模型的底纹修补质量本机无法验证（`--clean/--model/--model-meta` 只用合成底板验证了契约与回放）；`NotoSansCJK-Regular.ttc` 的 `index=2` 自动字面与 `tesseract` 候选框因本机缺件未实测；`--verify` 只证明重放一致与框外零变化，不能代替 OCR、专业内容审阅或底纹/遮挡的人工复核；字体需覆盖目标字符，字号与断行会随实际字体度量变化。

## 版本变更（R7 修订）

脚本 `scripts/labels.py`（与 R6 相比）：

1. **掩膜按可写区排版**：原实现先在整个 box 上居中排版再要求图层完全落在掩膜内，紧邻箭头的框几乎必然报 `mask would cut the approved text`（实测 R6 退出 2）。现在先取掩膜可写区包围框作排版区、在该区域内定位旧字与排版，再回填到原框；墨迹检测只在可写区内做，掩膜外与框外均保持零变化。
2. **紧框不再被无谓压小，也不再丢失对齐信息**：原实现把“旧墨迹贴框边”的紧框判为不可靠（`old_ink_box` 返回空），并强行按整张 `padding` 收缩可用面积，实测 22 px 紧框替换被压到 15 px/13 px。现在贴边紧框仍作为旧墨迹框，但要求墨迹占框面积 ≥6% 且 ≤50%（排除细线与纹理噪声）；`padding` 在旧字已贴边时自动放宽到旧留白；左右对齐越界时做最小平移而不是退回居中。
3. **单标签问题不再拖垮整张图**：缺字、放不下、掩膜裁字、`auto` 拒绝、文字不可见/溢出改为“保留原像素 + `operation:"kept"` + `reason`”，`status` 取工单的 partial 值（默认 `partial`），`pending_labels` 与 `limitations` 列出；`--strict` 或规则 `on_label_error:"fail"` 恢复硬失败并指明标签。新增显式未决词条（`pending:true` / `status:"pending"`，可不给 box），对应 SKILL.md 一直声称的“未决不猜”。
4. **`--verify` 不再留下过期的 `success`**：校验失败（含导出后篡改、核对表被改）时退出 2 并把 `result.json` 改写为 `status:"fail", stage:"verify"`；同时新增对核对表 `outside_changed_pixels/status/pending_labels` 字段、以及额外输出文件存在性的校验；空输出目录 verify 给出“先跑 edit”的提示。
5. **原图与文件参数自动发现**：新增 `--source`；`original.png` 不存在时依次从 `case.json` 中出现的图片名、输入目录唯一图片推断，二义时报错并列出候选；`--terms/--rules/--clean/--source` 相对路径找不到时回退到 `--input` 下解析。
6. **契约键名与形态容错**：`output_contract` 中图片/核对表键接受常见别名（`image`、`output_figure`、`figure_path`… / `labels_audit`、`audit`…），`result.json` 按契约自己的键名回填；`--extra-outputs` 新增 `{"inline":true,"value":…}`，让纯元数据键直接写进 `result.json`（与 SKILL.md 原先“不要另建文件”的说法一致）；`terms` 兼容 `{"edits":[…]}` 包裹；`to` 中的 `\r\n`、`\t` 归一化。
7. **错误信息与降级**：缺译文/缺语言/缺字段都带标签 id 与具体缺项（原来只抛 `'en'`、`'font'`、`'size'`）；`--model-meta` 非法时提示是哪个参数；缺 Pillow 时退出 2 并提示安装而不是裸 ImportError traceback；`case.json` 缺 `case_id` 在任何文件写出之前拒绝；失败信息去掉本机绝对路径并截断到 400 字符；`font_resolve` 对不存在的绝对路径字体直接报错，不再悄悄换用同名系统字体。
8. **`rotation` 对齐修正**：原实现把旧墨迹中心（box 纵坐标）与旋转后画布的高度直接比较，轴用错导致恒退回居中；现在按 PIL 旋转映射把旧墨迹中心换算到文字流向/垂直流向，并在 `alignment` 中如实记录 `flow_center`。
9. **框内异物提示**：纯色覆盖且无 `--clean`/`mask` 时，若框内墨迹列形成间隔大于框高的多个簇（箭头、边框等的常见形态），写入 `warnings`/`limitations` 提醒加掩膜或底板。
10. **可观测性**：编辑结束在 stdout 打印一行 `status=… replaced=… deleted=… pending=…`，有未决时再打一行 id 列表；`labels_check.json` 增加 `status`、`pending_labels` 与 `checks.inside_boxes_replayed`。

文档与新增文件：`SKILL.md` 按上述行为重写（`description` 改为约 397 字符的“做什么 + 何时触发”，保留 figure text repair / bilingual / mask / output_contract / result.json 等触发词，`name` 保持通用名 `scientific-label-repair`）；新增 `selftest.py`（纯标准库 + Pillow，全部在临时目录合成，不向仓库写二进制）与 `VALIDATION.md`；本文件“好效果”改为本地实测数字并加入与 R6 的同输入对照。
