#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Multistep data analysis skill self-test: stdlib-only regression in a temp dir.

Builds its own synthetic fixtures (never the official evaluation cases), runs
pipeline.py as a subprocess and checks every claimed path:

  A   mode A two-table SQLite alignment: task-text columns, V->mV conversion,
      exact-duplicate removal, repeated-measurement policy exclude/average,
      lookup conflicts, unmatched keys, audit evidence, re-run determinism
  A2  mode A with no task.md (structure scoring) and clean-row golden
  A3  mode A tie -> needs_config; --group / task text / --config resolve it;
      bad configured column -> failed; task-named missing group -> needs_config
  A4  mode A unit refusal (missing source unit, dimension mismatch)
  B1  mode B variant: GB18030 + semicolon + decimal comma + Unicode headers +
      Welch ANOVA + custom status word + custom/unknown contract keys
  B2  mode B single SQLite table + OLS vs independent normal-equation golden
  B3  mode B full CSV chain: profile -> clean -> stats -> chart -> report,
      Welch p-value golden, correlation golden, PNG magic, determinism
  B4  task-text priority over heuristics (tied columns), Chinese no-space text,
      missing named column, weak "by" phrase does not hard-refuse
  B5  UTF-16 tab CSV + --input directory auto-discovery
  C   adversarial: invalid case.json, tied columns, bad columns, empty CSV,
      corrupt SQLite, missing data, stub matplotlib, empty SQLite table,
      3-table DB, invalid config, --target edge cases, unsafe contract paths,
      contract collision, argparse rejection
  D   process ledger (steps.jsonl / .checkpoint.json) in both modes: step
      input/output SHA-256, command, status, elapsed, before/after shape
      metrics and raw-data-vs-step diagnosis; --resume reuse and
      recomputation when input or script version changes; --verify pass,
      mismatch failure and skipped-on-failure; early partial result.json
      skeleton; completed + failed steps listed in early-exit result.json

