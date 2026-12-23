# 本地验证记录（G04 · scientific-label-repair）

本文件只记录**真实运行过**的验证：命令、退出码、实测数值与仍然没验证的部分。所有图稿均为 `selftest.py`
在 `tempfile.mkdtemp()` 里用 Pillow 现场合成的样例，仓库内没有任何二进制产物。

## 1. 环境

R8 复测（本文件“3. 自检场景”的当前数字）在 Linux 沙箱完成；R7 首次实测在 Windows 上完成，两者都列在下表。

| 项 | 实测值（R8，当前） | R7 对照 |
|---|---|---|
| 平台 / Python | Linux 沙箱，Python 3.12.4 | Windows（win32）+ Git Bash，Python 3.13.14 |
| 依赖 | Pillow 12.2.0；fontTools 4.62.1；tesseract **不可用**（`shutil.which('tesseract')` 为空） | Pillow 13.0.0；fontTools 可用；tesseract 不可用 |
| 拉丁字体 | `DejaVuSans.ttf`（`/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf`，`font_resolve` 搜到） | `DejaVuSans.ttf`（matplotlib 自带副本）、`arial.ttf`（系统） |
| CJK 字体 | `NotoSansCJK-Regular.ttc`（`/usr/share/fonts/opentype/noto`，fontTools 读出 10 个面，`2: 'Noto Sans CJK SC'`） | `msyh.ttc`（Windows 微软雅黑，2 个面：`{0: 'Microsoft YaHei', 1: 'Microsoft YaHei UI'}`） |
| `index=2` 自动字面 | **已实测**：含汉字且未给 `font_index` 时 `default_index` 返回 2，C 小节断言 `font_index == 2` 且 `glyph_coverage` 针对 index 2 的 cmap 检查 `missing=[]` | 本机缺 `NotoSansCJK-Regular.ttc`，当时未实测 |
| 网络 / 生图服务 | 全程未联网、未调用任何在线生图或图像编辑服务（见 §5） | 同左 |

## 2. 复跑方式

```sh
cd <skill 目录>
PYTHONDONTWRITEBYTECODE=1 python -B selftest.py            # 退出码 0 表示全部检查通过
PYTHONDONTWRITEBYTECODE=1 python -B selftest.py --keep     # 保留临时目录以便查看产物
```

最近一次实测（R8，Linux，最终包）：退出码 `0`，`RESULT ok=153 fail=0 skip=0`（153 项断言、0 失败、0 跳过），
耗时约 1 分钟（最终包复跑 61 / 72 / 90 秒；本轮多次复跑 52–90 秒，随机器负载波动，其中 `--keep`
保留临时目录那一跑 64 秒；每个场景都是独立子进程）。
R7（Windows）为 127 项、约 54 秒；R8 在 A/C 增加 `glyph_coverage` 断言、L 增加 `glyph_coverage` 篡改断言，
并新增 N/O/P 三节（共 +26 项）。
`skip=0` 是因为本机同时具备可用拉丁字体与含简体字面的 CJK 字体；缺少 CJK 字体或字形覆盖时，对应小节会打印 `skip`
而不是假装通过。

脚本内部单次编辑/校验命令形如：

```sh
python -B scripts/labels.py --input <in> --output <out> --terms <edits.json> [--rules <rules.json>] [--verify]
```

## 3. 自检场景与实测数字

每一行都来自 `selftest.py` 本次运行（临时目录已清理或 `--keep` 保留）。`outside_changed_pixels` 一列由
`selftest.py` 自己用 `ImageChops.difference` 独立重算，不依赖脚本自报。未标“Windows”的数字为 R8（Linux）实测。

