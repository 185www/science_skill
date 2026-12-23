#!/usr/bin/env python3
"""Self-test for the auditable-statistical-analysis skill.

Pure Python standard library; SciPy is optional and only used for an extra
cross-check that is skipped when unavailable. All fixtures are synthetic and
created under tempfile.mkdtemp(); nothing is written inside the skill folder
(verified by a before/after tree fingerprint, and every child process runs
with -B and PYTHONDONTWRITEBYTECODE=1 from a temporary working directory).

Exit code 0 = all checks passed, 1 = at least one check failed.
Run:  python -B selftest.py        (set D2_KEEP_TMP=1 to keep the temp folder)
"""
import sys

sys.dont_write_bytecode = True

import hashlib
import json
import math
import os
import shutil
import sqlite3
import subprocess
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent
PY = sys.executable
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
TOL = 1e-9

# ------------------------------------------------------------------ fixtures
PAIRED_CSV = "specimen,base,comp\n" + "".join(
    "S%d,%s,%s\n" % (i + 1, b, c) for i, (b, c) in enumerate(zip(
        ["10.1", "10.4", "10.2", "10.7", "10.0", "10.5", "10.3", "10.6"],
        ["10.9", "11.0", "11.5", "10.8", "11.2", "11.9", "10.6", "11.4"])))

A = [5.1, 4.8, 5.6, 5.0, 4.9, 5.3, 5.2, 4.7, 5.4, 5.5]
B = [6.2, 5.9, 6.8, 6.1, 6.0, 6.5, 6.3, 5.8, 6.6, 6.4]
C = [7.5, 8.0, 7.2, 7.8, 7.1, 7.9, 7.4, 7.7, 7.3, 7.6]
TWO_CSV = "specimen,group,value\n" + "".join(
    "A%d,ctrl,%s\n" % (i + 1, v) for i, v in enumerate(A)) + "".join(
    "B%d,drug,%s\n" % (i + 1, v) for i, v in enumerate(B))
THREE_CSV = TWO_CSV + "".join("C%d,high,%s\n" % (i + 1, v) for i, v in enumerate(C))

AT = [1.0, 2.0, 2.0, 3.5, 4.0, 5.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]
BT = [2.5, 3.0, 3.0, 4.5, 5.5, 6.5, 7.5, 8.5, 9.5, 10.5, 11.0, 12.0]
TIES_CSV = "specimen,group,value\n" + "".join(
    "a%d,g1,%s\n" % (i, v) for i, v in enumerate(AT)) + "".join(
    "b%d,g2,%s\n" % (i, v) for i, v in enumerate(BT))

NOTIES_CSV = "id,base,comp\n" + "".join(
    "%d,10.0,%.2f\n" % (i + 1, 10.0 + x)
    for i, x in enumerate([0.81, 0.62, 1.33, 0.11, 1.22, 1.41, 0.33, 0.84]))

REGRESSION_CSV = """id,run,x1,x2,x3,y
1,1,2.00123015,0.22092829,0.78660261,5.75465320
2,2,2.29874554,0.12756355,0.99753257,4.93332657
3,3,1.72586214,-2.45011165,1.03922561,6.98299149
4,4,1.10940816,0.15228046,0.49431886,0.28416036
5,5,1.54532921,2.71764684,0.67402249,0.42182817
6,6,1.00835345,-3.09428936,-0.05285685,6.58730704
7,7,2.06014360,1.71876538,1.02431107,-0.10658604
8,8,3.34021525,0.23870805,1.44831701,10.79725963
9,9,1.50779348,-1.28294079,1.33696063,2.58399063
10,10,1.37952510,4.00083309,1.01630680,2.77245305
11,11,2.48984205,1.52451942,1.23284922,3.60485294
12,12,2.35688701,-2.39857780,1.51263402,10.40249287
13,13,2.10541425,0.14903246,0.88277235,6.14591482
14,14,1.06953196,1.15337917,1.06082916,0.40143424
15,15,1.97074818,-0.37756425,0.98267431,8.71897221
16,16,2.69530319,1.36582053,1.63934277,9.88500357
17,17,0.65578545,-0.13303464,-0.31755390,2.72305269
18,18,1.54238424,1.33449512,0.94453214,3.26904011
19,19,0.09877726,2.87704518,-0.79471343,-1.04191580
20,20,0.71046226,-1.35132450,-0.66243334,2.30052305
21,21,0.15826496,0.40627722,-0.07310596,2.87133701
22,22,1.76490887,-0.92661515,0.43249063,4.78947243
23,23,0.73255352,0.25453682,0.44830316,2.81654017
24,24,2.27126436,-2.37438906,2.25801049,6.80263022
25,25,2.15675109,-1.15860319,0.66251395,5.53971495
26,26,1.81306906,-0.39239195,0.59456273,2.97318042
27,27,-0.51675971,1.79752774,-0.15567788,0.80204753
28,28,1.46130710,2.29044401,0.97716020,2.59042072
29,29,1.95149905,-2.64705558,0.88754649,9.85081013
30,30,2.11330899,-1.58928473,0.95368933,7.31365839
31,31,0.46986423,1.29380685,0.58616359,0.59063565
32,32,1.52224672,-3.98483957,1.02107718,7.40796407
33,33,1.02148092,-0.92633973,-0.00609746,3.33523977
34,34,1.19116276,-0.19457385,0.55599072,4.21888342
35,35,3.06089862,2.51402995,1.54809274,5.07332709
36,36,1.19246532,1.37880780,0.06899035,2.27100526
37,37,1.96747830,-0.65442684,1.11365870,3.33639448
38,38,2.88438987,-0.73715179,1.01321670,6.07716712
39,39,1.41639957,-0.50039080,1.19423314,8.20079785
40,40,1.88829805,3.04705880,1.04052198,1.73723138
"""

AUTOX_CSV = """id,x1,x2,y
1,0.5,1.0,0.6
2,1.2,0.2,2.9
3,2.1,1.8,2.55
4,0.8,0.9,1.55
5,1.9,0.4,4.05
6,2.6,2.2,3.12
7,1.1,1.5,0.87
8,2.9,0.6,6.02
9,1.6,1.1,2.3
10,2.3,0.3,5.33
11,0.7,1.9,-0.43
12,1.4,0.8,2.49
"""

# ------------------------------------------------------------------ plumbing
class Ctx(object):
    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix="d2_selftest_"))
        self.passed = 0
        self.failed = 0
        self.failures = []
        self.samples = {}       # name -> analysis dict, for the optional scipy check
        self.n = 0
        self.skill_before = None

    def dir(self, name):
        p = self.root / name
        p.mkdir(parents=True, exist_ok=True)
        return p

    def tmp_out(self, name):
        self.n += 1
        return self.root / ("out_%03d_%s" % (self.n, name))

C = Ctx()

def check(name, cond, detail=""):
    if cond:
        C.passed += 1
        print("PASS  %s" % name)
    else:
        C.failed += 1
        C.failures.append(name)
        print("FAIL  %s %s" % (name, (":: " + str(detail)) if detail else ""))

def approx(a, b, tol=TOL):
    if a is None or b is None:
        return False
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= tol * max(1.0, abs(a), abs(b))
    return False

def write(path, text, encoding="utf-8"):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding=encoding)
    return p

def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))

def sha256(path):
    h = hashlib.sha256()
    h.update(Path(path).read_bytes())
    return h.hexdigest()

def tree_state(root):
    files, dirs = {}, []
    for p in sorted(Path(root).rglob("*")):
        rel = p.relative_to(root).as_posix()
        if p.is_dir():
            dirs.append(rel)
        else:
            files[rel] = sha256(p)
    return files, dirs

def dir_digest(root):
    return tree_state(root)[0]

