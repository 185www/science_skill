# VALIDATION — 本地实测记录（scientific-figure-pipeline / D3）

所有数字来自 2026-12-17 在本机的真实运行（命令见下），未引用平台成绩。合成样例与产物
全部写在 `tempfile.mkdtemp()` 临时目录，运行后删除；仓库内不落任何二进制。

## 0. 环境

| 项 | 值 |
|---|---|
| 系统 / shell | Windows 11 + Git Bash（`python` 为原生 Windows 3.13.12） |
| 控制台代码页 | GBK（`sys.stdout.encoding` 为 gbk；本机 `PYTHONIOENCODING` 未设置时子进程管道为 gbk） |
| matplotlib | 3.11.2（Agg） |
| Pillow | 13.0.0（matplotlib 3.11 的 `matplotlib.colors` 直接 `from PIL import Image`） |
| PyMuPDF | 1.28.6（`pymupdf` / 旧名 `fitz` 均可导入） |
| CJK 字体 | 本机有 `Microsoft YaHei`（中文标签实测使用它；无 Noto CJK） |

## 1. 自测命令

```sh
python -B selftest.py          # 75 项断言，全部在临时目录内完成
python -B selftest.py -v       # 逐条打印 PASS
```

实测输出：`selftest: 75 passed, 0 failed, 75 checks in 47.9 s`（退出码 0；耗时随机器负载
在 43.7–57.6 s 间波动，单次 make_figure 约 2.4–2.8 s，主要是 matplotlib 导入）。

`selftest.py` 只用标准库 + 调用本目录脚本；期望值用独立代码复算（`statistics.stdev` /
`statistics.correlation`、自带 type-7 分位数与 `[left,right)` 计数），不导入 `figlib`。

## 2. 合成样例（`selftest.py` 内）

| 文件 | 行数（不含表头） | 用途 / 构造的脏数据 |
|---|---|---|
| `group.csv` | 13 | A×4、B×5、C×1；1 行整行重复、1 个空值、1 个非数值 `abc` |
| `box.csv` | 16 | X×6（1.5–5.5）、Y×10（10–19） |
| `hist.csv` | 16 | 15 个有效值 + 1 行整行重复 |
| `heat.csv` | 10 | a/b/c/d 四列强相关数值 |
| `panels.csv` | 15 | 2 个响应列（y1,y2）× 3 个系列 × 5 个 x；S3 在 x=2 缺 y2 |
| `line.csv` | 10 | 2 个系列 × 5 个有序 x |
| `unicode.csv` | 3 | 组名 `A✓`（非 GBK 字符）+ n=1 组 |

## 3. 主路径实测（默认 150×95 mm、300 dpi，`--contract case.json`）

`case.json` 的契约含六个 path 角色 + `summary`（自由字符串、无固定值、未给
`contract_values`），因此下表中 `status=partial` 是**预期**的「契约字段未满足」；在
`selftest.py` 里给 `contract_values.summary` 后同一份数据得到 `status=ok`、`occ.ok=true`。

| kind | 退出码 | status | audit_ok | 产物文件数 | 复跑差异 | plot.py 回放差异 | audit.py CLI | 单次耗时 |
|---|---|---|---|---|---|---|---|---|
| group（sd，manifest marks） | 0 | partial | true | 20 | 0 | 0 | rc 0 / ok | 2.5 s |
| group（sem，points marks） | 0 | partial | true | 20 | 0 | 0 | rc 0 / ok | 2.5 s |
| box | 0 | partial | true | 20 | 0 | 0 | rc 0 / ok | 2.7 s |
| hist（bins=6） | 0 | partial | true | 20 | 0 | 0 | rc 0 / ok | 2.6 s |
| heatmap（4×4） | 0 | partial | true | 20 | 0 | 0 | rc 0 / ok | 2.7 s |
| scatter（2 面板 × 3 系列） | 0 | partial | true | 19 | 0 | 0 | rc 0 / ok | 2.7 s |
| line（1 面板 × 2 系列） | 0 | partial | true | 19 | 0 | 0 | rc 0 / ok | 2.4 s |
| `--dry-run`（group） | 0 | ok（`dry_run: true`） | — | 1（仅 result.json） | — | — | — | 0.39 s |

「产物文件数」含 `_meta/` 内 11 个文件（recipe、case-lock、replay 脚本副本 9 个）；scatter/line
不写 `cleaned.csv` 故为 19。`group` 的 PNG 为 1771×1122 px @300 dpi（149.94×95.0 mm），
PDF 1 页 150.0×95.0 mm、0 张位图、42 段矢量线、字体全部 subset 嵌入；PDF 矢量读回
10/10 点可见、3/3 均值菱形、2/2 误差棒组匹配。`scatter` 29 个 mark（15+14），`missing=1`、
`dropped=0`；`line` 10 个 mark。

