#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unify a series of editable SVG figures (assets, style, terms) with honest result.json; see preview.py for PNG backends. Pure Python 3.9+ stdlib."""
import sys

sys.dont_write_bytecode = True

import argparse
import copy
import csv
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import unicodedata
import xml.etree.ElementTree as ET
SVG_NS = "http://www.w3.org/2000/svg"; XLINK_NS = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG_NS); ET.register_namespace("xlink", XLINK_NS); RESULT_NAME = "result.json"; MAPPING_NAME = "style_mapping.json"
SHAPE_TAGS = ("circle", "ellipse", "rect", "polygon"); RASTER_EXT = (".png", ".jpg", ".jpeg"); TERM_HEADERS = (("raw", "canonical"), ("alias", "term"), ("source", "target")); XHREF = "{%s}href" % XLINK_NS
DEFAULT_PANEL_STROKE = "#334155"; CJK_FALLBACK_FONT = "Noto Sans CJK SC"; CJK_RE = re.compile("[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
STYLE_CHECK_NAME = "style_check.json"
CONTRACT_ALIASES = ("output_contract", "outputs_contract", "contract", "expected_outputs", "deliverables")
CONTRACT_META_KEYS = {"status", "case_id", "mode", "limitations", "success_status", "result_status", "notes", "summary"}
MAPPING_KEY_ALIASES = {"mapping_config", "style_mapping", "mapping", "reuse_config", "reuse_mapping", "style_config",
                       "style_rules", "asset_map", "assets_map", "asset_mapping", "config", "mapping_file"}
STYLE_CHECK_KEY_ALIASES = {"style_check", "style_checks", "style_lint", "style_report", "style_qa", "stylecheck",
                           "style_check_report", "style_quality"}
REUSE_REQUIRED_KEYS = ("style", "style_sections", "assets", "alias", "terms", "font_stacks")
REUSE_OPTIONAL_KEYS = ("font_stacks", "figures")
COLOR_ATTR_KEYS = ("fill", "stroke", "color", "stop-color", "background-color", "background", "text-color")
COLOR_VALUE_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b|rgba?\([^)]*\)")
class InputError(Exception): pass
class SemanticError(Exception): pass
def q(name):
    return "{%s}%s" % (SVG_NS, name)
def local(tag):
    return tag.split("}", 1)[1] if isinstance(tag, str) and tag.startswith("{") else tag
def is_str_el(el):
    return isinstance(el.tag, str)
def load_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError) as exc:
        raise InputError("cannot read JSON %s: %s" % (path, exc))
def file_sha256(path):
    dig = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""): dig.update(chunk)
    return dig.hexdigest()
def parent_map(root):
    return {c: p for p in root.iter() if is_str_el(p) for c in p if is_str_el(c)}
def inside_defs(el, pm):
    node = pm.get(el)
    while node is not None:
        if local(node.tag) in ("defs", "symbol"): return True
        node = pm.get(node)
    return False
def parse_svg(path):
    try:
        with open(path, "rb") as fh:
            root = ET.fromstring(fh.read())
    except OSError as exc:
        raise InputError("cannot read SVG %s: %s" % (path, exc))
    except ET.ParseError as exc:
        raise InputError("SVG parse error in %s: %s" % (path, exc))
    if local(root.tag) != "svg": raise InputError("%s: root element is not <svg>" % path)
    _reject_active(root, path); return root
def _reject_active(el, path):
    if not is_str_el(el): return
    if local(el.tag) == "script": raise InputError("%s: active content <script> refused" % path)
    for key in el.attrib:
        if re.match(r"^on[a-z]+$", local(key), re.IGNORECASE): raise InputError("%s: event attribute %s refused" % (path, key))
    for child in el:
        _reject_active(child, path)
def text_content(el):
    """Space-joined text of a <text>: multi-<tspan> lines are joined with a
    real separator, so "μ-reactor" + "chamber A" never fuses into
    "μ-reactorchamber A" (which no label matcher could hit)."""
    parts = [t.strip() for t in el.itertext() if t and t.strip()]
    return " ".join(parts)
def fmt(value):
    return "%g" % value if isinstance(value, float) else str(value)
def norm_label(text):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text or "").strip().casefold())
def split_words(text):
    return [p for p in re.split(r"[\s()（）\[\]【】{}<>,，;；:：_\-–—/]+", norm_label(text)) if p]
def slug(text):
    return re.sub(r"[^0-9A-Za-z]+", "-", unicodedata.normalize("NFKD", text or "")).strip("-").lower()
def role_symbol_id(role, taken):
    if role and all(ord(c) < 128 for c in role): sid = "asset-" + slug(role)
    else: sid = "asset-x" + hashlib.sha256(role.encode("utf-8")).hexdigest()[:10]
    if sid in taken and taken[sid] != role: sid += "-" + hashlib.sha256(role.encode("utf-8")).hexdigest()[:6]
    return sid
def _floats(el, names, defaults):
    out = []
    for name, default in zip(names, defaults):
        try:
            out.append(float(el.get(name, default)))
        except (TypeError, ValueError):
            out.append(float(default))
    return out