| 小节 | 检查数 | 关键实测数字 |
|---|---|---|
| A 英文纯色底替换 + verify | 17 | 2 个标签，`font_size` 22 / 17 px；`changed_pixels` 1316 / 887（Windows 为 1316 / 899）；框外 RGB 差异 0；`status=success`；`--verify` 退出 0；仅写出 `figure.png`、`labels_check.json`、`result.json`；两行 `glyph_coverage` 的 `required` 等于 `to` 的非空白码位、`missing=[]`、`font=DejaVuSans.ttf`、`font_index=0`、`method="cmap"`；表头 `labels_checked=2`、`fonts=[{font: DejaVuSans.ttf, font_index: 0}]`、`missing_codepoints=[]`、`fonttools_available=true` |
| B 科学符号（`CO₂`、`µmol m⁻² s⁻¹`、`ΔT = −2.50 °C`） | 8 | `font_size` 20 / 18；单行沿用 `original_baseline`（`source_baseline` 有数值）；框外差异 0；`--verify` 0 |
| C 双语 + 删除 | 10 | `入口\nInlet port` 21 px（96×70 框；Linux 字体把 `Inlet port` 折成两行共 3 行，墨迹高 66 px，`horizontal=left`；Windows 为 2 行）；该行 `glyph_coverage.font_index=2`（Noto Sans CJK SC）、`missing=[]`；`出口 (outlet)` 14 px 自动断成 2 行且拼回原文；授权删除项 `operation=delete`、`font_size=null`、`ink_box=null`，删除框 127×28 px（Windows 126×28）全部为 `(255,255,255)` 单色；`font_index` 与 `default_index` 一致；框外差异 0 |
| D 竖排 `rotation=90` | 6 | `Height (cm)` 20 px，墨迹盒 `[6,49,25,166]`（相对 box）在 30×170 框内；`alignment.horizontal=flow_center`；框外差异 0；`--verify` 0 |
| E 掩膜 + 箭头 | 9 | `Inlet port` 22 px（未缩字号），墨迹盒 `[12,14,111,36]`；箭头列（box 内 x≥114）逐像素与原图相同；框外差异 0；掩膜裁字时 `operation=kept`、`status=partial`、`changed_pixels=0`、整图 byte-identical，`--strict` 下退出 2 且 `status=fail` |
| F `background:auto` 与底纹 | 7 | 均匀浅灰底 `auto` 取到 `(242,244,246)` 并写入替换区；纹理底 `auto`：`status=partial`、标签 kept、整图零差异、`reason` 含 `non-uniform (188/376 px)`，`--strict` → 退出 2；纹理底显式纯色：`status=success` 但 `limitations` 含 `non-uniform (188/376 px)` 警告 |
| G 底板模式与回执 | 8 | `--clean/--model` → `mode=model_background`、`status=success`、`--verify` 0；无 `--model-meta` 时 `provenance_verified=false` 且有回执提示；带 `{"tool":…,"request_id":"req-0001"}` 时 `provenance_verified=true` 且 `meta` 原样记录；`--model-meta "{not json"` → 退出 2 且提示 `--model-meta`；`--clean` 无 `--model` → 退出 2 |
| H 未决 / 放不下标签 → partial | 12 | 4 个词条：1 个替换（824 px 变化，Windows 825）+ 3 个 kept（`pending_labels=["notrans","noident","toosmall"]`），`status=partial`；kept 框内与原图逐像素相同；`limitations` 与 stdout 都列出 3 个 id；`--verify` 0；case 给 `partial_status:"incomplete"` 时 `status=incomplete` |
| I 硬失败边界 | 21 | 结构/配置错误全部退出 2 且 `result.json.status=fail`、无 `figure.png`：未知字体、双语缺 `en`、`--strict`+缺字、box 非四整数/越界、框重叠、重复 id、叠到 `protected`、空 `to`、未映射必填契约键、`../evil.png` 路径、缺 `case_id`、空操作表、缺 terms、截断 PNG、缺原图、in==out、out 在 in 内；`limitations` 中不含临时目录绝对路径；默认策略下缺字 → kept + partial |
| J `--probe` | 8 | 800×500 图：`probe.json` 记 `size=[800,500]`、`mode=RGB`、64 位 sha256、`grid.step_px=75`（25 的倍数）、`scale=1.0`；无 tesseract → 写入 `ocr_error` 而不伪造候选框；`grid.png` 为 800×500 可解码 PNG；`--probe 图片路径` 可用；缺图 / 无 case.json 且无 probe → 退出 2 |
| K 契约变体与额外输出 | 9 | 契约键 `image` / `labels_audit` → 写出 `edited.png` / `audit.json`，`result.json` 用契约原键名，`--verify` 0；`--extra-outputs` 的 inline 值直接进 `result.json`，文件映射写出 `log.json`（带 `value`、`case_id`、源图与成图 sha256），`--verify` 0；两张候选图无提示 → 退出 2 并要求 `--source`，`--source` 后成功且可 verify |
| L 确定性 / 篡改 | 9 | 同输入 3 次运行（两个不同输出目录 + 一次换 cwd）`figure.png`/`labels_check.json`/`result.json` **逐字节相同**；原地复跑哈希不变且 verify 0；翻转 `figure.png` 末段一个字节 → verify 退出 2，`result.json` 被改写为 `status=fail, stage=verify`；改 `outside_changed_pixels` → verify 退出 2；篡改表头 `glyph_coverage.missing_codepoints` → verify 退出 2（`glyph coverage mismatch`）且 `result.json` 为 `fail`；对空输出目录 verify → 退出 2 并提示先跑 edit |
| N 语言键别名与缺语言未决 | 12 | `中文`/`英文` 无 `lang` → `入口\nInlet port`；`lang:"双语"`+`zh_cn`/`en_us` → `出口\nOutlet`；`lang:"en"`+`英文` → `Inlet`；只给 `中文` 的 `one` → kept、`pending_labels=["one"]`、`status=partial`、`reason` 含 `only zh` 与 `not specified`、框内逐像素不变、框外差异 0；表头 `glyph_coverage.fonts` 含 `NotoSansCJK-Regular.ttc` index 2；`--verify` 0。另一 case：`{"edits":[…]}` 包裹 + `lang:"zh"`+`中文` + `lang:"English"`+`english` → `status=success`、`to` 分别为 `入口`/`Inlet`、verify 0 |
| O fontTools 缺失降级 | 5 | `PYTHONPATH` 注入 `raise ImportError` 的影子 `fontTools` 包：正常替换仍退出 0，行 `method="pillow_probe"`、`fonttools=false`、`missing=[]`、`note` 含 `fontTools unavailable`，表头 `methods=["pillow_probe"]`、`fonttools_available=false`、`missing_codepoints=[]`；用 DejaVuSans 排 `入口` → kept、`missing=["U+5165","U+53E3"]`、`status=partial`（不假装做过 cmap 检查） |
| P 导出后改图 → verify 失败 | 5 | 清跑 edit + verify 0；用 Pillow 把一个框内像素改成 `(255,0,255)` 并**存成合法 PNG**（不是字节翻转）→ `--verify` 退出 2、stderr 含 `render mismatch` 并指出标签 id、`result.json` 改写为 `status="fail", stage="verify"` 且不再出现 `success`、`labels_check.json` 仍在；重跑 edit 后恢复 `success` 且 verify 0 |
| M 缺 Pillow | 1 | 用影子包模拟 `ImportError`：退出 2，stderr 为 `Pillow >= 9.2 is required …`，无 Traceback |
| Y 目录零写入 | 1 | 全部场景跑完后 skill 目录每个文件的 sha256 与运行前完全一致，无新增/删除 |
| Z 目录体检 | 5 | 无 `__pycache__`/`.pyc`；每个文件均为 UTF-8 文本；文件数 7（≤50）；无 >500 KB 文件（最大 `selftest.py` 约 52 KB、`labels.py` 约 50 KB）；总计 162,959 字节（约 159 KB，≤2 MB） |

