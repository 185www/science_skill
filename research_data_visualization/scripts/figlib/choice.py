"""Chart choice: data profile -> candidate kinds, rejected kinds, encoding, anti-patterns.

Used twice:
* ``scripts/choose_chart.py`` writes a ready-to-run ``plan.json`` whose
  ``chart_choice`` block records 2-3 candidate chart types, the rejected
  alternatives with reasons, the encoding scheme and the anti-pattern checks;
* ``make_figure.py`` rebuilds the anti-pattern checks from what was actually
  drawn and echoes the whole block into ``result.json`` and ``qa.json``, so a
  hand-written plan still gets a machine-readable choice audit.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from figlib import stats as S

KINDS = ("group", "box", "hist", "heatmap", "scatter", "line")

# Anti-pattern catalogue (Alto-R chart-type-chooser style).  ``triggered`` is
# filled from the real run; ``detail`` explains why an untriggered item stays
# untriggered, so the record is a check rather than a slogan.
ANTI_PATTERN_CATALOGUE = (
    ("pie_more_than_5_categories", "Pie/angle encoding is not generated; part-to-whole "
     "with many classes is shown with position encodings instead."),
    ("dual_y_axis", "One y axis per panel; two scales in one frame are never combined."),
    ("area_or_angle_encoding", "Values are encoded by position/length only; marker area "
     "is constant and colour never encodes the value."),
    ("truncated_axis", "No bar/area baseline: y limits always contain every value and "
     "error-bar end plus padding (non-zero baseline is honest for position marks)."),
    ("log_axis_as_linear", "No log transform is applied; linear axes are declared as such."),
    ("too_many_categories", "More than 7 categories repeat palette colours and marker "
     "shapes; split into panels or aggregate."),
    ("dense_heatmap_annotations", "A correlation matrix above 6x6 drops per-cell n "
     "annotations to keep the minimum font size; full values stay in marks.csv."),
    ("missing_unit", "Axis labels must carry a unit; missing units are reported instead "
     "of being guessed."),
    ("repeated_x_in_line", "Line series need distinct ordered x; repeated x is refused "
     "instead of being drawn as a zig-zag."),
)

GOAL_HINTS = (
    ("hist", ("distribution", "histogram", "distribution", "分布", "直方")),
    ("heatmap", ("correlation", "correlat", "相关")),
    ("line", ("trend", "time", "over time", "趋势", "时间", "series", "序列")),
    ("scatter", ("scatter", "relationship", "关系", "散点")),
    ("group", ("compare", "comparison", "difference", "mean", "比较", "差异", "均值", "group")),
)

ENCODING = {
    "group": lambda c: {"x": c.get("group"), "y": c.get("value"),
                        "colour": c.get("group"), "shape": c.get("group"),
                        "size": "fixed (constant marker area)",
                        "facet": None,
                        "position": "horizontal jitter within the group slot; y = value"},
    "box": lambda c: {"x": c.get("group"), "y": c.get("value"),
                      "colour": c.get("group"), "shape": "box + raw points",
                      "size": "fixed", "facet": None,
                      "position": "box = q1..q3, line = median, whiskers = min..max"},
    "hist": lambda c: {"x": c.get("value"), "y": "count", "colour": None,
                       "shape": None, "size": "fixed", "facet": None,
                       "position": "bin edges on x, count on y; no density/KDE"},
    "heatmap": lambda c: {"x": "column variable", "y": "row variable",
                          "colour": "Pearson r (diverging, fixed [-1, 1])",
                          "shape": None, "size": "fixed", "facet": None,
                          "position": "matrix cell; annotation = r (and n when <=6x6)"},
    "scatter": lambda c: {"x": c.get("x"), "y": c.get("values"),
                          "colour": c.get("series"), "shape": c.get("series"),
                          "size": "fixed", "facet": "one panel per response column",
                          "position": "raw x,y; no trend line inferred"},
    "line": lambda c: {"x": c.get("x"), "y": c.get("values"),
                       "colour": c.get("series"), "shape": c.get("series"),
                       "size": "fixed", "facet": "one panel per response column",
                       "position": "ordered x within each series; missing y breaks the line"},
}

CHOSEN_REASON = {
    "group": "compare group means with error bars and show every observation",
    "box": "compare group distributions (median, IQR, range) with every observation",
    "hist": "show the distribution of one numeric variable with explicit bin edges",
    "heatmap": "show pairwise linear association between numeric variables",
    "scatter": "show x-y relationship with one panel per response column",
    "line": "show ordered change of a response over a numeric predictor",
}

ALT_REASON = {
    "group": "shows the full distribution (median/IQR) instead of mean +/- error; less "
             "compact when the question is about means",
    "box": "shows group means with SD/SEM error bars; hides the distribution shape",
    "hist": "explicit bins and counts; no density estimate or smooth curve",
    "heatmap": "pairwise Pearson r with fixed [-1, 1] colour scale",
    "scatter": "points only; no connecting line or inferred trend",
    "line": "connects ordered x; requires distinct x within each series",
}


def goal_hint(goal):
    text = (goal or "").lower()
    for kind, keys in GOAL_HINTS:
        if any(k in text for k in keys):
            return kind
    return None


def profile_columns(header, rows):
    """Per-column type/cardinality profile from the real table."""
    cols = []
    for i, name in enumerate(header):
        raw = [r[i] if i < len(r) else "" for r in rows]
        present = [v for v in raw if not S.is_missing(v)]
        nums = [S.to_number(v) for v in present]
        valid = [v for v in nums if v is not None]
        uniq = sorted({str(v).strip() for v in present})
        numeric = bool(present) and len(valid) >= max(2, int(0.8 * len(present) + 0.999))
        if numeric:
            ctype = "numeric"
        elif present:
            ctype = "categorical"
        else:
            ctype = "empty"
        cols.append({"name": name, "type": ctype, "n_present": len(present),
                     "n_numeric": len(valid), "n_unique": len(uniq),
                     "unique_sample": uniq[:8]})
    return {"rows": len(rows), "columns": cols}


def anti_patterns(kind, *, n_groups=None, n_series=None, n_vars=None,
                  unit_missing=False, line_duplicate_x=False):
    """Evaluate every anti-pattern for the chart that was/will be drawn."""
    trig = {
        "pie_more_than_5_categories": False,
        "dual_y_axis": False,
        "area_or_angle_encoding": False,
        "truncated_axis": False,
        "log_axis_as_linear": False,
        "too_many_categories": bool((n_groups or 0) > 7 or (n_series or 0) > 7),
        "dense_heatmap_annotations": bool(kind == "heatmap" and (n_vars or 0) > 6),
        "missing_unit": bool(unit_missing),
        "repeated_x_in_line": bool(kind == "line" and line_duplicate_x),
    }
    out = []
    for pid, detail in ANTI_PATTERN_CATALOGUE:
        item = {"id": pid, "triggered": bool(trig.get(pid)), "detail": detail}
        if item["triggered"]:
            item["severity"] = "warning"
            if pid == "too_many_categories":
                item["observed"] = {"n_groups": n_groups, "n_series": n_series, "limit": 7}
            elif pid == "dense_heatmap_annotations":
                item["observed"] = {"n_vars": n_vars, "limit": 6}
            elif pid == "missing_unit":
                item["observed"] = {"kind": kind}
        out.append(item)
    return out


def _profile_lookup(profile):
    return {c["name"]: c for c in profile["columns"]}


def _dedupe(seq):
    out = []
    for x in seq:
        if x is not None and x not in out:
            out.append(x)
    return out


def suggest_plan(profile, *, goal=None, kind=None, group=None, value=None, id_col=None,
                 x=None, values=None, series=None, columns=None, unit=None,
                 error="sd", width_mm=150.0, height_mm=95.0, dpi=300):
    """Return a plan dict (including chart_choice) from a data profile."""
    cols = _profile_lookup(profile)
    numeric = [c["name"] for c in profile["columns"] if c["type"] == "numeric"]
    cats = [c["name"] for c in profile["columns"] if c["type"] == "categorical"]
    hint = goal_hint(goal)

    def pick_group():
        if group:
            return group
        cands = [c for c in cats
                 if 2 <= cols[c]["n_unique"] <= 12
                 and c.lower() not in ("id", "sample", "sample_id", "编号")]
        return (cands or [c for c in cats if 1 <= cols[c]["n_unique"] <= 12] or cats or [None])[0]

    def pick_value():
        if value:
            return value
        vals = [n for n in numeric if n != id_col]
        return (vals or numeric or [None])[0]

    def pick_x(ys):
        if x:
            return x
        cands = [n for n in numeric if n not in (ys or []) and n != id_col]
        return (cands or numeric or [None])[0]

    def pick_series(used):
        if series:
            return series
        cands = [c for c in cats if c not in used and 1 <= cols[c]["n_unique"] <= 7]
        return (cands or [None])[0]

    chosen = kind if kind in KINDS else None
    if chosen is None and hint in KINDS:
        if hint in ("group", "box") and cats and numeric:
            chosen = hint
        elif hint == "hist" and numeric:
            chosen = hint
        elif hint == "heatmap" and len(numeric) >= 2:
            chosen = hint
        elif hint in ("scatter", "line") and len(numeric) >= 1:
            chosen = hint
    if chosen is None:
        if cats and numeric:
            chosen = "group"
        elif len(numeric) >= 2:
            chosen = "heatmap"
        elif len(numeric) == 1:
            chosen = "hist"
        else:
            raise ValueError("cannot choose a chart: need at least one numeric column")

    plan = {"kind": chosen, "unit": unit, "error": error, "width_mm": width_mm,
            "height_mm": height_mm, "dpi": dpi}
    candidates = []
    if chosen in ("group", "box"):
        g, v = pick_group(), pick_value()
        if not g or not v:
            raise ValueError("group/box need a categorical group column and a numeric value column")
        plan.update({"group": g, "value": v, "id": id_col})
        alt = "box" if chosen == "group" else "group"
        candidates = [chosen, alt]
    elif chosen == "hist":
        v = pick_value()
        if not v:
            raise ValueError("hist needs a numeric value column")
        plan.update({"value": v, "id": id_col})
        candidates = [chosen, "box"]
    elif chosen == "heatmap":
        cs = columns or numeric
        if len(cs) < 2:
            raise ValueError("heatmap needs at least two numeric columns")
        plan.update({"columns": cs})
        candidates = [chosen]
        if len(numeric) >= 2:
            candidates.append("scatter")
    else:  # scatter / line
        ys = list(values or [])
        if not ys:
            cands = [n for n in numeric if n != id_col]
            y = pick_value()
            ys = [y] if y else []
        xcol = pick_x(ys)
        if not xcol or not ys:
            raise ValueError("scatter/line need an x column and at least one numeric response")
        plan.update({"x": xcol, "values": ys, "series": pick_series({xcol, *ys}),
                     "units": {}})
        candidates = [chosen, "line" if chosen == "scatter" else "scatter"]
    plan["chart_choice"] = {
        "source": "choose_chart",
        "goal": goal,
        "reader_takeaway": goal,
        "chosen": chosen,
        "candidates": [
            {"kind": k, "status": "recommended" if i == 0 else "alternative",
             "reason": CHOSEN_REASON.get(k) if i == 0 else ALT_REASON.get(k)}
            for i, k in enumerate(_dedupe(candidates)[:3])
        ],
        "rejected": [
            {"kind": "pie", "reason": "unordered class counts are not a part-to-whole "
             "goal; angle/area exaggerates differences and >5 classes is unreadable; "
             "not supported by make_figure"},
            {"kind": "dual_axis", "reason": "two different units in one frame invite a "
             "false correlation; use separate scatter/line panels instead"},
            {"kind": "bar", "reason": "mean bar would hide the spread and the raw "
             "observations; points + error bars show both"},
        ],
        "encoding": ENCODING[chosen]({**plan, "group": plan.get("group")}),
        "anti_patterns": anti_patterns(
            chosen,
            n_groups=cols[plan["group"]]["n_unique"] if plan.get("group") else None,
            n_series=cols[plan["series"]]["n_unique"] if plan.get("series") else None,
            n_vars=len(plan.get("columns") or []) or None,
            unit_missing=(chosen in ("group", "box", "hist") and not unit)
                         or (chosen in ("scatter", "line") and not unit)),
    }
    return plan


def _default_candidates(kind):
    alt = {"group": "box", "box": "group", "hist": "box", "heatmap": "scatter",
           "scatter": "line", "line": "scatter"}.get(kind)
    out = [{"kind": kind, "status": "recommended", "reason": CHOSEN_REASON.get(kind)}]
    if alt:
        out.append({"kind": alt, "status": "alternative", "reason": ALT_REASON.get(alt)})
    return out


def _default_rejected():
    return [
        {"kind": "pie", "reason": "angle/area encoding is not generated; unordered class "
         "counts with >5 classes are unreadable"},
        {"kind": "dual_axis", "reason": "two units in one frame invite false correlation; "
         "use separate panels"},
        {"kind": "bar", "reason": "bars hide the distribution and raw observations; "
         "points + error bars show both"},
    ]


def build_chart_choice(plan, result):
    """Merge the plan's chart choice with anti-patterns re-evaluated from the run.

    The plan (or choose_chart.py) supplies candidates/rejected/encoding; the
    triggered flags are always recomputed from the realized figure so a stale
    or hand-written plan cannot claim a clean choice.
    """
    settings = result.get("settings") or {}
    kind = settings.get("kind") or plan.get("kind")
    n_groups = n_series = n_vars = None
    if kind in ("group", "box"):
        n_groups = len(result.get("groups") or [])
    elif kind == "heatmap":
        n_vars = len(result.get("variables") or settings.get("columns") or [])
    elif kind in ("scatter", "line"):
        by_series = result.get("points_by_series")
        if isinstance(by_series, list):
            n_series = len(by_series)
    if kind in ("group", "box", "hist"):
        unit_missing = not (settings.get("unit") or settings.get("scale_unit"))
    elif kind in ("scatter", "line"):
        units = settings.get("units") or {}
        need = [settings.get("x")]
        ys = settings.get("values") or ([settings.get("value")] if settings.get("value") else [])
        unit_missing = any(not units.get(k) for k in need + list(ys) if k)
    else:
        unit_missing = False
    ap = anti_patterns(kind, n_groups=n_groups, n_series=n_series, n_vars=n_vars,
                       unit_missing=unit_missing)
    base = plan.get("chart_choice") if isinstance(plan.get("chart_choice"), dict) else {}
    out = {
        "source": base.get("source") or "derived",
        "goal": base.get("goal"),
        "reader_takeaway": base.get("reader_takeaway") or base.get("goal"),
        "chosen": kind,
        "candidates": base.get("candidates") or _default_candidates(kind),
        "rejected": base.get("rejected") or _default_rejected(),
        "encoding": base.get("encoding") or ENCODING.get(kind, lambda c: {})(settings),
        "anti_patterns": ap,
        "ok": not any(a["triggered"] for a in ap),
    }
    return out
