# 科研数据清洗与处理 —— 提交说明

作品目录：本文件所在目录（`science_skill/research_data_cleaning_and_processing/`）。入口 `SKILL.md`，主脚本 `scripts/clean.py`（Python 3.9+ 标准库，无第三方依赖，脚本头部设置 `sys.dont_write_bytecode = True`，运行绝不污染 skill 目录）；自带 `selftest.py`（纯标准库，临时目录合成样例）与 `VALIDATION.md`（实测记录）。当前版本 `3.3.0`。

## 好任务

题目要求依据数据字典和明确工单清洗"脏表"：正确识别缺失、左删失、非法数值与越界值，按单位换算到目标单位并检查闭区间，按真实键处理重复与冲突，保留逐行原始证据、动作计数、规则和可重跑代码。这类任务的高频失分不是算法难，而是数据口径错：把小数逗号当非法、误删不同试件的相同值、冲突组处理与工单相反、清洗表与审计/计数对不上、字段名或状态码与输出契约不一致、绝对路径或未转写的清洗值混入交付物、多表/多文件来源无法对齐主键、存储/编码故障把 `µg/L`、`°C` 或中文单位悄悄解成乱码。做成 skill 的价值在于把这些口径固定成字典驱动、逐行可核对的一条命令。

## 好作品

**调用方式**

```
python -B /skills/weekly-skill/scripts/clean.py --input /input --out /app/output
```

输入目录含 `case.json`、工单 `task.md`、数据表和字典（独立 JSON，或内嵌在 `case.json` 的 `dictionary` / 顶层 `codes`+`metrics`），全部自动发现；`--input` 也可直接给表格文件或 SQLite `.sqlite`/`.db` 文件（`--table` 可选，单表自动发现，只读打开；`--table t1,t2` 合并多表）。**`--input` 可重复传入或逗号分隔多个文件（`--input a.csv --input b.csv`），全部行进入同一条 Decimal 清洗管线，跨文件按 `(站号归一键, indicator)` 统一去重与冲突检测**。列名可用 `--station-col` 等覆盖；四列无常见列名时按位置回退映射；**列数 > 4 且别名未全命中时，按前 200 行数据形态（metric/value/unit/id/非空占比）回退绑定四角色，逐列分数完整记录在 `rules.json` 的 `column_shape_scores`；`value` 列仅在其 `value_frac` ≥ 0.65 且领先次高列 ≥ 0.15 时绑定，出现两个高数值列的真歧义时诚实失败（exit 2 + 合法 `result.json` + 逐列分数与 `--value-col` 建议），绝不静默猜绑**；`--keep-extra-cols` 原样透传附加元数据列；`--success-status` 覆盖成功状态值；`--exact-station-case` 关闭站号键归一。

**流程**