另外做过的手工边界（未全部写进 `selftest.py`，结果同向）：R7/R8 都手工用 4200×3000 大图跑过 `--probe`（`scale=0.381`、`grid_size=[1600,1143]`、`step_px=200`）、`--rules` 指向外部文件、
`terms.json` 用 `{"edits":[…]}` 包裹（R8 已进 N 小节）、`to` 里的 `\r\n` 归一化为 `\n`、`lang:"en"` 却含汉字 → 退出 2
（`label a: unexpected Chinese text in an en target`）、`to` 与 `zh` 不一致 → 退出 2、`style` 不是对象 → 退出 2、
直接用 `python scripts/labels.py`（不加 `-B`）运行后 skill 目录仍无 `__pycache__`（脚本在导入 `font_resolve`
之前设置了 `sys.dont_write_bytecode`）。

## 4. 与基线 R6/G04 的同输入对照（R7 实测，Windows）

同一组合成输入分别喂给 R6 的 `scripts/labels.py`（只读执行）和本次修订版：

| 样例 | R6 行为（实测） | 修订后（实测） |
|---|---|---|
| 旧字紧框（`Scale (mm)`→`Scale (µm)`，box 恰为旧墨迹 110×20） | 退出 0，但旧墨迹框识别失败（`source_ink_box=null`，`vertical=box_center`），字号被压到 **15 px**；`Time (min)` **13 px** | 退出 0，识别到 `source_ink_box=[0,0,110,20]`，`vertical=original_center`，字号 **20 px** / **14 px** |
| 框内含箭头竖线 + `mask`（`Inlet`→`Inlet port`，box 150×40，可写区 114×40） | 退出 2：`mask would cut the approved text`，无图片产出 | 退出 0，`Inlet port` 以 **22 px** 排在可写区（墨迹盒 `[12,14,111,36]`），箭头区域逐像素不变，`--verify` 0 |
| 箭头三角形完全落在框内、无 mask（`Valve`→`Valve A`） | 退出 0，`warnings=[]`，箭头被纯色盖掉且无提示 | 退出 0，`warnings` 写入“2 个墨迹簇，间隔 74 px，纯色覆盖会擦除，请加 mask 或底板”，并进入 `limitations` |
| 纹理底 + `background:"auto"` | 退出 2，`status=fail`，无图片 | 默认退出 0、`status=partial`、该标签 kept（零像素改动，`reason` 说明 non-uniform）；`--strict` 仍退出 2 + `status=fail` |
| 一个标签放不下（紧框 + 变长文本） | 退出 2，整张图无产出 | 默认退出 0，该标签 kept、其余标签照常替换、`status=partial`；`--strict` 退出 2 |