def shape_bbox(el):
    tag = local(el.tag)
    if tag == "circle":
        cx, cy, r = _floats(el, ("cx", "cy", "r"), ("0", "0", "0"))
        return (cx - r, cy - r, 2 * r, 2 * r)
    if tag == "ellipse":
        cx, cy, rx, ry = _floats(el, ("cx", "cy", "rx", "ry"), ("0",) * 4)
        return (cx - rx, cy - ry, 2 * rx, 2 * ry)
    if tag == "rect":
        x, y, w, h = _floats(el, ("x", "y", "width", "height"), ("0",) * 4)
        return (x, y, w, h)
    if tag == "polygon":
        nums = [float(v) for v in re.findall(r"[-+0-9.eE]+", el.get("points", ""))]
        if len(nums) < 4: return (0, 0, 0, 0)
        xs, ys = nums[0::2], nums[1::2]
        return (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
    return (0, 0, 0, 0)
def make_icon(fig_key, group_id, idx, slot, sym_id, asset_vb, raster_rel):
    x, y, size = slot
    gid = re.sub(r"[^0-9A-Za-z]+", "-", group_id or "g").strip("-") or "g"; fkey = re.sub(r"[^0-9A-Za-z]+", "-", fig_key or "fig").strip("-") or "fig"
    attrs = {"id": "icon-%s-%s-%d" % (fkey, gid, idx), "class": "asset-icon", "x": fmt(x), "y": fmt(y), "width": fmt(size), "height": fmt(size)}
    if asset_vb and not raster_rel: attrs["viewBox"] = " ".join(fmt(v) for v in asset_vb)
    svg = ET.Element(q("svg"), attrs)
    if raster_rel:
        ET.SubElement(svg, q("image"), {XHREF: raster_rel, "href": raster_rel, "width": "100%", "height": "100%", "preserveAspectRatio": "xMidYMid meet"})
    else: ET.SubElement(svg, q("use"), {XHREF: "#" + sym_id})
    return svg
def replace_element(parent, old, new):
    idx = list(parent).index(old); parent.remove(old); parent.insert(idx, new)
def parse_viewbox(root):
    vb = root.get("viewBox")
    if vb:
        try:
            nums = [float(v) for v in re.split(r"[ ,]+", vb.strip())]
            if len(nums) == 4: return nums
        except ValueError:
            pass
    width = re.sub(r"[a-z%]+$", "", root.get("width", "") or "", flags=re.I); height = re.sub(r"[a-z%]+$", "", root.get("height", "") or "", flags=re.I)
    try:
        return [0.0, 0.0, float(width), float(height)] if width and height else None
    except ValueError:
        return None
def _rename_ids(el, prefix, idmap):
    if is_str_el(el):
        old = el.get("id")
        if old: idmap[old] = prefix + old; el.set("id", prefix + old)
        for child in el:
            _rename_ids(child, prefix, idmap)
def _fix_refs(el, idmap):
    if not idmap or not is_str_el(el): return
    for key in (XHREF, "href"):
        val = el.get(key)
        if val and val.startswith("#") and val[1:] in idmap: el.set(key, "#" + idmap[val[1:]])
    for attr in ("fill", "stroke", "clip-path", "mask", "filter", "marker-end", "marker-start", "marker-mid"):
        val = el.get(attr)
        if val and "url(#" in val:
            for old, new in sorted(idmap.items()): val = val.replace("url(#%s)" % old, "url(#%s)" % new)
            el.set(attr, val)
    for child in el:
        _fix_refs(child, idmap)
def build_symbol(role, asset_path, taken):
    if asset_path.lower().endswith(RASTER_EXT): return None, None
    root = parse_svg(asset_path); vb = parse_viewbox(root); sid = role_symbol_id(role, taken); taken[sid] = role; sym = ET.Element(q("symbol"), {"id": sid})
    if vb: sym.set("viewBox", " ".join(fmt(v) for v in vb))
    idmap = {}
    for child in root:
        if is_str_el(child): clone = copy.deepcopy(child); _rename_ids(clone, sid + "-", idmap); sym.append(clone)
    _fix_refs(sym, idmap); return sym, vb
class Resolver(object):

    def __init__(self, assets, alias, terms, strict=False):
        self.assets, self.alias, self.terms = dict(assets or {}), dict(alias or {}), dict(terms or {})
        self.strict = bool(strict)
    def _tables(self):
        return ((self.alias, "alias", lambda k: self.alias[k]), (self.assets, "assets", lambda k: k), (self.terms, "terms", lambda k: self.terms[k]))
    def _via_terms(self, raw):
        canon = self.terms.get(raw)
        if canon is None: return None
        return canon if canon in self.assets else self.alias.get(canon)
    def resolve(self, label, max_level=4):
        """Levels: 1 exact, 2 normalized, 3 token/substring containment,
        4 controlled reverse-unique. max_level lets callers prefer exact
        fragment matches before any fuzzy whole-sentence match."""
        lab = (label or "").strip()
        if not lab: return None, None, None
        if lab in self.alias: return self.alias[lab], "exact:alias", None
        if lab in self.assets: return lab, "exact:assets", None
        hit = self._via_terms(lab)
        if hit: return hit, "exact:terms", None
        norm = norm_label(lab)
        for table, kind, keyfn in self._tables():
            for key in table:
                if norm_label(key) == norm:
                    if kind == "terms":
                        hit = self._via_terms(key)
                        if hit: return hit, "normalized:terms", None
                        continue
                    return keyfn(key), "normalized:%s" % kind, None
        if max_level >= 3:
            words = set(split_words(lab)); best = None
            if words:
                for table, kind, keyfn in self._tables()[:2]:
                    for key in table:
                        kw = set(split_words(key))
                        if kw and kw <= words and (best is None or len(kw) > best[2]):
                            best = (keyfn(key), "contains:%s" % kind, len(kw))
                if best is None:
                    for table, kind, keyfn in self._tables()[:2]:
                        for key in table:
                            if norm_label(key) and norm_label(key) in norm: return keyfn(key), "substring:%s" % kind, None
            if best is not None: return best[0], best[1], None
        if max_level >= 4 and not self.strict:
            role, kind, conf = self._reverse_unique(norm, words)
            if role: return role, "reverse_unique:%s" % kind, conf
        return None, None, None
    def _reverse_unique(self, norm, words):
        """Level 4 (default on, off with --strict-labels): controlled reverse match.

        The label is a proper abbreviation of exactly one asset/alias key (label
        contained in key, or all label words contained in the key's words).
        Ambiguous (>=2 distinct roles) or empty matches never guess."""
        if len(norm) < 2: return None, None, None
        hits = {}
        for table, kind, keyfn in self._tables()[:2]:
            for key in table:
                nk, conf = norm_label(key), None
                if nk and norm != nk and norm in nk:
                    conf = round(len(norm) / float(len(nk)), 3)
                elif words:
                    kw = set(split_words(key))
                    if kw and words < kw: conf = round(len(words) / float(len(kw)), 3)
                if conf is None: continue
                role = keyfn(key)
                if role not in hits or conf > hits[role][1]: hits[role] = (kind, conf)
        if len(hits) == 1:
            role, (kind, conf) = next(iter(hits.items()))
            return role, kind, conf
        return None, None, None
    def suggest(self, label):
        norm = norm_label(label); cands = [k for k in list(self.assets) + list(self.alias) if difflib.SequenceMatcher(None, norm, norm_label(k)).ratio() >= 0.4]; return sorted(cands)[:3]
def outermost(groups, pm):
    chosen = set(groups); out = []
    for group in groups:
        node, nested = pm.get(group), False
        while node is not None:
            if node in chosen: nested = True; break
            node = pm.get(node)
        if not nested: out.append(group)
    return out
def _is_object_group(g):
    """A candidate object group: holds a <text> label and simple placeholder
    geometry (circle/ellipse/rect/polygon)."""
    return (any(is_str_el(t) and local(t.tag) == "text" for t in g.iter())
            and any(is_str_el(s) and local(s.tag) in SHAPE_TAGS for s in g.iter()))
def leaf_object_groups(auto):
    """Auto-detection picks leaf-level object groups, never an outer wrapper.

    When a <g> has a descendant <g> that is itself an object group (text +
    placeholder geometry), the outer <g> is a container wrapper (e.g. a
    <g id="row"> around <g id="a1"> catalyst and <g id="a2"> probe) and is
    never merged into one stage -- doing so would give every inner object the
    first label's asset. Descend to the innermost object groups instead."""
    chosen = set(auto); out = []
    for group in auto:
        wrapped = False
        for desc in group.iter(q("g")):
            if desc is not group and is_str_el(desc) and desc in chosen:
                wrapped = True; break
        if not wrapped: out.append(group)
    return out
def detect_stages(root, spec):
    pm = parent_map(root); groups = [g for g in root.iter(q("g")) if is_str_el(g) and not inside_defs(g, pm)]; sel = spec.get("stage_selector") if isinstance(spec, dict) else None
    if isinstance(sel, dict) and sel.get("class"):
        want = [sel["class"]] if isinstance(sel["class"], str) else list(sel["class"]); hit = [g for g in groups if any(c in (g.get("class") or "").split() for c in want)]
        if hit: return outermost(hit, pm), "stage_selector.class"
    if isinstance(sel, str) and sel.strip():
        parsed = parse_selector(sel); hit = [g for g in groups if selector_match(g, parsed)]
        if hit: return outermost(hit, pm), "stage_selector"
    hit = [g for g in groups if "stage" in (g.get("class") or "").split()]
    if hit: return outermost(hit, pm), "class:stage"
    auto = [g for g in groups if _is_object_group(g)]
    return (leaf_object_groups(auto), "auto") if auto else ([], "none")
def placeholder_shapes(group, spec):
    shapes = [s for s in group.iter() if is_str_el(s) and local(s.tag) in SHAPE_TAGS]; sel = spec.get("placeholder_selector") if isinstance(spec, dict) else None
    if isinstance(sel, str) and sel.strip():
        parsed = parse_selector(sel); shapes = [s for s in shapes if selector_match(s, parsed)]
    elif isinstance(sel, dict):
        if sel.get("id_prefix"): shapes = [s for s in shapes if (s.get("id") or "").startswith(sel["id_prefix"])]
        if sel.get("class"):
            want = [sel["class"]] if isinstance(sel["class"], str) else list(sel["class"]); shapes = [s for s in shapes if any(c in (s.get("class") or "").split() for c in want)]
    return shapes
def _label_candidates(el):
    """Label variants of one <text>: the space-joined whole sentence and each
    independent text slot (<text> or <tspan> text), so a multi-<tspan> label
    like "μ-reactor" + "chamber A" is tried both as the whole sentence and as
    its per-line fragments."""
    whole = text_content(el).strip()
    cands = [whole] if whole else []
    for owner, attr in _text_slots(el):
        raw = (getattr(owner, attr) or "").strip()
        if raw and raw not in cands: cands.append(raw)
    return cands
def group_label(group, resolver):
    """Resolve the object role of one stage group from its <text> labels.

    Both the space-joined whole sentence and each independent <tspan> text are
    tried (exact/normalized levels first, then fuzzy levels). Safety guard:
    when labels inside one group resolve to two or more different roles the
    role is not silently guessed as the first one -- the conflict is reported
    so the caller records it in unresolved_labels and degrades to partial."""
    per_text = []
    for el in group.iter(q("text")):
        if not is_str_el(el): continue
        cands = _label_candidates(el)
        best = None
        for max_level in (2, 4):
            for cand in cands:
                role, method, conf = resolver.resolve(cand, max_level=max_level)
                if role: best = (cand, role, method, conf); break
            if best: break
        if best: per_text.append(best)
    distinct = {}
    for cand, role, method, conf in per_text:
        distinct.setdefault(role, (cand, method, conf))
    if len(distinct) == 1:
        role, (cand, method, conf) = next(iter(distinct.items()))
        return cand, role, method, conf, None
    if len(distinct) >= 2:
        conflict = [{"label": info[0], "role": role} for role, info in sorted(distinct.items())]
        return None, None, None, None, conflict
    return None, None, None, None, None
def parse_selector(text):
    text = (text or "").strip()
    if text.startswith("."): return ("class", None, text[1:])
    if "." in text:
        tag, cls = text.split(".", 1)
        return ("tagclass", tag, cls)
    return ("tag", text, None)
def selector_match(el, sel):
    kind, first, second = sel
    classes = (el.get("class") or "").split()
    if kind == "class": return second in classes
    if kind == "tagclass": return local(el.tag) == first and second in classes
    return local(el.tag) == first
def normalize_style(style, override):
    sections = []
    if not isinstance(style, dict): return sections
    flat = {"font-family", "font-size", "text-color", "color", "palette", "stroke-width"}
    if not any(isinstance(v, dict) for v in style.values()) and \
            any(k.replace("_", "-") in flat for k in style):
        textp, panelp = {}, {}
        for key, val in style.items():
            kk = key.replace("_", "-")
            if kk in ("font-family", "font"): textp["font-family"] = val
            elif kk == "font-size": textp["font-size"] = val
            elif kk in ("text-color", "color"): textp["fill"] = val
            elif kk == "palette": panelp["fill"] = val
            elif kk == "stroke-width": panelp["stroke-width"] = val
        if textp: sections.append({"name": "text", "selectors": ["text"], "props": textp})
        if panelp: sections.append({"name": "panel", "selectors": [".panel", "rect.panel"], "props": panelp})
        return sections
    for name, value in style.items():
        if not isinstance(value, dict): continue
        sels = None
        if isinstance(override, dict) and override.get(name):
            sels = [override[name]] if isinstance(override[name], str) else list(override[name])
        base = ["text"] if name == "text" else ([".panel", "rect.panel"] if name == "panel" else ["." + name, name]); sections.append({"name": name, "selectors": sels or base, "props": dict(value)})
    return sections
def set_inline_style(el, props):
    style = el.get("style")
    if not style: return
    decls, order = {}, []
    for decl in style.split(";"):
        if ":" in decl:
            key, val = decl.split(":", 1)
            key = key.strip().lower()
            if key not in decls: order.append(key)
            decls[key] = val.strip()
    for key in props:
        if key not in decls: order.append(key)
        decls[key] = str(props[key])
    el.set("style", "; ".join("%s: %s" % (k, decls[k]) for k in order))
def style_candidates(root, sec, pm):
    sels = [parse_selector(s) for s in sec["selectors"]]; out = []
    for el in root.iter():
        if not is_str_el(el) or inside_defs(el, pm): continue
        if local(el.tag) == "path" and _is_edge_path(el): continue
        if any(selector_match(el, s) for s in sels): out.append(el)
    return out
def _is_edge_path(el):
    if (el.get("id") or "").startswith("edge"): return True
    if any(el.get(k) for k in ("marker-start", "marker-mid", "marker-end")): return True
    return any(c in ("edge", "connector", "arrow") for c in (el.get("class") or "").split())
def apply_style(root, sections, stats):
    """Apply sections in order; a later section may override an earlier one on
    the same element. stats therefore report the FINAL number of elements per
    section that still carry all of that section's props -- the exact same
    count verify_figure recomputes from the serialized output, so overlapping
    selectors (e.g. text then a caption override) can never fail verify."""
    pm = parent_map(root)
    for sec in sections:
        for el in style_candidates(root, sec, pm):
            for key, val in sec["props"].items(): el.set(key, str(val))
            set_inline_style(el, sec["props"])
    for sec in sections:
        stats[sec["name"]] = sum(1 for el in style_candidates(root, sec, pm)
                                 if all(el.get(k) == str(v) for k, v in sec["props"].items()))
    return stats
def load_terms_csv(path):
    try:
        with open(path, newline="", encoding="utf-8-sig") as fh:
            rows = [r for r in csv.reader(fh) if r and any(c.strip() for c in r)]
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError("cannot read terms %s: %s" % (path, exc))
    if rows and tuple(c.strip().lower() for c in rows[0][:2]) in TERM_HEADERS: rows = rows[1:]
    return {r[0].strip(): r[1].strip() for r in rows if len(r) >= 2 and r[0].strip() and r[1].strip()}
def term_for(content, terms):
    stripped = content.strip()
    if stripped in terms: return terms[stripped]
    norm = norm_label(stripped)
    for raw, canon in terms.items():
        if norm_label(raw) == norm: return canon
    return None
def apply_terms(root, terms):
    reps, pm = [], parent_map(root)
    for el in root.iter(q("text")):
        if not is_str_el(el) or inside_defs(el, pm): continue
        hit = False
        for owner, attr in _text_slots(el):
            raw = getattr(owner, attr) or ""
            stripped = raw.strip()
            if not stripped: continue
            new = term_for(stripped, terms)
            if new and new != stripped:
                setattr(owner, attr, new); reps.append({"from": stripped, "to": new}); hit = True
        if not hit:
            whole = text_content(el).strip(); new = term_for(whole, terms)
            if new and new != whole:
                nonempty = [(owner, attr) for owner, attr in _text_slots(el) if (getattr(owner, attr) or "").strip()]
                if len(nonempty) == 1:
                    owner, attr = nonempty[0]; setattr(owner, attr, new); reps.append({"from": whole, "to": new})
                # whole-text match across several non-empty slots is NOT collapsed into the
                # first slot: multi-<tspan> text keeps its line/local-style structure.
    return reps
def _text_slots(el):
    """(owner, attr) text slots of a <text> in document order, tspan structure kept."""
    slots = [(el, "text")]
    def walk(node):
        for child in node:
            if is_str_el(child):
                if local(child.tag) == "tspan":
                    slots.append((child, "text")); walk(child)
                slots.append((child, "tail"))
            else:
                slots.append((child, "tail"))
    walk(el)
    return slots
def figure_slot(fig_spec, group, shape):
    slots = fig_spec.get("slots") if isinstance(fig_spec, dict) else None; stages = fig_spec.get("stages") if isinstance(fig_spec, dict) else None; pergroup = literal = None
    if isinstance(slots, dict) and slots:
        if all(isinstance(v, dict) for v in slots.values()): pergroup = slots
        else: literal = slots
    gid = group.get("id"); chosen = pergroup.get(gid) if pergroup and gid else None
    if chosen is None and isinstance(stages, dict) and gid: chosen = stages.get(gid)
    if chosen is None: chosen = literal
    if isinstance(chosen, dict) and chosen.get("x") is not None:
        try:
            return (float(chosen.get("x", chosen.get("cx"))), float(chosen.get("y", chosen.get("cy"))), float(chosen.get("size", chosen.get("width"))))
        except (TypeError, ValueError): pass
    bb = shape_bbox(shape); side = max(bb[2], bb[3])
    if side <= 0: side = 1.0
    return (bb[0] + (bb[2] - side) / 2.0, bb[1] + (bb[3] - side) / 2.0, side)
def locate(in_dir, name, skip=None):
    for dirpath, dirnames, filenames in os.walk(in_dir):
        dirnames.sort()
        if skip and os.path.abspath(dirpath) == os.path.abspath(skip): dirnames[:] = []; continue
        if dirpath != in_dir and os.path.relpath(dirpath, in_dir).count(os.sep) > 2: dirnames[:] = []; continue
        if name in filenames: return os.path.join(dirpath, name)
    return None
def svg_dir_of(in_dir):
    best, best_count = in_dir, -1
    for cand in (os.path.join(in_dir, "inputs", "series"), os.path.join(in_dir, "series"), os.path.join(in_dir, "inputs"), in_dir):
        if not os.path.isdir(cand): continue
        try:
            count = len([f for f in os.listdir(cand) if f.lower().endswith((".svg",) + RASTER_EXT)])
        except OSError:
            continue
        if count > best_count: best, best_count = cand, count
    return best
def raster_href(out_dir, out_name, asset_name):
    """Raster href relative to the SVG's own output directory, so real SVG
    renderers (which resolve hrefs against the SVG file location) find the
    copied asset, e.g. "../assets/catalyst.png" for outputs/f1.svg."""
    svg_dir = os.path.dirname(os.path.join(out_dir, out_name)) or out_dir
    return os.path.relpath(os.path.join(out_dir, "assets", asset_name), svg_dir).replace(os.sep, "/")
def declared_figure_paths(case, spec):
    """Figure paths declared by case.json / spec.json (figures, figure,
    figure_paths, files, inputs lists) -- honored before any directory guess."""
    paths = []
    for src in (case, spec):
        if not isinstance(src, dict): continue
        for key in ("figures", "figure", "figure_paths", "files", "inputs"):
            val = src.get(key)
            if isinstance(val, str): val = [val]
            if isinstance(val, list): paths.extend(v for v in val if isinstance(v, str))
    return paths
def scan_figure_files(in_dir, out_dir, asset_real):
    """Recursive figure discovery: every .svg / raster file under --input,
    excluding asset dirs (assets/, icons/), the output tree and files already
    resolved as assets. Deterministic (sorted) order."""
    skip_names = {"assets", "icons", "__pycache__"}
    found = []
    for dirpath, dirnames, filenames in os.walk(in_dir):
        dirnames.sort()
        if os.path.abspath(dirpath) == os.path.abspath(out_dir):
            dirnames[:] = []; continue
        rel = os.path.relpath(dirpath, in_dir)
        if rel != "." and any(part in skip_names for part in rel.split(os.sep)):
            dirnames[:] = []; continue
        for name in sorted(filenames):
            low = name.lower()
            if not (low.endswith(".svg") or low.endswith(RASTER_EXT)): continue
            full = os.path.join(dirpath, name)
            if os.path.realpath(full) in asset_real: continue
            found.append(full)
    return found
def _figure_like(path):
    return path.lower().endswith((".svg",) + RASTER_EXT)
def _cjk_in_file(path):
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as fh:
            return bool(CJK_RE.search(fh.read()))
    except OSError:
        return False
def _font_fallback_stacks(sections, figures):
    """Single Latin font-family + CJK text in the figures -> explicit fallback
    stack (font, Noto Sans CJK SC, sans-serif) applied to the text section so
    mixed CJK/Latin labels keep one traceable font rule per series."""
    if not any(not f["raster"] and _cjk_in_file(f["input"]) for f in figures or []): return sections
    out = []
    for sec in sections or []:
        props = dict(sec.get("props") or {}); ff = props.get("font-family")
        if sec.get("name") == "text" and isinstance(ff, str):
            ff = ff.strip()
            if ff and "," not in ff and ff.isascii(): props["font-family"] = ", ".join([ff, CJK_FALLBACK_FONT, "sans-serif"])
        out.append({"name": sec["name"], "selectors": sec["selectors"], "props": props})
    return out
def _panel_visible_stroke(sections, warnings):
    """panel section with stroke-width but no stroke -> default visible stroke,
    so the panel border never turns invisible."""
    out = []
    for sec in sections or []:
        props = sec.get("props") or {}
        if sec.get("name") == "panel" and "stroke-width" in props and not props.get("stroke"):
            props = dict(props); props["stroke"] = DEFAULT_PANEL_STROKE
            warnings.append("panel section sets stroke-width without stroke; added default visible stroke %s" % DEFAULT_PANEL_STROKE)
        out.append({"name": sec["name"], "selectors": sec["selectors"], "props": dict(props)})
    return out
def normalize_assets_map(raw):
    assets = {}
    def add(role, path):
        if isinstance(path, str) and path.strip() and role.strip(): assets[role.strip()] = path.strip()
    if isinstance(raw, dict):
        for key, val in raw.items():
            if isinstance(val, str): add(key, val)
            elif isinstance(val, dict):
                for sub in ("file", "path", "svg", "asset"):
                    if isinstance(val.get(sub), str): add(key, val[sub]); break
            elif isinstance(val, list):
                for i, item in enumerate(val): add(key if i == 0 else "%s-%d" % (key, i + 1), item)
    return assets
def contract_items(case, spec):
    """Flatten output_contract into (key, path, is_list_entry) tuples. Values may be a
    path string, {"type": "path", "value": ...} ({"path": ...} accepted as an alias),
    or a list of either; list entries keep their contract key so result.json backfills
    the key with the real output path list. A required key without a mappable path is
    an input error naming the key -- never silently dropped."""
    for src in (spec if isinstance(spec, dict) else {}, case if isinstance(case, dict) else {}):
        raw = None
        for alias in CONTRACT_ALIASES:
            if src.get(alias) is not None: raw = src[alias]; break
        if raw is None: continue
        items = []
        if isinstance(raw, str): entries = [(None, raw)]
        elif isinstance(raw, dict): entries = raw.items()
        else: entries = [(None, v) for v in (raw if isinstance(raw, list) else [])]
        for key, val in entries:
            if key is not None and str(key).strip().lower() in CONTRACT_META_KEYS: continue
            for item in (val if isinstance(val, list) else [val]):
                required = True
                if isinstance(item, dict):
                    if item.get("required") is False or item.get("optional") is True: required = False
                    path = item.get("value", item.get("path"))
                else:
                    path = item
                if isinstance(path, str) and path.strip():
                    items.append((key, path.strip(), isinstance(val, list)))
                elif required:
                    raise InputError("output_contract key %r is required but has no mapped path value "
                                     "(give a path string or {\"type\": \"path\", \"value\": ...}, or mark \"required\": false)"
                                     % (key if key is not None else "<list item>"))
        if items: return items
    return []


def contract_items_safe(case, spec):
    try:
        return contract_items(case, spec)
    except InputError:
        return []
def result_rel_path(items):
    for _key, path, _lst in items:
        if os.path.basename(path) == RESULT_NAME: return os.path.normpath(path)
    return RESULT_NAME
def _out_key(name):
    return os.path.normpath(name).replace("\\", "/").lower()
def _claim_output(fig, name, taken):
    """Default output name for a figure; on collision (same basename from
    different input directories) fall back to the unique figure key + input
    extension, never silently overwriting another figure."""
    name = name.replace("\\", "/")
    if _out_key(name) in taken:
        ext = os.path.splitext(fig["input"])[1].lower() or ".svg"; folder = os.path.dirname(name)
        cand = fig["key"] + ext; name = (folder + "/" + cand) if folder else cand; n = 2
        while _out_key(name) in taken:
            cand = "%s-%d%s" % (fig["key"], n, ext); name = (folder + "/" + cand) if folder else cand; n += 1
    taken.add(_out_key(name)); return name
def build_context(args, in_dir, out_dir, case):
    spec = load_json(args.spec) if args.spec else {}
    if not isinstance(spec, dict): raise InputError("spec root must be a JSON object")
    sdir = svg_dir_of(in_dir)
    warnings = []
    reuse_base, mapping, reuse_check = None, None, None
    if args.reuse:
        reuse_path = os.path.abspath(args.reuse); mapping = load_json(reuse_path)
        if not isinstance(mapping, dict): raise InputError("reuse mapping root must be a JSON object")
        reuse_base = os.path.dirname(reuse_path)
        missing = []
        for key in REUSE_REQUIRED_KEYS:
            val = mapping.get(key)
            if key == "style_sections":
                if not isinstance(val, (dict, list)): missing.append(key)
            elif key == "style":
                if key not in mapping: missing.append(key)
            elif key == "font_stacks":
                if not isinstance(val, list): missing.append(key)
            elif not isinstance(val, dict): missing.append(key)
        reuse_check = {"source": os.path.basename(reuse_path), "required_keys": list(REUSE_REQUIRED_KEYS),
                       "missing_keys": missing, "figures_checked": [], "mismatched": [],
                       "action": "none", "repaired": False, "reasons": []}
        if "style" in missing and "style_sections" in missing:
            reuse_check["action"] = "redo"
            reuse_check["reasons"].append("style_mapping lacks both style and style_sections; redo from the source style rules")
            exc = InputError("reuse mapping %s is unusable: missing style and style_sections; re-run without --reuse (redo)" % os.path.basename(reuse_path))
            exc.reuse_check = reuse_check; raise exc
    style_raw, sections = None, None
    if mapping is not None:
        style_raw = mapping.get("style")
        if isinstance(style_raw, str): style_raw = load_json(os.path.join(reuse_base, style_raw))
        secs = mapping.get("style_sections")
        if isinstance(secs, dict):
            sections = [{"name": n, "selectors": v.get("selectors") or (["text"] if n == "text" else [".panel", "rect.panel"] if n == "panel" else ["." + n, n]), "props": v.get("props", {})}
                        for n, v in secs.items() if isinstance(v, dict)]
        elif isinstance(secs, list): sections = [s for s in secs if isinstance(s, dict) and s.get("name")]
    if style_raw is None:
        style_src = spec.get("style")
        if isinstance(style_src, str): style_raw = load_json(os.path.join(in_dir, style_src))
        else:
            found = locate(in_dir, "style.json", skip=out_dir)
            if found: style_raw = load_json(found)
            elif isinstance(style_src, dict): style_raw = style_src
            elif isinstance(case, dict) and isinstance(case.get("style"), dict): style_raw = case["style"]
    if sections is None: sections = normalize_style(style_raw, spec.get("style_sections"))
    assets = {}; amap = locate(in_dir, "assets_map.json", skip=out_dir)
    if isinstance(mapping, dict):
        for key in ("assets", "asset_copies"):
            if isinstance(mapping.get(key), dict): assets.update(normalize_assets_map(mapping[key])); break
    if amap: assets.update(normalize_assets_map(load_json(amap)))
    for src in (case, spec):
        if isinstance(src, dict):
            for key in ("assets", "assets_map"):
                if isinstance(src.get(key), dict): assets.update(normalize_assets_map(src[key]))
    spec_figs = spec.get("figures")
    use_spec_figs = isinstance(spec_figs, dict) and bool(spec_figs)
    declared = [] if use_spec_figs else ([v for v in spec_figs if isinstance(v, str)] if isinstance(spec_figs, list) else declared_figure_paths(case, spec))
    declared_files = []
    for rel in declared:
        full = rel if os.path.isabs(rel) else os.path.join(in_dir, rel)
        if not _figure_like(full): continue
        if os.path.isfile(full): declared_files.append(full)
        else: warnings.append("declared figure path not found: %s" % rel)
    pre_dirs = [] if declared_files else sorted(set(os.path.dirname(p) for p in scan_figure_files(in_dir, out_dir, set())))
    bases = [in_dir, sdir] + sorted(set(os.path.dirname(p) for p in declared_files)) + pre_dirs + ([reuse_base] if reuse_base else []) + ([os.path.dirname(amap)] if amap else []); resolved = {}
    for role, rel in sorted(assets.items()):
        found = rel if os.path.isabs(rel) and os.path.isfile(rel) else next((os.path.join(b, rel) for b in bases if os.path.isfile(os.path.join(b, rel))), None)
        if found is None: raise InputError("asset file for role %r not found: %s" % (role, rel))
        resolved[role] = found
    alias = {}
    for src in (mapping, case, spec):
        if isinstance(src, dict) and isinstance(src.get("alias"), dict): alias.update(src["alias"])
    for raw_label, raw_role in sorted(alias.items(), key=lambda kv: str(kv[0])):
        if not isinstance(raw_label, str) or not raw_label.strip() or not isinstance(raw_role, str) or not raw_role.strip():
            raise InputError("alias entry %r -> %r must map a non-empty label to an asset role name" % (raw_label, raw_role))
        alias[raw_label] = raw_role.strip()
        if resolved and alias[raw_label] not in resolved:
            raise InputError("alias %r points to %r which is not an asset role (known roles: %s)" % (raw_label, alias[raw_label], ", ".join(sorted(resolved))))
    terms = {}; terms_src = spec.get("terms")
    if isinstance(mapping, dict) and isinstance(mapping.get("terms"), dict):
        terms.update({k: v for k, v in mapping["terms"].items() if isinstance(k, str) and isinstance(v, str)})
    if isinstance(terms_src, dict): terms.update({k: v for k, v in terms_src.items() if isinstance(k, str) and isinstance(v, str)})
    elif isinstance(terms_src, str): terms.update(load_terms_csv(os.path.join(in_dir, terms_src)))
    else:
        found = locate(in_dir, "terms.csv", skip=out_dir)
        if found: terms.update(load_terms_csv(found))
    figures = []
    top_layout = {k: spec[k] for k in ("slots", "stages") if isinstance(spec.get(k), dict)}
    if use_spec_figs:
        for key in sorted(spec_figs):
            fs = spec_figs[key]
            if not isinstance(fs, dict) or not fs.get("input"): continue
            src = fs["input"]; src = src if os.path.isabs(src) else os.path.join(in_dir, src)
            fspec = dict(fs)
            for k, v in top_layout.items(): fspec.setdefault(k, v)
            figures.append({"key": key, "input": src, "output": fs.get("output"), "png": fs.get("png"), "spec": fspec, "raster": src.lower().endswith(RASTER_EXT)})
    else:
        asset_real = set(os.path.realpath(p) for p in resolved.values())
        candidates = declared_files or scan_figure_files(in_dir, out_dir, asset_real)
        seen, stems = set(), {}
        for full in candidates:
            real = os.path.realpath(full)
            if real in seen or real in asset_real: continue
            seen.add(real)
            stem = os.path.splitext(os.path.basename(full))[0]; n = stems.get(stem, 0) + 1; stems[stem] = n
            figures.append({"key": stem if n == 1 else "%s-%d" % (stem, n), "input": full, "output": None, "png": None, "spec": dict(top_layout), "raster": full.lower().endswith(RASTER_EXT)})
    if not figures: raise InputError("no input figures found under the input tree")
    if reuse_check is not None:
        recorded_figs = mapping.get("figures") if isinstance(mapping.get("figures"), dict) else {}
        for fig in figures:
            if fig["raster"]: continue
            cur = file_sha256(fig["input"]); rec = recorded_figs.get(fig["key"])
            if not isinstance(rec, dict):
                rec = next((r for r in recorded_figs.values() if isinstance(r, dict) and r.get("input") == os.path.basename(fig["input"])), None)
            if rec is None:
                reuse_check["figures_checked"].append({"key": fig["key"], "input": os.path.basename(fig["input"]), "recorded_sha256": None, "current_sha256": cur, "match": None})
                continue
            old = rec.get("sha256") or rec.get("input_sha256")
            match = bool(old) and old == cur
            reuse_check["figures_checked"].append({"key": fig["key"], "input": os.path.basename(fig["input"]), "recorded_sha256": old, "current_sha256": cur, "match": match})
            if not match:
                reuse_check["mismatched"].append({"key": fig["key"], "input": os.path.basename(fig["input"]), "recorded_sha256": old, "current_sha256": cur,
                                                  "reason": "figure changed after the style mapping was confirmed" if old else "confirmed figure record has no input sha256"})
        reasons = []
        if reuse_check["missing_keys"]:
            reasons.append("style_mapping is missing required key(s): %s" % ", ".join(reuse_check["missing_keys"]))
        if reuse_check["mismatched"]:
            reasons.append("confirmed figure input hash mismatch: %s" % ", ".join(
                "%s (recorded %s, current %s)" % (m["key"], (m["recorded_sha256"] or "none")[:12], m["current_sha256"][:12]) for m in reuse_check["mismatched"]))
        if reasons:
            reuse_check["reasons"].extend(reasons)
            if getattr(args, "repair_reuse", False):
                reuse_check["action"] = "repair"; reuse_check["repaired"] = True
                warnings.append("reuse mapping repaired: " + "; ".join(reasons))
            else:
                reuse_check["action"] = "redo" if reuse_check["mismatched"] else "repair"
                exc = InputError("reuse mapping needs repair-or-redo: %s. Re-run with --repair-reuse to repair the confirmed rules and re-record the current input hashes, or re-run without --reuse (redo)" % "; ".join(reasons))
                exc.reuse_check = reuse_check; raise exc
    sections = _panel_visible_stroke(_font_fallback_stacks(sections, figures), warnings)
    items = contract_items(case, spec); svg_contract = [p for _k, p, _l in items if p.lower().endswith(".svg")]
    raster_contract = [p for _k, p, _l in items if p.lower().endswith(RASTER_EXT)]; vector_figs = [f for f in figures if not f["raster"]]; raster_figs = [f for f in figures if f["raster"]]
    mapping_targets = [MAPPING_NAME]; style_check_targets = []
    for key, path, _lst in items:
        if os.path.basename(path) == RESULT_NAME or not path.lower().endswith(".json"): continue
        kfold = (key or "").strip().casefold()
        if kfold in STYLE_CHECK_KEY_ALIASES:
            if os.path.normpath(path) not in [os.path.normpath(t) for t in style_check_targets]: style_check_targets.append(path)
            continue
        if os.path.normpath(path) not in [os.path.normpath(t) for t in mapping_targets]: mapping_targets.append(path)
    if svg_contract and len(svg_contract) != len(vector_figs):
        warnings.append("contract lists %d svg files but %d vector figures found; " "extra figures keep their input names" % (len(svg_contract), len(vector_figs)))
    matched = set()
    for fig in figures:
        if fig["output"] is None:
            for key, path, _lst in items:
                ext_ok = path.lower().endswith(RASTER_EXT) if fig["raster"] else path.lower().endswith(".svg")
                if ext_ok and key and (key == fig["key"] or os.path.splitext(os.path.basename(path))[0] == fig["key"]):
                    fig["output"] = path; matched.add(path); break
    taken_out = set(_out_key(f["output"]) for f in figures if f["output"])
    leftover = [p for p in svg_contract if p not in matched]
    for i, fig in enumerate(f for f in vector_figs if f["output"] is None):
        name = leftover[i] if i < len(leftover) else os.path.basename(fig["input"])
        fig["output"] = _claim_output(fig, name, taken_out)
    leftover_r = [p for p in raster_contract if p not in matched]
    for i, fig in enumerate(f for f in raster_figs if f["output"] is None):
        name = leftover_r[i] if i < len(leftover_r) else os.path.basename(fig["input"])
        fig["output"] = _claim_output(fig, name, taken_out)
    png_contract = [p for _k, p, _l in items if p.lower().endswith(".png") and p not in matched]
    for i, fig in enumerate(vector_figs):
        if fig["png"] is None and i < len(png_contract): fig["png"] = png_contract[i]
    png_auto = bool(png_contract) and not args.png
    if png_auto: warnings.append("contract requires PNG outputs while --png was not passed; auto-attempting PNG rendering")
    calls = []
    if args.model_log:
        raw = load_json(os.path.abspath(args.model_log))
        if isinstance(raw, list): calls = [c for c in raw if isinstance(c, dict)]
        elif isinstance(raw, dict) and isinstance(raw.get("calls"), list): calls = [c for c in raw["calls"] if isinstance(c, dict)]
    ok_status = "success"
    if isinstance(case, dict):
        for key in ("success_status", "result_status"):
            if isinstance(case.get(key), str) and case[key].strip(): ok_status = case[key].strip()
    return {"in_dir": in_dir, "out_dir": out_dir, "sdir": sdir, "case": case, "spec": spec, "style_raw": style_raw, "sections": sections, "assets": resolved, "alias": alias,
            "terms": terms, "figures": figures, "contract": items, "calls": calls, "png_auto": png_auto,
            "success_value": ok_status, "warnings": warnings, "reuse": mapping, "reuse_check": reuse_check,
            "mapping_targets": mapping_targets, "style_check_targets": style_check_targets}
def process(ctx, args):
    resolver = Resolver(ctx["assets"], ctx["alias"], ctx["terms"], strict=bool(getattr(args, "strict_labels", False)))
    taken, symbols = {}, {}
    trees, metas = [], []
    icons_total = labels_resolved = 0; unresolved_all = []
    def semantic(message):
        exc = SemanticError(message); exc.metas = list(metas); return exc
    for fig in ctx["figures"]:
        if fig["raster"]:
            metas.append({"key": fig["key"], "input": os.path.basename(fig["input"]), "output": fig["output"] or os.path.basename(fig["input"]), "raster": True, "icons": 0,
                          "reason": "raster source figure is not vector-editable; the original file is copied to the output path as-is (no automatic vector tracing); convert it to SVG and re-run"})
            trees.append(None); continue
        root = parse_svg(fig["input"])
        meta = {"key": fig["key"], "input": os.path.basename(fig["input"]), "output": fig["output"] or os.path.basename(fig["input"]), "png": fig.get("png"), "icons": 0, "labels": {}, "unresolved": [], "roles": [], "icon_roles": []}
        if ctx["assets"]:
            groups, method = detect_stages(root, ctx["spec"])
            meta["stage_detection"] = method
            if not groups:
                raise semantic("%s: no object groups detected (class=stage, " "stage_selector and auto-detection all failed) while " "external assets are provided" % fig["input"])
            pm = parent_map(root)
            for pos, group in enumerate(groups):
                gid = group.get("id") or "g%d" % (pos + 1)
                label, role, match, conf, conflict = group_label(group, resolver)
                if role is None:
                    entry = {"figure": fig["key"], "group": gid, "label": next((text_content(e).strip() for e in group.iter(q("text")) if is_str_el(e) and text_content(e).strip()), "")}; sugg = resolver.suggest(entry["label"])
                    if conflict:
                        entry["label"] = "; ".join(c["label"] for c in conflict)
                        entry["reason"] = "labels in one group resolve to different roles; refusing to silently apply the first role's asset"
                        entry["conflicting_labels"] = conflict
                        sugg = []
                    if sugg: entry["suggestions"] = sugg
                    meta["unresolved"].append(entry)
                    unresolved_all.append(entry); continue
                labels_resolved += 1
                info = {"label": label, "role": role, "match": match}
                if conf is not None: info["confidence"] = conf
                meta["labels"][gid] = info; asset_path = ctx["assets"][role]; raster_rel = sym_id = vb = None
                if asset_path.lower().endswith(RASTER_EXT):
                    raster_rel = raster_href(ctx["out_dir"], fig["output"] or os.path.basename(fig["input"]), os.path.basename(asset_path))
                else:
                    if role not in symbols: symbols[role] = build_symbol(role, asset_path, taken)
                    sym, vb = symbols[role]
                    sym_id = sym.get("id")
                for idx, shape in enumerate(placeholder_shapes(group, ctx["spec"])):
                    slot = figure_slot(fig["spec"], group, shape); icon = make_icon(fig["key"], gid, idx, slot, sym_id, vb, raster_rel); parent = pm.get(shape)
                    if parent is None: continue
                    replace_element(parent, shape, icon)
                    meta["icons"] += 1
                    icons_total += 1
                    meta["icon_roles"].append({"group": gid, "role": role, "icon": icon.get("id")})
                if role not in meta["roles"]: meta["roles"].append(role)
        meta["term_replacements"] = apply_terms(root, ctx["terms"]); meta["style_stats"] = apply_style(root, ctx["sections"], {}); trees.append(root); metas.append(meta)
    if ctx["assets"] and labels_resolved > 0 and icons_total == 0:
        raise semantic("external assets provided and labels resolved, but 0 icons " "were replaced (no placeholder shapes found); refusing vacuous success")
    return trees, metas, {"icons_total": icons_total, "symbols": symbols, "taken": taken, "unresolved": unresolved_all}
def attach_symbols(root, roles, symbols):
    if not roles: return
    defs = next(iter(root.iter(q("defs"))), None)
    if defs is None: defs = ET.Element(q("defs")); root.append(defs)
    existing = set(el.get("id") for el in defs if is_str_el(el))
    for role in roles:
        sym = symbols.get(role)
        if sym and sym[0].get("id") not in existing:
            defs.append(copy.deepcopy(sym[0])); existing.add(sym[0].get("id"))
def write_json(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)); fh.write("\n")
def write_tree(root, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write('<?xml version="1.0" encoding="UTF-8"?>\n'); fh.write(ET.tostring(root, encoding="unicode")); fh.write("\n")
def write_outputs(ctx, trees, metas, extras):
    out_dir = ctx["out_dir"]; used = sorted(set(r for meta in metas for r in meta.get("roles", [])))
    for role in used:
        dst = os.path.join(out_dir, "assets", os.path.basename(ctx["assets"][role])); os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.copyfile(ctx["assets"][role], dst)
    for tree, meta in zip(trees, metas):
        if tree is not None:
            attach_symbols(tree, meta.get("roles", []), extras["symbols"]); path = os.path.join(out_dir, meta["output"]); write_tree(tree, path)
            meta["master_sha256"] = file_sha256(path); meta["master_bytes"] = os.path.getsize(path)
    for fig, meta in zip(ctx["figures"], metas):
        if meta.get("raster"):
            dst = os.path.join(out_dir, meta["output"]); os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True); shutil.copyfile(fig["input"], dst)
            meta["copy_sha256"] = file_sha256(dst)