1. 输入解析：自动尝试 UTF-16（BOM）→ UTF-8/BOM → **GB18030 与 Windows-1252/Latin-1 双候选：按字典标签/单位在两种解码文本中的命中数择优，平票再用"非 ASCII 字节是否紧邻 ASCII 字母"的字节上下文启发式**（因此 GBK 中文表仍走 GB18030，而 Latin-1 的 `µg/L`/`°C` 不会被 GB18030 吞成 CJK 乱码）；自动识别逗号/分号/制表符/竖线分隔；`station` 去首尾空白（含全角空格、零宽字符）并保留前导零；数值支持小数逗号与科学计数法，使用 `Decimal` 精确换算，**换算与格式化在局部高精度上下文中进行，超过 28 位的长读数不再被默认上下文舍入**。SQLite 输入以 `mode=ro` + `PRAGMA query_only=ON` 只读读取，读取前后文件 sha256 必须一致并记录在 `rules.json`（单表/多表均记录 `sqlite_tables` 与 `sqlite_read_only_verified`）。
2. 字典读取：`codes`（兼容 `value_codes`/`missing_codes`/`code_map`）支持 `码→标签/语义`、`类别→记号列表`（`{"censored": ["<DL", ...]}`）与对象列表；`metrics`（兼容 `metrics_rules`/`indicators`/`fields`/`variables`/`parameters`）支持映射或对象列表；外层 `dictionary`/`data_dictionary` 包装自动解包；无独立字典文件时可读取 `case.json` 内嵌字典（记录为 `case.json#dictionary`）。记号映射到缺失/左删失/非法/有效零，**字典显式声明优先于默认码表**；**`scale` 条目可为纯倍数或 `{"factor": f, "offset": o}`（或指标级 `offset`），按 `raw * factor + offset` 精确换算，支持 K→°C 类带偏移换算，完整公式写入 `rules.json`；省略 `scale` 时对 canonical 单位做恒等换算**；`inclusive` 支持 `[lo, hi]`、`{"min":..,"max":..}` 或 `min`/`max`（可单边）。标签先做 NFKC、大小写折叠与标点归一化再按词表分类；无法归类的标签写入 `unmapped_codes` 并计入 `limitations`，状态降级 `partial`。默认码口径：`not detected`/`undetected`/`nd`/`n.d.`/`未检出` 为**左删失 censored**（低于检出限，不插补）；`not measured`/`not tested`/`NA`/`缺失`/`未录入` 等为 **missing**（未测/录入缺失），两类均不进入 clean.csv 但分别计数并写明原因。
3. 动作判定顺序：缺失标识 → 字典/默认码 → 数值解析失败/未知指标/未知单位（invalid）→ 换算到规范单位 → 超出闭区间（range）→ 有效值按 `(站号归一键, indicator)` 分组。
4. 重复与冲突：**站号分组键默认 = 去首尾空白（含全角/零宽）+ NFKC + 大小写折叠，`'AB-1'`/`'ab-1'`/`'ａｂ－１'`/`' 0049 '` 与 `'0049'` 归入同一主键（`--exact-station-case` 可切换为精确拼写分组）**；同一键的有效值换算后数值相等则保留首次 `keep`、其余 `duplicate`；多个不同有效规范值则整键有效行标 `conflict`；非有效行保持自身动作，不插补。**多文件/多表合并时全部行共用一个全局主键空间，跨文件等值重复与冲突的判定与单表完全一致**，每行在 `audit.json` 记录 `source_file`（SQLite 行加记 `source_table`）。
5. 交付物：`clean.csv`（仅 keep 行，数值至少 10 位有效数字，可选附加列）、`audit.json`（全局 1-based `row` + 原文不改的 `raw` + `action`/`reason` + 来源字段，及冲突组/重复组/近重复键对照）、`quality.json`（七个动作计数补零）、`rules.json`（规则、换算公式、键归一、列映射与绑定方式、**逐列形态分数 `column_shape_scores`**、每个来源文件的 sha256、`input_format`）、`report.md`（汇总表、keep 表、非 keep 行明细与近重复站号对照）、`result.json`（`case_id`、状态、`warnings`、`limitations`、契约路径字段）以及按契约路径复制的可运行脚本副本。

**输出契约与状态**：`output_contract` 值接受纯字符串、`{"type": "path", "value": ...}`、`{"path": ...}`，以及 `type` 为 `file`/`artifact`/`output`/`csv`/`json`/`md`/`code` 等别名对象；键名支持语义别名（清洗表 `clean_data/cleaned/cleaned_table/clean_csv/data/output_table`，行审计 `audit/row_audit/row_evidence/provenance/changes`，质量 `qc/quality/quality_report/summary/counts`，代码 `code/script/clean_script/pipeline`，规则 `rules/rules_json/config`，报告 `report/report_md/markdown_report`，`result`/`result_json` 指向 `result.json`）。`result.json` 优先按契约原键名回填实际写入的路径，并补齐六个角色默认键。**未文档化的契约键若值像路径且键名/扩展名可推断角色（如 `cleaned_table_csv`、`data_quality_report`、`repro_code`），把对应角色的文件复制到该路径并回填；非路径契约值（数字、数组、对象、说明文本）原样保留在 `result.json` 而不是置 null；同一角色被多个键指向不同路径时写副本；位于 `--out` 之内的绝对路径归一化为相对路径；无法识别/无法物化/URL/越出 `--out` 的路径键置 `null`、写入 `warnings` 与 `limitations`、状态诚实降级 `partial`，绝不静默忽略。**契约值含 URL（如 `{"type": "url", "value": "https://example.com"}` 或纯 `https://...`）时一律按数据处理：字段置 `null`、写入 `warnings`/`limitations`、诚实 `partial` 且 exit 0，不会当路径写盘；绝对路径自检先剥离全部 `scheme://...` 片段，绝不把 `https://` 误报为盘符泄漏。成功状态值可由 `case.json` 的 `success_status`/`completion_status`、`output_contract.status`（字符串或 `{"allowed": [...]}`）、`task.md` 的 `success_status:` 声明或 `--success-status` 指定，默认 `ok`；`result.json`、`quality.json`、`report.md` 三处状态完全同源。

