#!/usr/bin/env python3
"""choose_chart.py -- profile a table and write a ready-to-run plan.json.

    python make_figure.py --plan work/plan.json ...   (after this script)
    python choose_chart.py --input data.csv --out work/ --goal "compare group means" \
        --unit mg

The plan records the recommended chart kind, 2-3 candidate kinds, rejected
alternatives with reasons, the encoding scheme and the anti-pattern checks
(pie > 5 classes, dual axis, truncated axis, palette overflow, ...).  Pass the
written plan to make_figure.py; the same choice block is echoed into
result.json/qa.json and its anti-pattern flags are re-evaluated on the run.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from figlib import choice as C  # noqa: E402
from figlib import data as D   # noqa: E402


def run(input_path, out_dir, goal=None, kind=None, **kw):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    header, rows, _prov = D.load_table(input_path, table=kw.pop("table", None),
                                       where=kw.pop("where", None))
    profile = C.profile_columns(header, rows)
    plan = C.suggest_plan(profile, goal=goal, kind=kind, **kw)
    plan["_headers"] = header
    plan["_profile"] = {"rows": profile["rows"],
                        "columns": [{"name": c["name"], "type": c["type"],
                                     "n_present": c["n_present"],
                                     "n_unique": c["n_unique"]}
                                    for c in profile["columns"]]}
    (out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
    print(json.dumps({"plan": str(out / "plan.json"), "kind": plan["kind"],
                      "candidates": plan["chart_choice"]["candidates"],
                      "rejected": [r["kind"] for r in plan["chart_choice"]["rejected"]],
                      "anti_patterns_triggered": [a["id"] for a in
                                                  plan["chart_choice"]["anti_patterns"]
                                                  if a["triggered"]]},
                     ensure_ascii=True))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--goal", default=None,
                    help="one sentence: what should the reader remember?")
    ap.add_argument("--kind", default=None, choices=C.KINDS)
    ap.add_argument("--group", default=None)
    ap.add_argument("--value", default=None)
    ap.add_argument("--id", dest="id_col", default=None)
    ap.add_argument("--x", default=None)
    ap.add_argument("--values", nargs="+", default=None)
    ap.add_argument("--series", default=None)
    ap.add_argument("--columns", nargs="+", default=None)
    ap.add_argument("--unit", default=None)
    ap.add_argument("--error", default="sd", choices=["sd", "sem", "none"])
    ap.add_argument("--table", default=None)
    ap.add_argument("--where", default=None)
    ap.add_argument("--width-mm", type=float, default=150.0)
    ap.add_argument("--height-mm", type=float, default=95.0)
    ap.add_argument("--dpi", type=int, default=300)
    a = ap.parse_args(argv)
    kw = dict(group=a.group, value=a.value, id_col=a.id_col, x=a.x, values=a.values,
              series=a.series, columns=a.columns, unit=a.unit, error=a.error,
              width_mm=a.width_mm, height_mm=a.height_mm, dpi=a.dpi,
              table=a.table, where=a.where)
    try:
        return run(a.input, a.out, goal=a.goal, kind=a.kind, **kw)
    except Exception as exc:
        print("FAILED: %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