def write_mapping(ctx, metas):
    out_dir = ctx["out_dir"]; used = sorted(set(r for meta in metas for r in meta.get("roles", [])))
    figures_rec = {}
    for fig, meta in zip(ctx["figures"], metas):
        rec = {"input": meta["input"], "output": meta.get("output"), "icons": meta.get("icons", 0), "raster": bool(meta.get("raster"))}
        rec["sha256"] = file_sha256(fig["input"])
        if meta.get("master_sha256"): rec["output_sha256"] = meta["master_sha256"]
        if meta.get("copy_sha256"): rec["copy_sha256"] = meta["copy_sha256"]
        if meta.get("png_sha256"):
            rec["derived"] = [{"kind": "png_preview", "path": meta.get("png"), "sha256": meta["png_sha256"],
                               "derived_from": meta.get("output"), "source_sha256": meta.get("master_sha256")}]
        figures_rec[meta["key"]] = rec
    style_sections = {sec["name"]: {"selectors": sec["selectors"], "props": sec["props"]} for sec in ctx["sections"]}
    font_stacks = [([p.strip() for p in sec["props"]["font-family"].split(",")] if "," in sec["props"]["font-family"] else sec["props"]["font-family"])
                   for sec in ctx["sections"] if sec["name"] == "text" and isinstance(sec["props"].get("font-family"), str)]
    copies = {role: "assets/" + os.path.basename(ctx["assets"][role]) for role in used}
    payload = {"style": ctx["style_raw"] if ctx["style_raw"] is not None else {}, "style_sections": style_sections, "assets": copies, "asset_copies": copies,
               "alias": ctx["alias"], "terms": ctx["terms"], "font_stacks": font_stacks,
               "figures": figures_rec}
    for rel in ctx.get("mapping_targets") or [MAPPING_NAME]:
        write_json(os.path.join(out_dir, rel), payload)