**硬失败也交付结构化结果**：缺字典、字典 JSON 语法损坏（保留原始 `invalid JSON` 诊断）、二进制损坏（NUL/控制字节超标）、空文件、空目录、无法映射列、启发式列绑定歧义、契约路径碰撞等硬失败，脚本先在 `--out` 目录写出合法 `result.json`（`case_id` 尽早取自 `case.json`，`status: "failed"`、具体 `error`（含逐列形态分数与 `--value-col` 建议）、`limitations`、已计算的输入指纹，**契约路径键仅对本次运行真正写出的文件非空，否则一律 `null`，绝不复用同一 `--out` 上次遗留的旧文件**），再向 stderr 打印 `ERROR: ...` 并以退出码 2 结束。未预期的 `OSError`/`ValueError`/`sqlite3.Error`/`UnicodeError` 也走同一结构化失败路径（不再裸 traceback 退出码 1）。**若本次已完成（含 partial）的运行写出 `result.json` 后自检失败，绝不重写/覆盖已写好的诚实结果：错误追加到 `verify_error` 字段、stderr 报错、exit 2。**

**状态与一致性自检**：正常运行输出成功状态值；全部数据行 invalid、存在无法归类的字典码或无法物化的路径契约键（含 URL 值）时记 `partial` 并写明疑似原因（退出码 0，完整审计留痕）。脚本写出后自检：所有计划文件（含契约副本）存在、`clean.csv` 每行与 `audit.json` 对应 keep 行逐一相同、计数求和、**对整份 JSON 文本剥离 URL 后再做绝对路径泄漏检查**、`result.json` 每个契约字段与解析记录逐键一致且指向真实存在的相对路径文件、三处状态同源，任一失败以退出码 2 报错且不覆盖诚实状态。

**适用条件与边界**：字典驱动的确定性清洗（不插补、不做总体推断或建模）；单文件/多文件、单表/多表合并均支持，但合并来源的表头必须一致（或列集合相同仅顺序不同，自动按首输入重排）；字典未定义的指标/单位记 `invalid` 并写明原因；表头为空数据仍产出计数为 0 的合法结果；缺文件、坏字典、二进制损坏文件、空目录、无法映射列或列绑定歧义以退出码 2 明确报错并留下失败版 `result.json`；站号键归一仅合并空白/全半角/大小写差异（不合并真实不同的站号），需要区分大小写时用 `--exact-station-case`。编码仅覆盖 UTF-16(BOM)/UTF-8/GB18030/Windows-1252/Latin-1；UTF-16 无 BOM 或同文件混用多种编码不在自动修复范围内（会在逐行 `invalid`/`unmapped_codes` 中暴露）。

## 好效果

> **本地合成验证，不代表平台分数。** 以下全部数字来自 `PYTHONDONTWRITEBYTECODE=1 python -B selftest.py` 及 `VALIDATION.md` 记录的实际运行，
> 输入为自建合成脏表，不是平台固定案例，也没有平台白板对照实验。`selftest.py` 结果为 **125 checks passed, 0 failed（ALL PASS，退出码 0）**。