## 4. 关键数值（与独立复算逐一相等）

- **group**（`group.csv`）：清洗 `n_raw=12`、重复 0、缺值 1、非数值 1、`n_plotted=10`。
  A：n=4，mean=3.5，sd(ddof=1)=1.9148542155126762，sem=0.9574271077563381；
  B：n=5，mean=12.8，sd=2.280350850198276，sem=1.019803902718557；
  C：n=1，mean=5.0，sd/sem/err 均为 `null`（不画误差棒）。
  `selftest` 用 `statistics.stdev` 复算误差 <1e-9（相对），并核对 marks.csv 逐点 y、
  均值/上下误差棒 y = mean、mean±sd，以及口径等式
  `n_plotted == cleaned 行数 == point marks 行数 == Σn = 10`。
- **box**（`box.csv`，type-7 分位数）：X：n=6，min=1.5，q1=2.125，median=2.75，q3=3.75，
  max=5.5，IQR=1.625；Y：n=10，min=10.0，q1=12.25，median=14.5，q3=16.75，max=19.0，IQR=4.5。
- **hist**（`hist.csv`，bins=6）：edges `[1.2, 2.65, 4.1, 5.55, 7.0, 8.45, 9.9]`（浮点原值
  `4.1000000000000005` 等，落盘一致），counts `[2, 4, 4, 3, 0, 2]`，合计 15 = 有效行数。
- **heatmap**（`heat.csv`）：16 格；a/a r=1.0；a/b=0.99987；a/c=0.999905；a/d=0.999924；
  每格 n=10，与 `statistics.correlation` 复算一致（相对误差 <1e-9）。
- **scatter / line**：marks.csv 的 `x,y` 与源单元格数值逐一相等，`source_loc` 指向源行号，
  单位列随面板写入。

## 5. 复跑确定性