## 5. 没有验证 / 已知限制（如实声明）

- **未做任何在线生图**：本机没有可调用的图像生成/局部编辑服务，也没有联网。`--clean/--model/--model-meta`
  只用 Pillow 合成的“无字纯色底板 + 虚构 model 名 + 虚构回执”验证了契约、哈希、回执校验和 `--verify` 重放；
  **真实模型的底纹修补质量、回执字段形态、底板尺寸错位时的拒绝逻辑都没有实测**。
- **`tesseract` 候选框**：R7 与 R8 的环境都不可用（`shutil.which('tesseract')` 为空），`--probe` 只验证了写入
  `ocr_error` 的降级路径，没有验证过真实 OCR 候选框。`NotoSansCJK-Regular.ttc` 的 `index=2` 自动字面已在 R8 的
  Linux 实测通过（R7 的 Windows 缺该字体）。
- **fontTools 分支**：`fontTools` 缺失用影子包模拟 `ImportError` 验证（正常替换与缺字两种）；“fontTools 存在但
  读不了该字面”（`fonttools=true` + `method="pillow_probe"`）与 `method="unavailable"` 没有真实样例，未实测。
- **OCR 不存在**：脚本不做 OCR；`--verify` 只证明重放一致与框外零变化，不能证明文字语义、标签指向正确或没有遮挡图形。
- **Pillow 版本差异**：实测过 Pillow 13.0.0（R7，Windows）与 12.2.0（R8，Linux）；文档要求 ≥ 9.2，9.2–11.x 未实测
  （用到的 `ImageFont.truetype(index=…)`、`rotate(expand=True)` 等均为旧 API）。
- **字体度量差异**：字号/断行结果依赖实际字体与 FreeType 版本；换字体（例如 R8 的 Noto Sans CJK 与 R7 的微软雅黑）
  会得到不同的行数、`font_size` 与 `ink_box`（例如 `入口\nInlet port` 在 R7 为 2 行、R8 折成 3 行），自检断言按结构写
  （落在 `[min_size, size]` 内、拼回原文、不越框），不绑死像素值。
- **平台覆盖**：R7 在 Windows + Git Bash 跑过，R8 在 Linux 沙箱跑过全部 153 项；`/input`、`/app/output` 只是脚本的
  CLI 默认值，尚未在真实 Harbor 容器里端到端执行；中文路径 / GBK 终端没有单独断言。
- **底纹复杂且未提供底板/mask 的图**：脚本只能给警告并按纯色覆盖，无法判断被覆盖的是纹理还是旧字；这类情况仍需人工复核或改用 `--clean`。
- 合成样例规模都很小（640×360 为主，另有 800×500、4200×3000 各一张），未在真实科研图上做过端到端评测，**不代表平台分数**。

## 主对话最终复核（2026-12-23）

- 环境：Linux 沙箱，Python 3.12.4；numpy/scipy/matplotlib/pandas/sympy/python-pptx 1.0.2/PyMuPDF 1.24.14/lxml/reportlab/Pillow/fontTools 已装，LibreOffice 24.2 可用；无网络。
- 命令：`PYTHONDONTWRITEBYTECODE=1 python -B selftest.py`（在本题目录），退出码 0。
- 实测：**ok=153, fail=0, skip=0**，耗时约 37 s。
- 本文件前文如出现「缺依赖/跳过/待复跑」字样，均为子任务沙箱当时的中间状态，以本节完整依赖复核为准。