- **标准脏表（24 行合成样例：分号 + 小数逗号 + 前导零 + 等值重复/冲突 + 左删失 + 单位换算含 K→°C 偏移）**：退出码 0，`status=ok`，`warnings=[]`；独立 `Decimal` oracle 逐行核对 24/24 动作与数值一致：**`keep=11, duplicate=4, conflict=2, missing=2, censored=2, invalid=2, range=1`**；`284,15 K → 11.00 °C`、`2,7 mS/cm → 2700 µS/cm`、`12,3 µg/L ≡ 12300 ng/L → 0.0123 mg/L` 判重复、`98760 µg/L → 98.76 mg/L` 越界、上边界 `50 mg/L` 保留、全角站号 `ａｂ－１` 保留原拼写、`0049` 前导零不丢；`clean.csv` 11 行与审计 keep 行逐一相同，数值 ≥10 位有效数字。
- **契约与状态机（含 URL 契约回归）**：`{"type":"url","value":"https://example.com/data"}`、`source_url`、`linked` 等 URL 值 → **exit 0、`status=partial`、字段 `null`、5 条 `warnings`，无 traceback**；未文档化键 `cleaned_table_csv`/`data_quality_report`/`repro_code` 分别按角色复制到 `tables/clean_out.csv`/`qa/qc_report.json`/`code/run.py`（与源文件同 SHA-256），`schema_version=2` 原样保留；`{"type":"path"}`/`{"type":"file"}`/`--out` 内绝对路径归一化/`result` 键/非路径文本原样保留全部通过。两个高数值列歧义表 → **exit 2、`status=failed`、`result.json` 合法且含 6 列五维分数（两数值列 `value_frac=1`）与 `--value-col` 建议**；追加 `--value-col reading_a` → exit 0、8 行全部 keep。坏字典 JSON / 缺输入路径 / 契约路径碰撞 → exit 2 + 结构化 `failed`；全 invalid → exit 0 + `partial`；同一 `--out` 先成功后失败 → 第二次 `failed` 且契约字段为 `null`（不冒领旧文件）。
- **编码 / 字典 / 精度修复实测**：Latin-1 表（`µg/L` 为单字节 0xB5）旧版误按 GB18030 解成 `礸/L` 判 invalid → 现识别为 `windows-1252/latin-1`，2 行均 keep、`12,5 µg/L → 0.0125 mg/L`；GBK 中文表头 + `未检出` → `gb18030`，`censored` 正确；UTF-16 BOM 正常；NUL 二进制 → exit 2 `failed`。31 位读数 `1234567890123456789012345678901` 精确保留（旧版默认 28 位上下文舍入为 `...679000`）；`case.json` 内嵌字典 + 类别→记号列表 + 对象列表 metrics + 无 `scale` 指标 + 仅 `max` 边界 → exit 0 `ok`，动作 `missing, censored, keep, range, keep×4`，`dictionary_file=case.json#dictionary`。
- **多文件 / 多表 / SQLite**：两文件列顺序不同（`note,unit,station,value,indicator`）合并 + `--keep-extra-cols` → 退出码 0，动作 `keep, conflict, conflict, conflict, duplicate, conflict`，`source_file` 与附加列按首文件列序正确对齐，`task.md` 的 `success_status: complete` 在 `result.json`/`quality.json`/`report.md` 三处一致；SQLite 双表 `--table t1,t2` → 退出码 0、库文件读前读后 SHA-256 相同、跨表动作 `keep, conflict, duplicate, conflict, keep`、每行 `source_table`、`rules.inputs.sqlite_read_only_verified=true`。
- **确定性与卫生（实测）**：同一输入输出到 3 个独立目录并原地复跑，共 4 次运行，7 个交付文件（`clean.csv/audit.json/quality.json/rules.json/report.md/result.json/clean.py`）的 SHA-256 **100% 逐字节一致**（标准场景哈希见 `VALIDATION.md`），输出无时间戳、无本机绝对路径；`selftest.py` 前后对 skill 目录做全文件哈希快照，**运行前后零变化、无 `__pycache__`/`.pyc`**，所有样例只在临时目录生成。

**与"不加载 Skill / 朴素做法"的定性对照（本地自建样例观察，非平台对照评分）**：朴素通用脚本在同类合成样例上典型表现为——小数逗号/前导零被强转数值、等价单位不判重或把不同试件相同值误删、`<DL` 与缺失混为一类、K→°C 只乘系数不加偏移、Latin-1/GBK 之一解成乱码后整行静默丢弃、状态写死 `ok` 而无逐行证据。加载本 Skill 后同输入一条命令给出逐行动作、换算公式、计数与可复跑副本；但**增益幅度与平台两组的实际对比须以组织方固定案例评测为准，本仓库不提供也不冒充该结果**。

## 依赖与版本

Python 3.9+ 标准库（`argparse`、`csv`、`hashlib`、`io`、`json`、`os`、`re`、`shutil`、`sqlite3`、`sys`、`unicodedata`、`urllib.parse`、`collections`、`decimal`、`pathlib`）；无第三方包、无网络、无绝对路径。本作品只交付 6 个 UTF-8 文本文件：`SKILL.md`、`SUBMISSION.md`、`VALIDATION.md`、`GITHUB_URL.txt`、`scripts/clean.py`、`selftest.py`。