- 7 个主路径用例各自跑两次到全新目录：**逐文件 SHA-256 全部相同**（含 PNG/PDF/
  marks/cleaned/caption/plot.py/export(qa).json/result.json/audit.json/_meta/*）。
- 7 个用例再用 `<OUT>/plot.py --input … --out <FRESH>` 回放到全新目录：**与原始输出逐字节相同**。
- 固定基线哈希（group 默认样例）：PNG `9686d6f2d192a0c3…`、PDF `5bab2f275e05395d…`，
  本次两轮独立运行一致。
- 确定性边界：PNG 含 `tEXt Software=Matplotlib version3.11.2, https://matplotlib.org/`，
  PDF `Producer=Matplotlib pdf backend v3.11.2`、`CreationDate/ModDate` 为空 —— **无时间戳**，
  但记录 matplotlib 版本；换机器/换 matplotlib 版本后 PNG/PDF 字节会变，数据类产物不变。
- 运行全程 Skill 目录树哈希不变、无 `__pycache__`/`.pyc`（`selftest` 前后比对 + `PYTHONDONTWRITEBYTECODE=1`）。

## 6. 失败 / 边界路径退出码（实测）

| 场景 | 退出码 | status | case_id 来源 | result.json | 裸 traceback |
|---|---|---|---|---|---|
| 输入不存在（带 `--contract`） | 2 | failed | case.json `case_id` | 有，契约字段全 missing + `produced` | 无（stderr 仅一行 `FAILED: …`） |
| 空文件 | 2 | failed | 输入文件名 | 有 | 无 |
| 只有表头 | 2 | failed（`header row but no data rows`） | 输入文件名 | 有 | 无 |
| plan 非法 JSON | 2 | failed | plan/输入名 | 有 | 无 |
| plan 是数组 | 2 | failed（`plan must be a JSON object (got list)`） | 同上 | 有 | 无 |
| 缺列（group 列不存在） | 3 | needs_input | case.json `case_id` | 有 + `plan.template.json`（含真实表头），六角色为 null | 无 |
| scatter 缺 `x`/`values` | 3 | needs_input | 输入文件名 | 同上 | 无 |
| 未知 kind（`pie`） | 2 | failed | plan/输入名 | 有 | 无 |
| 未知 `error`（`iqr`） | 2 | failed | plan/输入名 | 有 | 无 |
| `plan.outputs` 用 `../escape.png` | 2 | failed | plan/输入名 | 有，out 之外无任何写入 | 无 |
| `--contract` 指向不存在的文件 | 0 | partial（图照出，`contract not checked: contract file not found: …`） | plan/输入名 | 有 | 无 |
| case.json 没有 `output_contract` | 0 | partial（`no output_contract found in the case file`），不镜像杂项文件 | case.json `case_id` | 有 | 无 |
| 缺 `matplotlib`（meta_path 拦截） | 2 | failed，`limitations` 含安装提示，`case_id` 与 `output_contract_check` 保留，仅 `result.json` | case.json | 有 | 无 |
| 缺 `PyMuPDF`（拦截 `fitz,pymupdf`） | 0 | partial，audit 仍 ok，limitations 记 PDF 读回不可用 | — | 有 | 无 |

说明：`result.json` 的 `traceback` 字段已把 Skill 目录与 `--out` 路径替换为 `<skill>/scripts`、
`<out>`；stderr 只打印一行摘要。

## 7. 契约容错实测

- `qa=qa.json`、`marks=cleaned.csv` 等重命名直接命中，不产生重名冲突；`n_groups` 自动回填 3；
  `ok_state`（allowed `[ok,partial,failed]`）回填运行状态；`contract_values.summary` 回填自由
  文本字段 → `status=ok`、`occ.ok=true`。
- 嵌套路径 `figures/heatmap.png`、`text/caption.md`、`tables/marks.csv`、`reports/qa.json`
  自动建子目录、audit 仍 ok、回放逐字节一致；`--out` 内部绝对路径映射为相对名。
- 越界声明（`../escape.pdf`、`/abs/escape.md`）：忽略并保留默认名，写 limitations，
  契约检查记 `bad=['vector','caption']` → `status=partial`，`--out` 之外无文件生成。
- `contract_values` 覆盖契约里带固定 `value` 的字段：值被采纳，但契约校验记 `bad` → partial
  （不静默通过）。
- 中文契约键 `报告摘要: summary.md` 由 caption 镜像复制；`report.json` 由 qa 镜像复制。

## 8. 布局 / 可读性回归

- 默认 150×95 mm、短组名的 `axes_rect` 与图例位置与修改前一致（`[0.14, 0.175, 0.62, 0.72]`，
  图例右侧 8.5 pt，未触发自适应）。
- 90×60 mm 小画布：group/box/hist/heatmap 全部 `status=ok`、`audit_ok=true`（修复前 group 的
  x 轴标目被裁 → QA 报 `PDF size/text check failed` → 整跑 `failed`）。
- 长中文组名（`空白对照组（未处理样本）` 等 3 组）在 150×95、90×70、90×60 下均 ok；
  box 对 >12 字符的组名按 10 字符换行（修复前不换行、10 组时重叠）。
- 10 组：150×95 与 90×60 均 ok，`limitations` 记 `10 groups exceed 7 palette styles …` 与
  `x tick labels are tight … increase width_mm`（如实提示，不静默）。
- 窄控制台（GBK）+ 组名 `A✓` + n=1 组：修复前 `print` 抛 `UnicodeEncodeError` 把已成功的
  运行改写成 `status=failed`/退出码 2；修复后 `rc=0`、`status=ok`、stdout 为 `\u2713` 转义的
  合法 JSON。`needs_input` 路径含非 GBK 表头时修复前退出码 2，现为 3 + `needs_input`。
- 数据格式：TSV + 十进制逗号（`1,5`→1.5）、GB18030 编码中文表头、SQLite（中文表名/列名 +
  `unit_column` 逐行换算 s→ms）均 `status=ok`，SQLite 库文件 SHA-256 运行前后不变。

## 9. 未验证 / 仍有限制

- **平台 3 个固定案例未见过**：`/input/case.json` 的 `output_contract` 真实形态（字段名、
  `type` 取值、是否要求多文件/图表类型）未知；本 Skill 对契约的容错按「path 字符串 / 规格
  对象 / 固定值 / allowed 集合」推断实现，真实契约若有其他形态可能只得到 `partial`。
- **只在 Windows 3.13.12 + matplotlib 3.11.2 实测**；Linux（平台运行环境 `/skills/weekly-skill`、
  `/app/output`）与 Python 3.9–3.12 未跑过。字体选择表含 Noto Sans CJK SC / WenQuanYi 等
  Linux 字体名，但本机只验证了 Microsoft YaHei。
- 换 matplotlib 版本后 PNG/PDF 字节不一致（数据类产物仍一致），未做跨版本对照。
- 缺 Pillow 但 matplotlib 可用的组合未能在本机实测（拦截 PIL 会让 matplotlib 3.11 自身
  导入失败）；只对 `qa.png_report` 的 `skipped=True` 分支做了单元级验证。
- 未做真实期刊投稿检查（栏宽/字号下限/色觉模拟/灰度打印模拟），色觉可辨只做了「形状 +
  亮度」设计记录（`qa.json` 的 `grayscale_encoding` / `visible_marker_shapes`）。
- 多面板只支持 1 个 y 轴/面板、1–4 个响应列、≤7 个系列；未测试超大表（>10 万行）性能。
- 未在平台提交、未测「基础 Agent vs 加载 Skill」的对照增益；本文件所有结论均为本地合成验证。