def _parse_preview_payload(stdout):
    """preview.py prints one JSON object line; native render libraries may also
    print their own warning lines to stdout, so scan lines for the JSON object."""
    for line in reversed((stdout or "").splitlines()):
        line = line.strip()
        if not line.startswith("{"): continue
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if isinstance(data, dict) and "ok" in data: return data
    return None
def render_pngs(ctx, metas):
    preview_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "preview.py")
    previews, failed = [], []
    for meta in metas:
        if meta.get("raster"): continue
        meta["png"] = meta.get("png") or os.path.splitext(meta["output"])[0] + ".png"; png_abs = os.path.join(ctx["out_dir"], meta["png"]); svg_abs = os.path.join(ctx["out_dir"], meta["output"])
        try:
            proc = subprocess.run([sys.executable, "-B", preview_script, svg_abs, png_abs], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
            payload = _parse_preview_payload(proc.stdout)
            if payload is None: payload = {"ok": False, "error": "preview.py produced no JSON result (exit code %s)" % proc.returncode}
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            payload = {"ok": False, "error": str(exc)}
        entry = {"figure": meta["key"], "png": meta["png"]}
        if payload.get("ok") and payload.get("svg") and os.path.realpath(payload.get("svg")) != os.path.realpath(svg_abs):
            payload = {"ok": False, "error": "preview rendered from a different source than the SVG master %s" % meta["output"]}
        if payload.get("ok") and os.path.isfile(png_abs) and os.path.getsize(png_abs) > 0:
            entry["backend"] = payload.get("backend"); entry["source"] = meta["output"]
            entry["derived_from"] = meta["output"]; entry["source_sha256"] = meta.get("master_sha256")
            entry["sha256"] = file_sha256(png_abs)
            meta["png_sha256"] = entry["sha256"]; meta["png_source_sha256"] = meta.get("master_sha256")
            previews.append(entry)
        else:
            entry["reason"] = payload.get("error") or "render failed without detail"; failed.append(entry)
    return previews, failed
def _outside(root, tag):
    pm = parent_map(root); return [el for el in root.iter(q(tag)) if is_str_el(el) and not inside_defs(el, pm)]
def collect_groups(root):
    return [(g.get("id") or "", g.get("class") or "", g.get("transform") or "") for g in _outside(root, "g")]
def collect_texts(root):
    keys = ("x", "y", "dx", "dy", "text-anchor", "transform", "dominant-baseline", "rotate"); return [(text_content(t), {k: t.get(k) for k in keys if k in t.attrib}) for t in _outside(root, "text")]
def expected_texts(root, terms):
    """Gold standard: the input tree with terms.csv applied (tspan structure kept)."""
    mirror = copy.deepcopy(root); apply_terms(mirror, terms)
    return [c for c, _a in collect_texts(mirror)]
def collect_paths(root):
    return [sorted(el.attrib.items()) for el in _outside(root, "path") if _is_edge_path(el)]
def collect_icons(root):
    icons = []
    for el in root.iter(q("svg")):
        if el.get("class") != "asset-icon": continue
        child = el[0] if len(el) else None; icons.append({"tag": local(child.tag) if child is not None else "", "href": (child.get(XHREF) or child.get("href") or "") if child is not None else ""})
    return icons
def verify_figure(ctx, fig, meta, sym_roles, raster_roles):
    in_root = parse_svg(fig["input"]); out_root = parse_svg(os.path.join(ctx["out_dir"], meta["output"]))
    svg_dir = os.path.dirname(os.path.abspath(os.path.join(ctx["out_dir"], meta["output"])))
    def href_full(href):
        if not href or href.startswith("#") or os.path.isabs(href): return href
        return os.path.normpath(os.path.join(svg_dir, href))
    res = {"size_and_viewBox": all(in_root.get(k) == out_root.get(k) for k in ("width", "height", "viewBox")), "groups_preserved": collect_groups(in_root) == collect_groups(out_root),
           "edges": collect_paths(in_root) == collect_paths(out_root)}
    tin, tout = collect_texts(in_root), collect_texts(out_root)
    res["texts_content"] = expected_texts(in_root, ctx["terms"]) == [c for c, _a in tout] and len(tin) == len(tout)
    res["texts_placement"] = [a for _, a in tin] == [a for _, a in tout]
    res["tspan_structure"] = len(_outside(in_root, "tspan")) == len(_outside(out_root, "tspan")); icons = collect_icons(out_root)
    res["icon_count"] = len(icons) == meta.get("icons", 0)
    def shape_count(root):
        pmx = parent_map(root); return sum(1 for el in root.iter() if is_str_el(el) and local(el.tag) in SHAPE_TAGS and not inside_defs(el, pmx))
    res["no_placeholder_left"] = (shape_count(out_root) == shape_count(in_root) - meta.get("icons", 0)) if (ctx["assets"] and meta.get("icon_roles")) else True
    sids = set(el.get("id") for el in out_root.iter(q("symbol")) if is_str_el(el))
    res["icons_resolved"] = all((icon["tag"] == "image" and icon["href"] and not icon["href"].startswith("#") and os.path.isfile(href_full(icon["href"]))) or (icon["tag"] != "image" and icon["href"].startswith("#") and icon["href"][1:] in sids) for icon in icons)
    want = [r["role"] for r in meta.get("icon_roles", [])]
    got = [sym_roles.get(icon["href"][1:]) if icon["href"].startswith("#") else raster_roles.get(os.path.relpath(href_full(icon["href"]), ctx["out_dir"]).replace(os.sep, "/")) for icon in icons]
    res["assets_match_label"] = want == got
    pm = parent_map(out_root); style_ok = True
    for sec in ctx["sections"]:
        hits = sum(1 for el in style_candidates(out_root, sec, pm) if all(el.get(k) == str(v) for k, v in sec["props"].items()))
        if hits != meta.get("style_stats", {}).get(sec["name"], 0): style_ok = False
    res["style_applied"] = style_ok; res["svg_editable"] = local(out_root.tag) == "svg" and out_root.get("viewBox") is not None
    out_path = os.path.join(ctx["out_dir"], meta["output"])
    res["master_hash_matches"] = (file_sha256(out_path) == meta.get("master_sha256")) if meta.get("master_sha256") else True
    if meta.get("png_sha256"):
        png_abs = os.path.join(ctx["out_dir"], meta.get("png"))
        res["derived_png_matches_master"] = bool(os.path.isfile(png_abs) and file_sha256(png_abs) == meta["png_sha256"]
                                                 and meta.get("png_source_sha256") == meta.get("master_sha256"))
    return res
def _norm_color_vals(text):
    return [c.lower() for c in COLOR_VALUE_RE.findall(text)] if isinstance(text, str) else []
def _declared_palette(sections):
    colors = set()
    for sec in sections or []:
        for key, val in (sec.get("props") or {}).items():
            if key == "font-family": continue
            colors.update(_norm_color_vals(val))
    return sorted(colors)
def _font_whitelist(sections):
    fulls = set()
    for sec in sections or []:
        ff = (sec.get("props") or {}).get("font-family")
        if isinstance(ff, str) and ff.strip(): fulls.add(ff.strip())
    return sorted(fulls)
def _font_size_whitelist(sections):
    sizes = set()
    for sec in sections or []:
        props = sec.get("props") or {}
        if "font-size" in props:
            v = props["font-size"]; sizes.add(str(v)); sizes.add(fmt(v) if isinstance(v, (int, float)) else str(v))
    return sorted(sizes)
def _inline_prop(el, key):
    for decl in (el.get("style") or "").split(";"):
        if ":" in decl:
            k, v = decl.split(":", 1)
            if k.strip().lower() == key: return v.strip()
    return None
def _float_attr(el, name, default=0.0):
    raw = el.get(name)
    if raw is None: return default
    m = re.match(r"\s*([-+]?[0-9.]+(?:[eE][-+]?\d+)?)", str(raw))
    return float(m.group(1)) if m else default
def _font_size_of(el):
    raw = el.get("font-size") or _inline_prop(el, "font-size")
    if raw is None: return 13.0
    try: return float(re.sub(r"[a-z%]+$", "", str(raw).strip(), flags=re.I))
    except ValueError: return 13.0
def _translate_sum(el, pm):
    tx = ty = 0.0; node = el
    while node is not None:
        tr = node.get("transform") or ""
        for m in re.finditer(r"translate\(\s*([-+]?[0-9.]+(?:[eE][-+]?\d+)?)(?:[\s,]+([-+]?[0-9.]+(?:[eE][-+]?\d+)?))?\s*\)", tr):
            tx += float(m.group(1)); ty += float(m.group(2) or 0)
        node = pm.get(node)
    return tx, ty
def _text_width(txt, size):
    w = 0.0
    for ch in txt:
        if ord(ch) >= 0x2e80: w += size
        elif ch == " ": w += size * 0.33
        else: w += size * 0.55
    return w
def _text_bbox(el, pm):
    size = _font_size_of(el); dx, dy = _translate_sum(el, pm)
    x = _float_attr(el, "x") + dx; y = _float_attr(el, "y") + dy
    w = _text_width(text_content(el), size); anchor = (el.get("text-anchor") or _inline_prop(el, "text-anchor") or "start").strip().lower()
    if anchor == "middle": x -= w / 2.0
    elif anchor == "end": x -= w
    top = y - size * 0.8
    return {"x": round(x, 2), "y": round(top, 2), "w": round(w, 2), "h": round(size * 1.05, 2)}
def _label_name(el):
    return el.get("id") or (text_content(el).strip()[:40] or local(el.tag))
def run_style_check(ctx, metas):
    """Write style_check.json: palette / font family / font size whitelists, label
    collisions & overflow, and provenance of every icon + asset copy. Lint only:
    findings are warnings and never flip status to partial."""
    out_dir = ctx["out_dir"]
    palette = _declared_palette(ctx["sections"]); fonts = _font_whitelist(ctx["sections"]); sizes = _font_size_whitelist(ctx["sections"])
    out_of_palette, font_viol, size_viol, collisions, overflows, icons, icon_viol = [], [], [], [], [], [], []
    checked = []
    for meta in metas:
        if meta.get("raster"): continue
        checked.append(meta["key"]); root = parse_svg(os.path.join(out_dir, meta["output"])); pm = parent_map(root)
        seen = set()
        for sec in ctx["sections"]:
            for el in style_candidates(root, sec, pm):
                if id(el) in seen: continue
                seen.add(id(el))
                for attr in ("fill", "stroke", "color", "stop-color"):
                    for col in _norm_color_vals(el.get(attr)):
                        if palette and col not in palette:
                            out_of_palette.append({"figure": meta["key"], "element": local(el.tag), "id": el.get("id") or "", "attribute": attr, "value": col})
        for el in _outside(root, "text"):
            ff = el.get("font-family")
            if fonts and (not ff or ff.strip() not in fonts):
                font_viol.append({"figure": meta["key"], "text": _label_name(el), "value": ff})
            fs = el.get("font-size")
            if sizes and (fs is None or str(fs).strip() not in sizes):
                size_viol.append({"figure": meta["key"], "text": _label_name(el), "value": fs})
        vb = parse_viewbox(root)
        texts = [(el, _text_bbox(el, pm)) for el in _outside(root, "text") if text_content(el).strip()]
        if vb:
            for el, b in texts:
                if b["x"] < vb[0] - 0.5 or b["y"] < vb[1] - 0.5 or b["x"] + b["w"] > vb[0] + vb[2] + 0.5 or b["y"] + b["h"] > vb[1] + vb[3] + 0.5:
                    overflows.append({"figure": meta["key"], "text": _label_name(el), "bbox": b})
        for i in range(len(texts)):
            for j in range(i + 1, len(texts)):
                a, b = texts[i][1], texts[j][1]
                ox = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
                oy = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
                if ox > 1 and oy > 1:
                    collisions.append({"figure": meta["key"], "a": _label_name(texts[i][0]), "b": _label_name(texts[j][0]), "overlap": [round(ox, 1), round(oy, 1)]})
        roles_by_icon = {r.get("icon"): r.get("role") for r in meta.get("icon_roles", [])}
        sids = set(el.get("id") for el in root.iter(q("symbol")) if is_str_el(el))
        svg_dir = os.path.dirname(os.path.abspath(os.path.join(out_dir, meta["output"])))
        for el in root.iter(q("svg")):
            if el.get("class") != "asset-icon": continue
            child = el[0] if len(el) else None
            href = (child.get(XHREF) or child.get("href") or "") if child is not None else ""
            tag = local(child.tag) if child is not None else ""
            role = roles_by_icon.get(el.get("id")); ok = False
            if role in ctx["assets"]:
                if tag == "image":
                    full = href if os.path.isabs(href) else os.path.normpath(os.path.join(svg_dir, href))
                    ok = bool(href) and os.path.isfile(full)
                else:
                    ok = href.startswith("#") and href[1:] in sids
            rec = {"figure": meta["key"], "icon": el.get("id"), "role": role, "tag": tag, "href": href}
            icons.append(rec)
            if not ok: icon_viol.append(dict(rec, reason="icon href is not resolved from an assets_map role (missing symbol or image file)"))
    asset_copies = []
    for role in sorted(set(r for meta in metas for r in meta.get("roles", []))):
        src = ctx["assets"][role]; copy_rel = "assets/" + os.path.basename(src); copy_abs = os.path.join(out_dir, copy_rel)
        entry = {"role": role, "copy": copy_rel, "source_sha256": file_sha256(src), "copy_sha256": file_sha256(copy_abs) if os.path.isfile(copy_abs) else None}
        entry["match"] = entry["copy_sha256"] == entry["source_sha256"]; asset_copies.append(entry)
    out_of_palette.sort(key=lambda d: (d["figure"], d["element"], d["id"], d["attribute"], d["value"]))
    font_viol.sort(key=lambda d: (d["figure"], d["text"])); size_viol.sort(key=lambda d: (d["figure"], d["text"]))
    collisions.sort(key=lambda d: (d["figure"], d["a"], d["b"])); overflows.sort(key=lambda d: (d["figure"], d["text"]))
    icons.sort(key=lambda d: (d["figure"], d["icon"] or "")); icon_viol.sort(key=lambda d: (d["figure"], d["icon"] or ""))
    checks = {"palette": not out_of_palette, "font_family": not font_viol, "font_size": not size_viol,
              "icon_sources": not icon_viol and all(c["match"] for c in asset_copies),
              "label_collisions": not collisions, "label_overflow": not overflows}
    issues = {"palette": len(out_of_palette), "font_family": len(font_viol), "font_size": len(size_viol),
              "icon_sources": len(icon_viol) + sum(0 if c["match"] else 1 for c in asset_copies),
              "label_collisions": len(collisions), "label_overflow": len(overflows)}
    payload = {"schema": "series-style-check/1", "case_id": _case_id(ctx["case"], ctx["spec"]), "figures_checked": sorted(checked),
               "palette": {"declared": palette, "out_of_palette": out_of_palette},
               "font_family": {"whitelist": fonts, "violations": font_viol},
               "font_size": {"whitelist": sizes, "violations": size_viol},
               "label_collisions": collisions, "label_overflow": overflows,
               "icon_sources": {"declared_roles": sorted(ctx["assets"]), "icons": icons, "violations": icon_viol, "asset_copies": asset_copies},
               "summary": {"ok": all(checks.values()), "checks": checks, "issues": issues}}
    targets = [STYLE_CHECK_NAME]
    for rel in ctx.get("style_check_targets") or []:
        if os.path.normpath(rel) not in [os.path.normpath(t) for t in targets]: targets.append(rel)
    for rel in targets: write_json(os.path.join(out_dir, rel), payload)
    summary = {"path": STYLE_CHECK_NAME, "outputs": targets, "ok": all(checks.values()), "checks": checks, "issues": issues}
    warnings = []
    if not summary["ok"]:
        bad = ", ".join("%s=%d" % (k, v) for k, v in sorted(issues.items()) if v)
        warnings.append("style_check reported issue(s): %s; see %s" % (bad, STYLE_CHECK_NAME))
    return summary, warnings
def build_artifacts(ctx, metas, previews, style_summary, mapping_outputs):
    out_dir = ctx["out_dir"]; items = {}
    def add(rel, kind, **extra):
        if not isinstance(rel, str) or os.path.isabs(rel): return
        full = os.path.join(out_dir, rel)
        if not os.path.isfile(full): return
        rec = {"path": rel.replace("\\", "/"), "kind": kind, "sha256": file_sha256(full)}; rec.update(extra); items[rec["path"]] = rec
    for fig, meta in zip(ctx["figures"], metas):
        if meta.get("raster"):
            add(meta.get("output"), "raster_copy", figure=meta["key"], source_sha256=file_sha256(fig["input"]))
        else:
            add(meta.get("output"), "svg_master", figure=meta["key"])
    for role in sorted(set(r for meta in metas for r in meta.get("roles", []))):
        add("assets/" + os.path.basename(ctx["assets"][role]), "asset_copy", role=role)
    for p in previews:
        add(p.get("png"), "png_preview", figure=p.get("figure"), derived_from=p.get("derived_from"), source_sha256=p.get("source_sha256"))
    for rel in mapping_outputs: add(rel, "style_mapping")
    if style_summary:
        for rel in style_summary.get("outputs") or []: add(rel, "style_check")
    return [items[k] for k in sorted(items)]
def compute_missing(items, out_dir):
    missing = []
    for key, path, _lst in items:
        if os.path.basename(path) == RESULT_NAME: continue
        full = path if os.path.isabs(path) else os.path.join(out_dir, path)
        if not os.path.isfile(full):
            name = key or path
            if name not in missing: missing.append(name)
    return missing
def _case_id(case, spec):
    for src in (case, spec):
        if isinstance(src, dict) and isinstance(src.get("case_id"), str) and src["case_id"].strip():
            return src["case_id"].strip()
    return "unknown"
def fill_contract(result, items, out_dir=None):
    """Backfill contract keys in result.json: scalar keys get the path, list keys the
    real list of output paths (existing files only when out_dir is given)."""
    lists, scalars = {}, []
    for key, path, is_list in items:
        if not key: continue
        if not is_list: scalars.append((key, path)); continue
        full = path if os.path.isabs(path) else os.path.join(out_dir, path) if out_dir else None
        if full is None or os.path.isfile(full): lists.setdefault(key, []).append(path)
    for key, path in scalars: result[key] = path
    for key, vals in lists.items(): result[key] = vals
    return result
def write_failed_result(out_dir, case, message, items, spec=None, in_dir=None, reuse_check=None):
    result = {"case_id": _case_id(case, spec), "status": "failed", "error": _scrub_local_paths(message, in_dir), "problems": ["failed"], "figures": [], "model_calls": [], "failed_model_calls": [], "missing_required_outputs": [], "verify": {}}
    if reuse_check is not None: result["reuse_check"] = reuse_check
    fill_contract(result, items)
    write_json(os.path.join(out_dir, result_rel_path(items)), result)
_MACHINE_ABS_RE = re.compile(r"(?:[A-Za-z]:[\\/]|/)(?:[^\s:'\"<>|]+[\\/])+([^\s:'\"<>|,;)]+)")
def write_skeleton(ctx):
    """Early partial result.json: if the run dies unexpectedly after the input
    is validated, a partial skeleton is on disk instead of nothing. It is
    overwritten by the real result at the end of every normal path."""
    mode = "online_model_and_vector_reuse" if ctx["calls"] else ("offline_vector_reuse" if ctx["assets"] else "offline_style_unify")
    result = {"case_id": _case_id(ctx["case"], ctx["spec"]), "status": "partial", "stage": "processing",
              "generation_mode": mode, "model_calls": ctx["calls"], "failed_model_calls": [], "figures": [],
              "icons_replaced": 0, "verify": {}, "png_preview": [], "failed_png": [],
              "missing_required_outputs": [], "warnings": list(ctx["warnings"]), "problems": ["incomplete"],
              "limitations": ["run stopped before completion; this early skeleton is not a deliverable"]}
    if ctx.get("reuse_check") is not None: result["reuse_check"] = ctx["reuse_check"]
    fill_contract(result, ctx["contract"])
    write_json(os.path.join(ctx["out_dir"], result_rel_path(ctx["contract"])), result)
    return result
def _scrub_local_paths(text, in_dir):
    """Keep error messages informative but free of machine-specific absolute paths."""
    if not text: return text
    if in_dir: text = text.replace(in_dir + os.sep, "").replace(in_dir, "input tree")
    return _MACHINE_ABS_RE.sub(r"\1", text)
def _load_spec_or_none(args):
    if not args.spec: return {}
    try: return load_json(args.spec)
    except InputError: return {}
def partial_result(ctx, metas, previews, failed_png, verify, error, verify_run, style_info=None):
    items = ctx["contract"]; missing = compute_missing(items, ctx["out_dir"]); failed_calls = [c for c in ctx["calls"] if c.get("ok") is False]
    mapping_outputs = [rel for rel in (ctx.get("mapping_targets") or []) if os.path.isfile(os.path.join(ctx["out_dir"], rel))]
    unresolved, no_match, term_reps, limitations, figures = [], [], [], [], []
    icons_total = 0
    label_resolutions = []
    for meta in metas:
        unresolved += meta.get("unresolved", [])
        term_reps += meta.get("term_replacements", [])
        for gid, info in sorted((meta.get("labels") or {}).items()):
            entry = {"figure": meta["key"], "group": gid, "label": info.get("label"), "role": info.get("role"), "match_mode": info.get("match")}
            if info.get("confidence") is not None: entry["confidence"] = info["confidence"]
            label_resolutions.append(entry)
        no_match += [{"figure": meta["key"], "section": name} for name, hits in sorted(meta.get("style_stats", {}).items()) if hits == 0]
        if meta.get("raster"): limitations.append("%s: %s" % (meta["key"], meta.get("reason")))
        icons_total += meta.get("icons", 0)
        frec = {"key": meta["key"], "input": meta["input"], "output": meta.get("output"), "icons": meta.get("icons", 0), "labels": meta.get("labels", {}), "unresolved": meta.get("unresolved", []),
                "stage_detection": meta.get("stage_detection"),
                "raster": bool(meta.get("raster"))}
        if meta.get("master_sha256"): frec["output_sha256"] = meta["master_sha256"]
        if meta.get("png_sha256"):
            frec["derived"] = [{"kind": "png_preview", "path": meta.get("png"), "sha256": meta["png_sha256"],
                                "derived_from": meta.get("output"), "source_sha256": meta.get("master_sha256")}]
        figures.append(frec)
    warnings = list(ctx["warnings"])
    warnings += ["style section %r matched 0 elements in figure %r" % (hit["section"], hit["figure"]) for hit in no_match]
    style_summary, style_warnings = (style_info if style_info else (None, []))
    warnings += style_warnings
    raster_assets = sorted(role for role, path in ctx["assets"].items() if path.lower().endswith(RASTER_EXT))
    if raster_assets:
        limitations.append("raster assets embedded via <image> (not pure vector): %s" % ", ".join(raster_assets))
    mode = "online_model_and_vector_reuse" if ctx["calls"] else ( "offline_vector_reuse" if ctx["assets"] else "offline_style_unify")
    verify_ok = bool(verify) and all("skipped" in fig or all(bool(v) for v in fig.values()) for fig in verify.values())
    problems = [name for flag, name in ( (missing, "missing_required_outputs"), (failed_png, "failed_png"), (failed_calls, "failed_model_calls"), (unresolved, "unresolved_labels"),
        (error, "semantic_error"), (verify_run and not verify_ok, "verify"),
        (any("raster source" in text for text in limitations), "raster_source_figures"),
        (ctx["assets"] and icons_total == 0 and not error, "zero_icons_replaced")) if flag]
    result = {"case_id": _case_id(ctx["case"], ctx["spec"]), "status": ctx["success_value"] if not problems else "partial",
              "generation_mode": mode, "model_calls": ctx["calls"],
              "failed_model_calls": failed_calls, "figures": figures,
              "icons_replaced": icons_total, "verify": verify, "png_preview": previews,
              "failed_png": failed_png, "missing_required_outputs": missing, "mapping_outputs": mapping_outputs,
              "warnings": warnings, "style_sections_no_match": no_match,
              "term_replacements": term_reps, "label_resolutions": label_resolutions,
              "unresolved_labels": unresolved,
              "limitations": limitations, "problems": problems}
    if style_summary is not None:
        artifacts = build_artifacts(ctx, metas, previews, style_summary, mapping_outputs)
        result["artifacts"] = artifacts
        result["artifacts_consistent"] = all(os.path.isfile(os.path.join(ctx["out_dir"], a["path"])) and file_sha256(os.path.join(ctx["out_dir"], a["path"])) == a["sha256"] for a in artifacts)
    if ctx.get("reuse_check") is not None: result["reuse_check"] = ctx["reuse_check"]
    if error: result["error"] = _scrub_local_paths(error, ctx["in_dir"])
    fill_contract(result, items, ctx["out_dir"])
    if style_summary is not None:
        # a contract key literally named "style_check" keeps its path value;
        # the lint summary then moves to "style_check_summary" so neither is lost
        if "style_check" in result and not isinstance(result["style_check"], dict): result["style_check_summary"] = style_summary
        else: result["style_check"] = style_summary
    if result.get("figures") is not figures: result["figure_details"] = figures
    write_json(os.path.join(ctx["out_dir"], result_rel_path(items)), result); return result
def main(argv=None):
    ap = argparse.ArgumentParser(description="Unify a series of SVG figures (assets, style, terms).")
    ap.add_argument("--input", required=True, help="input directory"); ap.add_argument("--output", required=True, help="output directory")
    ap.add_argument("--spec", help="explicit spec.json (paths relative to --input)"); ap.add_argument("--reuse", help="style_mapping.json from a previous run")
    ap.add_argument("--model-log", dest="model_log", help="calls.json of real model invocations"); ap.add_argument("--png", action="store_true", help="render PNG previews for every figure")
    ap.add_argument("--verify", action="store_true", help="re-read and verify structure invariants")
    ap.add_argument("--repair-reuse", dest="repair_reuse", action="store_true", help="accept a --reuse mapping with missing keys or changed figure hashes, re-recording hashes")
    ap.add_argument("--strict-labels", action="store_true", help="disable level-4 reverse label matching and exit 2 on unresolved labels"); args = ap.parse_args(argv)
    in_dir, out_dir = os.path.abspath(args.input), os.path.abspath(args.output)
    if not os.path.isdir(in_dir): print("ERROR: --input directory not found: %s" % in_dir, file=sys.stderr); return 2
    case = None; case_path = locate(in_dir, "case.json", skip=out_dir)
    if case_path:
        try:
            case = load_json(case_path)
        except InputError as exc:
            spec = _load_spec_or_none(args)
            write_failed_result(out_dir, None, str(exc), contract_items_safe(None, spec), spec, in_dir)
            print("ERROR: %s" % _scrub_local_paths(str(exc), in_dir), file=sys.stderr); return 2
    try:
        ctx = build_context(args, in_dir, out_dir, case)
    except InputError as exc:
        spec = _load_spec_or_none(args)
        write_failed_result(out_dir, case, str(exc), contract_items_safe(case, spec), spec, in_dir, getattr(exc, "reuse_check", None))
        print("ERROR: %s" % _scrub_local_paths(str(exc), in_dir), file=sys.stderr); return 2
    write_skeleton(ctx)
    try:
        trees, metas, extras = process(ctx, args)
        if args.strict_labels and extras["unresolved"]:
            raise InputError("unresolved labels: %s" % "; ".join( u["label"] or "<empty>" for u in extras["unresolved"]))
    except InputError as exc:
        write_failed_result(out_dir, case, str(exc), ctx["contract"], ctx["spec"], in_dir, getattr(exc, "reuse_check", None) or ctx.get("reuse_check")); print("ERROR: %s" % _scrub_local_paths(str(exc), in_dir), file=sys.stderr); return 2
    except SemanticError as exc:
        partial_result(ctx, getattr(exc, "metas", []), [], [], {}, str(exc), False); print("PARTIAL: %s" % _scrub_local_paths(str(exc), in_dir), file=sys.stderr); return 3
    write_outputs(ctx, trees, metas, extras)
    previews, failed_png = [], []
    if args.png or ctx.get("png_auto"): previews, failed_png = render_pngs(ctx, metas)
    write_mapping(ctx, metas)
    verify = {}
    if args.verify:
        sym_roles = {sym[0].get("id"): role for role, sym in extras["symbols"].items()}
        raster_roles = {"assets/" + os.path.basename(p): role for role, p in ctx["assets"].items() if p.lower().endswith(RASTER_EXT)}
        for fig, meta in zip(ctx["figures"], metas):
            verify[meta["key"]] = ({"skipped": "raster source figure"} if meta.get("raster") else verify_figure(ctx, fig, meta, sym_roles, raster_roles))
    style_summary, style_warnings = run_style_check(ctx, metas)
    partial_result(ctx, metas, previews, failed_png, verify, None, args.verify, (style_summary, style_warnings))
    try:
        payload = load_json(os.path.join(out_dir, result_rel_path(ctx["contract"])))
    except InputError:
        return 3
    return 0 if payload.get("status") == ctx["success_value"] else 3
if __name__ == "__main__": sys.exit(main())