def raw_run(argv, out):
    cmd = [PY, "-B"] + list(argv)
    if "--" in cmd:  # --out must precede the forwarded-arguments separator
        i = cmd.index("--")
        cmd = cmd[:i] + ["--out", str(out)] + cmd[i:]
    else:
        cmd += ["--out", str(out)]
    proc = subprocess.run(cmd, cwd=str(C.root), env=ENV, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    rp = Path(out) / "result.json"
    res = read_json(rp) if rp.is_file() else None
    return proc.returncode, proc.stdout, proc.stderr, res

def run(script, args, out, case=None):
    argv = [str(SKILL_DIR / script)] + list(args)
    if case is not None:
        argv += ["--case", str(case)]
    return raw_run(argv, out)

def no_traceback(stderr):
    return "Traceback" not in stderr and "File \"" not in stderr

# ------------------------------------------------------------------ pytest-style tests
def fixture_files():
    fx = C.dir("fixtures")
    write(fx / "paired.csv", PAIRED_CSV)
    write(fx / "two.csv", TWO_CSV)
    write(fx / "three.csv", THREE_CSV)
    write(fx / "ties.csv", TIES_CSV)
    write(fx / "noties.csv", NOTIES_CSV)
    write(fx / "reg.csv", REGRESSION_CSV)
    write(fx / "autox.csv", AUTOX_CSV)
    return fx

def test_paired_t(fx):
    out = C.tmp_out("paired")
    rc, so, se, res = run("analyze.py", ["--input", str(fx / "paired.csv"), "--pair", "base:comp",
                                         "--unit", "specimen"], out)
    check("paired_t: exit 0 / status ok / clean stderr",
          rc == 0 and res and res["status"] == "ok" and no_traceback(se) and se == "", (rc, se))
    if not res or not (out / "analysis.json").is_file():
        check("paired_t: analysis.json written", False)
        return
    an = read_json(out / "analysis.json")
    C.samples["paired"] = an
    p = an["primary"]
    check("paired_t: t=4.8856991820183895 p=0.00178197608500247 df=7",
          approx(p["t"], 4.8856991820183895) and approx(p["p"], 0.00178197608500247)
          and p["df"] == 7, p)
    check("paired_t: mean diff 0.8125 CI [0.4192590056526111, 1.2057409943473893]",
          approx(p["mean_diff"], 0.8125) and approx(p["ci_lower"], 0.4192590056526111)
          and approx(p["ci_upper"], 1.2057409943473893), p)
    ef = an["effect_size"]
    check("paired_t: Cohen dz 1.7273555112213859 CI [0.4076392132015374, 3.0470718092412343]",
          approx(ef["cohens_dz"], 1.7273555112213859)
          and approx(ef["dz_ci_lower"], 0.4076392132015374)
          and approx(ef["dz_ci_upper"], 3.0470718092412343), ef)
    sw = an["diagnostics"][0]
    check("paired_t: Shapiro-Wilk of differences W=0.9421389395470025 p=0.632241109011008",
          approx(sw["W"], 0.942138947, 1e-8) and approx(sw["p"], 0.632241109011008, 1e-8), sw)
    check("paired_t: result.json contract fields + sha256 + case_id",
          all(k in res for k in ("case_id", "status", "script_version", "analysis", "report",
                                 "audit", "plots", "script", "warnings", "limitations",
                                 "plan", "assumptions", "inputs"))
          and len(res["inputs"]["sha256"]) == 64 and res["script_version"] == "2.3.0", res)
    check("paired_t: artifacts exist (analysis/report/audit/plots/script copy/sorted_audit)",
          all((out / f).is_file() for f in ("analysis.json", "report.md", "audit.json",
                                            "group_plot.svg", "analyze.py", "sorted_audit.csv",
                                            "plan.json")))
    svg = (out / "group_plot.svg").read_text(encoding="utf-8")
    check("paired_t: svg well-formed root + plan.test", svg.startswith("<svg") and
          svg.rstrip().endswith("</svg>") and read_json(out / "plan.json")["test"] == "paired_t")

def test_paired_row_index(fx):
    bare = write(fx / "bare.csv", "before,after\n" + "".join(
        "%.3f,%.3f\n" % (1 + i * 0.1, 2 + i * 0.13) for i in range(8)))
    out = C.tmp_out("bare")
    rc, so, se, res = run("stat_run.py", ["--input", str(bare)], out)
    check("auto paired (2 numeric cols, no id): exit 0 ok", rc == 0 and res and
          res["status"] == "ok", (rc, res and res.get("error")))
    if rc != 0:
        return
    an = read_json(out / "analysis.json")
    plan = read_json(out / "plan.json")
    check("auto paired: header order baseline=before comparison=after",
          an["baseline_column"] == "before" and an["comparison_column"] == "after"
          and an["primary"]["mean_diff"] > 0, (an["baseline_column"], an["comparison_column"]))
    check("auto paired: t=42.531469830302406 p=1.0365347036124578e-09",
          approx(an["primary"]["t"], 42.531469830302406) and
          approx(an["primary"]["p"], 1.0365347036124578e-09), an["primary"])
    check("auto paired: plan column_inference=row_index + limitation recorded",
          plan["column_inference"] == "row_index"
          and any("no experimental-unit column" in l for l in an["limitations"]),
          plan["column_inference"])

def test_paired_wilcoxon(fx):
    out = C.tmp_out("paired_w")
    rc, so, se, res = run("analyze.py", ["--input", str(fx / "noties.csv"), "--pair", "base:comp",
                                         "--unit", "id", "--test", "wilcoxon"], out)
    an = read_json(out / "analysis.json") if rc == 0 else {}
    p = an.get("primary", {})
    check("paired wilcoxon exact (no ties): W=36 p=0.0078125 mode=exact",
          rc == 0 and res["status"] == "ok" and p.get("W") == 36.0 and p.get("mode") == "exact"
          and approx(p.get("p"), 0.0078125, 1e-12), p)
    ef = an.get("effect_size", {})
    check("paired wilcoxon effect: r_rb=1, HL pseudomedian 0.8275, CI [0.365, 1.315], exact",
          approx(ef.get("r_rb"), 1.0, 1e-12) and approx(ef.get("hl_pseudomedian"), 0.8275)
          and approx(ef.get("hl_pseudomedian_ci_lower"), 0.365)
          and approx(ef.get("hl_pseudomedian_ci_upper"), 1.315)
          and ef.get("hl_ci_mode", "").startswith("exact"), ef)
    # the PAIRED_CSV fixture has a floating-point rank tie (0.7999999999999998 twice)
    out2 = C.tmp_out("paired_w_tie")
    rc2, _, _, res2 = run("analyze.py", ["--input", str(fx / "paired.csv"), "--pair", "base:comp",
                                          "--unit", "specimen", "--test", "wilcoxon"], out2)
    p2 = read_json(out2 / "analysis.json")["primary"] if rc2 == 0 else {}
    check("paired wilcoxon with tie: tie-corrected asymptotic p=0.011616044899262481",
          rc2 == 0 and res2["status"] == "ok" and p2.get("mode", "").startswith("asymptotic")
          and approx(p2.get("p"), 0.011616044899262481), p2)
    # paired permutation is rejected instead of silently running a paired t
    out3 = C.tmp_out("paired_perm")
    rc3, _, se3, res3 = run("analyze.py", ["--input", str(fx / "paired.csv"), "--pair", "base:comp",
                                            "--unit", "specimen", "--test", "permutation"], out3)
    check("paired --test permutation rejected exit 2 failed result.json",
          rc3 == 2 and res3 and res3["status"] == "failed"
          and "only implemented for independent" in res3["error"] and no_traceback(se3),
          res3 and res3.get("error"))

def test_paired_degenerate(fx):
    p = write(fx / "constdiff.csv", "specimen,base,comp\n" + "".join(
        "S%d,%.3f,%.3f\n" % (i, 1.0 + i * 0.1, 2.0 + i * 0.1) for i in range(6)))
    out = C.tmp_out("constdiff")
    rc, so, se, res = run("analyze.py", ["--input", str(p), "--pair", "base:comp",
                                         "--unit", "specimen"], out)
    an = read_json(out / "analysis.json") if rc == 0 else {}
    pr = an.get("primary", {})
    check("paired constant differences: exit 0 partial, t/p/dz null (no 1e15 artifact)",
          rc == 0 and res["status"] == "partial" and pr.get("t") is None
          and pr.get("p") is None and an["effect_size"].get("cohens_dz") is None
          and an["effect_size"].get("degenerate") is True, (rc, pr))
    rep = (out / "report.md").read_text(encoding="utf-8") if (out / "report.md").is_file() else ""
    check("paired constant differences: report states undefined + no inf/nan text",
          "undefined" in rep and "inf" not in rep.lower().replace("information", ""), )

def test_independent(fx):
    def ind(test, name, extra=()):
        out = C.tmp_out("ind_" + name)
        rc, so, se, res = run("analyze.py", ["--input", str(fx / "two.csv"), "--design", "independent",
                                             "--arm", "group", "--value", "value", "--unit", "specimen",
                                             "--test", test] + list(extra), out)
        an = read_json(out / "analysis.json") if (out / "analysis.json").is_file() else None
        return rc, res, an, out, se
    rc, res, an, out, se = ind("welch", "welch")
    C.samples["welch"] = an
    p = an["primary"]
    check("independent welch: status ok, t=7.96249786264919 df=17.942512420156135 p=2.679036695479779e-07",
          rc == 0 and res["status"] == "ok" and approx(p["t"], 7.96249786264919)
          and approx(p["df"], 17.942512420156135) and approx(p["p"], 2.679036695479779e-07), p)
    check("independent welch: diff 1.11 CI [0.8170568566306696, 1.4029431433693293]",
          approx(p["diff_b_minus_a"], 1.1099999999999994)
          and approx(p["ci_lower"], 0.8170568566306696)
          and approx(p["ci_upper"], 1.4029431433693293), p)
    ef = an["effect_size"]
    check("independent welch: Cohen d 3.560937298316075 Hedges g 3.4104751589506073",
          approx(ef["cohens_d"], 3.560937298316075) and approx(ef["hedges_g"], 3.4104751589506073), ef)
    swA, swB, lev = an["diagnostics"]
    check("independent welch: Shapiro ctrl W=0.970164611230666 p=0.8923673075239242; "
          "drug W=0.9808779657774105; Levene(median) F=0.020044543429843936 p=0.8889852817808735",
          approx(swA["W"], 0.970164611230666, 1e-8) and approx(swA["p"], 0.8923673075239242, 1e-8)
          and approx(swB["W"], 0.9808779657774105, 1e-8)
          and approx(lev["F"], 0.020044543429843936) and approx(lev["p"], 0.8889852817808735), (swA, swB, lev))
    check("independent welch: method/test fields", p["method"].startswith("Welch t-test")
          and an["test"] == "welch" and an["group_a"] == "ctrl" and an["group_b"] == "drug")

    rc, res, an, out, se = ind("student", "student")
    p = an["primary"]
    check("independent student: df=18 p=2.62016237234842e-07 method pooled",
          rc == 0 and res["status"] == "ok" and p["df"] == 18
          and approx(p["p"], 2.62016237234842e-07) and p["method"].startswith("Student"), p)

    rc, res, an, out, se = ind("mannwhitney", "mwu")
    C.samples["mwu"] = an
    p = an["primary"]
    ef = an["effect_size"]
    check("independent Mann-Whitney exact: U=0 p=1.082508822446903e-05 mode=exact",
          rc == 0 and res["status"] == "ok" and p["U"] == 0.0 and p["mode"] == "exact"
          and approx(p["p"], 1.082508822446903e-05), p)
    check("Mann-Whitney effect: r_rb=1 CLES=1 HL shift 1.1 CI [0.8, 1.4] exact",
          approx(ef["r_rb"], 1.0, 1e-12) and approx(ef["cles"], 1.0, 1e-12)
          and approx(ef["hl_shift"], 1.0999999999999996)
          and approx(ef["hl_shift_ci_lower"], 0.7999999999999998)
          and approx(ef["hl_shift_ci_upper"], 1.4000000000000004)
          and ef["hl_ci_mode"].startswith("exact"), ef)
    check("Mann-Whitney report carries r_rb/CLES/HL text",
          all(s in (out / "report.md").read_text(encoding="utf-8") for s in
              ("Mann-Whitney U", "rank-biserial", "CLES", "Hodges-Lehmann")))

    out = C.tmp_out("mwu_ties")
    rc, so, se, res = run("analyze.py", ["--input", str(fx / "ties.csv"), "--design", "independent",
                                         "--arm", "group", "--value", "value", "--unit", "specimen",
                                         "--test", "mannwhitney"], out)
    an = read_json(out / "analysis.json") if rc == 0 else {}
    p = an.get("primary", {})
    check("Mann-Whitney ties n=12: U=49 asymptotic p=0.19363999812923888",
          rc == 0 and res["status"] == "ok" and p.get("U") == 49.0
          and "asymptotic" in p.get("mode", "") and approx(p.get("p"), 0.19363999812923888), p)

    rc, res, an, out, se = ind("permutation", "perm")
    p = an["primary"]
    check("independent permutation: p=0.0001999600079984003 n_perm=5000 seed=20240101",
          rc == 0 and res["status"] == "ok" and approx(p["p"], 0.0001999600079984003, 1e-12)
          and p["n_permutations"] == 5000 and p["perm_seed"] == 20240101, p)
    rep = (out / "report.md").read_text(encoding="utf-8")
    check("permutation report has p line, no 'CI [NA, NA]', sensitivity Welch present",
          "5000 permutations" in rep and "NA, NA" not in rep
          and "sensitivity" in an and "welch_t" in an["sensitivity"], )
    tree_a = dir_digest(out)
    out_b = C.tmp_out("perm_b")
    run("analyze.py", ["--input", str(fx / "two.csv"), "--design", "independent",
                       "--arm", "group", "--value", "value", "--unit", "specimen",
                       "--test", "permutation"], out_b)
    check("permutation rerun byte-identical (deterministic seed)", tree_a == dir_digest(out_b))

def test_independent_edges(fx):
    # single group detected -> routed failure with failed result.json
    one = write(fx / "onegroup.csv", "specimen,group,value\ns1,A,1.1\ns2,A,1.3\ns3,A,1.0\n")
    out = C.tmp_out("onegroup")
    rc, so, se, res = run("stat_run.py", ["--input", str(one)], out)
    check("auto single group: exit 2 failed result.json, contract keys null",
          rc == 2 and res and res["status"] == "failed"
          and "only a single group" in res["error"] and res["analysis"] is None
          and res["report"] is None and res["script"] is None and no_traceback(se), res)
    # zero variance in both groups (same constant) -> degenerate partial, no fabricated t
    z = write(fx / "zerovar2.csv", "specimen,group,value\n" + "".join(
        "a%d,A,5.0\n" % i for i in range(5)) + "".join("b%d,B,5.0\n" % i for i in range(5)))
    out = C.tmp_out("zerovar2")
    rc, so, se, res = run("analyze.py", ["--input", str(z), "--design", "independent",
                                         "--arm", "group", "--value", "value", "--unit", "specimen"], out)
    an = read_json(out / "analysis.json") if rc == 0 else {}
    p = an.get("primary", {})
    check("independent zero SE: exit 0 partial, t/p null, note recorded",
          rc == 0 and res["status"] == "partial" and p.get("t") is None and p.get("p") is None
          and "zero standard error" in (p.get("note") or ""), (rc, p))

def test_anova(fx):
    out = C.tmp_out("anova")
    rc, so, se, res = run("welch_anova.py", ["--input", str(fx / "three.csv"), "--group", "group",
                                             "--value", "value", "--unit", "specimen", "--kruskal",
                                             "--expected-unit", "MPa"], out)
    an = read_json(out / "anova.json") if (out / "anova.json").is_file() else None
    C.samples["anova"] = an
    check("welch anova: exit 0 ok, analysis artifact anova.json", rc == 0 and res and
          res["status"] == "ok" and se == "" and res["analysis"] == "anova.json", (rc, se))
    if not an:
        check("welch anova: anova.json readable", False)
        return
    check("welch anova: F=151.73978956744412 df1=2 df2=17.987662782727895 p=5.4735137667825115e-12",
          approx(an["F"], 151.73978956744412) and an["df1"] == 2
          and approx(an["df2"], 17.987662782727895) and approx(an["p"], 5.4735137667825115e-12), an)
    ef = an["effect_size"]
    check("welch anova: eta2=0.9180985108820161 omega2=0.909273553981178",
          approx(ef["eta_squared"], 0.9180985108820161)
          and approx(ef["omega_squared"], 0.909273553981178), ef)
    bf = an["brown_forsythe"]
    check("welch anova: Brown-Forsythe F=0.013867488443759506 df(2,27) p=0.9862352418601719",
          approx(bf["F"], 0.013867488443759506) and bf["df1"] == 2 and bf["df2"] == 27
          and approx(bf["p"], 0.9862352418601719), bf)
    kw = an["kruskal_wallis"]
    check("welch anova: Kruskal-Wallis H=25.80645161290323 df=2 p=2.49000508218493e-06",
          approx(kw["H"], 25.80645161290323) and kw["df"] == 2
          and approx(kw["p"], 2.49000508218493e-06), kw)
    pw = an["pairwise"]
    check("welch anova: pairwise keys 'B vs A' with alpha-free metadata",
          len(pw) == 3 and pw[0]["comparison"] == "drug vs ctrl"
          and pw[1]["comparison"] == "high vs ctrl" and pw[2]["comparison"] == "high vs drug"
          and an["group_order"] == ["ctrl", "drug", "high"], [p["comparison"] for p in pw])
    check("pairwise welch t: 7.96249786264919 / 17.72517470102391 / 9.25371373226798",
          approx(pw[0]["t"], 7.96249786264919) and approx(pw[1]["t"], 17.72517470102391)
          and approx(pw[2]["t"], 9.25371373226798), [p["t"] for p in pw])
    check("pairwise raw p: 2.679036695479779e-07 / 7.659599055067401e-13 / 2.988035990076669e-08",
          approx(pw[0]["p"], 2.679036695479779e-07) and approx(pw[1]["p"], 7.659599055067401e-13)
          and approx(pw[2]["p"], 2.988035990076669e-08), [p["p"] for p in pw])
    check("pairwise Holm adjusted p: 2.679036695479775e-07 / 2.297879716520221e-12 / 5.976071980153354e-08",
          approx(pw[0]["adjusted_p"], 2.679036695479775e-07)
          and approx(pw[1]["adjusted_p"], 2.297879716520221e-12)
          and approx(pw[2]["adjusted_p"], 5.976071980153354e-08)
          and an["correction"] == "holm" and pw[0]["correction"] == "holm",
          [p["adjusted_p"] for p in pw])
    check("anova unit label MPa from --expected-unit + shapiro per group recorded",
          an["unit"] == "MPa" and an["unit_source"] == "--expected-unit"
          and approx(an["descriptives"]["ctrl"]["shapiro_W"], 0.970164611230666, 1e-8)
          and (out / "group_plot.svg").is_file())

    # bh / bonferroni corrections through the CLI
    out_bh = C.tmp_out("anova_bh")
    rc, so, se, res = run("welch_anova.py", ["--input", str(fx / "three.csv"), "--correction", "bh"], out_bh)
    pw_bh = read_json(out_bh / "anova.json")["pairwise"] if rc == 0 else []
    check("pairwise BH adjusted 2.679e-07 / 2.2978e-12 / 4.482053985115016e-08",
          rc == 0 and len(pw_bh) == 3 and approx(pw_bh[0]["adjusted_p"], 2.679036695479775e-07)
          and approx(pw_bh[1]["adjusted_p"], 2.297879716520221e-12)
          and approx(pw_bh[2]["adjusted_p"], 4.482053985115016e-08),
          [p.get("adjusted_p") for p in pw_bh])
    out_b = C.tmp_out("anova_bonf")
    rc, so, se, res = run("welch_anova.py", ["--input", str(fx / "three.csv"), "--correction", "bonferroni"], out_b)
    pw_b = read_json(out_b / "anova.json")["pairwise"] if rc == 0 else []
    check("pairwise Bonferroni adjusted = min(1, 3p)",
          rc == 0 and all(approx(p["adjusted_p"], min(1.0, 3 * p["p"])) for p in pw_b), )

def test_anova_edges(fx):
    zv = write(fx / "an_zv.csv", "specimen,group,value\n" + "".join(
        "a%d,A,5.0\n" % i for i in range(4)) + "".join(
        "b%d,B,%.2f\n" % (i, 6 + i * 0.1) for i in range(4)) + "".join(
        "c%d,C,%.2f\n" % (i, 7 + i * 0.2) for i in range(4)))
    out = C.tmp_out("an_zv")
    rc, so, se, res = run("welch_anova.py", ["--input", str(zv), "--group", "group", "--value", "value",
                                             "--unit", "specimen", "--kruskal"], out)
    an = read_json(out / "anova.json") if rc == 0 else {}
    check("anova zero-variance group: exit 0 partial F/p null + zero_variance_groups ['A']",
          rc == 0 and res["status"] == "partial" and an.get("F") is None and an.get("p") is None
          and an.get("note", "").find("zero variance") >= 0 and no_traceback(se),
          (rc, an.get("note")))
    am = write(fx / "an_am.csv", "specimen,group,value\nS1,A,NA\nS2,B,nan\nS3,C,\n")
    out = C.tmp_out("an_am")
    rc, so, se, res = run("welch_anova.py", ["--input", str(am), "--group", "group", "--value", "value",
                                             "--unit", "specimen", "--kruskal"], out)
    an = read_json(out / "anova.json") if rc == 0 else {}
    check("anova all-missing + --kruskal: exit 0 partial (guarded, no ZeroDivisionError)",
          rc == 0 and res["status"] == "partial" and an.get("F") is None
          and (an.get("kruskal_wallis") or {}).get("H") is None and no_traceback(se),
          (rc, an.get("kruskal_wallis"), res and res.get("error")))
    out = C.tmp_out("an_sub")
    rc, so, se, res = run("welch_anova.py", ["--input", str(fx / "three.csv"), "--groups", "ctrl,drug"], out)
    an = read_json(out / "anova.json") if rc == 0 else {}
    check("anova --groups subset of 2: exit 0 partial, F null, points to analyze.py",
          rc == 0 and res["status"] == "partial" and an.get("F") is None
          and "analyze.py" in (an.get("note") or ""), (rc, an.get("note")))

def test_regression(fx):
    out = C.tmp_out("reg")
    rc, so, se, res = run("regression.py", ["--input", str(fx / "reg.csv"), "--y", "y", "--x", "x1,x2,x3",
                                            "--unit", "id", "--order-by", "run",
                                            "--expected-unit", "mg/L"], out)
    an = read_json(out / "regression.json") if (out / "regression.json").is_file() else None
    C.samples["reg"] = an
    check("regression: exit 0 ok", rc == 0 and res and res["status"] == "ok" and se == "", (rc, se))
    if not an:
        return
    beta = [1.200392095189891, 1.8081920083810634, -0.8632955772635506, 0.4892552786680363]
    se_ = [0.7112352804387575, 0.6024983943914834, 0.1735362953386712, 0.7787800389209762]
    pv = [0.10010474388232396, 0.0048623618017022445, 1.622989177963102e-05, 0.5338169442215831]
    hc3 = [0.7800451796648857, 0.7093565849088069, 0.16085409871092365, 0.8120769295551687]
    coef = an["coefficients"]
    check("regression: beta matches numpy lstsq (4 terms incl intercept)",
          all(approx(c["estimate"], b) for c, b in zip(coef, beta)) and len(coef) == 4,
          [c["estimate"] for c in coef])
    check("regression: classical SE/t/p match numpy/scipy",
          all(approx(c["se"], s) for c, s in zip(coef, se_))
          and all(approx(c["p"], p) for c, p in zip(coef, pv)), [c["se"] for c in coef])
    ci = an["coefficients"][1]
    check("regression: 95% CI of x1 = [estimate - t*.SE, estimate + t*.SE] finite",
          ci["ci_lower"] < ci["estimate"] < ci["ci_upper"] and ci["df"] == 36)
    check("regression: HC3 sandwich SE match numpy bread*(X'diag(e^2/(1-h)^2)X)*bread",
          all(approx(c["hc3_se"], s) for c, s in zip(coef, hc3)), [c["hc3_se"] for c in coef])
    check("regression: R^2=0.634882216211303 adj=0.6044557342289116",
          approx(an["r_squared"], 0.634882216211303)
          and approx(an["adj_r_squared"], 0.6044557342289116), (an["r_squared"], an["adj_r_squared"]))
    check("regression: F(3,36)=20.86610659026324 p=5.2547158498355194e-08",
          approx(an["f"], 20.86610659026324) and an["df1"] == 3 and an["df2"] == 36
          and approx(an["p"], 5.2547158498355194e-08), (an["f"], an["p"]))
    check("regression: RMSE=1.8619078470701678 residual_sd=1.9626231966940648",
          approx(an["rmse"], 1.8619078470701678)
          and approx(an["residual_sd"], 1.9626231966940648), (an["rmse"], an["residual_sd"]))
    rd = an["residual_diagnostics"]
    check("regression: Breusch-Pagan LM=5.738851962343703 df=3 p=0.12503043748857676",
          approx(rd["breusch_pagan"]["lm"], 5.738851962343703)
          and rd["breusch_pagan"]["df"] == 3
          and approx(rd["breusch_pagan"]["p"], 0.12503043748857676), rd["breusch_pagan"])
    check("regression: Durbin-Watson=2.493867118166433 (ordered by run)",
          approx(rd["durbin_watson"], 2.493867118166433), rd["durbin_watson"])
    check("regression: VIF x1=2.475853167594966 x2=1.0177527079822035 x3=2.4516969308765875",
          approx(rd["vif"]["x1"], 2.475853167594966) and approx(rd["vif"]["x2"], 1.0177527079822035)
          and approx(rd["vif"]["x3"], 2.4516969308765875), rd["vif"])
    check("regression: residual Shapiro-Wilk present", rd["shapiro_wilk"].get("W") is not None
          and rd["shapiro_wilk"].get("p") is not None)
    corr = an["correlation"]
    check("regression: Pearson y~x1 r=0.6174561983606967 p=2.1936378033449262e-05; Spearman r=0.6082551594746718",
          approx(corr["pearson"]["y~x1"]["r"], 0.6174561983606967)
          and approx(corr["pearson"]["y~x1"]["p"], 2.1936378033449262e-05)
          and approx(corr["spearman"]["y~x1"]["r"], 0.6082551594746718), corr["pearson"].get("y~x1"))
    import csv as _csv
    with open(out / "residuals.csv", newline="", encoding="utf-8") as fh:
        rows = list(_csv.DictReader(fh))
    max_cook = max(float(r["cooks_d"]) for r in rows)
    max_lev = max(float(r["leverage"]) for r in rows)
    check("regression: residuals.csv 40 rows, max Cook's D=0.1390248479365849, max leverage=0.27820546797103013",
          len(rows) == 40 and approx(max_cook, 0.1390248479365849, 1e-8)
          and approx(max_lev, 0.27820546797103013, 1e-8), (len(rows), max_cook, max_lev))
    flagged_rows = sorted(f["row"] for f in rd["flagged_observations"])
    check("regression: flagged observations reported and retained (not deleted)",
          flagged_rows == [8, 9, 17, 20, 21, 25, 28] and an["n"] == 40, flagged_rows)
    svg = (out / "residual_plots.svg").read_text(encoding="utf-8")
    check("regression: two-panel SVG + report sections + unit mg/L",
          svg.startswith("<svg") and svg.count("<circle") >= 80
          and "HC3" in (out / "report.md").read_text(encoding="utf-8")
          and an["unit"] == "mg/L" and an["unit_source"] == "--expected-unit"
          and res["residuals"] == "residuals.csv" and res["plots"] == "residual_plots.svg")

def test_regression_edges(fx):
    out = C.tmp_out("autox")
    rc, so, se, res = run("regression.py", ["--input", str(fx / "autox.csv")], out)
    an = read_json(out / "regression.json") if (out / "regression.json").is_file() else {}
    check("regression auto --y/--x: y from vocabulary, id NOT auto-selected as predictor",
          rc == 0 and res["status"] == "ok" and an.get("y_column") == "y"
          and an.get("x_columns") == ["x1", "x2"]
          and any("auto-selected" in l for l in an.get("limitations", [])),
          (rc, an.get("x_columns"), res and res.get("error")))
    if rc == 0:
        coef = an["coefficients"]
        check("regression auto: beta [0.88072883, 2.04092876, -1.43310907] approx, R^2 0.992132549507874",
              approx(coef[0]["estimate"], 0.88072883396, 2e-6) and approx(coef[1]["estimate"], 2.04092876, 2e-6)
              and approx(coef[2]["estimate"], -1.43310907, 2e-6)
              and approx(an["r_squared"], 0.992132549507874, 1e-6),
              ([c["estimate"] for c in coef], an.get("r_squared")))

    consty = write(fx / "consty.csv", "id,x,y\n" + "".join("%d,%d,5.0\n" % (i, i) for i in range(1, 9)))
    out = C.tmp_out("consty")
    rc, so, se, res = run("regression.py", ["--input", str(consty), "--y", "y", "--x", "x"], out)
    an = read_json(out / "regression.json") if (out / "regression.json").is_file() else {}
    check("regression constant y: exit 0 partial, residuals/plots null and not fabricated",
          rc == 0 and res["status"] == "partial" and res["residuals"] is None and res["plots"] is None
          and an.get("r_squared") is None and an.get("coefficients") == []
          and not (out / "residuals.csv").exists() and not (out / "residual_plots.svg").exists(), res)

    perf = write(fx / "perfect.csv", "id,x,y\n1,1,3\n2,2,5\n3,3,7\n4,4,9\n5,5,11\n6,6,13\n")
    out = C.tmp_out("perfect")
    rc, so, se, res = run("regression.py", ["--input", str(perf), "--y", "y", "--x", "x"], out)
    an = read_json(out / "regression.json") if rc == 0 else {}
    coef = an.get("coefficients", [{}, {}])
    check("regression perfect fit: exit 0 partial, SE/t/p null, slope 2 intercept 1, R^2 1",
          rc == 0 and res["status"] == "partial" and approx(coef[0]["estimate"], 1.0000000000000004, 1e-9)
          and approx(coef[1]["estimate"], 2.0, 1e-9) and coef[1]["se"] is None
          and coef[1]["p"] is None and approx(an["r_squared"], 1.0)
          and (out / "residuals.csv").is_file() and (out / "residual_plots.svg").is_file(), coef)

    coll = write(fx / "collin.csv", "id,x1,x2,y\n" + "".join("%d,%d,%d,%d\n" % (i, i, 2 * i, 3 * i + 1)
                                                              for i in range(1, 9)))
    out = C.tmp_out("collin")
    rc, so, se, res = run("regression.py", ["--input", str(coll), "--y", "y", "--x", "x1,x2"], out)
    check("regression collinear: exit 2 failed result.json 'rank deficient'",
          rc == 2 and res and res["status"] == "failed"
          and "rank deficient" in res["error"] and res["analysis"] is None and no_traceback(se), res)

    noy = write(fx / "noy.csv", "alpha,beta,gamma\n1.0,2.0,3.1\n2.0,1.0,5.2\n3.0,4.0,6.9\n4.0,3.0,9.1\n5.0,6.0,11.2\n")
    out = C.tmp_out("noy")
    rc, so, se, res = run("regression.py", ["--input", str(noy)], out)
    check("regression ambiguous outcome (no --y, no vocabulary match): exit 2 failed asking --y",
          rc == 2 and res and res["status"] == "failed"
          and "could not detect y column" in res["error"] and no_traceback(se), res)

    mix = write(fx / "mixord.csv", "id,ord,x,y\n1,2,1,3.1\n2,10,2,5.2\n3,abc,3,6.9\n4,1,4,9.1\n"
                "5,5,5,10.8\n6,6,6,13.2\n7,7,7,14.9\n")
    out = C.tmp_out("mixord")
    rc, so, se, res = run("regression.py", ["--input", str(mix), "--y", "y", "--x", "x", "--order-by", "ord"], out)
    check("regression mixed numeric/text --order-by: no TypeError, exit 0 ok",
          rc == 0 and res["status"] == "ok" and no_traceback(se), (rc, res and res.get("error")))

def make_db(path):
    conn = sqlite3.connect(str(path))
    conn.execute("CREATE TABLE 测定结果 (编号 TEXT, 组别 TEXT, 活性 REAL, 备注 BLOB, batch INTEGER)")
    rows = [("S1", "对照", 1.1, None, 1), ("S2", "对照", 1.3, b"ab", 1), ("S3", "给药", 2.2, None, 1),
            ("S4", "给药", 2.4, b"\x00\x01", 2), ("S5", "给药", 2.9, None, 2)]
    conn.executemany("INSERT INTO 测定结果 VALUES (?,?,?,?,?)", rows)
    conn.execute("CREATE TABLE empty_t (a INTEGER, b TEXT)")
    conn.commit()
    conn.close()

def test_sqlite(fx):
    db = fx / "trial.db"
    make_db(db)
    db_sha = sha256(db)
    out = C.tmp_out("sq_basic")
    rc, so, se, res = run("sqlite_extract.py", ["--input", str(db), "--table", "测定结果",
                                                "--columns", "编号,组别,活性",
                                                "--where", '{"组别":["对照","给药"]}',
                                                "--order-by", "编号:asc", "--limit", "3"], out)
    ex = read_json(out / "extraction.json") if (out / "extraction.json").is_file() else {}
    data = (out / "data.csv").read_text(encoding="utf-8") if (out / "data.csv").is_file() else ""
    check("sqlite chinese identifiers + where IN + order + limit: exit 0 ok",
          rc == 0 and res["status"] == "ok" and se == "", (rc, se))
    check("sqlite data.csv exact content",
          data == "编号,组别,活性\nS1,对照,1.1\nS2,对照,1.3\nS3,给药,2.2\n", repr(data))
    check("sqlite row_stats rows=3 columns=3 null=0 blob=0 non_finite=0",
          ex["row_stats"] == {"rows": 3, "columns": 3, "null": 0, "blob": 0, "non_finite": 0},
          ex.get("row_stats"))
    check("sqlite read-only audit: query_only, sha unchanged, db file unchanged",
          ex["read_only_audit"]["query_only"] is True
          and ex["read_only_audit"]["sha256_before"] == ex["read_only_audit"]["sha256_after"]
          and ex["read_only_audit"]["database_unchanged"] is True and sha256(db) == db_sha
          and not (fx / "trial.db-wal").exists() and not (fx / "trial.db-journal").exists())
    check("sqlite result.json contract fields + executed SQL recorded",
          all(k in res for k in ("analysis", "data", "report", "script", "inputs", "warnings",
                                 "limitations")) and "LIMIT 3" in ex["executed_sql"]
          and '"测定结果"' in ex["executed_sql"], ex.get("executed_sql"))

    out = C.tmp_out("sq_blob")
    rc, so, se, res = run("sqlite_extract.py", ["--input", str(db), "--table", "测定结果",
                                                "--where", '{"组别":"给药"}'], out)
    ex = read_json(out / "extraction.json") if rc == 0 else {}
    data = (out / "data.csv").read_text(encoding="utf-8") if rc == 0 else ""
    check("sqlite NULL->empty, BLOB->base64, all columns: header + S3/S4/S5 rows",
          rc == 0 and res["status"] == "ok" and data.splitlines()[0] == "编号,组别,活性,备注,batch"
          and data.splitlines()[1] == "S3,给药,2.2,,1" and data.splitlines()[2] == "S4,给药,2.4,AAE=,2"
          and ex["row_stats"]["blob"] == 1 and ex["row_stats"]["null"] == 2, repr(data))

    out = C.tmp_out("sq_sql")
    rc, so, se, res = run("sqlite_extract.py", ["--input", str(db), "--sql",
                                                "SELECT 编号, 活性 FROM 测定结果 WHERE 活性 > :t ORDER BY 活性 DESC",
                                                "--sql-params", '{"t": 2.0}'], out)
    data = (out / "data.csv").read_text(encoding="utf-8") if rc == 0 else ""
    check("sqlite custom SELECT + named params: rows S5,S4,S3",
          rc == 0 and res["status"] == "ok" and data == "编号,活性\nS5,2.9\nS4,2.4\nS3,2.2\n", repr(data))

    out = C.tmp_out("sq_empty")
    rc, so, se, res = run("sqlite_extract.py", ["--input", str(db), "--table", "empty_t"], out)
    rep = (out / "report.md").read_text(encoding="utf-8") if rc == 0 else ""
    check("sqlite empty result: exit 0 partial, explicit warning, report starts with WARNING",
          rc == 0 and res["status"] == "partial"
          and any("0 rows" in w for w in res["warnings"])
          and rep.startswith("> WARNING: query returned 0 rows"), (rc, res and res["status"]))

    # injection / write attempts all fail cleanly and leave the database byte-identical
    attempts = [("delete", ["--sql", "DELETE FROM 测定结果"], "must start with SELECT"),
                ("multi", ["--sql", "SELECT * FROM 测定结果; DROP TABLE 测定结果"], "single read-only"),
                ("attach", ["--sql", "SELECT 1; ATTACH DATABASE 'x.db' AS x"], "single read-only"),
                ("pragma", ["--sql", "PRAGMA table_info(测定结果)"], "must start with SELECT"),
                ("loadext", ["--sql", "SELECT load_extension('evil')"], "single read-only"),
                ("badwhere", ["--table", "测定结果", "--where", '{"badcol":"x"}'], "unknown --where column"),
                ("badtable", ["--table", "nope"], "not found"),
                ("badorder", ["--table", "测定结果", "--order-by", "组别:sideways"], "asc or desc")]
    ok_all = True
    detail = []
    for name, extra, needle in attempts:
        out = C.tmp_out("sq_" + name)
        rc, so, se, res = run("sqlite_extract.py", ["--input", str(db)] + extra, out)
        good = (rc == 2 and res and res["status"] == "failed" and needle in res["error"]
                and res["analysis"] is None and res["data"] is None and no_traceback(se))
        ok_all = ok_all and good
        if not good:
            detail.append((name, rc, res and res.get("error")))
    check("sqlite injections/unknown identifiers rejected: exit 2 failed result.json, no traceback", ok_all, detail)
    conn = sqlite3.connect(str(db))
    tables = sorted(r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'"))
    conn.close()
    check("sqlite db intact after all rejected attempts (sha unchanged, tables kept)",
          sha256(db) == db_sha and tables == ["empty_t", "测定结果"], tables)

    out = C.tmp_out("sq_missing")
    rc, so, se, res = run("sqlite_extract.py", ["--input", str(fx / "missing.db")], out)
    check("sqlite missing file: exit 2 failed 'input file not found', no traceback",
          rc == 2 and res["status"] == "failed" and "input file not found" in res["error"]
          and no_traceback(se), res and res.get("error"))
    corrupt = fx / "corrupt.db"
    corrupt.write_bytes(b"not a sqlite file at all" * 40)
    out = C.tmp_out("sq_corrupt")
    rc, so, se, res = run("sqlite_extract.py", ["--input", str(corrupt)], out)
    check("sqlite corrupt file: exit 2 failed 'SQLite error: file is not a database', no traceback",
          rc == 2 and res["status"] == "failed" and "file is not a database" in res["error"]
          and no_traceback(se), res and res.get("error"))
    csv_as_db = write(fx / "notadb.csv", "a,b\n1,2\n")
    out = C.tmp_out("sq_notdb")
    rc, so, se, res = run("sqlite_extract.py", ["--input", str(csv_as_db)], out)
    check("sqlite non-.db suffix: exit 2 failed 'not a SQLite file'",
          rc == 2 and res["status"] == "failed" and "not a SQLite file" in res["error"], res)
    check("sqlite error message uses basename only (no temp-directory path leak)",
          str(C.root) not in res["error"], res["error"])
    for name in ("sq_basic", "sq_corrupt", "sq_blob"):
        pass
    # analysis on the SQLite input directly (read-only SELECT through d2_common)
    out = C.tmp_out("sq_analyze")
    rc, so, se, res = run("analyze.py", ["--input", str(db), "--table", "测定结果", "--design", "independent",
                                         "--arm", "组别", "--value", "活性", "--unit", "编号",
                                         "--expected-unit", "mg/L"], out)
    an = read_json(out / "analysis.json") if rc == 0 else {}
    check("analyze.py on SQLite (--table, chinese cols): exit 0 ok, groups 对照 vs 给药, unit mg/L",
          rc == 0 and res["status"] == "ok" and an.get("group_a") == "对照" and an.get("group_b") == "给药"
          and an.get("unit") == "mg/L" and sha256(db) == db_sha
          and an["input"]["format"] == "sqlite", (rc, res and res.get("error")))
    out = C.tmp_out("sq_route")
    rc, so, se, res = run("stat_run.py", ["--input", str(db), "--table", "测定结果"], out)
    check("stat_run auto on .db routes to sqlite_extract: exit 0 ok data.csv written",
          rc == 0 and res["status"] == "ok" and (out / "data.csv").is_file()
          and res["analysis"] == "extraction.json", (rc, res and res.get("error")))

def test_plan_assumptions_and_verify(fx):
    import sys as _sys
    _sys.path.insert(0, str(SKILL_DIR))
    import d2_common
    # ---- independent --test auto: normal + equal variance -> Student t (documented switch)
    out = C.tmp_out("plan_ind_auto")
    rc, so, se, res = run("analyze.py", ["--input", str(fx / "two.csv"), "--design", "independent",
                                         "--arm", "group", "--value", "value", "--unit", "specimen",
                                         "--test", "auto"], out)
    an = read_json(out / "analysis.json") if rc == 0 else {}
    plan = read_json(out / "analysis_plan.json") if (out / "analysis_plan.json").is_file() else {}
    ass = read_json(out / "assumptions.json") if (out / "assumptions.json").is_file() else {}
    comp = (an.get("comparisons") or [{}])[0]
    check("analyze --test auto (normal, equal variance): picks Student t and records the switch",
          rc == 0 and res["status"] == "ok" and an.get("test") == "student"
          and an.get("assumption_driven_switch") is True
          and ass.get("recommended_test") == "student" and ass.get("chosen_test") == "student"
          and ass.get("assumption_driven_switch") is True,
          (rc, an.get("test"), ass.get("chosen_test")))
    check("analysis_plan.json carries hypotheses/alpha/planned_tests/multiplicity/missing rule/effect size",
          plan.get("alpha") == 0.05 and plan.get("ci_level") == 0.95
          and (plan.get("planned_tests") or [{}])[0].get("id") == "primary"
          and (plan.get("multiplicity") or {}).get("method") == "none"
          and "complete-case" in (plan.get("missing_data") or {}).get("rule", "")
          and (plan.get("effect_size") or {}).get("primary") == "cohens_d"
          and res.get("plan") == "analysis_plan.json"
          and res.get("assumptions") == "assumptions.json", plan)
    checks = {c.get("check"): c for c in ass.get("checks", [])}
    check("assumptions.json records sample_size/normality/variance_homogeneity with pass values",
          checks.get("sample_size", {}).get("passed") is True
          and checks.get("normality", {}).get("passed") is True
          and checks.get("variance_homogeneity", {}).get("passed") is True
          and "selection_rule" in ass, checks)
    check("comparison record: estimate/CI/effect size/p_raw/p_adjusted/n with consistent verdict",
          comp.get("estimate") is not None and comp.get("ci_lower") is not None
          and comp.get("ci_upper") is not None
          and (comp.get("effect_size") or {}).get("name") == "cohens_d"
          and comp.get("p_raw") is not None and comp.get("p_adjusted") == comp.get("p_raw")
          and comp.get("n") == 20 and comp.get("correction") == "none"
          and (comp.get("conclusion") or {}).get("conclusion_consistent") is True
          and (comp.get("conclusion") or {}).get("significant_adjusted") is True, comp)
    check("planned vs reported reconciliation: omitted/unexpected lists empty on a complete run",
          res.get("omitted_tests") == [] and res.get("unexpected_tests") == []
          and an.get("test_reconciliation", {}).get("planned_tests") == ["primary"]
          and an.get("test_reconciliation", {}).get("reported_tests") == ["primary"],
          an.get("test_reconciliation"))
    # ---- independent --test auto: non-normal small groups -> Mann-Whitney
    skew = write(fx / "skew2.csv", "specimen,group,value\n" + "".join(
        "a%d,A,%s\n" % (i, v) for i, v in enumerate([1, 1, 1, 1, 1, 1, 1, 2])) + "".join(
        "b%d,B,%s\n" % (i, v) for i, v in enumerate([1, 1, 1, 1, 1, 1, 1, 3])))
    out = C.tmp_out("plan_mwu_auto")
    rc, so, se, res = run("analyze.py", ["--input", str(skew), "--design", "independent",
                                         "--arm", "group", "--value", "value", "--unit", "specimen",
                                         "--test", "auto"], out)
    an = read_json(out / "analysis.json") if rc == 0 else {}
    ass = read_json(out / "assumptions.json") if (out / "assumptions.json").is_file() else {}
    chk = {c.get("check"): c for c in ass.get("checks", [])}
    check("analyze --test auto (non-normal, n<30): switches to Mann-Whitney, limitation recorded",
          rc == 0 and an.get("test") == "mannwhitney" and ass.get("chosen_test") == "mannwhitney"
          and ass.get("assumption_driven_switch") is True
          and chk.get("normality", {}).get("passed") is False
          and (an.get("comparisons") or [{}])[0].get("p_raw") == an.get("primary", {}).get("p"),
          (an.get("test"), chk.get("normality")))
    # ---- post hoc downgrade (subset chosen from 3 cleaned groups)
    out = C.tmp_out("plan_posthoc")
    rc, so, se, res = run("analyze.py", ["--input", str(fx / "three.csv"), "--design", "independent",
                                         "--arm", "group", "--value", "value", "--unit", "specimen",
                                         "--group-a", "ctrl", "--group-b", "high"], out)
    an = read_json(out / "analysis.json") if rc == 0 else {}
    comp = (an.get("comparisons") or [{}])[0]
    rep = (out / "report.md").read_text(encoding="utf-8") if (out / "report.md").is_file() else ""
    check("analyze subset of 3 groups: post_hoc flagged, conclusion downgraded, warning recorded",
          rc == 0 and an.get("post_hoc") is True and res.get("post_hoc") is True
          and comp.get("post_hoc") is True
          and (comp.get("conclusion") or {}).get("conclusion", "").startswith("post_hoc")
          and "POST HOC" in rep and any("post hoc" in w for w in res.get("warnings", [])),
          (an.get("post_hoc"), comp.get("conclusion")))
    # ---- data quality from audit feeds the plan (missing/duplicate/conflict)
    A = [5.1, 4.8, 5.6, 5.0, 4.9, 5.3, 5.2, 4.7, 5.4, 5.5]
    B = [6.2, 5.9, 6.8, 6.1, 6.0, 6.5, 6.3, 5.8, 6.6, 6.4]
    rows = ["specimen,group,value\n"]
    rows += ["A%d,ctrl,%s\n" % (i + 1, v) for i, v in enumerate(A)]
    rows += ["B%d,drug,%s\n" % (i + 1, v) for i, v in enumerate(B)]
    rows.append("A1,ctrl,5.1\n")
    rows += ["S97,ctrl,NA\n", "S98,drug,NA\n", "S99,ctrl,\n", "S100,drug,.\n"]
    rows += ["X1,ctrl,5.5\n", "X1,drug,6.5\n"]
    dirty = write(fx / "dirty.csv", "".join(rows))
    out = C.tmp_out("plan_dirty")
    rc, so, se, res = run("analyze.py", ["--input", str(dirty), "--design", "independent",
                                         "--arm", "group", "--value", "value", "--unit", "specimen"], out)
    plan = read_json(out / "analysis_plan.json") if rc == 0 else {}
    ass = read_json(out / "assumptions.json") if (out / "assumptions.json").is_file() else {}
    md = plan.get("missing_data", {})
    check("cleaning audit feeds analysis_plan missing_data (27 input, 7 excluded: 4 incomplete, 1 dup, 2 conflict)",
          rc == 0 and md.get("input_rows") == 27 and md.get("excluded_rows") == 7
          and md.get("by_action", {}).get("incomplete") == 4
          and md.get("by_action", {}).get("duplicate") == 1
          and md.get("by_action", {}).get("conflict") == 2
          and approx(md.get("exclusion_rate"), 7 / 27.0)
          and (ass.get("data_quality") or {}).get("excluded_rows") == 7, md)
    check("more than 20% excluded rows triggers a warning and a limitation",
          rc == 0 and any("more than 20%" in w for w in res.get("warnings", []))
          and any("more than 20%" in l for l in res.get("limitations", [])), res.get("warnings"))
    # ---- ANOVA plan / assumptions / unified comparisons
    out = C.tmp_out("plan_anova")
    rc, so, se, res = run("welch_anova.py", ["--input", str(fx / "three.csv"), "--group", "group",
                                             "--value", "value", "--unit", "specimen", "--kruskal"], out)
    an = read_json(out / "anova.json") if rc == 0 else {}
    plan = read_json(out / "analysis_plan.json") if (out / "analysis_plan.json").is_file() else {}
    ass = read_json(out / "assumptions.json") if (out / "assumptions.json").is_file() else {}
    pids = [t.get("id") for t in plan.get("planned_tests", [])]
    comps = an.get("comparisons", [])
    check("ANOVA analysis_plan.json: omnibus + 3 pairwise planned tests, Holm family size 3",
          rc == 0 and pids == ["omnibus", "pair:ctrl|drug", "pair:ctrl|high", "pair:drug|high"]
          and plan.get("multiplicity", {}).get("method") == "holm"
          and plan.get("multiplicity", {}).get("family_size") == 3
          and res.get("plan") == "analysis_plan.json"
          and res.get("assumptions") == "assumptions.json",
          (pids, plan.get("multiplicity")))
    chk = {c.get("check"): c for c in ass.get("checks", [])}
    check("ANOVA assumptions.json: normality/variance/group_count checks, Welch chosen without switch",
          ass.get("chosen_test") == "welch_anova" and ass.get("recommended_test") == "welch_anova"
          and ass.get("assumption_driven_switch") is False
          and chk.get("group_count", {}).get("passed") is True
          and chk.get("normality", {}).get("passed") is True
          and chk.get("variance_homogeneity", {}).get("passed") is True
          and "selection_rule" in ass, (ass.get("chosen_test"), chk))
    pw = an.get("pairwise", [])
    check("ANOVA comparisons: estimate/CI/effect/p_raw/p_adjusted/n, consistent with pairwise and CI",
          len(comps) == 3 and len(pw) == 3
          and comps[0]["p_raw"] == pw[0]["p"] and comps[0]["p_adjusted"] == pw[0]["adjusted_p"]
          and comps[0]["ci_lower"] == pw[0]["ci_lower"] and comps[0]["ci_upper"] == pw[0]["ci_upper"]
          and comps[0]["n"] == pw[0]["n"] == 20 and comps[0]["correction"] == "holm"
          and (comps[0].get("effect_size") or {}).get("name") == "cohens_d"
          and all(c["conclusion"]["conclusion_consistent"] is True for c in comps)
          and all(c["conclusion"]["significant_adjusted"] is True for c in comps)
          and comps[0]["conclusion"]["ci_excludes_zero"] is True, comps[:1])
    check("ANOVA planned vs reported: omitted_tests and unexpected_tests empty",
          res.get("omitted_tests") == [] and res.get("unexpected_tests") == []
          and an.get("test_reconciliation", {}).get("planned_tests") == pids
          and an.get("test_reconciliation", {}).get("reported_tests") == pids,
          an.get("test_reconciliation"))
    # ---- ANOVA --test auto: non-normal groups -> Kruskal-Wallis primary
    s3 = write(fx / "skew3.csv", "specimen,group,value\n" + "".join(
        [("a%d,A,%s\n" % (i, v)) for i, v in enumerate([1, 1, 1, 1, 1, 2, 2, 3])]
        + [("b%d,B,%s\n" % (i, v)) for i, v in enumerate([1, 1, 1, 1, 2, 2, 3, 5])]
        + [("c%d,C,%s\n" % (i, v)) for i, v in enumerate([1, 1, 1, 2, 2, 3, 4, 6])]))
    out = C.tmp_out("plan_anova_auto")
    rc, so, se, res = run("welch_anova.py", ["--input", str(s3), "--group", "group", "--value", "value",
                                             "--unit", "specimen", "--test", "auto"], out)
    an = read_json(out / "anova.json") if rc == 0 else {}
    ass = read_json(out / "assumptions.json") if (out / "assumptions.json").is_file() else {}
    rep = (out / "report.md").read_text(encoding="utf-8") if (out / "report.md").is_file() else ""
    chk = {c.get("check"): c for c in ass.get("checks", [])}
    check("ANOVA --test auto (non-normal): Kruskal-Wallis becomes primary, switch recorded",
          rc == 0 and an.get("primary_test") == "kruskal_wallis"
          and (an.get("kruskal_wallis") or {}).get("H") is not None
          and ass.get("chosen_test") == "kruskal_wallis"
          and ass.get("assumption_driven_switch") is True
          and chk.get("normality", {}).get("passed") is False
          and "PRIMARY" in rep and "Kruskal-Wallis" in rep,
          (an.get("primary_test"), chk.get("normality")))
    # ---- ANOVA post hoc: 3 of 4 groups -> downgraded
    four = write(fx / "four4.csv", "specimen,group,value\n" + "".join(
        "d%d,D,%s\n" % (i, v) for i, v in enumerate([8.5, 8.8, 8.2, 8.9, 8.4, 8.7, 8.3, 8.6]))
        + THREE_CSV.split("\n", 1)[1])
    out = C.tmp_out("plan_anova_posthoc")
    rc, so, se, res = run("welch_anova.py", ["--input", str(four), "--group", "group", "--value", "value",
                                             "--unit", "specimen", "--groups", "ctrl,drug,high"], out)
    an = read_json(out / "anova.json") if rc == 0 else {}
    rep = (out / "report.md").read_text(encoding="utf-8") if (out / "report.md").is_file() else ""
    check("ANOVA --groups subset of 4: post_hoc flagged and pairwise conclusions downgraded",
          rc == 0 and an.get("post_hoc") is True and res.get("post_hoc") is True
          and all(c.get("post_hoc") is True for c in an.get("comparisons", []))
          and all(c["conclusion"]["conclusion"].startswith("post_hoc")
                  for c in an.get("comparisons", []))
          and "POST HOC" in rep,
          (an.get("post_hoc"), (an.get("comparisons") or [{}])[0].get("conclusion")))
    # ---- reconcile_tests unit check: planned but unreported -> omitted
    rec = d2_common.reconcile_tests([{"id": "a"}, {"id": "b"}, {"id": "c"}],
                                    [{"id": "a", "p": 0.1}, {"id": "c", "p": 0.2}])
    check("reconcile_tests: planned-but-unreported tests land in omitted_tests",
          rec["omitted_tests"] == ["b"] and rec["unexpected_tests"] == []
          and rec["reported_tests"] == ["a", "c"], rec)
    # ---- regression plan / assumptions / comparisons
    out = C.tmp_out("plan_reg")
    rc, so, se, res = run("regression.py", ["--input", str(fx / "reg.csv"), "--y", "y", "--x", "x1,x2,x3",
                                            "--unit", "id", "--order-by", "run"], out)
    an = read_json(out / "regression.json") if (out / "regression.json").is_file() else {}
    plan = read_json(out / "analysis_plan.json") if (out / "analysis_plan.json").is_file() else {}
    ass = read_json(out / "assumptions.json") if (out / "assumptions.json").is_file() else {}
    pids = [t.get("id") for t in plan.get("planned_tests", [])]
    chk = {c.get("check"): c for c in ass.get("checks", [])}
    comps = an.get("comparisons", [])
    check("regression plan/assumptions: overall F + coefficients planned, checks recorded, HC3 rec",
          rc == 0 and pids == ["overall_f", "coef:intercept", "coef:x1", "coef:x2", "coef:x3"]
          and all(k in chk for k in ("sample_size", "residual_normality", "homoscedasticity",
                                     "multicollinearity", "independence"))
          and chk.get("residual_normality", {}).get("passed") is True
          and chk.get("homoscedasticity", {}).get("passed") is True
          and ass.get("recommended_test") == "ols_classical"
          and ass.get("chosen_test") == "ols_classical+HC3_sensitivity"
          and ass.get("assumption_driven_switch") is False
          and res.get("omitted_tests") == [] and res.get("unexpected_tests") == [],
          (pids, chk))
    check("regression comparisons: per-term estimate/CI/standardized beta/p/n and p_adjusted=p_raw",
          len(comps) == 4 and comps[1]["n"] == 40 and comps[1]["p_adjusted"] == comps[1]["p_raw"]
          and (comps[1].get("effect_size") or {}).get("name") == "standardized_beta"
          and comps[1]["ci_lower"] < comps[1]["estimate"] < comps[1]["ci_upper"]
          and comps[0].get("effect_size") is None
          and comps[1]["conclusion"]["conclusion_consistent"] is True, comps[1])
    # ---- --verify: replay ok, byte-identical rerun, tamper -> failed
    out = C.tmp_out("verify_paired")
    args = ["--input", str(fx / "paired.csv"), "--pair", "base:comp", "--unit", "specimen", "--verify"]
    rc, so, se, res = run("analyze.py", args, out)
    check("analyze --verify: rc 0, verify.status ok, artifacts compared, verify block in result.json",
          rc == 0 and res.get("status") == "ok"
          and res.get("verify", {}).get("status") == "ok"
          and res["verify"].get("mismatched_files") == []
          and res["verify"].get("files_compared", 0) >= 9
          and res["verify"].get("replay_exit_code") == 0, res.get("verify"))
    out_b = C.tmp_out("verify_paired_b")
    run("analyze.py", args, out_b)
    check("--verify rerun byte-identical (verify block is deterministic)",
          dir_digest(out) == dir_digest(out_b))
    apath = out / "analysis.json"
    apath.write_text(apath.read_text(encoding="utf-8") + " ", encoding="utf-8")
    res2, ok = d2_common.apply_verify(out, res, SKILL_DIR / "analyze.py",
                                      args + ["--out", str(out)])
    after = read_json(out / "result.json")
    check("apply_verify mismatch: status failed, stage verify, only tampered file named, result rewritten",
          ok is False and res2.get("status") == "failed" and res2.get("stage") == "verify"
          and res2.get("verify", {}).get("mismatched_files") == ["analysis.json"]
          and after.get("status") == "failed" and after.get("stage") == "verify"
          and "analysis.json" in after.get("error", ""),
          res2.get("verify"))
    # --verify on the other modules + stat_run forwarding
    out = C.tmp_out("verify_anova")
    rc, so, se, res = run("welch_anova.py", ["--input", str(fx / "three.csv"), "--group", "group",
                                             "--value", "value", "--unit", "specimen", "--verify"], out)
    check("welch_anova --verify: rc 0 and verify ok", rc == 0
          and res.get("verify", {}).get("status") == "ok", res.get("verify"))
    out = C.tmp_out("verify_reg")
    rc, so, se, res = run("regression.py", ["--input", str(fx / "reg.csv"), "--y", "y", "--x", "x1,x2",
                                            "--verify"], out)
    check("regression --verify: rc 0 and verify ok", rc == 0
          and res.get("verify", {}).get("status") == "ok", res.get("verify"))
    out = C.tmp_out("verify_sql")
    rc, so, se, res = run("sqlite_extract.py", ["--input", str(fx / "trial.db"), "--table", "测定结果",
                                                "--columns", "编号,组别,活性", "--verify"], out)
    check("sqlite_extract --verify: rc 0 and verify ok (db read-only replay)",
          rc == 0 and res.get("verify", {}).get("status") == "ok"
          and (out / "data.csv").is_file(), res.get("verify"))
    out = C.tmp_out("verify_route")
    rc, so, se, res = run("stat_run.py", ["--input", str(fx / "two.csv"), "--verify"], out)
    check("stat_run --verify forwards to the target module: rc 0 and verify ok",
          rc == 0 and res.get("verify", {}).get("status") == "ok"
          and res.get("analysis") == "analysis.json", res.get("verify"))

def test_encoding_and_ragged(fx):
    u16 = fx / "u16.csv"
    u16.write_bytes(("id,grp,val\n" + "".join("a%d,A,%.2f\n" % (i, 1 + i * 0.1) for i in range(4))
                     + "".join("b%d,B,%.2f\n" % (i, 2 + i * 0.1) for i in range(4))).encode("utf-16"))
    out = C.tmp_out("u16")
    rc, so, se, res = run("analyze.py", ["--input", str(u16), "--design", "independent"], out)
    an = read_json(out / "analysis.json") if rc == 0 else {}
    check("UTF-16 BOM table decodes (encoding utf-16, exit 0 ok)",
          rc == 0 and res["status"] == "ok" and an["input"]["encoding"] == "utf-16", (rc, res and res.get("error")))
    gb = fx / "gb.csv"
    gb.write_bytes(("编号,组别,数值\n" + "".join("a%d,对照,%.2f\n" % (i, 1 + i * 0.1) for i in range(4))
                    + "".join("b%d,给药,%.2f\n" % (i, 2 + i * 0.1) for i in range(4))).encode("gb18030"))
    out = C.tmp_out("gb")
    rc, so, se, res = run("analyze.py", ["--input", str(gb)], out)
    an = read_json(out / "analysis.json") if rc == 0 else {}
    plan = read_json(out / "plan.json") if (out / "plan.json").is_file() else {}
    check("GB18030 chinese header + structural fallback: exit 0 ok, plan column_inference=structural_fallback",
          rc == 0 and res["status"] == "ok" and plan.get("column_inference") == "structural_fallback"
          and an.get("group_column") == "组别" and an.get("value_column") == "数值", (rc, plan, res and res.get("error")))
    semi = fx / "semi.csv"
    semi.write_text("id;grp;val\n" + "".join("a%d;A;%.1f\n" % (i, 1 + i * 0.2) for i in range(5))
                    .replace(".", ",") + "".join("b%d;B;%.1f\n" % (i, 2 + i * 0.2) for i in range(5)).replace(".", ","))
    out = C.tmp_out("semi")
    rc, so, se, res = run("analyze.py", ["--input", str(semi), "--design", "independent"], out)
    an = read_json(out / "analysis.json") if rc == 0 else {}
    d = an.get("descriptives", [{}, {}, {}])
    check("semicolon delimiter + decimal comma: exit 0 ok, means 1.4 and 2.4",
          rc == 0 and res["status"] == "ok" and approx(d[0].get("mean"), 1.4) and approx(d[1].get("mean"), 2.4),
          [x.get("mean") for x in d[:2]])

    rag = write(fx / "ragged.csv", "id,x1,x2,y\n1,1.0,2.0,3.1\n2,2.0,1.0\n3,3.0,3.0,6.2\n4,4.0,2.0,7.9\n5,5.0,5.0,10.1\n6,6.0,1.0\n7,7.0,2.0,11.2\n")
    out = C.tmp_out("ragged")
    rc, so, se, res = run("regression.py", ["--input", str(rag), "--y", "y", "--x", "x1,x2"], out)
    an = read_json(out / "regression.json") if rc == 0 else {}
    audit = read_json(out / "audit.json") if (out / "audit.json").is_file() else {}
    actions = [(r["row"], r["action"]) for r in audit.get("rows", [])]
    check("ragged CSV short rows padded: exit 0 ok, input.ragged_rows=2, audit marks rows 3 and 7 incomplete",
          rc == 0 and res["status"] == "ok" and an["input"].get("ragged_rows") == 2
          and actions == [(3, "incomplete"), (7, "incomplete")], (rc, actions, an.get("input")))
    rag2 = write(fx / "ragged_pair.csv", "specimen,base,comp\nS1,1,2\nS2,1\nS3,2,4\nS4,3,5\nS5\n")
    out = C.tmp_out("ragged_pair")
    rc, so, se, res = run("analyze.py", ["--input", str(rag2), "--pair", "base:comp", "--unit", "specimen",
                                         "--design", "paired"], out)
    check("ragged paired CSV: exit 0 ok, 3 complete pairs analysed",
          rc == 0 and res["status"] == "ok"
          and read_json(out / "analysis.json")["primary"]["n_pairs"] == 3, (rc, res and res.get("error")))

def test_contract_and_failures(fx):
    # nested contract paths, aliases, unknown key warning
    cdir = C.dir("indir")
    case = {"case_id": "c-001", "measurement_unit": "mg/L",
            "output_contract": {"analysis": {"value": "res/anova.json"}, "markdown": "res/report.md",
                                "figure": "res/plot.svg", "audit": {"value": "res/audit.json"},
                                "script": "code/welch_anova.py", "bogus_key": "x.json"}}
    write(cdir / "case.json", json.dumps(case, ensure_ascii=False))
    write(cdir / "data.csv", THREE_CSV)
    out = C.tmp_out("contract_ok")
    rc, so, se, res = run("stat_run.py", ["--input", str(cdir), "--case", str(cdir / "case.json")], out)
    check("dir input (csv+case.json) auto routes to ANOVA: exit 0 ok, case_id echoed",
          rc == 0 and res and res["status"] == "ok" and res["case_id"] == "c-001", (rc, res and res.get("error")))
    check("nested contract paths + aliases honoured (res/anova.json, res/report.md, res/plot.svg, code/welch_anova.py)",
          all((out / f).is_file() for f in ("res/anova.json", "res/report.md", "res/plot.svg",
                                            "res/audit.json", "code/welch_anova.py"))
          and res["analysis"] == "res/anova.json" and res["plots"] == "res/plot.svg"
          and res["report"] == "res/report.md" and res["script"] == "code/welch_anova.py",
          sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file()))
    check("unknown contract key warns (not silently dropped)",
          any("bogus_key" in w for w in res["warnings"]), res["warnings"])
    an = read_json(out / "res" / "anova.json")
    check("case.json measurement_unit propagated to analysis/report (mg/L)",
          an["unit"] == "mg/L" and an["unit_source"] == "case.json:measurement_unit"
          and "mg/L" in (out / "res" / "report.md").read_text(encoding="utf-8"), an["unit"])

    # contract key recognised globally but not produced by analyze.py -> warning
    c2 = write(fx / "c2.json", json.dumps({"case_id": "c2", "output_contract": {"data": "cleaned.csv", "analysis": "a.json"}}))
    out = C.tmp_out("c2")
    rc, so, se, res = run("analyze.py", ["--input", str(fx / "two.csv"), "--case", str(c2), "--design", "independent",
                                         "--arm", "group", "--value", "value", "--unit", "specimen"], out)
    check("contract key 'data' not produced by analyze.py warns and keeps default keys",
          rc == 0 and any("'data'" in w and "not produced" in w for w in res["warnings"])
          and res["analysis"] == "a.json" and res["report"] == "report.md", res.get("warnings"))

    # path escape rejected
    c3 = write(fx / "c3.json", json.dumps({"case_id": "c3", "output_contract": {"analysis": "../evil.json"}}))
    out = C.tmp_out("c3")
    rc, so, se, res = run("analyze.py", ["--input", str(fx / "two.csv"), "--case", str(c3), "--design", "independent",
                                         "--arm", "group", "--value", "value", "--unit", "specimen"], out)
    check("contract path escape rejected: exit 2 failed, all contract keys present and null",
          rc == 2 and res["status"] == "failed" and "unsafe output_contract path" in res["error"]
          and all(k in res and res[k] is None for k in ("analysis", "audit", "plots", "report", "script"))
          and res["case_id"] == "c3", res)

    # unit ambiguity / task.md / expected-unit precedence
    c4 = write(fx / "c4.json", json.dumps({"case_id": "u1", "unit": "specimen"}))
    out = C.tmp_out("unit_amb")
    rc, so, se, res = run("analyze.py", ["--input", str(fx / "two.csv"), "--case", str(c4), "--design", "independent",
                                         "--arm", "group", "--value", "value", "--unit", "specimen"], out)
    an = read_json(out / "analysis.json") if rc == 0 else {}
    check("case.json legacy unit == unit column name: ambiguous -> unit null + warning + neutral report",
          rc == 0 and an.get("unit") is None and an.get("unit_source") == "case.json:unit(ambiguous)"
          and any("experimental-unit identifier column" in w for w in res["warnings"])
          and "measurement unit not specified" in (out / "report.md").read_text(encoding="utf-8"), an.get("unit_source"))
    task = write(fx / "task.md", "请分析数据，单位 mg/L，按组别比较。\n")
    out = C.tmp_out("unit_task")
    rc, so, se, res = run("analyze.py", ["--input", str(fx / "two.csv"), "--case", str(c4), "--design", "independent",
                                         "--arm", "group", "--value", "value", "--unit", "specimen",
                                         "--task", str(task)], out)
    an = read_json(out / "analysis.json") if rc == 0 else {}
    check("unit fallback order: task.md '单位 mg/L' used when case.json unit is ambiguous",
          rc == 0 and an.get("unit") == "mg/L" and an.get("unit_source") == "task.md", an.get("unit"))
    out = C.tmp_out("unit_exp")
    rc, so, se, res = run("analyze.py", ["--input", str(fx / "two.csv"), "--case", str(c4), "--task", str(task),
                                         "--design", "independent", "--arm", "group", "--value", "value",
                                         "--unit", "specimen", "--expected-unit", "kPa"], out)
    an = read_json(out / "analysis.json") if rc == 0 else {}
    check("--expected-unit beats case.json/task.md", an.get("unit") == "kPa"
          and an.get("unit_source") == "--expected-unit", an.get("unit_source"))

    # header-only / empty / binary
    hdr = write(fx / "hdr.csv", "specimen,base,comp\n")
    out = C.tmp_out("hdr_auto")
    rc, so, se, res = run("stat_run.py", ["--input", str(hdr)], out)
    check("header-only via stat_run: exit 2 failed 'no usable data rows', contract null",
          rc == 2 and res and res["status"] == "failed" and "no usable data rows" in res["error"]
          and res["analysis"] is None and no_traceback(se), res)
    out = C.tmp_out("hdr_pair")
    rc, so, se, res = run("analyze.py", ["--input", str(hdr), "--design", "paired", "--pair", "base:comp",
                                         "--unit", "specimen"], out)
    check("header-only direct paired: exit 2 failed (was exit 0 partial before fix)",
          rc == 2 and res and res["status"] == "failed" and "no usable data rows" in res["error"], (rc, res))
    emp = write(fx / "empty.csv", "")
    out = C.tmp_out("empty")
    rc, so, se, res = run("stat_run.py", ["--input", str(emp)], out)
    check("empty file: exit 2 failed 'input table is empty', no traceback",
          rc == 2 and res and res["status"] == "failed" and "input table is empty" in res["error"]
          and no_traceback(se), res)
    binf = fx / "bin.csv"
    binf.write_bytes(b"a,b\n1,2\x00\x00\x01\n")
    out = C.tmp_out("bin")
    rc, so, se, res = run("stat_run.py", ["--input", str(binf)], out)
    check("binary NUL file: exit 2 failed 'binary input', no traceback",
          rc == 2 and res and res["status"] == "failed" and "binary input" in res["error"]
          and no_traceback(se), res)
    badcase = write(fx / "badcase.json", "{not valid json")
    out = C.tmp_out("badcase")
    rc, so, se, res = run("stat_run.py", ["--input", str(hdr), "--case", str(badcase)], out)
    check("stat_run bad case.json on routing failure: exit 2 failed result.json, no traceback",
          rc == 2 and res and res["status"] == "failed" and "no usable data rows" in res["error"]
          and "case.json also unusable" in res["error"] and no_traceback(se), res)
    out = C.tmp_out("badcase2")
    rc, so, se, res = run("analyze.py", ["--input", str(fx / "two.csv"), "--case", str(badcase), "--design", "independent",
                                         "--arm", "group", "--value", "value"], out)
    check("analyze bad case.json: exit 2 failed 'cannot read case file', no traceback",
          rc == 2 and res and res["status"] == "failed" and "cannot read case file" in res["error"]
          and no_traceback(se), res)
    badhdr = write(fx / "badhdr.csv", "a,a\n1,2\n")
    out = C.tmp_out("badhdr")
    rc, so, se, res = run("stat_run.py", ["--input", str(badhdr)], out)
    check("duplicate header names: exit 2 failed 'distinct non-empty header', no traceback",
          rc == 2 and res and res["status"] == "failed" and "distinct non-empty header" in res["error"]
          and no_traceback(se), res)
    out = C.tmp_out("missing")
    rc, so, se, res = run("stat_run.py", ["--input", str(fx / "nope.csv")], out)
    check("missing input via stat_run: exit 2 failed 'input file not found', result.json written",
          rc == 2 and res and res["status"] == "failed" and "input file not found" in res["error"]
          and res["analysis"] is None and no_traceback(se), res)

def test_routing(fx):
    # explicit --design paired without --pair: auto-detects exactly two numeric columns
    two = write(fx / "two_num.csv", "id,before,after\n" + "".join(
        "%d,%.3f,%.3f\n" % (i, 1 + i * 0.1, 2 + i * 0.13) for i in range(1, 8)))
    out = C.tmp_out("r_paired_explicit")
    rc, so, se, res = run("stat_run.py", ["--input", str(two), "--design", "paired"], out)
    an = read_json(out / "analysis.json") if rc == 0 else {}
    check("stat_run --design paired (no --pair): auto pair id=base:before, after; exit 0 ok",
          rc == 0 and res["status"] == "ok" and an.get("baseline_column") == "before"
          and an.get("comparison_column") == "after", (rc, an.get("baseline_column"), res and res.get("error")))
    # explicit --design paired on 3 numeric columns: failed result.json, exit 2
    three = write(fx / "four_num.csv", "a,b,c,d\n1,2,3,4\n2,4,5,7\n3,6,8,10\n4,8,9,11\n5,10,12,15\n")
    out = C.tmp_out("r_paired_fail")
    rc, so, se, res = run("stat_run.py", ["--input", str(three), "--design", "paired"], out)
    check("stat_run --design paired on 4 numeric cols (no 2-col pair): exit 2 failed mentioning --pair",
          rc == 2 and res and res["status"] == "failed" and "--pair" in res["error"]
          and res["analysis"] is None and no_traceback(se), res)
    # forwarded options after '--', with --out before '--'
    out = C.tmp_out("r_dashdash")
    argv = [str(SKILL_DIR / "stat_run.py"), "--input", str(fx / "two.csv"), "--out", str(out),
            "--", "--unit", "specimen", "--test", "mannwhitney"]
    proc = subprocess.run([PY, "-B"] + argv, cwd=str(C.root), env=ENV, capture_output=True, text=True, encoding="utf-8")
    res = read_json(out / "result.json") if (out / "result.json").is_file() else None
    an = read_json(out / "analysis.json") if (out / "analysis.json").is_file() else {}
    check("stat_run forwards args after '--': routes independent and runs Mann-Whitney",
          proc.returncode == 0 and res["status"] == "ok" and an.get("test") == "mannwhitney", (proc.returncode, proc.stderr[:200]))
    # explicit forwarded --arm/--value/--group honoured during routing
    out = C.tmp_out("r_override")
    rc, so, se, res = run("stat_run.py", ["--input", str(fx / "two.csv"), "--design", "auto", "--",
                                          "--arm", "group", "--value", "value", "--unit", "specimen"], out)
    an = read_json(out / "analysis.json") if rc == 0 else {}
    check("stat_run honours forwarded --arm/--value: independent ok",
          rc == 0 and res["status"] == "ok" and an.get("group_column") == "group"
          and an.get("value_column") == "value", (rc, res and res.get("error")))
    # directory with a single sqlite database
    dbdir = C.dir("dbdir")
    make_db(dbdir / "data.db")
    out = C.tmp_out("r_dbdir")
    rc, so, se, res = run("stat_run.py", ["--input", str(dbdir), "--table", "测定结果"], out)
    check("stat_run auto on directory holding one .db: routes extract, exit 0 ok",
          rc == 0 and res and res["status"] == "ok" and (out / "data.csv").is_file(),
          (rc, res and res.get("error")))
    out = C.tmp_out("r_sqdir")
    rc, so, se, res = run("sqlite_extract.py", ["--input", str(dbdir), "--table", "测定结果"], out)
    check("sqlite_extract on directory proxy: resolves single file, exit 0 ok",
          rc == 0 and res and res["status"] == "ok", (rc, res and res.get("error")))

def test_determinism(fx):
    cases = [
        ("auto_paired", "stat_run.py", ["--input", str(fx / "paired.csv")]),
        ("auto_two", "stat_run.py", ["--input", str(fx / "two.csv")]),
        ("auto_three", "stat_run.py", ["--input", str(fx / "three.csv")]),
        ("regression", "regression.py", ["--input", str(fx / "reg.csv"), "--y", "y", "--x", "x1,x2,x3",
                                         "--unit", "id", "--order-by", "run"]),
        ("sqlite", "sqlite_extract.py", ["--input", str(fx / "trial.db"), "--table", "测定结果",
                                         "--columns", "编号,组别,活性"]),
    ]
    for name, script, args in cases:
        a, b = C.tmp_out("det_a_" + name), C.tmp_out("det_b_" + name)
        ra, _, _, resa = run(script, args, a)
        rb, _, _, resb = run(script, args, b)
        same = dir_digest(a) == dir_digest(b)
        check("determinism: %s rerun byte-identical (%d files)" % (name, len(dir_digest(a))),
              ra == 0 and rb == 0 and same and resa["status"] == resb["status"],
              (ra, rb, set(dir_digest(a)) ^ set(dir_digest(b))))
    # no temp-directory absolute paths leaked into any produced text artifact
    leak = False
    for out in [p for p in C.root.iterdir() if p.is_dir() and p.name.startswith("out_")]:
        for f in out.rglob("*"):
            if f.is_file() and f.suffix in (".json", ".md", ".csv", ".svg"):
                txt = f.read_text(encoding="utf-8", errors="replace")
                if str(C.root) in txt:
                    leak = True
    check("outputs contain no temp-directory absolute paths", not leak)

def scipy_crosscheck():
    try:
        import numpy as np
        from scipy import stats
    except Exception as exc:
        print("SKIP  scipy cross-check (%s)" % type(exc).__name__)
        return
    checks = []
    paired = C.samples.get("paired")
    if paired:
        dd = np.array([10.9, 11.0, 11.5, 10.8, 11.2, 11.9, 10.6, 11.4]) - \
            np.array([10.1, 10.4, 10.2, 10.7, 10.0, 10.5, 10.3, 10.6])
        r = stats.ttest_rel([10.9, 11.0, 11.5, 10.8, 11.2, 11.9, 10.6, 11.4],
                            [10.1, 10.4, 10.2, 10.7, 10.0, 10.5, 10.3, 10.6])
        checks.append(("paired t/p vs scipy.ttest_rel", approx(paired["primary"]["t"], float(r.statistic), 1e-9)
                       and approx(paired["primary"]["p"], float(r.pvalue), 1e-9)))
        sw = stats.shapiro(dd)
        # SciPy uses the AS R94 approximation; Royston (1995) differs by ~2e-9 in the tail p
        checks.append(("paired Shapiro W/p vs scipy.shapiro", approx(paired["diagnostics"][0]["W"], float(sw.statistic), 1e-6)
                       and approx(paired["diagnostics"][0]["p"], float(sw.pvalue), 1e-6)))
    welch = C.samples.get("welch")
    if welch:
        A = [5.1, 4.8, 5.6, 5.0, 4.9, 5.3, 5.2, 4.7, 5.4, 5.5]
        B = [6.2, 5.9, 6.8, 6.1, 6.0, 6.5, 6.3, 5.8, 6.6, 6.4]
        tw = stats.ttest_ind(B, A, equal_var=False)
        ts = stats.ttest_ind(B, A, equal_var=True)
        checks.append(("Welch t/df/p vs scipy.ttest_ind(equal_var=False)",
                       approx(welch["primary"]["t"], float(tw.statistic), 1e-9)
                       and approx(welch["primary"]["p"], float(tw.pvalue), 1e-9)
                       and approx(welch["primary"]["df"], float(tw.df), 1e-9)))
        lev = stats.levene(A, B, center="median")
        checks.append(("Levene(median) F/p vs scipy.levene",
                       approx(welch["diagnostics"][2]["F"], float(lev.statistic), 1e-9)
                       and approx(welch["diagnostics"][2]["p"], float(lev.pvalue), 1e-9)))
        del ts
    mwu = C.samples.get("mwu")
    if mwu:
        A = [5.1, 4.8, 5.6, 5.0, 4.9, 5.3, 5.2, 4.7, 5.4, 5.5]
        B = [6.2, 5.9, 6.8, 6.1, 6.0, 6.5, 6.3, 5.8, 6.6, 6.4]
        m = stats.mannwhitneyu(A, B, alternative="two-sided", method="exact")
        checks.append(("Mann-Whitney exact U/p vs scipy (method='exact')",
                       approx(mwu["primary"]["U"], float(m.statistic), 1e-12)
                       and approx(mwu["primary"]["p"], float(m.pvalue), 1e-12)))
    an = C.samples.get("anova")
    if an:
        A = [5.1, 4.8, 5.6, 5.0, 4.9, 5.3, 5.2, 4.7, 5.4, 5.5]
        B = [6.2, 5.9, 6.8, 6.1, 6.0, 6.5, 6.3, 5.8, 6.6, 6.4]
        Cc = [7.5, 8.0, 7.2, 7.8, 7.1, 7.9, 7.4, 7.7, 7.3, 7.6]
        kw = stats.kruskal(A, B, Cc)
        bf = stats.levene(A, B, Cc, center="median")
        checks.append(("Kruskal-Wallis H/p vs scipy.kruskal", approx(an["kruskal_wallis"]["H"], float(kw.statistic), 1e-9)
                       and approx(an["kruskal_wallis"]["p"], float(kw.pvalue), 1e-9)))
        checks.append(("Brown-Forsythe F/p vs scipy.levene(center='median')",
                       approx(an["brown_forsythe"]["F"], float(bf.statistic), 1e-9)
                       and approx(an["brown_forsythe"]["p"], float(bf.pvalue), 1e-9)))
        # Welch ANOVA recomputed independently from the formula
        ns = np.array([10.0, 10.0, 10.0]); ms = np.array([np.mean(A), np.mean(B), np.mean(Cc)])
        vs = np.array([np.var(A, ddof=1), np.var(B, ddof=1), np.var(Cc, ddof=1)])
        k = 3; w = ns / vs; wg = np.sum(w * ms) / np.sum(w)
        term = np.sum((1 - w / np.sum(w)) ** 2 / (ns - 1))
        F = (np.sum(w * (ms - wg) ** 2) / (k - 1)) / (1 + (2 * (k - 2) / (k * k - 1)) * term)
        df2 = (k * k - 1) / (3 * term)
        checks.append(("Welch ANOVA F/df2/p vs independent formula + scipy.f.sf",
                       approx(an["F"], float(F), 1e-10) and approx(an["df2"], float(df2), 1e-10)
                       and approx(an["p"], float(stats.f.sf(F, k - 1, df2)), 1e-10)))
    reg = C.samples.get("reg")
    if reg:
        rows = [l.split(",") for l in REGRESSION_CSV.strip().splitlines()[1:]]
        x1 = np.array([float(r[2]) for r in rows]); x2 = np.array([float(r[3]) for r in rows])
        x3 = np.array([float(r[4]) for r in rows]); y = np.array([float(r[5]) for r in rows])
        X = np.column_stack([np.ones(len(y)), x1, x2, x3])
        beta = np.linalg.lstsq(X, y, rcond=None)[0]
        e = y - X @ beta
        mse = float(e @ e) / (len(y) - 4)
        se = np.sqrt(np.diag(np.linalg.inv(X.T @ X)) * mse)
        pv = 2 * stats.t.sf(np.abs(beta / se), len(y) - 4)
        h = np.diag(X @ np.linalg.inv(X.T @ X) @ X.T)
        V = np.linalg.inv(X.T @ X) @ (X.T @ np.diag(e ** 2 / (1 - h) ** 2) @ X) @ np.linalg.inv(X.T @ X)
        se3 = np.sqrt(np.diag(V))
        coef = reg["coefficients"]
        checks.append(("OLS beta/SE/p and HC3 SE vs numpy (lstsq + sandwich)",
                       all(approx(c["estimate"], float(b), 1e-9) for c, b in zip(coef, beta))
                       and all(approx(c["se"], float(s), 1e-9) for c, s in zip(coef, se))
                       and all(approx(c["p"], float(p), 1e-9) for c, p in zip(coef, pv))
                       and all(approx(c["hc3_se"], float(s), 1e-9) for c, s in zip(coef, se3))))
        pr = stats.pearsonr(y, x1)
        sp = stats.spearmanr(y, x1)
        checks.append(("Pearson/Spearman y~x1 vs scipy",
                       approx(reg["correlation"]["pearson"]["y~x1"]["r"], float(pr.statistic), 1e-9)
                       and approx(reg["correlation"]["spearman"]["y~x1"]["r"], float(sp.statistic), 1e-9)))
        aux = np.linalg.lstsq(X, e ** 2, rcond=None)[0]
        ae = e ** 2 - X @ aux
        bp = len(y) * (1 - float(ae @ ae) / float(np.sum((e ** 2 - np.mean(e ** 2)) ** 2)))
        checks.append(("Breusch-Pagan LM/p vs numpy + scipy.chi2.sf",
                       approx(reg["residual_diagnostics"]["breusch_pagan"]["lm"], bp, 1e-8)
                       and approx(reg["residual_diagnostics"]["breusch_pagan"]["p"], float(stats.chi2.sf(bp, 3)), 1e-8)))
    for name, ok in checks:
        check("scipy cross-check: " + name, ok)

def main():
    print("skill dir : %s" % SKILL_DIR)
    print("temp dir  : %s" % C.root)
    C.skill_before = tree_state(SKILL_DIR)
    fx = fixture_files()
    tests = [test_paired_t, test_paired_row_index, test_paired_wilcoxon, test_paired_degenerate,
             test_independent, test_independent_edges, test_anova, test_anova_edges,
             test_regression, test_regression_edges, test_sqlite,
             test_plan_assumptions_and_verify, test_encoding_and_ragged,
             test_contract_and_failures, test_routing, test_determinism]
    for fn in tests:
        try:
            fn(fx)
        except Exception as exc:  # a selftest bug or a crash is a failure, never hidden
            import traceback
            check("%s raised %s" % (fn.__name__, type(exc).__name__), False, exc)
            traceback.print_exc()
    scipy_crosscheck()
    after = tree_state(SKILL_DIR)
    check("skill directory unchanged during the whole run (files+dirs+sha256)",
          after == C.skill_before,
          set(after[0]) ^ set(C.skill_before[0]) or set(after[1]) ^ set(C.skill_before[1]))
    bad = [p for p in SKILL_DIR.rglob("*") if p.name == "__pycache__" or p.suffix == ".pyc"]
    check("no __pycache__ / .pyc in skill directory", not bad, bad)
    print("")
    print("RESULT: %d passed, %d failed" % (C.passed, C.failed))
    if C.failed:
        print("FAILED: " + ", ".join(C.failures))
    if os.environ.get("D2_KEEP_TMP") == "1":
        print("kept temp dir: %s" % C.root)
    else:
        shutil.rmtree(C.root, ignore_errors=True)
    return 1 if C.failed else 0

if __name__ == "__main__":
    sys.exit(main())
