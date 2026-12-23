#!/usr/bin/env python3
"""Unified routing entry for the D2 statistical skill."""
import sys

sys.dont_write_bytecode = True

import argparse
import subprocess
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent
TARGETS = {"paired": "analyze.py", "independent": "analyze.py", "anova": "welch_anova.py",
           "regression": "regression.py", "extract": "sqlite_extract.py"}
ROUTING_CONTRACT = {"analysis": "analysis.json", "report": "report.md", "script": "stat_run.py",
                    "plan": "analysis_plan.json", "assumptions": "assumptions.json"}

def routing_failure(out_dir, case_path, message):
    """Write a legal failed result.json (contract keys null) and exit 2."""
    from d2_common import load_case, parse_contract, write_failed_result
    case = {}
    try:
        case, _ = load_case(case_path)
        paths, _, _ = parse_contract(case, ROUTING_CONTRACT)
    except Exception as exc:
        message = "%s (case.json also unusable: %s)" % (message, exc)
        paths = dict(ROUTING_CONTRACT)
    write_failed_result(out_dir, case.get("case_id"), message, paths)

def option_value(argv, names):
    """Value of the first --name VALUE / --name=VALUE in forwarded arguments."""
    for i, tok in enumerate(argv):
        for name in names:
            if tok == name and i + 1 < len(argv):
                return argv[i + 1]
            if tok.startswith(name + "="):
                return tok.split("=", 1)[1]
    return None

def sniff_design(input_path, remainder):
    """Inspect the input once -> (design, pair_columns or None, error message or None).

    Explicit --arm/--group/--value forwarded by the caller are honoured before
    vocabulary/structure guesses. Vocabulary matching runs first; when the
    English candidate lists miss (unfamiliar or non-English headers) a
    structural content fallback picks value/group/unit. The chosen module
    re-runs the same resolution, so its plan.json records the actual
    column_inference."""
    p = Path(input_path)
    if p.suffix.lower() in (".db", ".sqlite", ".sqlite3"):
        return "extract", None, None
    if any(a == "--pair" or a.startswith("--pair=") for a in remainder):
        return "paired", None, None
    from d2_common import (ARM_CANDIDATES, VALUE_CANDIDATES, UNIT_CANDIDATES,
                           numeric_like_columns, read_table_file, SkillFailure,
                           structural_sniff)
    try:
        header, body, _ = read_table_file(p)
    except SkillFailure as exc:
        return "bad_input", None, str(exc)
    if not body:
        return "no_data", None, None
    low = {h.lower(): h for h in header}

    def vocab_hit(cands):
        return next((low[c] for c in cands if c in low), None)

    arm_col = vocab_hit(ARM_CANDIDATES)
    value_col, unit_col = vocab_hit(VALUE_CANDIDATES), vocab_hit(UNIT_CANDIDATES)
    override_arm = option_value(remainder, ("--arm", "--group"))
    override_value = option_value(remainder, ("--value",))
    if override_arm in header:
        arm_col = override_arm
    if override_value in header:
        value_col = override_value
    if None in (arm_col, value_col, unit_col):
        sniff = structural_sniff(header, body)
        arm_col = arm_col or sniff["group"]
        value_col = value_col or sniff["value"]
        unit_col = unit_col or sniff["unit"]
    if arm_col is None:
        # header order: first numeric column is the baseline, second the comparison
        numeric_cols = numeric_like_columns(header, body, exclude=(unit_col,))
        if len(numeric_cols) == 2:
            return "paired", tuple(numeric_cols), None
        return "regression", None, None
    i = header.index(arm_col)
    # scan every data row: an export sorted by group must still see all groups
    groups = {row[i].strip() for row in body if i < len(row) and row[i].strip()}
    if len(groups) >= 3:
        return "anova", None, None
    if len(groups) == 2:
        return "independent", None, None
    return "single_group", None, None

def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Unified entry: routes to analyze.py / welch_anova.py / regression.py / sqlite_extract.py",
        epilog="Extra arguments after the common ones are forwarded verbatim, e.g. "
               "stat_run.py --input data.csv --out out --case case.json -- --test mannwhitney --unit specimen")
    ap.add_argument("--input", required=True)
    ap.add_argument("--case")
    ap.add_argument("--out", required=True)
    ap.add_argument("--design", default="auto",
                    choices=("auto", "paired", "independent", "anova", "regression", "extract"))
    ap.add_argument("--task")
    ap.add_argument("--table", help="forwarded: SQLite table for non-extract designs")
    ap.add_argument("--verify", action="store_true",
                    help="forward --verify to the target module: replay the same command into "
                         "a fresh temp dir and compare every artifact by SHA-256")
    args, remainder = ap.parse_known_args(argv)
    if remainder and remainder[0] == "--":
        remainder = remainder[1:]
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    from d2_common import SkillFailure, find_input
    try:
        # a directory holding one data file (+ optional case.json) resolves to that file,
        # for every design including SQLite extraction
        input_path = find_input(args.input, args.case)
    except SkillFailure as exc:
        routing_failure(out_dir, args.case, str(exc))
        return 2
    has_pair_arg = any(a == "--pair" or a.startswith("--pair=") for a in remainder)
    design, pair_cols, route_error = args.design, None, None
    if design == "auto":
        design, pair_cols, route_error = sniff_design(input_path, remainder)
    elif design == "paired" and not has_pair_arg:
        detected, cols, _ = sniff_design(input_path, remainder)
        if detected == "paired" and cols:
            pair_cols = cols
    if design == "bad_input":
        routing_failure(out_dir, args.case, route_error or "unusable input table")
        return 2
    if design == "no_data":
        routing_failure(out_dir, args.case, "no usable data rows in input table")
        return 2
    if design == "single_group":
        routing_failure(out_dir, args.case,
                        "only a single group detected; at least 2 groups are required "
                        "for group comparison")
        return 2
    target = SKILL_DIR / TARGETS[design]
    if not target.is_file():
        routing_failure(out_dir, args.case, "missing module %s in %s" % (target.name, SKILL_DIR))
        return 2
    cmd = [sys.executable, "-B", str(target), "--input", str(input_path), "--out", args.out]
    if args.case:
        cmd += ["--case", args.case]
    if args.task:
        cmd += ["--task", args.task]
    if args.table:
        cmd += ["--table", args.table]
    if design == "paired":
        if not has_pair_arg:
            if not pair_cols:
                routing_failure(out_dir, args.case,
                                "paired design needs --pair baseline:comparison and exactly two "
                                "numeric columns could not be auto-detected; pass --pair "
                                "baseline:comparison")
                return 2
            cmd += ["--pair", "%s:%s" % pair_cols]
        cmd += ["--design", "paired"]
    elif design == "independent":
        cmd += ["--design", "independent"]
    if args.verify:
        cmd.append("--verify")
    cmd += remainder
    proc = subprocess.run(cmd)
    return proc.returncode

if __name__ == "__main__":
    sys.exit(main())