## 版本变更（3.2.0 → 3.3.0）

1. **修复契约 URL 值写入已知角色时崩溃**：旧版 `output_contract` 如 `{"report": "https://example.com/r.md"}` 被当相对路径写出 `output/https:/...`，在 Windows 抛 `OSError` 未捕获 → traceback、退出码 1、无 `result.json`。现任何 URL 值（字符串或 `{"type":"url",...}`）先于路径判定按数据处理：字段 `null` + `warnings` + `partial` + exit 0。
2. **修复 Latin-1/Windows-1252 数据表被 GB18030 抢先误解码**：`µg/L`、`°C` 等单字节符号被 GB18030 吞成 CJK 乱码，整行判 `invalid` 且状态仍 `ok`（静默丢数据）。现 GB18030 与 Windows-1252/Latin-1 双解码后按字典标签/单位命中数择优、平票用字节上下文启发式；GBK 中文表仍走 GB18030。
3. **修复 >28 位数值精度丢失**：`Decimal` 默认上下文 28 位使 30/31 位读数在换算和 `normalize()` 时被舍入；现换算与 `fmt_value` 使用局部高精度上下文，候选值不再 `normalize()`，重复判定依赖 `Decimal` 数值相等与同哈希。
4. **扩展 `output_contract` 容错**：未文档化键按名称/扩展名推断角色并复制文件（`cleaned_table_csv`、`data_quality_report`、`repro_code` 等不再一律 `null`+`partial`）；接受 `{"type":"file"/"artifact"/"csv"/...}` 对象；`--out` 内绝对路径归一化为相对路径，`\` 统一 `/`；非路径契约值（数字/数组/对象/说明文本）原样保留；`result`/`result_json` 键指向 `result.json`；同角色多路径写副本；契约路径碰撞给出键名诊断。
5. **放宽字典解析**：`codes` 支持类别→记号列表、对象列表、语义词 `zero`；`metrics` 支持对象列表；新增 `canonical_unit`/`units`/`scales`/`conversions`/`range`/`valid_range`/`qc_range`/`limits`/`min`/`max`/`inclusive:{min,max}` 等常见写法；无 `scale` 的指标默认对 canonical 恒等换算（旧版直接 exit 2）；外层 `dictionary`/`data_dictionary` 自动解包；无字典文件时使用 `case.json` 内嵌字典（`dictionary_file=case.json#dictionary`）。
6. **修复 SQLite 多表合并时规则漏记**：`--table t1,t2` 时 `input_format=multi_input`，旧版只在单表 sqlite 分支写 `sqlite_tables`/`sqlite_sha256_*`/`sqlite_read_only_verified`，多表时全部缺失；现按来源中是否含 sqlite 记录。
7. **修复硬失败 `result.json` 的诚实性与 `case_id`**：`case_id` 在读到 `case.json` 后立即采用（旧版在 `resolve_contract` 等早期失败时退回目录名如 `input`）；失败结果只对本次运行实际写出的文件给非空路径（旧版按磁盘存在性判定，会把同一 `--out` 上次遗留文件冒领为本次产物）；旧成功 `result.json` 仅在本次已写出 `result.json` 后发生 verify 失败时才保留并追加 `verify_error`，不再吞掉本次早期失败的 `failed` 结果。
8. **未捕获异常结构化**：`OSError`/`ValueError`/`sqlite3.Error`/`UnicodeError` 统一写入失败版 `result.json`、stderr 打 `ERROR:`、退出码 2（旧版裸 traceback、退出码 1）；CSV 字段上限提升；`report.md` 表格单元格转义 `|` 和换行。
9. **其他修正**：`_class_action('')` 不再误返回 `missing`；`success_status` 为非字符串时回退 `task.md` 再回退 `ok`；单位匹配统一 NFKC/casefold；`rules.json` 的 `skill` 名改为 `scientific-data-cleaning`、`version=3.3.0`，并补充字典/编码/契约策略说明。
10. **新增验证资产**：`selftest.py`（125 条断言，纯标准库、临时目录、零仓库写入）与 `VALIDATION.md`（命令、实测数字、未验证限制）；`SKILL.md` 重写为触发导向描述并同步上述全部行为。
