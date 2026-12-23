#!/usr/bin/env python3
"""selftest.py -- offline self-test for the scientific-figure-pipeline skill.

    python -B selftest.py            # full run, exit 0 = all checks passed
    python -B selftest.py -v         # also print per-check details

Everything is built in a temporary directory (tempfile.mkdtemp) and removed
afterwards: synthetic CSV inputs, plans and contracts, small 300-dpi figures.
Nothing is written into the skill directory.  Expected numbers are recomputed
here with independent code (statistics module / plain formulas), never read
back from the skill's own modules.

Needs matplotlib (the skill's only required dependency).  Pillow / PyMuPDF
are optional: when PyMuPDF is missing the PDF checks degrade to partial and
this script only asserts the honest partial status.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import csv
import hashlib
import json
import math
import os
import shutil
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAKE = HERE / "scripts" / "make_figure.py"
AUDIT = HERE / "scripts" / "audit.py"
MISSING = {"", "na", "n/a", "nan", "null", "none", "missing", "."}

CHECKS = []          # (name, ok, detail)
T0 = time.perf_counter()


def check(name, ok, detail=""):
    CHECKS.append((name, bool(ok), str(detail)))
    return bool(ok)


def eq(a, b, tol=1e-9):
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


# ------------------------------------------------------------------ helpers
def run(args, timeout=300):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    t0 = time.perf_counter()
    p = subprocess.run([sys.executable, "-B", *map(str, args)], capture_output=True,
                       env=env, timeout=timeout)
    return {"rc": p.returncode, "out": p.stdout.decode("utf-8", "replace"),
            "err": p.stderr.decode("utf-8", "replace"),
            "dt": round(time.perf_counter() - t0, 2)}


def make(input_path, plan, out, contract=None, extra=()):
    args = ["--input", input_path, "--out", out]
    if isinstance(plan, (dict, list)):
        pp = Path(out).parent / (Path(out).name + ".plan.json")
        pp.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        args += ["--plan", pp]
    elif plan is not None:
        args += ["--plan", plan]
    if contract is not None:
        if isinstance(contract, dict):
            cp = Path(out).parent / (Path(out).name + ".case.json")
            cp.write_text(json.dumps(contract, ensure_ascii=False), encoding="utf-8")
            args += ["--contract", cp]
        else:
            args += ["--contract", contract]
    r = run([MAKE, *args, *extra])
    r["result"] = {}
    rp = Path(out) / "result.json"
    if rp.is_file():
        try:
            r["result"] = json.loads(rp.read_text(encoding="utf-8"))
        except ValueError:
            pass
    return r


def tree(root):
    """{relative posix path: sha256} for every file under root."""
    root = Path(root)
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


def files_of(d):
    d = Path(d)
    return sorted(p.relative_to(d).as_posix() for p in d.rglob("*") if p.is_file())


def num(s):
    s = str(s).strip()
    if s.lower() in MISSING:
        return None
    try:
        v = float(s)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def read_rows(path):
    with open(path, encoding="utf-8-sig", newline="") as fh:
        table = list(csv.reader(fh))
    return table[0], table[1:]


def read_dicts(path):
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def norm_key(row):
    out = []
    for c in row:
        v = num(c)
        if v is not None:
            out.append(round(v, 12))
        elif str(c).strip().lower() in MISSING:
            out.append(None)
        else:
            out.append(" ".join(str(c).split()).casefold())
    return tuple(out)


def quantile7(values, q):
    s = sorted(values)
    h = (len(s) - 1) * q
    lo = math.floor(h)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (h - lo) * (s[hi] - s[lo])


def expect_group(path, group_col="group", value_col="value"):
    """Independent recount: whole-row dedup, drop missing/non-numeric."""
    header, rows = read_rows(path)
    gi, vi = header.index(group_col), header.index(value_col)
    seen, kept, stats = set(), [], {"dups": 0, "missing": 0, "non_numeric": 0, "raw": len(rows)}
    for r in rows:
        key = norm_key(r)
        if key in seen:
            stats["dups"] += 1
            continue
        seen.add(key)
        g = " ".join(r[gi].split())
        if not g:
            continue
        if str(r[vi]).strip().lower() in MISSING:
            stats["missing"] += 1
            continue
        v = num(r[vi])
        if v is None:
            stats["non_numeric"] += 1
            continue
        kept.append((g, v))
    groups = {}
    for g, v in kept:
        groups.setdefault(g, []).append(v)
    expect = {}
    for g, vals in groups.items():
        n = len(vals)
        m = sum(vals) / n
        sd = statistics.stdev(vals) if n > 1 else None
        expect[g] = {"n": n, "mean": m, "sd": sd,
                     "sem": sd / math.sqrt(n) if sd is not None else None}
    return kept, expect, stats


def assert_artifact_set(res, out, roles=("figure", "vector", "caption", "marks", "script", "qa")):
    out = Path(out)
    missing = [r for r in roles if not isinstance(res.get(r), str) or not (out / res[r]).is_file()]
    return missing


# ------------------------------------------------------------------ datasets
GROUP_CSV = """id,group,value
s1,A,2
s2,A,4
s3,A,6
s4,A,2
s5,B,10
s6,B,12
s7,B,14
s8,B,16
s9,B,12
s10,C,5
s11,A,
s12,B,abc
s3,A,6
"""

BOX_CSV = """id,group,value
1,X,1.5
2,X,2.0
3,X,2.5
4,X,3.0
5,X,4.0
6,X,5.5
7,Y,10
8,Y,11
9,Y,12
10,Y,13
11,Y,14
12,Y,15
13,Y,16
14,Y,17
15,Y,18
16,Y,19
"""

HIST_CSV = """id,value
1,1.2
2,2.3
3,2.9
4,3.4
5,3.8
6,4.1
7,4.4
8,4.9
9,5.2
10,5.8
11,6.3
12,7.0
13,8.5
14,9.9
15,4.4
1,1.2
"""

HEAT_CSV = """a,b,c,d
1.0,2.1,3.3,4.2
2.0,4.2,6.1,7.9
3.0,6.1,9.4,12.1
4.0,8.0,12.2,15.8
5.0,10.1,15.0,19.9
6.0,12.2,18.1,24.2
7.0,13.9,21.3,27.8
8.0,16.2,24.0,32.1
9.0,18.0,27.2,36.0
10.0,20.1,30.1,39.9
"""

PANEL_CSV = """x,series,y1,y2
1,S1,2.1,4.0
2,S1,2.4,4.4
3,S1,2.2,4.1
4,S1,2.8,5.0
5,S1,3.1,5.6
1,S2,3.0,6.1
2,S2,3.3,6.4
3,S2,3.6,7.0
4,S2,3.9,7.5
5,S2,4.2,8.1
1,S3,1.1,2.0
2,S3,1.3,
3,S3,1.0,2.2
4,S3,1.6,2.9
5,S3,1.9,3.1
"""

LINE_CSV = """t,series,response
0,S1,1.0
1,S1,1.4
2,S1,2.0
3,S1,2.7
4,S1,3.5
0,S2,0.5
1,S2,0.7
2,S2,1.1
3,S2,1.3
4,S2,1.9
"""

UNICODE_CSV = """id,group,value
1,A\u2713,2
2,B,4
3,B,6
"""


def contract_default(case_id, **extra):
    oc = {
        "figure": {"type": "path", "value": "figure.png"},
        "vector": {"type": "path", "value": "figure.pdf"},
        "caption": {"type": "path", "value": "caption.md"},
        "marks": {"type": "path", "value": "marks.csv"},
        "script": {"type": "path", "value": "plot.py"},
        "qa": {"type": "path", "value": "export.json"},
        "ok_state": {"type": "string", "allowed": ["ok", "partial", "failed"]},
    }
    oc.update(extra)
    return {"case_id": case_id, "output_contract": oc}


# --------------------------------------------------------------------- suite
def main():
    verbose = "-v" in sys.argv
    try:
        import matplotlib  # noqa: F401
    except Exception as exc:  # pragma: no cover
        print("SKIP: matplotlib is required for the rendering checks (%s)" % exc)
        return 2
    try:
        import pymupdf  # noqa: F401
        has_pdf_reader = True
    except Exception:
        try:
            import fitz  # noqa: F401
            has_pdf_reader = True
        except Exception:
            has_pdf_reader = False
    try:
        import PIL  # noqa: F401
        has_pillow = True
    except Exception:
        has_pillow = False

    before = tree(HERE)
    tmp = Path(tempfile.mkdtemp(prefix="sci_fig_selftest_"))
    data = tmp / "data"
    data.mkdir()
    for name, text in (("group.csv", GROUP_CSV), ("box.csv", BOX_CSV), ("hist.csv", HIST_CSV),
                       ("heat.csv", HEAT_CSV), ("panels.csv", PANEL_CSV),
                       ("line.csv", LINE_CSV), ("unicode.csv", UNICODE_CSV)):
        (data / name).write_text(text, encoding="utf-8")
    try:
        suite(data, tmp, has_pdf_reader, has_pillow)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        after = tree(HERE)
        check("skill directory is byte-identical before/after the run", before == after,
              "files=%d" % len(before))
        stray = [k for k in after if "__pycache__" in k or k.endswith(".pyc")]
        check("no __pycache__ / .pyc written into the skill directory", not stray, str(stray))

    passed = sum(1 for _, ok, _ in CHECKS if ok)
    failed = [(n, d) for n, ok, d in CHECKS if not ok]
    for name, ok, detail in CHECKS:
        if verbose or not ok:
            print("%s  %s%s" % ("PASS" if ok else "FAIL", name, ("  -- " + detail) if detail else ""))
    print("selftest: %d passed, %d failed, %d checks in %.1f s"
          % (passed, len(failed), len(CHECKS), time.perf_counter() - T0))
    return 0 if not failed else 1


def suite(data, tmp, has_pdf_reader, has_pillow):
    small = {"width_mm": 90, "height_mm": 60, "dpi": 300}
    # Without PyMuPDF the PDF read-back is honestly skipped, so a clean run is
    # "partial"; with PyMuPDF it must be "ok".  All other checks stay the same.
    ok_status = "ok" if has_pdf_reader else "partial"

    # ---------------------------------------------------------- 1. group (rich contract)
    contract = contract_default(
        "selftest-group",
        **{"qa": {"type": "path", "value": "qa.json"},
           "cleaned": {"type": "path", "value": "cleaned.csv"},
           "n_groups": {"type": "integer"},
           "summary": {"type": "string"}})
    plan = dict({"kind": "group", "group": "group", "value": "value", "id": "id", "unit": "mg",
                 "error": "sd", "contract_values": {"summary": "three groups, 10 plotted rows"}},
                **small)
    out = tmp / "out_group"
    r = make(data / "group.csv", plan, out, contract)
    res = r["result"]
    check("group: exit code 0", r["rc"] == 0, "rc=%s err=%s" % (r["rc"], r["err"][-160:]))
    check("group: status ok (clean contract, audit ok)", res.get("status") == ok_status,
          "status=%s lim=%s" % (res.get("status"), res.get("limitations")))
    check("group: case_id from case.json preserved", res.get("case_id") == "selftest-group")
    check("group: result.json audit_ok true and no audit issues",
          res.get("audit_ok") is True and not res.get("audit_issues"), str(res.get("audit_issues")))
    miss = assert_artifact_set(res, out)
    check("group: six output artifacts exist on disk", not miss, str(miss))
    check("group: cleaned.csv exists and is listed",
          (out / res.get("cleaned_file", "cleaned.csv")).is_file(), str(res.get("cleaned_file")))
    occ = res.get("output_contract_check") or {}
    check("group: output_contract_check ok, nothing missing/bad",
          occ.get("ok") is True and not occ.get("missing") and not occ.get("bad"), str(occ))
    check("group: contract fields filled (qa alias, n_groups, ok_state, contract_values)",
          res.get("qa") == "qa.json" and res.get("n_groups") == 3
          and res.get("ok_state") == ok_status
          and res.get("summary") == "three groups, 10 plotted rows",
          "qa=%r n_groups=%r ok_state=%r summary=%r"
          % (res.get("qa"), res.get("n_groups"), res.get("ok_state"), res.get("summary")))
    check("group: qa=qa.json claimed without an internal name clash",
          (out / "qa.json").is_file() and not (out / "export.json").exists())
    check("group: audit.json written and ok",
          (out / "audit.json").is_file() and json.loads((out / "audit.json").read_text(encoding="utf-8")).get("ok") is True)

    kept, expect, est = expect_group(data / "group.csv")
    got = {g["group"]: g for g in res.get("groups", [])}
    check("group: group order A,B,C (first appearance)", [g["group"] for g in res["groups"]] == ["A", "B", "C"],
          str([g["group"] for g in res["groups"]]))
    ok_stats = True
    for g, e in expect.items():
        s = got.get(g, {})
        ok_stats &= (s.get("n") == e["n"] and eq(s.get("mean"), e["mean"])
                     and eq(s.get("sd"), e["sd"]) and eq(s.get("sem"), e["sem"])
                     and eq(s.get("err"), e["sd"]))
    check("group: n/mean/sample SD(ddof=1)/SEM/err equal independent statistics",
          ok_stats, "expect=%s" % {k: (v["n"], round(v["mean"], 6),
                                       None if v["sd"] is None else round(v["sd"], 6))
                                   for k, v in expect.items()})
    cl = res.get("cleaning", {})
    check("group: cleaning counts (13 raw, 1 duplicate, 1 missing, 1 non-numeric, 10 plotted)",
          (cl.get("n_raw"), len(cl.get("duplicates_removed", [])), len(cl.get("missing_value", [])),
           len(cl.get("non_numeric", [])), cl.get("n_plotted")) == (13, 1, 1, 1, 10)
          and len(kept) == 10 and est == {"dups": 1, "missing": 1, "non_numeric": 1, "raw": 13},
          "got=%s" % [cl.get("n_raw"), len(cl.get("duplicates_removed", [])), len(cl.get("missing_value", [])),
                      len(cl.get("non_numeric", [])), cl.get("n_plotted")])
    marks = read_dicts(out / res["marks"])
    cleaned = read_rows(out / res["cleaned_file"])[1]
    pts = [m for m in marks if m["kind"] == "point"]
    means = {m["group"]: float(m["y"]) for m in marks if m["kind"] == "mean"}
    lo = {m["group"]: float(m["y"]) for m in marks if m["kind"] == "error_low"}
    hi = {m["group"]: float(m["y"]) for m in marks if m["kind"] == "error_high"}
    check("group: identity n_plotted == cleaned rows == point marks == sum of group n",
          len(cleaned) == len(pts) == cl.get("n_plotted") == sum(e["n"] for e in expect.values()) == 10,
          "cleaned=%d points=%d n_plotted=%s" % (len(cleaned), len(pts), cl.get("n_plotted")))
    ok_marks = True
    for g, e in expect.items():
        gp = [float(m["y"]) for m in pts if m["group"] == g]
        ok_marks &= (len(gp) == e["n"] and eq(sum(gp) / len(gp), e["mean"])
                     and eq(means.get(g), e["mean"]))
        if e["sd"] is None:
            ok_marks &= (g not in lo and g not in hi)
        else:
            ok_marks &= (eq(lo.get(g), e["mean"] - e["sd"]) and eq(hi.get(g), e["mean"] + e["sd"]))
    check("group: every point y equals a source value; mean/error marks equal mean, mean-SD, mean+SD",
          ok_marks, "means=%s" % means)
    xs = {g: sorted(float(m["x"]) for m in pts if m["group"] == g) for g in expect}
    check("group: points stay inside their group slot and are spread horizontally",
          all(0.55 < x < len(expect) + 0.45 for g in xs for x in xs[g])
          and all(abs(x - (list(expect).index(g) + 1)) <= 0.33 for g in xs for x in xs[g])
          and all(len(set(xs[g])) == len(xs[g]) for g in xs))
    check("group: point y values are the source values (sorted multiset per group)",
          all(sorted(float(m["y"]) for m in pts if m["group"] == g)
              == sorted(v for gg, v in kept if gg == g) for g in expect))
    cap = (out / res["caption"]).read_text(encoding="utf-8")
    check("group: caption states order, per-group n, SD definition (ddof=1), unit, no significance",
          "Groups in order: A, B, C." in cap and "A n=4; B n=5; C n=1." in cap
          and "sample standard deviation" in cap and "ddof = 1" in cap
          and "Unit: mg." in cap and "No significance testing was performed" in cap)
    png = (out / res["figure"]).read_bytes()[:8]
    check("group: figure is a real PNG (signature)", png == b"\x89PNG\r\n\x1a\n")
    check("group: vector is a real PDF", (out / res["vector"]).read_bytes()[:5] == b"%PDF-")
    pdf_rep = (json.loads((out / res["qa"]).read_text(encoding="utf-8")).get("pdf_vector") or {})
    if has_pdf_reader:
        check("group: QA PDF check ran (vector, text, embedded fonts)",
              pdf_rep.get("skipped") is not True and pdf_rep.get("images") == 0
              and pdf_rep.get("fonts_embedded") is True and not pdf_rep.get("missing_texts"),
              str({k: pdf_rep.get(k) for k in ("size_ok", "images", "fonts_embedded", "missing_texts")}))
    else:
        check("group: without PyMuPDF the run stays honest (partial + limitation)",
              res.get("status") == "partial"
              and any("readback unavailable" in x or "PDF" in x for x in res.get("limitations", [])),
              str(res.get("limitations")))

    # ---------------------------------------------------------- 2. determinism + replay
    out_b = tmp / "out_group_b"
    rb = make(data / "group.csv", plan, out_b, contract)
    ha, hb = tree(out), tree(out_b)
    diff = sorted(k for k in set(ha) | set(hb) if ha.get(k) != hb.get(k))
    check("group: a second run into a fresh directory is byte-identical (all files)",
          rb["rc"] == 0 and not diff, "differing=%s" % diff)
    fresh = tmp / "out_group_replay"
    rr = run([out / "plot.py", "--input", data / "group.csv", "--out", fresh])
    hr = tree(fresh)
    diff_r = sorted(k for k in set(ha) | set(hr) if ha.get(k) != hr.get(k))
    check("group: plot.py replay into a fresh directory is byte-identical (PNG/PDF/marks/cleaned/caption/JSON)",
          rr["rc"] == 0 and not diff_r, "rc=%s differing=%s err=%s" % (rr["rc"], diff_r, rr["err"][-160:]))
    check("group: _meta holds recipe, case-lock and the replay copy of the scripts",
          all((out / "_meta" / n).exists() for n in ("recipe.json", "case-lock.json", "replay/make_figure.py")))
    recipe = json.loads((out / "_meta" / "recipe.json").read_text(encoding="utf-8"))
    check("group: recipe.json has no private (_-prefixed) keys and no input path",
          not any(k.startswith("_") for k in recipe) and "input" not in recipe)
    ra = run([AUDIT, "--input", data / "group.csv", "--out", out])
    check("group: audit.py independent re-check exits 0 with ok=true",
          ra["rc"] == 0 and json.loads(ra["out"]).get("ok") is True, ra["out"][:200])

    # ---------------------------------------------------------- 3. box
    plan = dict({"kind": "box", "group": "group", "value": "value", "id": "id", "unit": "mg"}, **small)
    out_box = tmp / "out_box"
    r = make(data / "box.csv", plan, out_box, contract_default("selftest-box"))
    res = r["result"]
    check("box: exit 0, status ok, audit ok",
          r["rc"] == 0 and res.get("status") == ok_status and res.get("audit_ok") is True,
          "rc=%s status=%s lim=%s" % (r["rc"], res.get("status"), res.get("limitations")))
    check("box: six artifacts + cleaned.csv exist", not assert_artifact_set(res, out_box)
          and (out_box / res.get("cleaned_file", "cleaned.csv")).is_file())
    header, rows = read_rows(data / "box.csv")
    exp_vals = {}
    for row in rows:
        exp_vals.setdefault(row[1], []).append(float(row[2]))
    marks = read_dicts(out_box / res["marks"])
    ok_box = len(marks) == 2
    for m in marks:
        v = exp_vals[m["group"]]
        want = {"n": len(v), "min": min(v), "q1": quantile7(v, .25), "median": quantile7(v, .5),
                "q3": quantile7(v, .75), "max": max(v), "iqr": quantile7(v, .75) - quantile7(v, .25)}
        ok_box &= int(m["n"]) == want["n"] and all(eq(float(m[k]), want[k]) for k in
                                                   ("min", "q1", "median", "q3", "max", "iqr"))
    check("box: marks.csv five-number summary + IQR equal independent type-7 quantiles",
          ok_box, str([(m["group"], m["n"], m["q1"], m["median"], m["q3"]) for m in marks]))
    ra = run([AUDIT, "--input", data / "box.csv", "--out", out_box])
    check("box: audit.py exits 0", ra["rc"] == 0 and json.loads(ra["out"]).get("ok") is True)

    # ---------------------------------------------------------- 4. hist
    plan = dict({"kind": "hist", "value": "value", "unit": "mg", "bins": 5}, **small)
    out_hist = tmp / "out_hist"
    r = make(data / "hist.csv", plan, out_hist, contract_default("selftest-hist"))
    res = r["result"]
    check("hist: exit 0, status ok, audit ok",
          r["rc"] == 0 and res.get("status") == ok_status and res.get("audit_ok") is True,
          "rc=%s status=%s lim=%s" % (r["rc"], res.get("status"), res.get("limitations")))
    header, rows = read_rows(data / "hist.csv")
    seen, vals = set(), []
    dups = 0
    for row in rows:
        key = norm_key(row)
        if key in seen:
            dups += 1
            continue
        seen.add(key)
        v = num(row[1])
        if v is not None:
            vals.append(v)
    edges = [min(vals) + (max(vals) - min(vals)) * i / 5 for i in range(6)]
    counts = [0] * 5
    for v in vals:
        idx = 0
        for i in range(5):
            if edges[i] <= v < edges[i + 1] or (i == 4 and v == edges[5]):
                idx = i
                break
        counts[idx] += 1
    hist = res.get("histogram", {})
    check("hist: 15 plotted rows, 1 duplicate removed, 5 bins, counts equal independent [left,right) count",
          hist.get("total_count") == 15 and dups == 1 and hist.get("counts") == counts
          and sum(counts) == 15 and all(eq(a, b) for a, b in zip(hist.get("bin_edges", []), edges)),
          "counts=%s expect=%s" % (hist.get("counts"), counts))
    marks = read_dicts(out_hist / res["marks"])
    check("hist: marks.csv has one row per bin with matching counts and edges",
          len(marks) == 5 and [int(m["count"]) for m in marks] == counts
          and all(eq(float(m["bin_left"]), edges[i]) and eq(float(m["bin_right"]), edges[i + 1])
                  for i, m in enumerate(marks)))
    ra = run([AUDIT, "--input", data / "hist.csv", "--out", out_hist])
    check("hist: audit.py exits 0", ra["rc"] == 0 and json.loads(ra["out"]).get("ok") is True)

    # ---------------------------------------------------------- 5. heatmap with nested contract paths
    nested = {"case_id": "selftest-heatmap", "output_contract": {
        "figure": {"type": "path", "value": "figures/heatmap.png"},
        "vector": {"type": "path", "value": "figures/heatmap.pdf"},
        "caption": {"type": "path", "value": "text/caption.md"},
        "marks": {"type": "path", "value": "tables/marks.csv"},
        "script": {"type": "path", "value": "plot.py"},
        "qa": {"type": "path", "value": "reports/qa.json"},
        "ok_state": {"type": "string", "allowed": ["ok", "partial", "failed"]}}}
    plan = dict({"kind": "heatmap", "columns": ["a", "b", "c", "d"]}, **small)
    out_hm = tmp / "out_heatmap"
    r = make(data / "heat.csv", plan, out_hm, nested)
    res = r["result"]
    check("heatmap: exit 0, status ok, audit ok (contract paths in sub-directories)",
          r["rc"] == 0 and res.get("status") == ok_status and res.get("audit_ok") is True,
          "rc=%s status=%s lim=%s" % (r["rc"], res.get("status"), res.get("limitations")))
    check("heatmap: nested contract paths honoured (figures/, text/, tables/, reports/)",
          all((out_hm / p).is_file() for p in ("figures/heatmap.png", "figures/heatmap.pdf",
                                               "text/caption.md", "tables/marks.csv", "reports/qa.json"))
          and res.get("figure") == "figures/heatmap.png",
          str(files_of(out_hm)))
    header, rows = read_rows(data / "heat.csv")
    cols = ["a", "b", "c", "d"]
    colv = {c: [float(rw[i]) for rw in rows] for i, c in enumerate(cols)}
    marks = read_dicts(out_hm / res["marks"])
    ok_hm = len(marks) == 16
    for m in marks:
        r_want = statistics.correlation(colv[m["row_var"]], colv[m["col_var"]])
        ok_hm &= int(m["n"]) == 10 and eq(float(m["r"]), r_want, 1e-9)
    check("heatmap: 16 cells, each r equals independent Pearson (statistics.correlation), n=10",
          ok_hm, str([(m["row_var"], m["col_var"], m["r"]) for m in marks[:4]]))
    diag = [m for m in marks if m["row_var"] == m["col_var"]]
    check("heatmap: diagonal r == 1", all(eq(float(m["r"]), 1.0, 1e-9) for m in diag))
    ra = run([AUDIT, "--input", data / "heat.csv", "--out", out_hm])
    check("heatmap: audit.py exits 0", ra["rc"] == 0 and json.loads(ra["out"]).get("ok") is True)
    fresh = tmp / "out_heatmap_replay"
    rr = run([out_hm / "plot.py", "--input", data / "heat.csv", "--out", fresh])
    check("heatmap: replay into a fresh directory is byte-identical",
          rr["rc"] == 0 and tree(out_hm) == tree(fresh), "rc=%s err=%s" % (rr["rc"], rr["err"][-160:]))

    # ---------------------------------------------------------- 6. scatter (2 panels, 3 series, 1 missing y)
    plan = dict({"kind": "scatter", "x": "x", "values": ["y1", "y2"], "series": "series",
                 "units": {"x": "s", "y1": "mV", "y2": "mV"}},
                width_mm=100, height_mm=120, dpi=300)
    out_sc = tmp / "out_scatter"
    r = make(data / "panels.csv", plan, out_sc, contract_default("selftest-scatter"))
    res = r["result"]
    check("scatter: exit 0, status ok, audit ok",
          r["rc"] == 0 and res.get("status") == ok_status and res.get("audit_ok") is True,
          "rc=%s status=%s lim=%s" % (r["rc"], res.get("status"), res.get("limitations")))
    header, rows = read_rows(data / "panels.csv")
    marks = read_dicts(out_sc / res["marks"])
    exp = []
    for loc, row in enumerate(rows, start=1):
        d = dict(zip(header, row))
        for panel in ("y1", "y2"):
            if num(d[panel]) is None:
                continue
            exp.append((panel, d["series"], loc, float(d["x"]), num(d[panel])))
    got = [(m["panel"], m["series"], int(m["source_loc"]), float(m["x"]), float(m["y"])) for m in marks]
    check("scatter: marks hold exactly the 29 valid (panel, series, row) pairs, sorted by x per series",
          len(marks) == len(exp) == 29 and sorted(got) == sorted(exp),
          "marks=%d expected=%d" % (len(marks), len(exp)))
    check("scatter: 1 missing response reported, 0 rows dropped, no duplicate removal",
          res.get("missing") == 1 and res.get("dropped") == 0 and res.get("duplicates") == 0,
          "missing=%s dropped=%s" % (res.get("missing"), res.get("dropped")))
    check("scatter: marks columns are panel,series,source_loc,raw_x,raw_y,x,y,unit",
          list(marks[0].keys()) == ["panel", "series", "source_loc", "raw_x", "raw_y", "x", "y", "unit"])
    check("scatter: every mark x/y equals the raw source cell and carries its unit",
          all(float(m["x"]) == float(m["raw_x"]) and float(m["y"]) == float(m["raw_y"])
              and m["unit"] == "mV" for m in marks))
    ra = run([AUDIT, "--input", data / "panels.csv", "--out", out_sc])
    check("scatter: audit.py exits 0", ra["rc"] == 0 and json.loads(ra["out"]).get("ok") is True,
          ra["out"][:200])

    # ---------------------------------------------------------- 7. line, no contract at all
    plan = dict({"kind": "line", "x": "t", "values": ["response"], "series": "series",
                 "units": {"t": "s", "response": "V"}}, width_mm=100, height_mm=60, dpi=300)
    out_ln = tmp / "out_line"
    r = make(data / "line.csv", plan, out_ln)
    res = r["result"]
    check("line: exit 0, status ok, audit ok, no contract -> empty check with ok=true",
          r["rc"] == 0 and res.get("status") == ok_status and res.get("audit_ok") is True
          and (res.get("output_contract_check") or {}).get("checked_fields") == []
          and (res.get("output_contract_check") or {}).get("ok") is True,
          "rc=%s status=%s occ=%s" % (r["rc"], res.get("status"), res.get("output_contract_check")))
    marks = read_dicts(out_ln / res["marks"])
    check("line: 10 marks (5 per series), x non-decreasing within each series",
          len(marks) == 10 and all(
              [float(m["x"]) for m in marks if m["series"] == s] == sorted(float(m["x"]) for m in marks if m["series"] == s)
              for s in ("S1", "S2")), "marks=%d" % len(marks))
    ra = run([AUDIT, "--input", data / "line.csv", "--out", out_ln])
    check("line: audit.py exits 0", ra["rc"] == 0 and json.loads(ra["out"]).get("ok") is True)

    # ---------------------------------------------------------- 8. dry run
    out_dry = tmp / "out_dry"
    r = make(data / "group.csv", plan={"kind": "group", "group": "group", "value": "value", "unit": "mg"},
             out=out_dry, extra=("--dry-run",))
    res = r["result"]
    check("dry-run: exit 0, no figure written, six roles null, dry_run true",
          r["rc"] == 0 and res.get("dry_run") is True and res.get("figure") is None
          and files_of(out_dry) == ["result.json"]
          and res["statistics"]["groups"][0]["n"] == 4
          and eq(res["statistics"]["groups"][0]["mean"], 3.5)
          and eq(res["statistics"]["groups"][0]["sd"], 1.9148542155126762),
          str(files_of(out_dry)))

    # ---------------------------------------------------------- 9. degradation: non-GBK console text
    out_uni = tmp / "out_unicode"
    r = make(data / "unicode.csv", {"kind": "group", "group": "group", "value": "value", "unit": "mg"},
             out=out_uni)
    lines = [ln for ln in r["out"].splitlines() if ln.strip()]
    try:
        printed = json.loads(lines[-1]) if lines else {}
    except ValueError:
        printed = {}
    check("unicode: group name outside the console code page never flips a good run to failed",
          r["rc"] == 0 and r["result"].get("status") == ok_status and printed.get("status") == ok_status
          and "Traceback" not in r["err"],
          "rc=%s status=%s stdout=%r err=%r" % (r["rc"], r["result"].get("status"), r["out"][-80:], r["err"][-120:]))

    # ---------------------------------------------------------- 10. failure paths
    def failure(label, args, want_rc, want_status, **kw):
        rr = run([MAKE, *args])
        rp = Path(args[args.index("--out") + 1]) / "result.json"
        res = json.loads(rp.read_text(encoding="utf-8")) if rp.is_file() else {}
        ok = (rr["rc"] == want_rc and res.get("status") == want_status
              and "Traceback" not in rr["err"] and "Traceback" not in rr["out"]
              and isinstance(res.get("case_id"), str) and "output_contract_check" in res)
        for key, val in kw.items():
            ok &= (res.get(key) == val)
        check("failure/%s: exit %d, status=%s, result.json with case_id + contract check, no raw traceback"
              % (label, want_rc, want_status), ok,
              "rc=%s status=%s case_id=%r err=%r" % (rr["rc"], res.get("status"), res.get("case_id"), rr["err"].strip()[-120:]))
        return res, rr

    good_plan = tmp / "good.plan.json"
    good_plan.write_text(json.dumps({"kind": "group", "group": "group", "value": "value", "unit": "mg"}), encoding="utf-8")
    contract_file = tmp / "out_group.case.json"

    res, rr = failure("missing input", ["--input", tmp / "nope.csv", "--plan", good_plan,
                                        "--out", tmp / "f_missing", "--contract", contract_file],
                      2, "failed", case_id="selftest-group")
    check("failure/missing input: contract fields all reported missing, produced list present",
          set((res.get("output_contract_check") or {}).get("missing", [])) >= {"figure", "marks", "qa"}
          and "produced" in (res.get("output_contract_check") or {}))
    check("failure/missing input: traceback recorded in result.json with the skill path sanitised",
          isinstance(res.get("traceback"), str) and "<skill>" in res["traceback"]
          and str(HERE) not in res["traceback"])
    check("failure/missing input: only result.json written (no partial artifacts)", files_of(tmp / "f_missing") == ["result.json"],
          str(files_of(tmp / "f_missing")))

    empty = tmp / "empty.csv"
    empty.write_text("", encoding="utf-8")
    failure("empty file", ["--input", empty, "--plan", good_plan, "--out", tmp / "f_empty"], 2, "failed")
    header_only = tmp / "header_only.csv"
    header_only.write_text("id,group,value\n", encoding="utf-8")
    failure("header-only table", ["--input", header_only, "--plan", good_plan, "--out", tmp / "f_header"], 2, "failed")
    bad_plan = tmp / "bad.plan.json"
    bad_plan.write_text("{not json", encoding="utf-8")
    failure("bad plan JSON", ["--input", data / "group.csv", "--plan", bad_plan, "--out", tmp / "f_badjson"], 2, "failed")
    list_plan = tmp / "list.plan.json"
    list_plan.write_text("[1, 2]", encoding="utf-8")
    failure("plan is not an object", ["--input", data / "group.csv", "--plan", list_plan, "--out", tmp / "f_listplan"], 2, "failed")
    bad_kind = tmp / "badkind.plan.json"
    bad_kind.write_text(json.dumps({"kind": "pie"}), encoding="utf-8")
    failure("unsupported chart kind (pie)", ["--input", data / "group.csv", "--plan", bad_kind, "--out", tmp / "f_pie"], 2, "failed")
    bad_out = tmp / "badout.plan.json"
    bad_out.write_text(json.dumps({"kind": "group", "group": "group", "value": "value",
                                   "outputs": {"figure": "../escape.png"}}), encoding="utf-8")
    failure("unsafe plan.outputs name", ["--input", data / "group.csv", "--plan", bad_out, "--out", tmp / "f_unsafe"], 2, "failed")
    check("failure/unsafe plan.outputs name: nothing written outside --out",
          not (tmp / "escape.png").exists() and files_of(tmp / "f_unsafe") == ["result.json"])

    missing_col = tmp / "missingcol.plan.json"
    missing_col.write_text(json.dumps({"kind": "group", "group": "grp", "value": "value"}), encoding="utf-8")
    res, _ = failure("missing column", ["--input", data / "group.csv", "--plan", missing_col,
                                        "--out", tmp / "f_missingcol", "--contract", contract_file],
                     3, "needs_input", case_id="selftest-group")
    tpl = tmp / "f_missingcol" / "plan.template.json"
    check("failure/missing column: plan.template.json carries the real header and six roles stay null",
          tpl.is_file() and json.loads(tpl.read_text(encoding="utf-8")).get("_headers") == ["id", "group", "value"]
          and all(res.get(k) is None for k in ("figure", "vector", "caption", "marks", "script", "qa"))
          and res.get("plan_file") == "plan.template.json"
          and (res.get("output_contract_check") or {}).get("ok") is False)
    sc_plan = tmp / "sc_nox.plan.json"
    sc_plan.write_text(json.dumps({"kind": "scatter"}), encoding="utf-8")
    failure("scatter plan without x", ["--input", data / "panels.csv", "--plan", sc_plan, "--out", tmp / "f_scatter_nox"], 3, "needs_input")
    sc_plan2 = tmp / "sc_badx.plan.json"
    sc_plan2.write_text(json.dumps({"kind": "scatter", "x": "nope", "values": ["y1"]}), encoding="utf-8")
    failure("scatter plan with unknown x column", ["--input", data / "panels.csv", "--plan", sc_plan2, "--out", tmp / "f_scatter_badx"], 3, "needs_input")
    bad_err = tmp / "baderr.plan.json"
    bad_err.write_text(json.dumps({"kind": "group", "group": "group", "value": "value", "error": "iqr"}), encoding="utf-8")
    failure("unknown error definition", ["--input", data / "group.csv", "--plan", bad_err, "--out", tmp / "f_baderr"], 2, "failed")

    # ---------------------------------------------------------- 11. contract tolerance
    case_no_oc = tmp / "case_no_contract.json"
    case_no_oc.write_text(json.dumps({"case_id": "case-plain-1", "task": "plot it",
                                      "materials": ["group.csv"], "notes_file": "notes.json"}), encoding="utf-8")
    r = make(data / "group.csv", {"kind": "group", "group": "group", "value": "value", "unit": "mg"},
             tmp / "out_no_oc", case_no_oc)
    res = r["result"]
    occ = res.get("output_contract_check") or {}
    check("contract/case.json without output_contract: figure still produced, status partial, honest note, no stray mirror files",
          r["rc"] == 0 and res.get("status") == "partial" and occ.get("ok") is False
          and "no output_contract" in str(occ.get("note"))
          and "notes.json" not in files_of(tmp / "out_no_oc")
          and (tmp / "out_no_oc" / "figure.png").is_file(),
          "status=%s occ=%s files=%s" % (res.get("status"), occ, files_of(tmp / "out_no_oc")))

    missing_contract = tmp / "does_not_exist.json"
    r = make(data / "group.csv", {"kind": "group", "group": "group", "value": "value", "unit": "mg"},
             tmp / "out_missing_contract", missing_contract)
    res = r["result"]
    check("contract/missing --contract file: degrades to partial with the figure kept, note names the file",
          r["rc"] == 0 and res.get("status") == "partial"
          and (tmp / "out_missing_contract" / "figure.png").is_file()
          and any("contract file not found: does_not_exist.json" in x for x in res.get("limitations", [])),
          "rc=%s status=%s lim=%s" % (r["rc"], res.get("status"), res.get("limitations")))

    trav = {"case_id": "selftest-traversal", "output_contract": {
        "figure": {"type": "path", "value": "plots/panel.png"},
        "vector": {"type": "path", "value": "../escape.pdf"},
        "caption": {"type": "path", "value": "/abs/escape.md"},
        "marks": {"type": "path", "value": "marks.csv"},
        "script": {"type": "path", "value": "plot.py"},
        "qa": {"type": "path", "value": "qa.json"},
        "ok_state": {"type": "string", "allowed": ["ok", "partial", "failed"]}}}
    r = make(data / "panels.csv", {"kind": "scatter", "x": "x", "values": ["y1"], "units": {"x": "s", "y1": "mV"},
                                   "width_mm": 100, "height_mm": 60, "dpi": 300},
             tmp / "out_traversal", trav)
    res = r["result"]
    occ = res.get("output_contract_check") or {}
    check("contract/unsafe contract paths: safe sub-path honoured, traversal/absolute claims ignored with notes, nothing escapes --out",
          r["rc"] == 0 and res.get("status") == "partial" and res.get("figure") == "plots/panel.png"
          and (tmp / "out_traversal" / "plots" / "panel.png").is_file()
          and not (tmp / "escape.pdf").exists() and not (tmp / "out_traversal" / "escape.pdf").exists()
          and sorted(occ.get("bad", [])) == ["caption", "vector"]
          and any("../escape.pdf" in x for x in res.get("limitations", [])),
          "rc=%s status=%s figure=%s bad=%s" % (r["rc"], res.get("status"), res.get("figure"), occ.get("bad")))

    # contract_values on a field WITHOUT a fixed value; a fixed-value field must not be silently rewritten
    cv = contract_default("selftest-cv", **{"summary": {"type": "string"},
                                            "status_text": {"type": "string", "value": "done"}})
    r = make(data / "group.csv", {"kind": "group", "group": "group", "value": "value", "unit": "mg",
                                  "contract_values": {"summary": "n=10 rows, 3 groups"}},
             tmp / "out_cv", cv)
    res = r["result"]
    occ = res.get("output_contract_check") or {}
    check("contract/contract_values fills a free string field (ok_state + summary) -> status ok",
          r["rc"] == 0 and res.get("status") == ok_status and occ.get("ok") is True
          and res.get("summary") == "n=10 rows, 3 groups" and res.get("status_text") == "done"
          and res.get("ok_state") == ok_status,
          "status=%s occ=%s" % (res.get("status"), occ))
    r = make(data / "group.csv", {"kind": "group", "group": "group", "value": "value", "unit": "mg",
                                  "contract_values": {"status_text": "overridden"}},
             tmp / "out_cv2", cv)
    res = r["result"]
    occ = res.get("output_contract_check") or {}
    check("contract/contract_values overriding a fixed-value field is reported as bad (not silently accepted)",
          res.get("status_text") == "overridden" and occ.get("bad") == ["status_text"]
          and res.get("status") == "partial",
          "occ=%s status=%s" % (occ, res.get("status")))

    # ---------------------------------------------------------- 12. R8: chart choice / stats / lint / glyph / verify
    choose = HERE / "scripts" / "choose_chart.py"
    choice_dir = tmp / "choice"
    rc_ch = run([choose, "--input", data / "group.csv", "--out", choice_dir,
                 "--goal", "compare group means", "--unit", "mg"])
    cp = choice_dir / "plan.json"
    cplan = json.loads(cp.read_text(encoding="utf-8")) if cp.is_file() else {}
    cc = cplan.get("chart_choice") or {}
    cands = [c.get("kind") for c in cc.get("candidates", [])]
    check("choice: choose_chart writes plan.json with 2-3 candidates, rejected kinds with reasons, encoding and anti-patterns",
          rc_ch["rc"] == 0 and cplan.get("kind") == "group" and 2 <= len(cands) <= 3
          and cands[0] == "group" and cc.get("chosen") == "group"
          and all(c.get("reason") for c in cc.get("candidates", []))
          and len(cc.get("rejected", [])) >= 2
          and all(r.get("kind") and r.get("reason") for r in cc.get("rejected", []))
          and isinstance(cc.get("encoding"), dict) and cc["encoding"].get("x") == "group"
          and len(cc.get("anti_patterns", [])) >= 6,
          "rc=%s chart_choice=%s" % (rc_ch["rc"], str(cc)[:300]))

    out_choice = tmp / "out_choice"
    r = make(data / "group.csv", cp, out_choice)
    res = r["result"]
    q = json.loads((out_choice / res.get("qa", "export.json")).read_text(encoding="utf-8")) \
        if res.get("qa") else {}
    stats_p = out_choice / "stats.json"
    stats = json.loads(stats_p.read_text(encoding="utf-8")) if stats_p.is_file() else {}
    check("choice: make_figure echoes chart_choice into result.json and qa.json with anti-patterns re-evaluated from the run",
          r["rc"] == 0 and res.get("audit_ok") is True
          and (res.get("chart_choice") or {}).get("source") == "choose_chart"
          and (res.get("chart_choice") or {}).get("ok") is True
          and (res.get("chart_choice") or {}).get("candidates") == cc.get("candidates")
          and (res.get("chart_choice") or {}).get("rejected") == cc.get("rejected")
          and q.get("chart_choice") == res.get("chart_choice"),
          "rc=%s status=%s choice=%s" % (r["rc"], res.get("status"),
                                         str(res.get("chart_choice"))[:260]))
    check("stats: stats.json is the single source of drawn statistics (stats/v1, groups equal result groups, pointer in result/qa)",
          res.get("stats_file") == "stats.json" and stats.get("schema") == "stats/v1"
          and stats.get("kind") == "group" and stats.get("case_id") == res.get("case_id")
          and stats.get("groups") == res.get("groups") and q.get("stats_file") == "stats.json",
          "stats=%s" % str(stats)[:260])

    many = tmp / "many_groups.csv"
    many.write_text("group,value\n" + "".join("G%d,%d\nG%d,%d\n" % (i, i, i, i + 1)
                                               for i in range(1, 9)), encoding="utf-8")
    rc_many = run([choose, "--input", many, "--out", tmp / "choice_many",
                   "--goal", "compare group means"])
    mp = tmp / "choice_many" / "plan.json"
    mplan = json.loads(mp.read_text(encoding="utf-8")) if mp.is_file() else {}
    aps = {a["id"]: a["triggered"] for a in (mplan.get("chart_choice") or {}).get("anti_patterns", [])}
    check("choice: anti-pattern checks trigger too_many_categories (>7 groups) and missing_unit, keep pie/dual_axis untriggered",
          rc_many["rc"] == 0 and aps.get("too_many_categories") is True
          and aps.get("missing_unit") is True
          and aps.get("pie_more_than_5_categories") is False
          and aps.get("dual_y_axis") is False and aps.get("truncated_axis") is False,
          "rc=%s triggered=%s" % (rc_many["rc"], [k for k, v in aps.items() if v]))

    out_many = tmp / "out_many"
    r = make(many, mp, out_many)
    res_many = r["result"]
    trig = [a["id"] for a in (res_many.get("chart_choice") or {}).get("anti_patterns", [])
            if a.get("triggered")]
    check("choice: anti-pattern warnings downgrade the run to partial but do not block the figure or audit",
          r["rc"] == 0 and res_many.get("status") == "partial"
          and res_many.get("audit_ok") is True and (out_many / "figure.png").is_file()
          and "too_many_categories" in trig and "missing_unit" in trig
          and any("chart choice anti-pattern" in x
                  for x in res_many.get("limitations", [])),
          "rc=%s status=%s triggered=%s lim=%s" % (r["rc"], res_many.get("status"), trig,
                                                   res_many.get("limitations")))

    tamper = tmp / "out_choice_stats_tamper"
    shutil.copytree(out_choice, tamper)
    st_bad = json.loads((tamper / "stats.json").read_text(encoding="utf-8"))
    st_bad["groups"][0]["mean"] = float(st_bad["groups"][0]["mean"]) + 1.0
    (tamper / "stats.json").write_text(json.dumps(st_bad, ensure_ascii=False), encoding="utf-8")
    ra = run([AUDIT, "--input", data / "group.csv", "--out", tamper])
    rep = json.loads(ra["out"]) if ra["out"].strip().startswith("{") else {}
    check("stats: audit.py recomputes stats.json from the raw input and flags a tampered group mean",
          ra["rc"] == 1 and rep.get("ok") is False
          and any("stats.json" in x for x in rep.get("issues", [])),
          "rc=%s issues=%s" % (ra["rc"], rep.get("issues")))

    long_title = ("A deliberately very long figure title that cannot fit inside a 90 mm "
                  "canvas because it keeps going and going and going")
    out_lt = tmp / "out_long_title"
    r = make(data / "group.csv",
             {"kind": "group", "group": "group", "value": "value", "unit": "mg",
              "title": long_title, "width_mm": 90, "height_mm": 60, "dpi": 300}, out_lt)
    res_lt = r["result"]
    q_lt = json.loads((out_lt / res_lt.get("qa", "export.json")).read_text(encoding="utf-8")) \
        if res_lt.get("qa") else {}
    lint = q_lt.get("layout_lint") or {}
    codes = [i.get("code") for i in lint.get("issues", [])]
    check("lint: rendered text boxes are measured; an overflowing title is reported in qa with its bbox but the figure is kept",
          r["rc"] == 0 and res_lt.get("status") == "partial" and res_lt.get("audit_ok") is True
          and (out_lt / "figure.png").is_file() and lint.get("ok") is False
          and "text_out_of_canvas" in codes
          and all("bbox" in i for i in lint.get("issues", []))
          and any("layout lint" in x for x in res_lt.get("limitations", [])),
          "rc=%s status=%s lint=%s" % (r["rc"], res_lt.get("status"), str(lint)[:260]))

    (data / "glyph.csv").write_text(
        "id,group,value\n1,A\ue000,2\n2,A\ue000,4\n3,B,6\n4,B,8\n", encoding="utf-8")
    out_gl = tmp / "out_glyph"
    r = make(data / "glyph.csv",
             {"kind": "group", "group": "group", "value": "value", "unit": "mg",
              "width_mm": 90, "height_mm": 60, "dpi": 300}, out_gl)
    res_gl = r["result"]
    q_gl = json.loads((out_gl / res_gl.get("qa", "export.json")).read_text(encoding="utf-8")) \
        if res_gl.get("qa") else {}
    gc = q_gl.get("glyph_coverage") or {}
    chain = q_gl.get("font_chain") or []
    check("font: font.family is set as a fallback list and the fontTools cmap check reports a missing glyph by code point",
          r["rc"] == 0 and res_gl.get("status") == "partial"
          and res_gl.get("audit_ok") is True
          and isinstance(chain, list) and len(chain) >= 1
          and q_gl.get("font_used") == chain[0]
          and gc.get("checked") is True and gc.get("ok") is False
          and any(m.get("codepoint") == "U+E000" for m in gc.get("missing", []))
          and any("missing glyph" in x for x in res_gl.get("limitations", [])),
          "rc=%s chain=%s glyph=%s" % (r["rc"], chain, str(gc)[:260]))

    vdir = tmp / "verify_base"
    shutil.copytree(out_box, vdir)
    vargs = ["--input", data / "box.csv", "--plan", tmp / "out_box.plan.json",
             "--contract", tmp / "out_box.case.json", "--out", vdir]
    rv = run([MAKE, *vargs, "--verify"])
    vj = json.loads((vdir / "verify.json").read_text(encoding="utf-8")) \
        if (vdir / "verify.json").is_file() else {}
    res_box = json.loads((out_box / "result.json").read_text(encoding="utf-8"))
    check("verify: replay from the same input/plan/contract reports every artifact hash identical (rc 0)",
          rv["rc"] == 0 and vj.get("ok") is True and vj.get("difference_count") == 0
          and vj.get("rerun_rc") == 0 and vj.get("checked_files", 0) >= 10,
          "rc=%s verify=%s" % (rv["rc"], str(vj)[:260]))
    names = vj.get("checked_names") or []
    check("verify: the compared hash set includes the figure, qa.json and stats.json",
          any(n.endswith(".png") for n in names) and res_box.get("qa") in names
          and "stats.json" in names,
          "names=%s" % names)
    capv = vdir / "caption.md"
    capv.write_text(capv.read_text(encoding="utf-8") + "\nmanual edit\n", encoding="utf-8")
    rv2 = run([MAKE, *vargs, "--verify"])
    vj2 = json.loads((vdir / "verify.json").read_text(encoding="utf-8")) \
        if (vdir / "verify.json").is_file() else {}
    res_v2 = json.loads((vdir / "result.json").read_text(encoding="utf-8"))
    check("verify: a modified deliverable makes --verify exit 2 and rewrites result.json as failed/stage=verify",
          rv2["rc"] == 2 and vj2.get("ok") is False
          and any(d.get("file") == "caption.md" for d in vj2.get("differences", []))
          and res_v2.get("status") == "failed" and res_v2.get("stage") == "verify"
          and any("verify:" in x for x in res_v2.get("limitations", [])),
          "rc=%s verify=%s result=%s" % (rv2["rc"], str(vj2)[:220],
                                          (res_v2.get("status"), res_v2.get("stage"))))
    rv3 = run([MAKE, "--input", data / "box.csv", "--plan", tmp / "out_box.plan.json",
               "--out", tmp / "verify_empty", "--verify"])
    rv3_res = {}
    if (tmp / "verify_empty" / "result.json").is_file():
        rv3_res = json.loads((tmp / "verify_empty" / "result.json").read_text(encoding="utf-8"))
    check("verify: without an existing result.json it fails structurally (exit 2, status failed) instead of pretending success",
          rv3["rc"] == 2 and rv3_res.get("status") == "failed"
          and any("no existing result.json" in x for x in rv3_res.get("limitations", [])),
          "rc=%s result=%s" % (rv3["rc"], str(rv3_res)[:200]))

    blocker = tmp / "block_matplotlib.py"
    blocker.write_text(
        "import sys\n"
        "class _Block:\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if name.split('.')[0] == 'matplotlib':\n"
        "            raise ModuleNotFoundError(\"No module named 'matplotlib'\", name='matplotlib')\n"
        "        return None\n"
        "sys.meta_path.insert(0, _Block())\n"
        "import runpy\n"
        "sys.argv = [%r] + sys.argv[1:]\n"
        "runpy.run_path(%r, run_name='__main__')\n" % (str(MAKE), str(MAKE)),
        encoding="utf-8")
    r_blk = run([blocker, "--input", data / "group.csv", "--plan", good_plan,
                 "--out", tmp / "f_no_matplotlib"])
    blk_res = {}
    if (tmp / "f_no_matplotlib" / "result.json").is_file():
        blk_res = json.loads((tmp / "f_no_matplotlib" / "result.json").read_text(encoding="utf-8"))
    check("degrade: without matplotlib make_figure exits 2 with a structured result.json + install hint and no figure",
          r_blk["rc"] == 2 and blk_res.get("status") == "failed"
          and any("matplotlib is required" in x for x in blk_res.get("limitations", []))
          and "output_contract_check" in blk_res and blk_res.get("figure") is None
          and files_of(tmp / "f_no_matplotlib") == ["result.json"]
          and "Traceback" not in r_blk["err"],
          "rc=%s result=%s files=%s" % (r_blk["rc"], str(blk_res)[:200],
                                        files_of(tmp / "f_no_matplotlib")))

    # ---------------------------------------------------------- 14. Pillow-missing branch of qa.png_report
    if has_pillow:
        probe = tmp / "probe_png_skip.py"
        probe.write_text(
            "import sys\n"
            "sys.dont_write_bytecode = True\n"
            "sys.modules['PIL'] = None\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "from figlib import qa\n"
            "print(qa.png_report(sys.argv[2], 150, 95, 300).get('skipped'))\n", encoding="utf-8")
        pr = run([probe, HERE / "scripts", out / "figure.png"])
        check("degrade/qa.png_report returns skipped=True when Pillow cannot be imported",
              pr["rc"] == 0 and pr["out"].strip() == "True",
              "rc=%s out=%r err=%r" % (pr["rc"], pr["out"].strip(), pr["err"][-160:]))


if __name__ == "__main__":
    sys.exit(main())