Exit code 0 means every check passed. No file inside this skill directory is
ever written; all outputs land in a temporary directory.
"""
import sys
sys.dont_write_bytecode = True
import json, math, os, shutil, sqlite3, subprocess, tempfile, time
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
PIPELINE = HERE / "pipeline.py"
RESULTS = []
T0 = time.time()
REQUIRED_RESULT_KEYS = ("case_id", "status", "limitations", "report", "chart", "cleaned",
  "summary", "audit", "code", "log", "script_version", "inputs")

def check(name, ok, detail=""):
  RESULTS.append({"name": name, "passed": bool(ok), "detail": str(detail)[:400]})
  print("%s %s%s" % ("PASS" if ok else "FAIL", name, (" :: " + str(detail)[:200]) if (not ok and detail) else ""), flush=True)
  return ok

def run_pipe(args, cwd, env_extra=None):
  env = dict(os.environ)
  env["PYTHONDONTWRITEBYTECODE"] = "1"
  if env_extra:
    env.update(env_extra)
  return subprocess.run([sys.executable, "-B", str(PIPELINE)] + list(args),
    cwd=str(cwd), capture_output=True, text=True, env=env)

def load_json(p):
  return json.loads(Path(p).read_text(encoding="utf-8"))

def csv_rows(p):
  import csv
  with open(p, encoding="utf-8", newline="") as fh:
    return list(csv.reader(fh))

def close(a, b, tol):
  return a is not None and b is not None and abs(float(a) - float(b)) <= tol * max(1.0, abs(float(a)), abs(float(b)))

def dir_sha256(root):
  import hashlib
  out = {}
  for p in sorted(Path(root).rglob("*")):
    if p.is_file():
      out[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
  return out

def sha256_file(p):
  import hashlib
  return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def mean_sd(xs):
  n = len(xs)
  m = sum(xs) / n
  sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1)) if n >= 2 else None
  return m, sd

def welch_anova_golden(groups):
  ns = [len(g) for g in groups]
  means = [sum(g) / len(g) for g in groups]
  varis = [sum((x - m) ** 2 for x in g) / (n - 1) for g, m, n in zip(groups, means, ns)]
  k = len(groups)
  w = [n / v for n, v in zip(ns, varis)]
  sw = sum(w)
  gm = sum(wi * mi for wi, mi in zip(w, means)) / sw
  numer = sum(wi * (mi - gm) ** 2 for wi, mi in zip(w, means)) / (k - 1)
  lam = sum((1.0 - wi / sw) ** 2 / (ni - 1) for wi, ni in zip(w, ns))
  denom = 1.0 + (2.0 * (k - 2) / (k * k - 1)) * lam
  return numer / denom, (k * k - 1) / (3.0 * lam)

def ols_golden(rows, y):
  """Normal-equation OLS solved by Gaussian elimination (independent of pipeline.py)."""
  p = len(rows[0])
  A = [[sum(r[i] * r[j] for r in rows) for j in range(p)] for i in range(p)]
  b = [sum(r[i] * yv for r, yv in zip(rows, y)) for i in range(p)]
  M = [row[:] + [b[i]] for i, row in enumerate(A)]
  for col in range(p):
    piv = max(range(col, p), key=lambda r: abs(M[r][col]))
    M[col], M[piv] = M[piv], M[col]
    M[col] = [v / M[col][col] for v in M[col]]
    for r in range(p):
      if r != col and M[r][col] != 0.0:
        M[r] = [rv - M[r][col] * cv for rv, cv in zip(M[r], M[col])]
  return [M[i][p] for i in range(p)]

def pearson_golden(xs, ys):
  n = len(xs)
  mx, my = sum(xs) / n, sum(ys) / n
  sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
  sxx = sum((x - mx) ** 2 for x in xs)
  syy = sum((y - my) ** 2 for y in ys)
  return sxy / math.sqrt(sxx * syy)

def result_key_problems(r, cid, allowed_status=("ok", "partial", "failed", "needs_config")):
  probs = []
  for k in REQUIRED_RESULT_KEYS:
    if k not in r: probs.append("missing key %s" % k)
  if r.get("case_id") != cid: probs.append("case_id=%r" % r.get("case_id"))
  if not isinstance(r.get("limitations"), list) or not r["limitations"]: probs.append("limitations empty")
  if not isinstance(r.get("inputs"), dict): probs.append("inputs is not a dict")
  if r.get("status") not in allowed_status: probs.append("status=%r" % r.get("status"))
  return probs

def result_path_problems(outdir, r):
  out = Path(outdir)
  probs = []
  for k in ("report", "cleaned", "summary", "audit", "code", "log"):
    v = r.get(k)
    if not (isinstance(v, str) and (out / v).is_file()): probs.append("%s=%r not on disk" % (k, v))
  if not (r.get("chart") is None or (out / r["chart"]).is_file()): probs.append("chart=%r not on disk" % r.get("chart"))
  inp = r.get("inputs") or {}
  if not inp.get("file") or len(str(inp.get("sha256", ""))) != 64: probs.append("inputs=%r" % inp)
  return probs

def abs_leaks(tmp, outdir, names=("result.json", "audit.json", "report.md", "run.json")):
  root = Path(tmp).resolve()
  needles = {str(root), str(root).replace("\\", "/"), str(Path(tmp))}
  hits = []
  for n in names:
    p = Path(outdir) / n
    if p.is_file():
      txt = p.read_text(encoding="utf-8")
      if any(x in txt for x in needles): hits.append(n)
  return hits

def checks_all_pass(audit):
  checks = audit.get("checks") or []
  return bool(checks) and all(c.get("status") == "pass" for c in checks)

def make_two_table_db(path, readings, lots, lots_extra_col=False):
  con = sqlite3.connect(str(path))
  if lots_extra_col:
    con.executescript("CREATE TABLE readings (lot_id TEXT, volt REAL);"
      "CREATE TABLE lots (lot_id TEXT, group_name TEXT, batch TEXT);")
    con.executemany("INSERT INTO lots VALUES (?,?,?)", lots)
  else:
    con.executescript("CREATE TABLE readings (lot_id TEXT, volt REAL);"
      "CREATE TABLE lots (lot_id TEXT, group_name TEXT);")
    con.executemany("INSERT INTO lots VALUES (?,?)", lots)
  con.executemany("INSERT INTO readings VALUES (?,?)", readings)
  con.commit()
  con.close()

STD_READINGS = [("S-01", 1.0), ("S-02", 1.5), ("S-03", 2.5), ("S-04", 3.0), ("S-05", 3.5), ("S-06", 2.0)]
STD_LOTS = [("S-01", "G1"), ("S-02", "G1"), ("S-03", "G1"), ("S-04", "G2"), ("S-05", "G2"), ("S-06", "G2")]

def scenario_a(tmp):
  d = Path(tmp) / "a"
  d.mkdir(parents=True)
  db = d / "measure.db"
  con = sqlite3.connect(str(db))
  con.executescript("""
  CREATE TABLE readings (lot_id TEXT, volt REAL);
  CREATE TABLE lots (lot_id TEXT, group_name TEXT);
  """)
  reads = [("S-01", 1.0), ("S-02", 1.5), ("S-03", 2.5), ("S-04", 3.0), ("S-05", 3.5),
    ("S-06", 2.0), ("S-06", 2.4), ("S-04", 3.0), ("S-07", 4.0), ("S-08", None),
    ("S-09", "N/A"), ("S-10", 5.0), ("S-12", 6.0)]
  lots = [("S-01", "G1"), ("S-02", "G1"), ("S-03", "G1"), ("S-04", "G2"), ("S-05", "G2"),
    ("S-06", "G2"), ("S-07", "G3"), ("S-08", "G3"), ("S-09", "G3"), ("S-04", "G2"),
    ("S-11", "G4"), ("S-12", "G2"), ("S-12", "G5")]
  con.executemany("INSERT INTO readings VALUES (?,?)", reads)
  con.executemany("INSERT INTO lots VALUES (?,?)", lots)
  con.commit()
  con.close()
  (d / "task.md").write_text("对 readings（lot_id, volt，单位 V）与 lots（lot_id, group_name）对齐，"
    "根据 group_name 分组，统计 volt，换算为 mV。\n", encoding="utf-8")
  (d / "case.json").write_text(json.dumps({"case_id": "selftest_a"}, ensure_ascii=False), encoding="utf-8")
  # exclude policy (default)
  p1 = run_pipe(["--case", "case.json", "--out", "out1"], d)
  check("A: exit code 0 (exclude)", p1.returncode == 0, p1.stderr[-300:])
  r1 = load_json(d / "out1" / "result.json")
  check("A: status ok/partial", r1["status"] in ("ok", "partial"), r1["status"])
  check("A: chart honestly null or real", (r1["chart"] is None) or Path(d / "out1" / r1["chart"]).is_file())
  check("A: result.json has all required keys", not result_key_problems(r1, "selftest_a"), result_key_problems(r1, "selftest_a"))
  check("A: every listed result path exists on disk", not result_path_problems(d / "out1", r1), result_path_problems(d / "out1", r1))
  check("A: inputs sha256 matches the input database", r1["inputs"]["sha256"] == sha256_file(db)
    and r1["inputs"]["file"] == "measure.db" and r1["inputs"]["kind"] == "sqlite", r1["inputs"])
  check("A: input snapshot is a byte copy of the input", sha256_file(d / "out1" / "input_snapshot.sqlite") == sha256_file(db))
  check("A: copied code script is byte-identical to pipeline.py",
    (d / "out1" / "pipeline.py").read_bytes() == PIPELINE.read_bytes())
  check("A: sqlite_queries.sql records the real SQL", (d / "out1" / "sqlite_queries.sql").is_file()
    and "INNER JOIN" in (d / "out1" / "sqlite_queries.sql").read_text(encoding="utf-8"))
  clean = csv_rows(d / "out1" / "clean.csv")
  got = sorted((r[0], r[1], float(r[2])) for r in clean[1:])
  exp = sorted([("S-01", "G1", 1000.0), ("S-02", "G1", 1500.0), ("S-03", "G1", 2500.0),
    ("S-04", "G2", 3000.0), ("S-05", "G2", 3500.0), ("S-07", "G3", 4000.0)])
  check("A: clean rows match golden (V->mV, dedup, exclusions)", len(got) == len(exp) and
    all(a[0] == b[0] and a[1] == b[1] and close(a[2], b[2], 1e-9) for a, b in zip(got, exp)), got)
  check("A: clean.csv header uses key, group, unit labels", clean[0] == ["lot_id", "group_name", "mV"], clean[0])
  summ = csv_rows(d / "out1" / "summary.csv")
  gold = {"G1": (3, 5000.0 / 3, None), "G2": (2, 3250.0, None), "G3": (1, 4000.0, None)}
  exp_sd = {"G1": 763.7626158259733, "G2": 353.55339059327373, "G3": None}
  ok = [r[0] for r in summ[1:]] == ["G1", "G2", "G3"]
  for r in summ[1:]:
    n, m, sd = int(r[1]), float(r[2]), (float(r[3]) if r[3] else None)
    ok = ok and n == gold[r[0]][0] and close(m, gold[r[0]][1], 1e-9)
    if exp_sd[r[0]] is None:
      ok = ok and sd is None
    else:
      ok = ok and close(sd, exp_sd[r[0]], 1e-9)
  check("A: summary n/mean/sd match golden", ok, summ)
  a1 = load_json(d / "out1" / "audit.json")
  check("A: audit records repeats/conflicts/unmatched", a1["unmatched"]["main_keys_without_group"] == ["S-10"]
    and a1["unmatched"]["lookup_keys_without_measurement"] == ["S-11"]
    and any(c["key"] == "S-12" for c in a1["key_checks"]["lookup"]["lookup_key_conflicts"]), a1.get("unmatched"))
  check("A: audit schema says task_text resolution with explicit columns", a1["schema"]["resolution"] == "task_text"
    and a1["schema"]["explicit_group"] and a1["schema"]["explicit_value"] and a1["schema"]["lot"] == "group_name"
    and a1["schema"]["value"] == "volt", a1.get("schema"))
  check("A: audit checks all pass", checks_all_pass(a1), a1.get("checks"))
  check("A: exclude ratio recorded (2/12 distinct rows)", close(a1["repeat_policy"].get("excluded_ratio"), 2.0 / 12.0, 1e-3)
    and a1["repeat_policy"].get("excluded_repeat_rows") == 2, a1.get("repeat_policy"))
  rep = (d / "out1" / "report.md").read_text(encoding="utf-8")
  check("A: report carries summary numbers and environment line", "1666.666667" in rep
    and "Python" in rep and "matplotlib" in rep and "G1" in rep, rep[:200])
  lim_sec = rep.split("## Limitations")[-1].split("##")[0]
  check("A: report Limitations section is non-empty and matches result", "- " in lim_sec
    and r1["limitations"][0] in rep, lim_sec[:200])
  check("A: no absolute temp path leaks into outputs", not abs_leaks(tmp, d / "out1"), abs_leaks(tmp, d / "out1"))
  # average policy
  p2 = run_pipe(["--case", "case.json", "--out", "out2", "--repeat-policy", "average"], d)
  check("A: exit code 0 (average)", p2.returncode == 0, p2.stderr[-300:])
  summ2 = csv_rows(d / "out2" / "summary.csv")
  rows2 = {r[0]: r for r in summ2[1:]}
  ok = close(rows2["G2"][2], 2900.0, 1e-9) and int(rows2["G2"][1]) == 3 and close(rows2["G2"][3], 655.7438524302, 1e-9)
  ok = ok and close(rows2["G1"][2], 5000.0 / 3, 1e-9) and int(rows2["G1"][1]) == 3
  check("A: average policy per-key means match golden", ok, summ2)
  a2 = load_json(d / "out2" / "audit.json")
  rep = a2["repeat_policy"]["aggregated_repeats"]
  check("A: average records within-key SD", any(r["key"] == "S-06" and r["measurements"] == 2
    and close(r["within_key_sd"], 282.842712474619, 1e-9) for r in rep), rep)
  check("A: average policy still excludes conflicting lookup keys", "S-12" not in [r[0] for r in summ2[1:]], summ2)
  # determinism: byte-identical core outputs across separate runs
  p3 = run_pipe(["--case", "case.json", "--out", "out3"], d)
  same_files = ("clean.csv", "summary.csv", "audit.json", "report.md", "result.json",
    "sqlite_queries.sql", "input_snapshot.sqlite", "pipeline.py")
  same = all((d / "out1" / f).read_bytes() == (d / "out3" / f).read_bytes() for f in same_files)
  if (d / "out1" / "figure.png").is_file() and (d / "out3" / "figure.png").is_file():
    same = same and (d / "out1" / "figure.png").read_bytes() == (d / "out3" / "figure.png").read_bytes()
  check("A: re-run core outputs byte-identical", p3.returncode == 0 and same,
    [f for f in same_files if (d / "out1" / f).read_bytes() != (d / "out3" / f).read_bytes()])

def scenario_a2(tmp):
  # structure-only mode A: no task.md at all
  d = Path(tmp) / "a2"
  d.mkdir(parents=True)
  make_two_table_db(d / "m.db", STD_READINGS, STD_LOTS)
  (d / "case.json").write_text('{"case_id": "selftest_a2"}', encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out"], d)
  check("A2: structure-only mode A exit 0", p.returncode == 0, p.stderr[-300:])
  r = load_json(d / "out" / "result.json")
  a = load_json(d / "out" / "audit.json")
  sch = a.get("schema", {})
  check("A2: structure scoring picks main/lookup/key/value/group", r["status"] in ("ok", "partial")
    and sch.get("resolution") == "structure" and sch.get("main_table") == "readings"
    and sch.get("lookup_table") == "lots" and sch.get("key") == "lot_id" and sch.get("value") == "volt"
    and sch.get("lot") == "group_name" and not sch.get("explicit_group"), sch)
  clean = csv_rows(d / "out" / "clean.csv")
  check("A2: no target unit -> values kept in source units", len(clean) == 7
    and close(clean[1][2], 1.0, 1e-12) and close(clean[6][2], 2.0, 1e-12), clean[:2])
  summ = csv_rows(d / "out" / "summary.csv")
  rows = {x[0]: x for x in summ[1:]}
  m1, sd1 = mean_sd([1.0, 1.5, 2.5])
  check("A2: summary golden (G1 n=3, G2 n=3)", set(rows) == {"G1", "G2"} and int(rows["G1"][1]) == 3
    and close(rows["G1"][2], m1, 1e-9) and close(rows["G1"][3], sd1, 1e-9), summ)
  check("A2: result paths exist and no abs path leaks", not result_path_problems(d / "out", r)
    and not abs_leaks(tmp, d / "out"))

def scenario_a3(tmp):
  # tie / overrides / task-named missing group in mode A
  d = Path(tmp) / "a3"
  d.mkdir(parents=True)
  lots = [("S-01", "G1", "B1"), ("S-02", "G1", "B1"), ("S-03", "G1", "B2"),
    ("S-04", "G2", "B1"), ("S-05", "G2", "B2"), ("S-06", "G2", "B2")]
  make_two_table_db(d / "m.db", STD_READINGS, lots, lots_extra_col=True)
  (d / "case.json").write_text('{"case_id": "selftest_a3"}', encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out"], d)
  r = load_json(d / "out" / "result.json")
  tmpl = load_json(d / "out" / "config_template.json") if (d / "out" / "config_template.json").is_file() else {}
  check("A3: tied group columns -> needs_config + template", p.returncode == 2 and r["status"] == "needs_config"
    and sorted(tmpl.get("lot", [])) == ["batch", "group_name"]
    and all(r.get(k) is None for k in ("cleaned", "summary", "report", "chart"))
    and not result_key_problems(r, "selftest_a3") and "Traceback" not in p.stderr, (p.returncode, tmpl))
  # --group resolves the tie (lookup-table group column)
  p = run_pipe(["--case", "case.json", "--out", "out_g", "--group", "batch"], d)
  r = load_json(d / "out_g" / "result.json")
  a = load_json(d / "out_g" / "audit.json")
  summ = csv_rows(d / "out_g" / "summary.csv")
  rows = {x[0]: x for x in summ[1:]}
  check("A3: --group resolves the tie in mode A", p.returncode == 0 and a["schema"]["lot"] == "batch"
    and a["schema"]["resolution"] == "config" and a["schema"]["explicit_group"], (p.returncode, a.get("schema")))
  check("A3: --group=batch summary matches golden", set(rows) == {"B1", "B2"} and int(rows["B1"][1]) == 3
    and close(rows["B1"][2], 5.5 / 3, 1e-9) and int(rows["B2"][1]) == 3 and close(rows["B2"][2], 8.0 / 3, 1e-9), summ)
  # task text resolves the tie
  (d / "task.md").write_text("按 batch 分组，统计 volt。\n", encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out_t"], d)
  a = load_json(d / "out_t" / "audit.json")
  check("A3: task text resolves the tie (batch outranks heuristic)", p.returncode == 0
    and a["schema"]["lot"] == "batch" and a["schema"]["explicit_group"]
    and a["schema"]["resolution"] in ("task_text", "structure"), a.get("schema"))
  # --config with only lot/value resolves the tie as well
  (d / "task.md").unlink()
  (d / "cfg.json").write_text('{"lot": "batch", "value": "volt"}', encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out_c", "--config", "cfg.json"], d)
  a = load_json(d / "out_c" / "audit.json")
  check("A3: --config lot/value resolves the tie", p.returncode == 0 and a["schema"]["lot"] == "batch"
    and a["schema"]["value"] == "volt" and a["schema"]["resolution"] == "config", a.get("schema"))
  # bad configured group column -> failed with a clear message
  p = run_pipe(["--case", "case.json", "--out", "out_bad", "--group", "nope"], d)
  r = load_json(d / "out_bad" / "result.json")
  check("A3: --group naming a missing column -> failed, clear message", p.returncode == 1 and r["status"] == "failed"
    and any("configured group column not found: nope (available: lot_id, group_name, batch, volt)" in e
      for e in r.get("errors", [])), r.get("errors"))
  # task-named group column missing from the tables -> needs_config, no heuristic substitute
  d2 = Path(tmp) / "a3b"
  d2.mkdir(parents=True)
  make_two_table_db(d2 / "m.db", STD_READINGS, STD_LOTS)
  (d2 / "case.json").write_text('{"case_id": "selftest_a3b"}', encoding="utf-8")
  (d2 / "task.md").write_text("根据 reactor 分组，统计 volt。\n", encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out"], d2)
  r = load_json(d2 / "out" / "result.json")
  check("A3b: task-named missing group column -> needs_config", p.returncode == 2
    and r["status"] == "needs_config" and any("reactor" in e and "does not exist" in e for e in r.get("errors", [])),
    (p.returncode, r.get("errors")))
  # task-named group column exists only in the main table -> needs_config (not a lookup column)
  d3 = Path(tmp) / "a3c"
  d3.mkdir(parents=True)
  con = sqlite3.connect(str(d3 / "m.db"))
  con.executescript("CREATE TABLE readings (lot_id TEXT, reactor TEXT, volt REAL);"
    "CREATE TABLE lots (lot_id TEXT, group_name TEXT);")
  con.executemany("INSERT INTO readings VALUES (?,?,?)", [("S-01", "X", 1.0), ("S-02", "X", 1.5), ("S-03", "Y", 2.5),
    ("S-04", "Y", 3.0), ("S-05", "Y", 3.5), ("S-06", "X", 2.0)])
  con.executemany("INSERT INTO lots VALUES (?,?)", STD_LOTS)
  con.commit(); con.close()
  (d3 / "case.json").write_text('{"case_id": "selftest_a3c"}', encoding="utf-8")
  (d3 / "task.md").write_text("按 reactor 分组，统计 volt。\n", encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out"], d3)
  r = load_json(d3 / "out" / "result.json")
  check("A3c: task-named group not in lookup table -> needs_config", p.returncode == 2
    and r["status"] == "needs_config" and any("not a column of the lookup table" in e for e in r.get("errors", [])),
    (p.returncode, r.get("errors")))

def scenario_a4(tmp):
  # unit refusal: missing source unit / dimension mismatch -> needs_config
  d = Path(tmp) / "a4"
  d.mkdir(parents=True)
  con = sqlite3.connect(str(d / "m.db"))
  con.executescript("CREATE TABLE readings (lot_id TEXT, signal REAL);"
    "CREATE TABLE lots (lot_id TEXT, group_name TEXT);")
  con.executemany("INSERT INTO readings VALUES (?,?)", STD_READINGS)
  con.executemany("INSERT INTO lots VALUES (?,?)", STD_LOTS)
  con.commit(); con.close()
  (d / "case.json").write_text('{"case_id": "selftest_a4"}', encoding="utf-8")
  (d / "task.md").write_text("对 readings（lot_id, signal）与 lots（lot_id, group_name）对齐，"
    "根据 group_name 分组，统计 signal，换算为 mV。\n", encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out"], d)
  r = load_json(d / "out" / "result.json")
  tmpl = load_json(d / "out" / "config_template.json") if (d / "out" / "config_template.json").is_file() else {}
  check("A4: missing source unit with target unit -> needs_config", p.returncode == 2
    and r["status"] == "needs_config" and any("source unit could not be inferred" in e for e in r.get("errors", []))
    and tmpl.get("target_unit") == "mV" and tmpl.get("value") == "signal"
    and all(r.get(k) is None for k in ("cleaned", "summary", "report", "chart")), (p.returncode, r.get("errors"), tmpl.keys()))
  (d / "task.md").write_text("对 readings（lot_id, signal，单位 V）与 lots（lot_id, group_name）对齐，"
    "根据 group_name 分组，统计 signal，换算为 m。\n", encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out2"], d)
  r = load_json(d / "out2" / "result.json")
  check("A4: dimension mismatch -> needs_config (never factor=1)", p.returncode == 2
    and r["status"] == "needs_config" and any("incompatible unit dimensions (V vs m)" in e for e in r.get("errors", [])),
    (p.returncode, r.get("errors")))
  # explicit conversion_factor in --config makes the same input solvable
  (d / "cfg.json").write_text('{"source_unit": "V", "target_unit": "mV"}', encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out3", "--config", "cfg.json"], d)
  check("A4: --config source/target units resolve the conversion", p.returncode == 0, p.stderr[-200:])

def scenario_b1(tmp):
  d = Path(tmp) / "b1"
  d.mkdir(parents=True)
  lines = ["试样编号;反应釜;电压_mV;温度_°C",
    "W-01;α釜;10,5;23,2", "W-02;α釜;10,7;23,4", "W-03;α釜;10,3;",
    "W-04;β釜;12,1;25,0", "W-05;β釜;12,3;25,2", "W-06;β釜;12,5;25,4",
    "W-07;γ釜;14,2;27,1", "W-08;γ釜;14,4;27,3", "W-07;γ釜;14,2;27,1",
    "W-09;;15,0;29,0", "W-10;γ釜;abc;27,9"]
  (d / "data.csv").write_text("\n".join(lines) + "\n", encoding="gb18030", newline="")
  contract = {"clean_table": "data/clean.csv", "stats": {"type": "path", "value": "data/summary.csv"},
    "report_doc": "report.md", "plot": "figure.png", "audit_json": "evidence/audit.json",
    "script": "code/pipeline.py", "run_log": "logs/run.json", "bogus_unknown_key": "x.csv",
    "status": {"value": "complete"}}
  (d / "case.json").write_text(json.dumps({"case_id": "selftest_b1", "output_contract": contract},
    ensure_ascii=False), encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out"], d)
  check("B1: exit code 0", p.returncode == 0, p.stderr[-300:])
  r = load_json(d / "out" / "result.json")
  check("B1: raw contract keys mirrored", r.get("clean_table") == "data/clean.csv"
    and r.get("stats") == "data/summary.csv" and r.get("audit_json") == "evidence/audit.json"
    and r.get("run_log") == "logs/run.json" and r.get("script") == "code/pipeline.py", r)
  check("B1: unknown contract key not silently ignored", r.get("bogus_unknown_key") is None
    and any("bogus_unknown_key" in w for w in r.get("warnings", [])), r.get("warnings"))
  check("B1: custom success word drives result.status", r["status"] == "complete"
    and load_json(d / "out" / "logs" / "run.json")["status"] == "complete", r.get("status"))
  check("B1: result keys complete and every listed path exists",
    not result_key_problems(r, "selftest_b1", allowed_status=("complete",))
    and not result_path_problems(d / "out", r), (result_key_problems(r, "selftest_b1", ("complete",)), result_path_problems(d / "out", r)))
  check("B1: no absolute temp path leaks into outputs", not abs_leaks(tmp, d / "out"), abs_leaks(tmp, d / "out"))
  summ = csv_rows(d / "out" / "data" / "summary.csv")
  rows = {r[0]: r for r in summ[1:]}
  gold = {"α釜": (3, 10.5, 0.2), "β釜": (3, 12.3, 0.2), "γ釜": (2, 14.3, 0.14142135623730951)}
  ok = set(rows) == set(gold)
  for g, (n, m, sd) in gold.items():
    row = rows.get(g)
    ok = ok and row and int(row[1]) == n and close(row[2], m, 1e-9) and close(row[3], sd, 1e-9)
  check("B1: group stats match golden (decimal comma, GB18030)", ok, summ)
  clean = csv_rows(d / "out" / "data" / "clean.csv")
  crows = {r[0]: r for r in clean[1:]}
  check("B1: clean.csv deduped (10 rows), analysis column dot-normalized, others verbatim",
    len(clean) == 11 and clean[0] == ["试样编号", "反应釜", "电压_mV", "温度_°C"]
    and close(crows["W-01"][2], 10.5, 1e-12) and crows["W-01"][3] == "23,2"
    and crows["W-03"][3] == "" and crows["W-10"][2] == "abc" and crows["W-09"][1] == "", clean[:3])
  a = load_json(d / "out" / "evidence" / "audit.json")
  check("B1: ID-like column excluded from group detection", a["analysis_schema"]["group"] == "反应釜"
    and "试样编号" in a["analysis_schema"].get("id_like_columns", []), a["analysis_schema"])
  check("B1: audit checks all pass", checks_all_pass(a), a.get("checks"))
  w = a.get("welch")
  F, df2 = welch_anova_golden([[10.5, 10.7, 10.3], [12.1, 12.3, 12.5], [14.2, 14.4]])
  check("B1: Welch ANOVA F/df2/p match independent golden", w and close(w["F"], F, 1e-9)
    and close(w["df2"], df2, 1e-9) and close(w["p"], 0.00033048261197571733, 1e-8), (w, F, df2))
  rep = Path(d / "out" / "report.md").read_text(encoding="utf-8")
  check("B1: report carries environment summary and summary numbers", "Python" in rep and "matplotlib" in rep
    and "10.50000000" in rep, rep[:200])
  lim_sec = rep.split("## Limitations")[-1].split("##")[0]
  check("B1: report Limitations section non-empty", "- " in lim_sec and r["limitations"][0] in rep, lim_sec[:200])
  check("B1: clean.csv format note recorded", "decimal commas" in json.dumps(a, ensure_ascii=False), a.get("clean_csv_format"))

def scenario_b2(tmp):
  d = Path(tmp) / "b2"
  d.mkdir(parents=True)
  db = d / "材料.db"
  con = sqlite3.connect(str(db))
  con.execute("CREATE TABLE 材料表 (样本 TEXT, 温度 REAL, 浓度 REAL, 产率 REAL)")
  data = [("M-01", 20.0, 1.0, 10.2), ("M-02", 21.0, 1.6, 10.8), ("M-03", 22.0, 2.0, 11.6),
    ("M-04", 23.0, 2.8, 12.0), ("M-05", 24.0, 3.0, 13.1)]
  con.executemany("INSERT INTO 材料表 VALUES (?,?,?,?)", data)
  con.commit()
  con.close()
  (d / "case.json").write_text(json.dumps({"case_id": "selftest_b2"}, ensure_ascii=False), encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out", "--target", "产率"], d)
  check("B2: exit code 0", p.returncode == 0, p.stderr[-300:])
  r = load_json(d / "out" / "result.json")
  check("B2: result keys complete, paths exist, no abs leaks", not result_key_problems(r, "selftest_b2")
    and not result_path_problems(d / "out", r) and not abs_leaks(tmp, d / "out"))
  check("B2: input sha256 recorded and unchanged", r["inputs"]["sha256"] == sha256_file(db) and sha256_file(db) == r["inputs"]["sha256"])
  a = load_json(d / "out" / "audit.json")
  check("B2: ID-like column not picked as group (5-row table)", a["analysis_schema"]["group"] is None
    and a["analysis_schema"].get("id_like_columns") == ["样本"], a["analysis_schema"])
  reg = a.get("regression")
  X = [[1.0, r[1], r[2]] for r in data]
  y = [r[3] for r in data]
  beta = ols_golden(X, y)
  ok = reg and not reg.get("singular")
  for t, b in zip(reg.get("terms", []), beta):
    ok = ok and close(t["coef"], b, 1e-9)
  check("B2: OLS coefficients match independent golden", ok, (reg, beta))
  summ = csv_rows(d / "out" / "summary.csv")
  cols = {r[0]: r for r in summ[1:]}
  m, sd = mean_sd([r[1] for r in data])
  check("B2: column-level stats for all numeric columns", set(cols) == {"温度", "浓度", "产率"}
    and close(cols["温度"][2], m, 1e-9) and close(cols["温度"][3], sd, 1e-9), summ)
  lim = " ".join(r["limitations"])
  check("B2: ID exclusion stated in limitations", "样本" in lim and "ID" in lim, lim[:300])

def scenario_b3(tmp):
  # full single-table CSV chain: profile -> clean -> stats -> chart -> report
  d = Path(tmp) / "b3"
  d.mkdir(parents=True)
  lines = ["reactor,run_id,yield_g,temperature",
    "R1,A1,71.2,23.1", "R1,A2,73.5,23.4", "R2,A3,68.0,25.0", "R2,A4,66.4,25.2",
    "R2,A5,69.1,25.6", "R3,A6,74.0,27.1", "R3,A7,75.5,27.3", "R1,A2,73.5,23.4",
    "R3,A8,,27.5", "R3,A9,abc,27.6"]
  (d / "data.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
  (d / "task.md").write_text("按 reactor 分组，统计 yield_g 的均值并出图。\n", encoding="utf-8")
  (d / "case.json").write_text('{"case_id": "selftest_b3"}', encoding="utf-8")
  p1 = run_pipe(["--case", "case.json", "--out", "out1"], d)
  check("B3: exit code 0", p1.returncode == 0, p1.stderr[-300:])
  r = load_json(d / "out1" / "result.json")
  a = load_json(d / "out1" / "audit.json")
  check("B3: status ok (or partial without matplotlib)", (r["status"] == "ok" and r["chart"] == "figure.png")
    or (r["status"] == "partial" and r["chart"] is None), (r["status"], r["chart"]))
  check("B3: result keys complete, every listed path exists", not result_key_problems(r, "selftest_b3")
    and not result_path_problems(d / "out1", r), (result_key_problems(r, "selftest_b3"), result_path_problems(d / "out1", r)))
  check("B3: no absolute temp path leaks into outputs", not abs_leaks(tmp, d / "out1"), abs_leaks(tmp, d / "out1"))
  prof = a["profile"]
  check("B3: profile rows/duplicates/missing", prof["rows_raw"] == 10 and prof["rows_clean"] == 9
    and prof["duplicate_row_indices"] == [8] and prof["columns"] == ["reactor", "run_id", "yield_g", "temperature"]
    and prof["columns_detail"]["yield_g"]["missing"] == 1, prof.get("duplicate_row_indices"))
  sch = a["analysis_schema"]
  check("B3: task-text group/value columns win, ID column not chosen", sch["group"] == "reactor"
    and sch["value"] == "yield_g" and sch["group_from_task_text"] and sch["value_from_task_text"]
    and "run_id" not in (sch["group"], sch["value"]), sch)
  clean = csv_rows(d / "out1" / "clean.csv")
  crow = {x[1]: x for x in clean[1:]}
  check("B3: clean.csv deduped, value normalized, missing/non-numeric kept verbatim",
    len(clean) == 10 and clean[0] == ["reactor", "run_id", "yield_g", "temperature"]
    and Decimal(crow["A3"][2]) == Decimal("68") and Decimal(crow["A1"][2]) == Decimal("71.2")
    and crow["A8"][2] == "" and crow["A9"][2] == "abc" and crow["A1"][3] == "23.1", clean[:3])
  summ = csv_rows(d / "out1" / "summary.csv")
  check("B3: summary header is the full 8-column stat set",
    summ[0] == ["reactor", "n", "mean", "sd", "median", "min", "max", "iqr"], summ[0])
  rows = {x[0]: x for x in summ[1:]}
  gold = {"R1": (2, 72.35, 1.6263455967290593), "R2": (3, 67.83333333333333, 1.3576941236277478),
    "R3": (2, 74.75, 1.0606601717798212)}
  ok = [x[0] for x in summ[1:]] == ["R1", "R2", "R3"]
  for g, (n, m, sd) in gold.items():
    row = rows.get(g)
    ok = ok and row and int(row[1]) == n and close(row[2], m, 1e-9) and close(row[3], sd, 1e-9)
  ok = ok and close(rows["R1"][4], 72.35, 1e-9) and close(rows["R1"][5], 71.2, 1e-9) \
    and close(rows["R1"][6], 73.5, 1e-9) and close(rows["R1"][7], 1.15, 1e-9)
  check("B3: group n/mean/sd/median/min/max/IQR match golden", ok, summ)
  w = a.get("welch")
  check("B3: Welch ANOVA F/df2/p match scipy-verified golden", w and w.get("test") == "welch_anova"
    and close(w["F"], 15.880658431391989, 1e-9) and close(w["df2"], 2.2539898011147756, 1e-9)
    and close(w["p"], 0.046944618747262662, 1e-8), w)
  corr = a.get("correlation")
  ok = corr and corr["columns"] == ["yield_g", "temperature"]
  if ok:
    i, j = corr["columns"].index("yield_g"), corr["columns"].index("temperature")
    r_gold = pearson_golden([71.2, 73.5, 68.0, 66.4, 69.1, 74.0, 75.5], [23.1, 23.4, 25.0, 25.2, 25.6, 27.1, 27.3])
    ok = abs(corr["r"][i][j] - r_gold) < 1e-6 and corr["n"][i][j] == 7  # audit rounds r to 6 decimals
  check("B3: Pearson r on pairwise complete rows matches golden", ok, corr)
  check("B3: audit checks all pass", checks_all_pass(a), a.get("checks"))
  if r["chart"] is not None:
    png = (d / "out1" / r["chart"]).read_bytes()
    fd = a.get("figure_data") or {}
    check("B3: figure.png is a real PNG whose data matches summary",
      png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 500 and fd.get("labels") == ["R1", "R2", "R3"]
      and all(close(m, rows[l][2], 1e-12) for l, m in zip(fd.get("labels", []), fd.get("means", []))), fd)
  else:
    check("B3: missing chart is reported honestly (figure_error + partial)",
      r["status"] == "partial" and bool(a.get("figure_error")), a.get("figure_error"))
  rep = (d / "out1" / "report.md").read_text(encoding="utf-8")
  lim_sec = rep.split("## Limitations")[-1].split("##")[0]
  check("B3: report numbers match summary and Limitations is non-empty", "72.35000000" in rep
    and "67.83333333" in rep and "Welch" in rep and "- " in lim_sec and r["limitations"][0] in rep, rep[:300])
  # determinism (core outputs incl. figure.png when present)
  p2 = run_pipe(["--case", "case.json", "--out", "out2"], d)
  files = ["clean.csv", "summary.csv", "audit.json", "report.md", "result.json", "input_snapshot.csv", "pipeline.py"]
  if (d / "out1" / "figure.png").is_file() and (d / "out2" / "figure.png").is_file():
    files.append("figure.png")
  diff = [f for f in files if (d / "out1" / f).read_bytes() != (d / "out2" / f).read_bytes()]
  check("B3: re-run core outputs byte-identical (timestamps only in run.json)", p2.returncode == 0 and not diff, diff)

def scenario_b4(tmp):
  # task text outranks heuristics; Chinese without spaces; missing named column; weak "by"
  d = Path(tmp) / "b4"
  d.mkdir(parents=True)
  (d / "data.csv").write_text("batch,reactor,yield_pct\nB1,R1,71.2\nB1,R2,73.5\nB2,R1,68.0\nB2,R2,66.4\nB2,R3,69.1\n", encoding="utf-8")
  (d / "case.json").write_text('{"case_id": "selftest_b4"}', encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out"], d)
  r = load_json(d / "out" / "result.json")
  tmpl = load_json(d / "out" / "config_template.json") if (d / "out" / "config_template.json").is_file() else {}
  check("B4: two tied text columns without task text -> needs_config", p.returncode == 2
    and r["status"] == "needs_config" and sorted(tmpl.get("group", [])) == ["batch", "reactor"], (p.returncode, tmpl.get("group")))
  (d / "task.md").write_text("按 reactor 分组，统计 yield_pct。\n", encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out_t"], d)
  r = load_json(d / "out_t" / "result.json")
  a = load_json(d / "out_t" / "audit.json")
  sch = a["analysis_schema"]
  check("B4: task text picks reactor over the tied batch column", p.returncode == 0 and sch["group"] == "reactor"
    and sch["value"] == "yield_pct" and sch["group_from_task_text"] and sch["value_from_task_text"], (p.returncode, sch))
  w = a.get("welch")
  check("B4: Welch t/df/p match scipy-verified golden", w and w.get("test") == "welch_t"
    and close(w["t"], -0.08988405098569903, 1e-9) and close(w["df"], 1.3901688483222228, 1e-9)
    and close(w["p"], 0.9395724882352916, 1e-8), w)
  # --group resolves the same tie
  (d / "task.md").unlink()
  p = run_pipe(["--case", "case.json", "--out", "out_g", "--group", "reactor"], d)
  a = load_json(d / "out_g" / "audit.json")
  check("B4: --group resolves the tie in mode B", p.returncode == 0 and a["analysis_schema"]["group"] == "reactor",
    (p.returncode, a.get("analysis_schema")))
  # task-named missing column -> needs_config (no heuristic substitute)
  (d / "task.md").write_text("按 missing_col 分组，统计 yield_pct。\n", encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out_m"], d)
  r = load_json(d / "out_m" / "result.json")
  check("B4: task-named missing group column -> needs_config", p.returncode == 2 and r["status"] == "needs_config"
    and any("missing_col" in e for e in r.get("errors", [])), (p.returncode, r.get("errors")))
  # weak "by" phrase naming a non-column must NOT trigger the hard refusal
  d2 = Path(tmp) / "b4b"
  d2.mkdir(parents=True)
  (d2 / "data.csv").write_text("g,v\nA,1.5\nA,2.5\nB,3.5\nB,4.5\n", encoding="utf-8")
  (d2 / "case.json").write_text('{"case_id": "selftest_b4b"}', encoding="utf-8")
  (d2 / "task.md").write_text("Remove outliers by IQR rule, then summarise the table.\n", encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out"], d2)
  r = load_json(d2 / "out" / "result.json")
  a = load_json(d2 / "out" / "audit.json")
  check("B4: weak 'by IQR' phrase does not hard-refuse; heuristic group still found", p.returncode == 0
    and r["status"] in ("ok", "partial") and a["analysis_schema"]["group"] == "g", (p.returncode, r.get("errors")))
  # Chinese task text written without spaces
  d3 = Path(tmp) / "b4c"
  d3.mkdir(parents=True)
  (d3 / "data.csv").write_text("反应釜,试样,电压_mV,温度\nA1,S1,10.5,23\nA1,S2,10.7,23\nB1,S3,12.1,25\nB1,S4,12.3,25\nB1,S5,12.5,25\n", encoding="utf-8")
  (d3 / "task.md").write_text("按反应釜分组，统计电压_mV的均值。\n", encoding="utf-8")
  (d3 / "case.json").write_text('{"case_id": "selftest_b4c"}', encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out"], d3)
  a = load_json(d3 / "out" / "audit.json")
  sch = a["analysis_schema"]
  check("B4: Chinese task text without spaces resolves group and value columns", p.returncode == 0
    and sch["group"] == "反应釜" and sch["value"] == "电压_mV"
    and sch["group_from_task_text"] and sch["value_from_task_text"], sch)

def scenario_b5(tmp):
  # UTF-16 (BOM) tab-separated CSV + --input directory auto-discovery
  d = Path(tmp) / "b5"
  d.mkdir(parents=True)
  (d / "data.csv").write_bytes("group\tvalue\nA\t1.5\nA\t2.5\nB\t3.5\nB\t4.5\n".encode("utf-16"))
  (d / "case.json").write_text('{"case_id": "selftest_b5"}', encoding="utf-8")
  p = run_pipe(["--input", str(d), "--out", str(d / "out")], Path(tmp))
  r = load_json(d / "out" / "result.json")
  a = load_json(d / "out" / "audit.json")
  summ = csv_rows(d / "out" / "summary.csv")
  rows = {x[0]: x for x in summ[1:]}
  check("B5: UTF-16 tab CSV via --input dir auto-discovery", p.returncode == 0 and r["status"] in ("ok", "partial")
    and a["csv_format"] == {"delimiter": "'\\t'", "encoding": "utf-16"}
    and a["analysis_schema"]["group"] == "group" and a["analysis_schema"]["value"] == "value", (p.returncode, a.get("csv_format"), a.get("analysis_schema")))
  check("B5: summary golden (A mean 2.0, B mean 4.0)", set(rows) == {"A", "B"} and close(rows["A"][2], 2.0, 1e-9)
    and close(rows["A"][3], 0.7071067811865476, 1e-9) and close(rows["B"][2], 4.0, 1e-9), summ)
  # --input pointing directly at the CSV file
  d2 = Path(tmp) / "b5b"
  d2.mkdir(parents=True)
  (d2 / "tab.csv").write_text("g,v\nA,1.5\nA,2.5\nB,3.5\nB,4.5\n", encoding="utf-8")
  p = run_pipe(["--input", "tab.csv", "--out", "out"], d2)
  r = load_json(d2 / "out" / "result.json")
  check("B5b: --input <csv file> works and derives case_id", p.returncode == 0 and r["case_id"] == "tab"
    and r["inputs"]["file"] == "tab.csv", (p.returncode, r.get("case_id")))

def scenario_c(tmp):
  # C1: invalid (truncated) case.json must still produce a valid failed result.json
  d = Path(tmp) / "c1"
  d.mkdir(parents=True)
  (d / "case.json").write_text('{"case_id": "broken", "output_contract": {', encoding="utf-8")
  (d / "data.csv").write_text("g,v\nA,1\nB,2\n", encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out"], d)
  rj = d / "out" / "result.json"
  ok = p.returncode == 1 and rj.is_file()
  r = load_json(rj) if ok else {}
  check("C1: invalid case.json -> exit 1 + valid result.json", ok and r.get("status") == "failed"
    and r.get("case_id") == "broken" and any("invalid case.json" in e for e in r.get("errors", []))
    and all(r.get(k) is None for k in ("cleaned", "summary", "report", "chart"))
    and all(r.get(k) is None or (d / "out" / r[k]).is_file() for k in ("code", "audit", "log"))
    and "Traceback" not in p.stderr, (p.returncode, r, p.stderr[-200:]))
  # C2: two equally-scoring candidate group columns -> needs_config, no silent guess
  d = Path(tmp) / "c2"
  d.mkdir(parents=True)
  (d / "data.csv").write_text("label1,label2,val\na,a,1\na,b,2\nb,a,3\nb,b,4\na,a,5\n", encoding="utf-8")
  (d / "case.json").write_text('{"case_id": "tie"}', encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out"], d)
  r = load_json(d / "out" / "result.json") if (d / "out" / "result.json").is_file() else {}
  tmpl = load_json(d / "out" / "config_template.json") if (d / "out" / "config_template.json").is_file() else {}
  check("C2: tied group columns -> needs_config + template", p.returncode == 2 and r.get("status") == "needs_config"
    and sorted(tmpl.get("group", [])) == ["label1", "label2"]
    and any(c.get("samples") for c in tmpl.get("candidates", []))
    and all(r.get(k) is None for k in ("cleaned", "summary", "report", "chart")), (p.returncode, r.get("status"), tmpl))
  # C3: configured --group column that does not exist
  d = Path(tmp) / "c3"
  d.mkdir(parents=True)
  (d / "data.csv").write_text("g,v\nA,1\nB,2\nA,3\n", encoding="utf-8")
  (d / "case.json").write_text('{"case_id": "badgroup"}', encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out", "--group", "nonexistent"], d)
  r = load_json(d / "out" / "result.json") if (d / "out" / "result.json").is_file() else {}
  check("C3: clear message for missing configured group column", p.returncode == 1
    and r.get("status") == "failed"
    and any("configured group column not found: nonexistent (available: g, v)" in e for e in r.get("errors", [])), r.get("errors"))
  # C4: empty CSV (header only)
  d = Path(tmp) / "c4"
  d.mkdir(parents=True)
  (d / "data.csv").write_text("g,v\n", encoding="utf-8")
  (d / "case.json").write_text('{"case_id": "empty"}', encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out"], d)
  r = load_json(d / "out" / "result.json") if (d / "out" / "result.json").is_file() else {}
  check("C4: empty CSV -> failed with valid result.json", p.returncode == 1 and r.get("status") == "failed", r)
  # C5: corrupt SQLite file
  d = Path(tmp) / "c5"
  d.mkdir(parents=True)
  (d / "bad.db").write_bytes(b"this is definitely not a sqlite database" * 10)
  (d / "case.json").write_text('{"case_id": "corrupt"}', encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out"], d)
  r = load_json(d / "out" / "result.json") if (d / "out" / "result.json").is_file() else {}
  check("C5: corrupt SQLite -> failed with valid result.json", p.returncode == 1
    and r.get("status") == "failed" and "Traceback" not in p.stderr, (p.returncode, r.get("status")))
  # C6: no data file at all
  d = Path(tmp) / "c6"
  d.mkdir(parents=True)
  (d / "case.json").write_text('{"case_id": "nodata"}', encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out"], d)
  r = load_json(d / "out" / "result.json") if (d / "out" / "result.json").is_file() else {}
  check("C6: no input data -> failed with valid result.json", p.returncode == 1 and r.get("status") == "failed", r)
  # C7: stub matplotlib whose use() raises AttributeError -> honest degradation
  d = Path(tmp) / "c7"
  (d / "stub").mkdir(parents=True)
  (d / "stub" / "matplotlib.py").write_text(
    "def use(*a, **k):\n    raise AttributeError('stub boom')\n", encoding="utf-8")
  (d / "data.csv").write_text("g,v\nA,1\nA,2\nB,3\nB,4\n", encoding="utf-8")
  (d / "case.json").write_text('{"case_id": "stubmpl"}', encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out"], d, env_extra={"PYTHONPATH": str(d / "stub")})
  r = load_json(d / "out" / "result.json") if (d / "out" / "result.json").is_file() else {}
  check("C7: stub matplotlib raising AttributeError -> partial, chart null", p.returncode == 0
    and r.get("status") == "partial" and r.get("chart") is None
    and (d / "out" / "clean.csv").is_file() and "Traceback" not in p.stderr, (p.returncode, r.get("status")))
  # C8: task text names a group column that does not exist -> needs_config, no heuristic substitute
  d = Path(tmp) / "c8"
  d.mkdir(parents=True)
  (d / "data.csv").write_text("g,v\nA,1\nA,2\nB,3\nB,4\n", encoding="utf-8")
  (d / "case.json").write_text('{"case_id": "grpmissing"}', encoding="utf-8")
  (d / "task.md").write_text("根据 reactor 分组统计。\n", encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out"], d)
  r = load_json(d / "out" / "result.json") if (d / "out" / "result.json").is_file() else {}
  check("C8: task-named missing group column -> needs_config (no silent substitute)", p.returncode == 2
    and r.get("status") == "needs_config" and any("reactor" in e for e in r.get("errors", [])), (p.returncode, r.get("errors")))
  # C9: 0-row SQLite table -> failed (message names the table, not just the file)
  d = Path(tmp) / "c9"
  d.mkdir(parents=True)
  con = sqlite3.connect(str(d / "empty.db"))
  con.executescript("CREATE TABLE only_one (g TEXT, v REAL);")
  con.commit(); con.close()
  (d / "case.json").write_text('{"case_id": "emptytable"}', encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out"], d)
  r = load_json(d / "out" / "result.json") if (d / "out" / "result.json").is_file() else {}
  check("C9: empty SQLite table -> failed, message names the table", p.returncode == 1
    and r.get("status") == "failed" and any("only_one" in e and "empty" in e for e in r.get("errors", [])),
    (p.returncode, r.get("errors")))
  # C10: 3-table SQLite -> needs_config exit 2
  d = Path(tmp) / "c10"
  d.mkdir(parents=True)
  con = sqlite3.connect(str(d / "three.db"))
  con.executescript("CREATE TABLE a (x TEXT); CREATE TABLE b (y TEXT); CREATE TABLE c (z TEXT);")
  con.commit(); con.close()
  (d / "case.json").write_text('{"case_id": "three"}', encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out"], d)
  r = load_json(d / "out" / "result.json") if (d / "out" / "result.json").is_file() else {}
  check("C10: 3-table DB -> needs_config exit 2 with table list", p.returncode == 2 and r.get("status") == "needs_config"
    and any("3 tables (a, b, c)" in e for e in r.get("errors", [])), (p.returncode, r.get("errors")))
  # C11: invalid --config JSON -> failed, valid result.json
  d = Path(tmp) / "c11"
  d.mkdir(parents=True)
  (d / "data.csv").write_text("g,v\nA,1.5\nA,2.5\nB,3.5\nB,4.5\n", encoding="utf-8")
  (d / "case.json").write_text('{"case_id": "badcfg"}', encoding="utf-8")
  (d / "cfg.json").write_text("{not json", encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out", "--config", "cfg.json"], d)
  r = load_json(d / "out" / "result.json") if (d / "out" / "result.json").is_file() else {}
  check("C11: invalid --config -> failed with valid result.json", p.returncode == 1 and r.get("status") == "failed"
    and any("config file could not be read" in e for e in r.get("errors", [])) and "Traceback" not in p.stderr,
    (p.returncode, r.get("errors")))
  # C12: --value / --target naming missing columns -> failed with available list
  p = run_pipe(["--case", "case.json", "--out", "out_v", "--value", "nope"], d)
  r = load_json(d / "out_v" / "result.json")
  ok_v = p.returncode == 1 and r.get("status") == "failed" and any(
    "configured value column not found: nope (available: g, v)" in e for e in r.get("errors", []))
  p = run_pipe(["--case", "case.json", "--out", "out_t", "--target", "nope"], d)
  r = load_json(d / "out_t" / "result.json")
  ok_t = p.returncode == 1 and r.get("status") == "failed" and any(
    "configured target column not found: nope (available: g, v)" in e for e in r.get("errors", []))
  check("C12: missing --value / --target columns -> failed with available columns", ok_v and ok_t, (r.get("errors"),))
  # C13: --target column with no numeric values -> honest skip, no crash
  d = Path(tmp) / "c13"
  d.mkdir(parents=True)
  (d / "data.csv").write_text("g,a,b,y\nA,1,2,\nA,2,3,\nB,3,4,\nB,4,5,\nB,5,6,\n", encoding="utf-8")
  (d / "case.json").write_text('{"case_id": "targetempty"}', encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out", "--target", "y"], d)
  r = load_json(d / "out" / "result.json") if (d / "out" / "result.json").is_file() else {}
  a = load_json(d / "out" / "audit.json") if (d / "out" / "audit.json").is_file() else {}
  check("C13: --target with no numeric rows -> skipped honestly, exit 0, no IndexError", p.returncode == 0
    and r.get("status") in ("ok", "partial") and a.get("regression") is None
    and any("Regression skipped" in x for x in r.get("limitations", [])) and "Traceback" not in p.stderr
    and not r.get("errors"), (p.returncode, r.get("errors"), r.get("limitations")))
  # C14: unsafe output_contract paths are refused, default paths written and reported truthfully
  d = Path(tmp) / "c14"
  d.mkdir(parents=True)
  (d / "data.csv").write_text("g,v\nA,1.5\nA,2.5\nB,3.5\nB,4.5\n", encoding="utf-8")
  (d / "case.json").write_text(json.dumps({"case_id": "unsafe", "output_contract": {
    "cleaned": "/abs/clean.csv", "summary": "../escape.csv", "report": "report.md"}}), encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out"], d)
  r = load_json(d / "out" / "result.json") if (d / "out" / "result.json").is_file() else {}
  w = " ".join(r.get("warnings", []))
  check("C14: absolute/escaping contract paths refused, default paths written and reported",
    p.returncode == 0 and r.get("cleaned") == "clean.csv" and r.get("summary") == "summary.csv"
    and (d / "out" / "clean.csv").is_file() and (d / "out" / "summary.csv").is_file()
    and "/abs/clean.csv" in w and "../escape.csv" in w and not (d / "escape.csv").exists()
    and not (Path(tmp) / "escape.csv").exists(), (p.returncode, r.get("cleaned"), r.get("warnings")))
  # C15: conflicting contract aliases -> failed, fallback result.json still mirrors contract keys
  d = Path(tmp) / "c15"
  d.mkdir(parents=True)
  (d / "data.csv").write_text("g,v\nA,1.5\nA,2.5\nB,3.5\nB,4.5\n", encoding="utf-8")
  (d / "case.json").write_text(json.dumps({"case_id": "collide", "output_contract": {"clean": "a.csv", "clean_table": "b.csv"}}), encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out"], d)
  r = load_json(d / "out" / "result.json") if (d / "out" / "result.json").is_file() else {}
  check("C15: colliding contract aliases -> failed, raw contract keys still mirrored as null",
    p.returncode == 1 and r.get("status") == "failed" and r.get("case_id") == "collide"
    and "clean" in r and "clean_table" in r and r.get("clean") is None and r.get("clean_table") is None
    and "Traceback" not in p.stderr, (p.returncode, r))
  # C16: invalid --repeat-policy value rejected by argparse (exit 2, no result.json)
  d = Path(tmp) / "c16"
  d.mkdir(parents=True)
  (d / "data.csv").write_text("g,v\nA,1.5\nA,2.5\nB,3.5\nB,4.5\n", encoding="utf-8")
  (d / "case.json").write_text('{"case_id": "badpolicy"}', encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out", "--repeat-policy", "median"], d)
  check("C16: invalid --repeat-policy rejected by argparse (exit 2, no result.json)", p.returncode == 2
    and not (d / "out" / "result.json").exists() and "invalid choice" in p.stderr.lower(), (p.returncode, p.stderr[-120:]))

def steps_records(outdir):
  p = Path(outdir) / "steps.jsonl"
  if not p.is_file(): return []
  recs = []
  for line in p.read_text(encoding="utf-8").splitlines():
    if line.strip():
      try: recs.append(json.loads(line))
      except Exception: pass
  return recs

def steps_problems(outdir, recs):
  """Structural + on-disk SHA-256 checks for every steps.jsonl record."""
  probs = []
  for r in recs:
    step = r.get("step")
    for k in ("step", "mode", "status", "cmd", "input_sha256", "inputs", "outputs", "metrics", "error", "elapsed_sec"):
      if k not in r: probs.append("%s missing %s" % (step, k))
    if not (isinstance(r.get("input_sha256"), str) and len(r.get("input_sha256", "")) == 64):
      probs.append("%s bad input_sha256" % step)
    if not isinstance(r.get("elapsed_sec"), (int, float)) or r.get("elapsed_sec", -1) < 0:
      probs.append("%s bad elapsed_sec" % step)
    if r.get("status") == "ok" and r.get("error") is not None: probs.append("%s ok with error" % step)
    for io in list(r.get("inputs") or []) + list(r.get("outputs") or []):
      if not io.get("path") or not (isinstance(io.get("sha256"), str) and len(io.get("sha256", "")) == 64):
        probs.append("%s bad io entry %r" % (step, io))
    for o in r.get("outputs") or []:
      fp = Path(outdir) / str(o.get("path"))
      if not fp.is_file(): probs.append("%s missing output %s" % (step, o.get("path")))
      elif sha256_file(fp) != o.get("sha256"): probs.append("%s output sha mismatch %s" % (step, o.get("path")))
  return probs

def step_by_name(recs, name):
  return next((r for r in recs if r.get("step") == name), {})

def scenario_d(tmp):
  # D1: mode A process ledger, before/after diagnosis, resume, verify
  d = Path(tmp) / "d_a"
  d.mkdir(parents=True)
  con = sqlite3.connect(str(d / "measure.db"))
  con.executescript("CREATE TABLE readings (lot_id TEXT, volt REAL);"
    "CREATE TABLE lots (lot_id TEXT, group_name TEXT);")
  reads = [("S-01", 1.0), ("S-02", 1.5), ("S-03", 2.5), ("S-04", 3.0), ("S-05", 3.5),
    ("S-06", 2.0), ("S-06", 2.4), ("S-04", 3.0), ("S-07", 4.0), ("S-08", None),
    ("S-09", "N/A"), ("S-10", 5.0), ("S-12", 6.0)]
  lots = [("S-01", "G1"), ("S-02", "G1"), ("S-03", "G1"), ("S-04", "G2"), ("S-05", "G2"),
    ("S-06", "G2"), ("S-07", "G3"), ("S-08", "G3"), ("S-09", "G3"), ("S-04", "G2"),
    ("S-11", "G4"), ("S-12", "G2"), ("S-12", "G5")]
  con.executemany("INSERT INTO readings VALUES (?,?)", reads)
  con.executemany("INSERT INTO lots VALUES (?,?)", lots)
  con.commit(); con.close()
  (d / "task.md").write_text("对 readings（lot_id, volt，单位 V）与 lots（lot_id, group_name）对齐，"
    "根据 group_name 分组，统计 volt，换算为 mV。\n", encoding="utf-8")
  (d / "case.json").write_text('{"case_id": "selftest_d1"}', encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out1"], d)
  r1 = load_json(d / "out1" / "result.json")
  recs = steps_records(d / "out1")
  check("D1: steps.jsonl records every stage in order", p.returncode == 0
    and [x.get("step") for x in recs] == ["dispatch", "load_input", "align_clean", "summary", "chart", "report"]
    and all(x.get("status") == "ok" for x in recs), [(x.get("step"), x.get("status")) for x in recs])
  probs = steps_problems(d / "out1", recs)
  check("D1: every step has input/output SHA-256, command, timing and existing outputs", not probs
    and all("--case case.json" in x.get("cmd", "") and "--out out1" in x.get("cmd", "")
      and str(tmp) not in x.get("cmd", "") for x in recs), probs[:4])
  li, ac, sm = step_by_name(recs, "load_input"), step_by_name(recs, "align_clean"), step_by_name(recs, "summary")
  ra = (li.get("metrics") or {}).get("diagnosis", {}).get("raw_data_issues") or {}
  check("D1: load_input records raw-data issues before any rule",
    (li.get("metrics") or {}).get("diagnosis", {}).get("origin") == "raw_data"
    and ra.get("main_repeated_measurement_keys") == 1 and ra.get("lookup_key_conflicts") == 1
    and ra.get("main_exact_duplicate_groups") == 1 and ra.get("missing_value_cells") == 1
    and ra.get("non_numeric_value_cells") == 1, ra)
  mb, ma = (ac.get("metrics") or {}).get("before") or {}, (ac.get("metrics") or {}).get("after") or {}
  check("D1: align_clean before/after rows, cols, unique key, missing + origin",
    mb.get("rows") == 8 and ma.get("rows") == 6 and mb.get("cols") == 3 and ma.get("cols") == 3
    and mb.get("unique_key") == 8 and ma.get("unique_key") == 6
    and mb.get("missing_cells") == 1 and ma.get("missing_cells") == 0
    and (ac.get("metrics") or {}).get("diagnosis", {}).get("origin") == "step_rules"
    and (ac.get("metrics") or {}).get("diagnosis", {}).get("rows_removed") == 2, (mb, ma))
  sb, sa = (sm.get("metrics") or {}).get("before") or {}, (sm.get("metrics") or {}).get("after") or {}
  check("D1: summary before/after shape (6x3 -> 3x4) and origin step_rules",
    sb.get("rows") == 6 and sa.get("rows") == 3 and sb.get("cols") == 3 and sa.get("cols") == 4
    and (sm.get("metrics") or {}).get("diagnosis", {}).get("origin") == "step_rules", (sb, sa))
  a1 = load_json(d / "out1" / "audit.json")
  ck = load_json(d / "out1" / ".checkpoint.json") if (d / "out1" / ".checkpoint.json").is_file() else {}
  check("D1: result/audit expose the step ledger and checkpoint states",
    r1.get("steps_file") == "steps.jsonl"
    and [s.get("step") for s in r1.get("steps", [])] == [x.get("step") for x in recs]
    and [s.get("step") for s in a1.get("step_ledger", [])] == [x.get("step") for x in recs]
    and ck.get("case_id") == "selftest_d1" and ck.get("script_version") == r1.get("script_version")
    and [s.get("step") for s in ck.get("steps", [])]
      == ["load_input", "align_clean", "summary", "chart", "report"],
    (r1.get("steps_file"), [s.get("step") for s in ck.get("steps", [])]))
  rep = (d / "out1" / "report.md").read_text(encoding="utf-8")
  prov = a1.get("provenance") or []
  step_names = {x.get("step") for x in recs}
  check("D1: report has step ledger + provenance, every number maps to a real step/table",
    "## Step ledger (process evidence)" in rep and "## Number provenance" in rep and prov
    and all(x.get("step") in step_names and x.get("rows") is not None for x in prov)
    and any(x.get("number") == "mean(G1)" and x.get("step") == "summary" and x.get("rows") == 3 for x in prov), prov[:2])
  check("D1: no host path in steps.jsonl / run.json / audit.json",
    str(tmp) not in (d / "out1" / "steps.jsonl").read_text(encoding="utf-8")
    and str(tmp) not in (d / "out1" / "run.json").read_text(encoding="utf-8")
    and str(tmp) not in (d / "out1" / "audit.json").read_text(encoding="utf-8"))
  check("D1: final result replaced the early partial skeleton",
    "Early partial skeleton" not in " ".join(r1.get("limitations", [])))
  # --resume: all steps reused, byte-identical artifacts
  shutil.copytree(str(d / "out1"), str(d / "out2"))
  p = run_pipe(["--case", "case.json", "--out", "out2", "--resume"], d)
  run2 = load_json(d / "out2" / "run.json")
  recs2 = steps_records(d / "out2")
  check("D1: --resume reuses all completed steps (5 hits, no recompute)", p.returncode == 0
    and run2.get("resume") is True and run2.get("resume_hits") == 5
    and [x.get("step") for x in recs2 if x.get("status") == "reused"]
      == ["load_input", "align_clean", "summary", "chart", "report"],
    (run2.get("resume_hits"), [(x.get("step"), x.get("status")) for x in recs2]))
  core = [f for f in ("clean.csv", "summary.csv", "audit.json", "report.md", "result.json",
    "figure.png", "input_snapshot.sqlite", "sqlite_queries.sql")
    if f != "figure.png" or (d / "out1" / "figure.png").is_file()]
  diff = [f for f in core if not (d / "out2" / f).is_file()
    or (d / "out1" / f).read_bytes() != (d / "out2" / f).read_bytes()]
  check("D1: resumed run reproduces identical core artifacts", not diff, diff)
  # checkpoint from another script version is never reused
  cp = load_json(d / "out2" / ".checkpoint.json")
  cp["script_version"] = "0.0.0"
  (d / "out2" / ".checkpoint.json").write_text(json.dumps(cp, ensure_ascii=False), encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out2", "--resume"], d)
  run2b, recs2b = load_json(d / "out2" / "run.json"), steps_records(d / "out2")
  check("D1: checkpoint from another script version is never reused", p.returncode == 0
    and run2b.get("resume_hits") == 0 and all(x.get("status") == "ok" for x in recs2b),
    (run2b.get("resume_hits"), [(x.get("step"), x.get("status")) for x in recs2b]))
  # --verify pass
  p = run_pipe(["--case", "case.json", "--out", "out1", "--verify"], d)
  rv = load_json(d / "out1" / "result.json")
  vv = load_json(d / "out1" / "verify.json") if (d / "out1" / "verify.json").is_file() else {}
  checked_paths = [c.get("path") for c in vv.get("checked", [])]
  check("D1: --verify replays the chain and passes on reproducible artifacts", p.returncode == 0
    and vv.get("status") == "pass" and vv.get("mismatches") == [] and vv.get("steps_match") is True
    and (rv.get("verify") or {}).get("status") == "pass"
    and all(x in checked_paths for x in ("clean.csv", "summary.csv", "audit.json",
      "report.md", "result.json (verify/steps stripped)"))
    and any(str(c).startswith("steps.jsonl") for c in checked_paths),
    (p.returncode, vv.get("status"), vv.get("mismatches"), checked_paths))
  # --verify mismatch: a stale delivered artifact not reproduced by the replay
  shutil.copytree(str(d / "out1"), str(d / "out5"))
  (d / "out5" / "config_template.json").write_text('{"stale": true}\n', encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out5", "--verify"], d)
  rf = load_json(d / "out5" / "result.json")
  vf = load_json(d / "out5" / "verify.json") if (d / "out5" / "verify.json").is_file() else {}
  check("D1: --verify mismatch rewrites result as failed (stage=verify) and exits 1", p.returncode == 1
    and rf.get("status") == "failed" and rf.get("stage") == "verify"
    and "config_template.json" in (vf.get("mismatches") or [])
    and (rf.get("verify") or {}).get("status") == "fail"
    and any("verify replay mismatch" in e for e in rf.get("errors", [])),
    (p.returncode, rf.get("status"), rf.get("stage"), vf.get("mismatches")))
  # --resume after the input hash changes: step + downstream recompute
  con = sqlite3.connect(str(d / "measure.db"))
  con.execute("UPDATE readings SET volt = volt + 1.0 WHERE lot_id = 'S-01'")
  con.commit(); con.close()
  p = run_pipe(["--case", "case.json", "--out", "out2", "--resume"], d)
  run2c, recs2c = load_json(d / "out2" / "run.json"), steps_records(d / "out2")
  summ = csv_rows(d / "out2" / "summary.csv")
  rows = {x[0]: x for x in summ[1:]}
  check("D1: --resume recomputes downstream when the input hash changes", p.returncode == 0
    and run2c.get("resume_hits") == 0
    and all(x.get("status") == "ok" and x.get("reused") is False for x in recs2c)
    and rows.get("G1") is not None and close(rows["G1"][2], 2000.0, 1e-9),
    (run2c.get("resume_hits"), summ[:3]))
  # D2: mode B ledger, resume, verify
  d = Path(tmp) / "d_b"
  d.mkdir(parents=True)
  lines = ["reactor,run_id,yield_g,temperature",
    "R1,A1,71.2,23.1", "R1,A2,73.5,23.4", "R2,A3,68.0,25.0", "R2,A4,66.4,25.2",
    "R2,A5,69.1,25.6", "R3,A6,74.0,27.1", "R3,A7,75.5,27.3", "R1,A2,73.5,23.4",
    "R3,A8,,27.5", "R3,A9,abc,27.6"]
  (d / "data.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
  (d / "task.md").write_text("按 reactor 分组，统计 yield_g 的均值并出图。\n", encoding="utf-8")
  (d / "case.json").write_text('{"case_id": "selftest_d2"}', encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out1"], d)
  recs = steps_records(d / "out1")
  check("D2: mode B steps.jsonl covers the whole single-table chain", p.returncode == 0
    and [x.get("step") for x in recs] == ["dispatch", "load_input", "clean", "statistics", "chart", "report"]
    and all(x.get("status") == "ok" for x in recs), [(x.get("step"), x.get("status")) for x in recs])
  probs = steps_problems(d / "out1", recs)
  check("D2: mode B step records carry SHA-256, outputs and metrics", not probs, probs[:4])
  li, cl, stt = step_by_name(recs, "load_input"), step_by_name(recs, "clean"), step_by_name(recs, "statistics")
  lb, la = (li.get("metrics") or {}).get("before") or {}, (li.get("metrics") or {}).get("after") or {}
  ci = (li.get("metrics") or {}).get("diagnosis", {}).get("raw_data_issues") or {}
  check("D2: load_input distinguishes raw-data issues (duplicate row, missing cell)",
    lb.get("rows") == 10 and la.get("rows") == 9 and ci.get("duplicate_rows") == 1
    and ci.get("duplicate_row_indices") == [8] and ci.get("missing_cells") == 1
    and (li.get("metrics") or {}).get("diagnosis", {}).get("origin") == "step_rules", (lb, la, ci))
  cb, ca = (cl.get("metrics") or {}).get("before") or {}, (cl.get("metrics") or {}).get("after") or {}
  check("D2: clean records before/after rows, cols, key, missing (rows unchanged, missing kept)",
    cb.get("rows") == 9 and ca.get("rows") == 9 and cb.get("cols") == 4 and ca.get("cols") == 4
    and ca.get("missing_cells") == 1 and ca.get("unique_key") == 3
    and (cl.get("metrics") or {}).get("diagnosis", {}).get("origin") == "none", (cb, ca))
  sb, sa = (stt.get("metrics") or {}).get("before") or {}, (stt.get("metrics") or {}).get("after") or {}
  check("D2: statistics before/after shape (9x4 -> 3x8) and origin step_rules",
    sb.get("rows") == 9 and sa.get("rows") == 3 and sb.get("cols") == 4 and sa.get("cols") == 8
    and (stt.get("metrics") or {}).get("diagnosis", {}).get("origin") == "step_rules", (sb, sa))
  a1 = load_json(d / "out1" / "audit.json")
  names = {x.get("step") for x in recs}
  prov = a1.get("provenance") or []
  check("D2: provenance maps report numbers to clean.csv/statistics rows", bool(prov)
    and all(x.get("step") in names for x in prov)
    and any(x.get("number") == "mean(R1)" and x.get("step") == "statistics" and x.get("rows") == 2 for x in prov), prov[:2])
  check("D2: no host path in steps.jsonl", str(tmp) not in (d / "out1" / "steps.jsonl").read_text(encoding="utf-8"))
  shutil.copytree(str(d / "out1"), str(d / "out2"))
  p = run_pipe(["--case", "case.json", "--out", "out2", "--resume"], d)
  run2 = load_json(d / "out2" / "run.json")
  check("D2: mode B --resume reuses all steps", p.returncode == 0 and run2.get("resume_hits") == 5, run2.get("resume_hits"))
  p = run_pipe(["--case", "case.json", "--out", "out2", "--verify"], d)
  vv = load_json(d / "out2" / "verify.json") if (d / "out2" / "verify.json").is_file() else {}
  check("D2: mode B --verify replays and passes", p.returncode == 0 and vv.get("status") == "pass"
    and vv.get("steps_match") is True, (p.returncode, vv.get("status"), vv.get("mismatches")))
  # D3: early partial result.json skeleton, caught by stopping the run mid-analysis
  d = Path(tmp) / "d_skel"
  d.mkdir(parents=True)
  rows = ["g,v"] + ["G%d,%.1f" % (i % 5, (i % 97) / 10.0) for i in range(80000)]
  (d / "data.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
  (d / "case.json").write_text(json.dumps(
    {"case_id": "selftest_skel", "output_contract": {"clean_table": "cleaned/x.csv", "unknown_key": "y.csv"}},
    ensure_ascii=False), encoding="utf-8")
  env = dict(os.environ)
  env["PYTHONDONTWRITEBYTECODE"] = "1"
  proc = subprocess.Popen([sys.executable, "-B", str(PIPELINE), "--case", "case.json", "--out", "out"],
    cwd=str(d), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True, env=env)
  deadline, skel = time.time() + 20, None
  while time.time() < deadline:
    f = d / "out" / "result.json"
    if f.is_file():
      try:
        skel = json.loads(f.read_text(encoding="utf-8"))
        break
      except Exception:
        pass
    if proc.poll() is not None:
      break
    time.sleep(0.005)
  alive = proc.poll() is None
  if alive: proc.kill()
  proc.wait(timeout=20)
  check("D3: early partial result.json skeleton exists before analysis finishes",
    skel is not None and alive and skel.get("status") == "partial" and skel.get("steps") == []
    and skel.get("steps_file") == "steps.jsonl"
    and any("Early partial skeleton" in x for x in skel.get("limitations", []))
    and all(skel.get(k) is None for k in ("cleaned", "summary", "report", "chart"))
    and skel.get("clean_table") is None and skel.get("unknown_key") is None,
    (alive, skel and skel.get("status"), skel and skel.get("limitations")))
  # D4: early needs_config exit still records completed + failed steps and skips verify
  d = Path(tmp) / "d_err"
  d.mkdir(parents=True)
  con = sqlite3.connect(str(d / "three.db"))
  con.executescript("CREATE TABLE a (x TEXT); CREATE TABLE b (y TEXT); CREATE TABLE c (z TEXT);")
  con.commit(); con.close()
  (d / "case.json").write_text('{"case_id": "selftest_d_err"}', encoding="utf-8")
  p = run_pipe(["--case", "case.json", "--out", "out", "--verify"], d)
  r = load_json(d / "out" / "result.json") if (d / "out" / "result.json").is_file() else {}
  vj = load_json(d / "out" / "verify.json") if (d / "out" / "verify.json").is_file() else {}
  recs = steps_records(d / "out")
  failed = [x for x in recs if x.get("status") in ("failed", "needs_config")]
  check("D4: early needs_config exit lists completed + failed steps and skips verify", p.returncode == 2
    and r.get("status") == "needs_config" and [x.get("step") for x in recs][:1] == ["dispatch"]
    and len(failed) == 1 and "3 tables" in (failed[0].get("error") or "")
    and r.get("failed_step") == failed[0].get("step")
    and any(s.get("step") == "dispatch" and s.get("status") == "ok" for s in r.get("steps", []))
    and vj.get("status") == "skipped" and (r.get("verify") or {}).get("status") == "skipped"
    and "Traceback" not in p.stderr,
    (p.returncode, r.get("status"), recs, vj.get("status")))

def main():
  if not PIPELINE.is_file():
    print("pipeline.py not found next to selftest.py", file=sys.stderr)
    return 2
  before = dir_sha256(HERE)
  tmp = tempfile.mkdtemp(prefix="d4_selftest_")
  try:
    scenario_a(tmp)
    scenario_a2(tmp)
    scenario_a3(tmp)
    scenario_a4(tmp)
    scenario_b1(tmp)
    scenario_b2(tmp)
    scenario_b3(tmp)
    scenario_b4(tmp)
    scenario_b5(tmp)
    scenario_c(tmp)
    scenario_d(tmp)
  finally:
    shutil.rmtree(tmp, ignore_errors=True)
  after = dir_sha256(HERE)
  check("skill directory unchanged (sha256) and no __pycache__", before == after
    and not any("__pycache__" in k or k.endswith(".pyc") for k in after),
    [k for k in after if "__pycache__" in k or k.endswith(".pyc")] or [k for k in after if before.get(k) != after.get(k)])
  failed = [r for r in RESULTS if not r["passed"]]
  print("\n%d/%d checks passed in %.1fs" % (len(RESULTS) - len(failed), len(RESULTS), time.time() - T0))
  if failed:
    print("FAILED: " + ", ".join(r["name"] for r in failed))
    return 1
  return 0

if __name__ == "__main__":
  sys.exit(main())
