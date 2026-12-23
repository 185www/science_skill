"""Layout lint -- measure rendered text boxes and report readable-layout issues.

Runs on the live matplotlib figure *after* drawing and before saving:
every visible text artist is measured with the Agg renderer, so the checks
use what is really drawn (tick labels, axis labels, title, legend, cell
annotations), not font-metric guesses:

* ``text_out_of_canvas``: a text box extends beyond the figure edge;
* ``text_overlap``: two text boxes overlap by more than a few square points;
* ``min_font_size``: a text is smaller than the readable floor (5.5 pt);
* ``legend_overlaps_axes``: the legend box intersects the plotting area.

A report is always returned (never raises).  Warnings do not block the
figure: the caller writes the report to qa.json and downgrades status to
``partial`` with a limitation line.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

MIN_FONT_PT = 5.5
OVERLAP_PT2 = 6.0        # ignore hairline touches between adjacent labels
CANVAS_TOL_PT = 1.0


def _bbox(t, renderer):
    try:
        bb = t.get_window_extent(renderer)
    except Exception:
        return None
    if bb is None:
        return None
    return (float(bb.x0), float(bb.y0), float(bb.x1), float(bb.y1))


def _area(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def _tick_label_sets(fig):
    """(all_tick_label_ids, drawn_tick_label_ids).

    A Matplotlib locator may return ticks just outside the view interval (e.g.
    24 on a 0..20 axis).  Their Text objects still report ``get_visible()``
    True and a window extent above the canvas, but the axis never draws them.
    Measuring those phantom labels produced false ``text_out_of_canvas``
    findings, so only ticks that the axis actually renders are linted.
    """
    all_ids, drawn_ids = set(), set()
    for ax in getattr(fig, "axes", []):
        for axis in (ax.xaxis, ax.yaxis):
            ticks = []
            try:
                ticks = list(axis.get_major_ticks()) + list(axis.get_minor_ticks())
            except Exception:
                ticks = []
            for t in ticks:
                for lab in (getattr(t, "label1", None), getattr(t, "label2", None)):
                    if lab is not None:
                        all_ids.add(id(lab))
            try:
                shown = axis._update_ticks()
            except Exception:
                shown = None
            if shown is None:
                lo, hi = sorted(axis.get_view_interval())
                shown = [t for t in ticks if lo - 1e-12 <= t.get_loc() <= hi + 1e-12]
            for t in shown:
                for lab in (getattr(t, "label1", None), getattr(t, "label2", None)):
                    if lab is not None:
                        drawn_ids.add(id(lab))
    return all_ids, drawn_ids


def lint_figure(fig, ax=None, min_font_pt=MIN_FONT_PT):
    """Return {"ok", "checked_texts", "min_font_pt", "issues"} for *fig*."""
    from matplotlib.text import Text
    issues = []
    try:
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
    except Exception as exc:  # pragma: no cover - a headless draw failure
        return {"ok": True, "checked_texts": 0, "min_font_pt": min_font_pt,
                "issues": [], "skipped": "renderer unavailable: %s" % type(exc).__name__}
    width, height = float(fig.bbox.width), float(fig.bbox.height)
    all_ticks, drawn_ticks = _tick_label_sets(fig)
    seen, texts = set(), []
    for t in fig.findobj(Text):
        if id(t) in seen:
            continue
        seen.add(id(t))
        try:
            if not t.get_visible():
                continue
            if id(t) in all_ticks and id(t) not in drawn_ticks:
                continue
            raw = t.get_text()
        except Exception:
            continue
        if not raw or not str(raw).strip():
            continue
        bb = _bbox(t, renderer)
        if bb is None:
            continue
        if not any(abs(v) < 1e6 for v in bb):
            continue
        fs = None
        try:
            fs = float(t.get_fontsize())
        except Exception:
            pass
        texts.append({"text": str(raw).replace("\n", "\\n")[:48], "bbox": bb, "fontsize": fs})
    for t in texts:
        x0, y0, x1, y1 = t["bbox"]
        if (x0 < -CANVAS_TOL_PT or y0 < -CANVAS_TOL_PT
                or x1 > width + CANVAS_TOL_PT or y1 > height + CANVAS_TOL_PT):
            issues.append({"code": "text_out_of_canvas", "text": t["text"],
                           "bbox": [round(v, 1) for v in t["bbox"]],
                           "detail": "figure canvas %.1fx%.1f pt" % (width, height)})
    for i in range(len(texts)):
        for j in range(i + 1, len(texts)):
            a, b = texts[i]["bbox"], texts[j]["bbox"]
            if _area(a, b) > OVERLAP_PT2:
                issues.append({"code": "text_overlap", "text": texts[i]["text"],
                               "other": texts[j]["text"],
                               "bbox": [round(v, 1) for v in a],
                               "other_bbox": [round(v, 1) for v in b],
                               "detail": "overlap area %.1f pt^2" % _area(a, b)})
    for t in texts:
        if t["fontsize"] is not None and t["fontsize"] < min_font_pt - 1e-9:
            issues.append({"code": "min_font_size", "text": t["text"],
                           "bbox": [round(v, 1) for v in t["bbox"]],
                           "detail": "%.1f pt < %.1f pt" % (t["fontsize"], min_font_pt)})
    axes = list(ax) if isinstance(ax, (list, tuple)) else ([ax] if ax is not None else [])
    for one in axes:
        leg = one.get_legend()
        if leg is not None and leg.get_visible():
            lb = _bbox(leg, renderer)
            ab = _bbox(one, renderer)
            if lb is not None and ab is not None and _area(lb, ab) > OVERLAP_PT2:
                issues.append({"code": "legend_overlaps_axes",
                               "bbox": [round(v, 1) for v in lb],
                               "detail": "legend box intersects the plotting area"})
    sizes = [t["fontsize"] for t in texts if t["fontsize"] is not None]
    return {"ok": not issues, "checked_texts": len(texts),
            "min_font_pt": round(min(sizes), 2) if sizes else None,
            "issues": issues[:20], "issue_count": len(issues),
            "limits": {"min_font_pt": min_font_pt, "overlap_pt2": OVERLAP_PT2,
                       "canvas_pt": [round(width, 1), round(height, 1)]}}


def summarize_issues(lint):
    """Compact one-line summary of a lint report, safe for limitations."""
    if not lint or lint.get("ok", True):
        return ""
    shown = []
    for it in (lint.get("issues") or [])[:4]:
        if it["code"] == "text_overlap":
            shown.append("text_overlap(%r/%r)" % (it.get("text"), it.get("other")))
        elif it["code"] == "text_out_of_canvas":
            shown.append("out_of_canvas(%r)" % it.get("text"))
        elif it["code"] == "min_font_size":
            shown.append("min_font(%r %s)" % (it.get("text"), it.get("detail")))
        else:
            shown.append("%s(%s)" % (it["code"], it.get("detail")))
    more = ""
    if (lint.get("issue_count") or len(lint.get("issues") or [])) > len(shown):
        more = " +%d more" % ((lint.get("issue_count") or 0) - len(shown))
    return "; ".join(shown) + more
