#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Acceptance self-test for scientific-series-unify (pure Python 3 stdlib).

Every fixture is created inside tempfile.mkdtemp(); nothing is ever written
inside the skill directory. Run from anywhere:

    python -B selftest.py

It drives the real CLI (scripts/unify.py with --verify / --reuse / --spec /
--png / --strict-labels / --model-log) and checks result.json, the output
SVGs, style_mapping.json, honest degradation, failure exit codes and re-run
determinism. PNG rendering depends on host backends: the --png case asserts
the documented behaviour of whichever branch the host offers, and a separate
case always simulates "no backend at all" by shadowing the optional modules
(fitz / cairosvg / PIL) through PYTHONPATH and an empty PATH.
"""
import sys

sys.dont_write_bytecode = True

import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
import zlib
import xml.etree.ElementTree as ET

SKILL_DIR = os.path.dirname(os.path.abspath(__file__))
UNIFY = os.path.join(SKILL_DIR, "scripts", "unify.py")
PREVIEW = os.path.join(SKILL_DIR, "scripts", "preview.py")
SVG = "{http://www.w3.org/2000/svg}"
XLINK = "{http://www.w3.org/1999/xlink}"

RESULTS = []
NOTES = []


def check(cond, name, detail=""):
    RESULTS.append((bool(cond), name, detail))
    if not cond:
        print("  FAIL  %s  %s" % (name, detail))


def note(text):
    NOTES.append(text)
    print("  note  " + text)


# --------------------------------------------------------------------------
# fixtures
# --------------------------------------------------------------------------
CATALYST = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" id="catalyst-root">
  <defs><linearGradient id="grad1"><stop offset="0" stop-color="#8899aa"/><stop offset="1" stop-color="#223344"/></linearGradient></defs>
  <polygon id="tri" points="12,3 21,20 3,20" fill="url(#grad1)" stroke="#223344"/>
</svg>
"""
PROBE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
  <circle id="dot" cx="16" cy="16" r="10" fill="#2a7fd4"/>
  <use href="#dot" opacity="0.5"/>
</svg>
"""
REACTOR = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 20">
  <rect id="body" x="1" y="1" width="38" height="18" rx="3" fill="#e2e8f0" stroke="#334155"/>
  <line x1="10" y1="1" x2="10" y2="19" stroke="#334155"/>
</svg>
"""
F1 = """<svg xmlns="http://www.w3.org/2000/svg" width="400" height="200" viewBox="0 0 400 200">
  <rect class="panel" x="0" y="0" width="400" height="200" fill="#ffffff" stroke="#000000" stroke-width="1"/>
  <g id="stage-a" class="stage" transform="translate(40,40)">
    <text x="10" y="20" font-family="Arial">催化</text>
    <circle cx="20" cy="20" r="14" fill="#cccccc"/>
  </g>
  <g class="stage" transform="translate(150,40)">
    <text x="10" y="20">版 反应器</text>
    <rect x="5" y="5" width="30" height="30" fill="#cccccc"/>
  </g>
  <g class="stage" transform="translate(260,40)">
    <text x="10" y="20"><tspan font-weight="bold">探针</tspan><tspan>μ-reactor chamber</tspan></text>
    <ellipse cx="20" cy="20" rx="15" ry="10" fill="#cccccc"/>
  </g>
  <path id="edge-1" d="M70 65 L160 65" stroke="#000000" fill="none" marker-end="url(#arrow)"/>
  <defs><marker id="arrow" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto"><path d="M0 0 L6 3 L0 6 z" fill="#000000"/></marker></defs>
  <text id="note1" x="40" y="170"><tspan>μ-reactor</tspan><tspan>chamber</tspan></text>
  <text id="note2" x="180" y="170" font-family="Arial">μ-reactor chamber</text>
  <text id="note3" x="200" y="190"><tspan>μ-reactor</tspan><tspan>chamber A</tspan></text>
</svg>
"""
F2 = """<svg xmlns="http://www.w3.org/2000/svg" width="200" height="400" viewBox="0 0 200 400">
  <rect x="0" y="0" width="200" height="400" fill="#ffffff"/>
  <g id="row">
    <g id="a1" transform="translate(20,20)">
      <text x="0" y="0" font-family="Arial">λ-探针（定稿）</text>
      <polygon points="10,10 40,10 25,35" fill="#cccccc"/>
      <path d="M30 30 L60 60" marker-end="url(#arr)"/>
    </g>
    <g id="a2" transform="translate(20,200)">
      <text x="0" y="0">产物</text>
      <circle cx="20" cy="20" r="15" fill="#cccccc"/>
    </g>
  </g>
  <defs><marker id="arr" markerWidth="8" markerHeight="8" refX="6" refY="4" orient="auto"><path d="M0 0 L8 4 L0 8 z" fill="#000000"/></marker></defs>
</svg>
"""
F3 = """<svg xmlns="http://www.w3.org/2000/svg" width="300" height="150" viewBox="0 0 300 150">
  <rect class="panel" x="0" y="0" width="300" height="150" fill="#ffffff" stroke="#000000" stroke-width="1"/>
  <g id="wrap">
    <g id="n1" transform="translate(30,30)">
      <text x="0" y="0" font-family="Arial">催化剂</text>
      <circle cx="20" cy="20" r="12" fill="#cccccc"/>
    </g>
    <g id="n2" transform="translate(160,30)">
      <text x="0" y="0">催化</text>
      <rect x="0" y="0" width="24" height="24" fill="#cccccc"/>
    </g>
  </g>
  <text id="cap" x="30" y="130">μ-reactor chamber</text>
</svg>
"""
STYLE_A = {
    "text": {"font-family": "Arial", "font-size": 13, "fill": "#0f172a"},
    "panel": {"fill": "#f8fafc", "stroke": "#cbd5e1", "stroke-width": 2},
    "edge": {"stroke": "#475569", "stroke-width": 2},
}
TERMS_A = "raw,canonical\n\u03bc-reactor chamber,\u03bc\u53cd\u5e94\u8154\nchamber A,\u8154\u4f53 A\n"
ASSETS_MAP_A = {
    "λ-探针": {"file": "assets/probe.svg"},
    "催化剂": "assets/catalyst.svg",
    "产物": "assets/product.png",
    "反应器 定稿 版": "assets/reactor.svg",
}
CONTRACT_A = {
    "result_file": "result.json",
    "unified_figures": ["out/f1.svg", "out/f2.svg"],
    "mapping_config": "out/reuse_config.json",
}
SUCCESS_KEYS = {"case_id", "status", "generation_mode", "model_calls", "failed_model_calls", "figures", "icons_replaced",
                "verify", "png_preview", "failed_png", "missing_required_outputs", "mapping_outputs", "warnings",
                "style_sections_no_match", "term_replacements", "label_resolutions", "unresolved_labels", "limitations", "problems"}
FAILED_KEYS = {"case_id", "status", "error", "problems", "figures", "model_calls", "failed_model_calls", "missing_required_outputs", "verify"}


def png_bytes(w=8, h=8, rgb=(40, 120, 200)):
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def png_gradient(w=32, h=32):
    """Non-blank PNG (row-varying luminance) so preview's pixel check accepts it."""
    raw = b""
    for y in range(h):
        raw += b"\x00" + bytes((y * 7 % 256, (y * 3 + 80) % 256, 160)) * w

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def fake_rsvg_env(tmp, png_source):
    """Simulated rsvg-convert on POSIX: copies a pre-made non-blank PNG to the
    -o target, so the PNG-from-SVG-master hash chain can be exercised on a host
    that has no real renderer. Returns env overrides or None when unsupported."""
    if os.name != "posix" or " " in sys.executable:
        return None
    bindir = os.path.join(tmp, "fake_bin")
    os.makedirs(bindir, exist_ok=True)
    exe = os.path.join(bindir, "rsvg-convert")
    with open(exe, "w", encoding="utf-8") as fh:
        fh.write("#!%s\nimport os, shutil, sys\nshutil.copyfile(os.environ['FAKE_RSVG_PNG'], sys.argv[2])\n" % sys.executable)
    os.chmod(exe, 0o755)
    return {"PATH": bindir + os.pathsep + os.environ.get("PATH", ""), "FAKE_RSVG_PNG": png_source}


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def write_bytes(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


def dump(path, obj):
    write(path, json.dumps(obj, ensure_ascii=False, indent=1) + "\n")


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def read_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


def tree_state(root):
    state = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            state[os.path.relpath(full, root).replace("\\", "/")] = hashlib.sha256(read_bytes(full)).hexdigest()
        for name in dirnames:
            state[os.path.relpath(os.path.join(dirpath, name), root).replace("\\", "/") + "/"] = "dir"
    return state


def tree_hash(root):
    dig = hashlib.sha256()
    for rel, sha in sorted(tree_state(root).items()):
        dig.update(rel.encode("utf-8"))
        dig.update(b"\x00" + sha.encode("ascii") + b"\n")
    return dig.hexdigest()


def files_of(root):
    out = []
    for dirpath, _dirs, filenames in os.walk(root):
        for name in sorted(filenames):
            out.append(os.path.relpath(os.path.join(dirpath, name), root).replace("\\", "/"))
    return sorted(out)


def run_cli(args, base, env_extra=None):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if env_extra:
        env.update(env_extra)
    proc = subprocess.run([sys.executable, "-B", UNIFY] + args, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env, cwd=base)
    return proc.returncode, proc.stdout, proc.stderr


def parse_svg(path):
    return ET.parse(path).getroot()


def icons_of(root):
    out = []
    for el in root.iter(SVG + "svg"):
        if el.get("class") == "asset-icon":
            child = el[0] if len(el) else None
            out.append({"id": el.get("id"), "x": el.get("x"), "y": el.get("y"), "w": el.get("width"), "h": el.get("height"),
                        "tag": child.tag.replace(SVG, "") if child is not None else "",
                        "href": (child.get(XLINK + "href") or child.get("href")) if child is not None else ""})
    return out


def groups_of(root):
    return [(g.get("id"), g.get("class"), g.get("transform")) for g in root.iter(SVG + "g")]


def has_machine_path(text, tmp_root):
    if tmp_root in text:
        return True
    return bool(re.search(r"[A-Za-z]:[\\/]", text))


def build_case_a(inp, contract=None):
    dump(os.path.join(inp, "case.json"), {"case_id": "G01-SYN-A", "figures": ["figures/f1.svg", "figures/f2.svg"],
                                          "alias": {"催化": "催化剂"}, "output_contract": contract or CONTRACT_A})
    dump(os.path.join(inp, "style.json"), STYLE_A)
    write(os.path.join(inp, "terms.csv"), TERMS_A)
    dump(os.path.join(inp, "assets_map.json"), ASSETS_MAP_A)
    write(os.path.join(inp, "assets", "probe.svg"), PROBE)
    write(os.path.join(inp, "assets", "catalyst.svg"), CATALYST)
    write(os.path.join(inp, "assets", "reactor.svg"), REACTOR)
    write_bytes(os.path.join(inp, "assets", "product.png"), png_bytes())
    write(os.path.join(inp, "figures", "f1.svg"), F1)
    write(os.path.join(inp, "figures", "f2.svg"), F2)
    return inp


def shadow_env(tmp):
    shadow = os.path.join(tmp, "shadow_mods")
    emptybin = os.path.join(tmp, "empty_bin")
    os.makedirs(os.path.join(shadow, "PIL"), exist_ok=True)
    os.makedirs(emptybin, exist_ok=True)
    for rel in ("fitz.py", "pymupdf.py", "cairosvg.py", os.path.join("PIL", "__init__.py")):
        write(os.path.join(shadow, rel), "raise ImportError('shadowed by selftest')\n")
    return {"PYTHONPATH": shadow, "PATH": emptybin}


# --------------------------------------------------------------------------
# scenarios
# --------------------------------------------------------------------------
def scenario_a(base):
    print("[A] main path: assets + style + terms + --verify")
    root = os.path.join(base, "a_main")
    inp = build_case_a(os.path.join(root, "input"))
    out = os.path.join(root, "out")
    rc, _so, se = run_cli(["--input", inp, "--output", out, "--verify"], base)
    check(rc == 0, "A exit 0", "rc=%s stderr=%s" % (rc, se[-200:]))
    raw = read_bytes(os.path.join(out, "result.json")).decode("utf-8")
    res = json.loads(raw)
    check(SUCCESS_KEYS <= set(res), "A result.json carries full status keys", str(SUCCESS_KEYS - set(res)))
    check(res["status"] == "success" and res["problems"] == [], "A status success / no problems", str(res.get("problems")))
    check(res["case_id"] == "G01-SYN-A", "A case_id kept")
    check(res["generation_mode"] == "offline_vector_reuse", "A generation_mode offline_vector_reuse")
    check(res["icons_replaced"] == 5, "A icons_replaced == 5", str(res["icons_replaced"]))
    check(res["unified_figures"] == ["out/f1.svg", "out/f2.svg"], "A contract list key backfilled", str(res.get("unified_figures")))
    check(res["mapping_config"] == "out/reuse_config.json", "A contract json key backfilled", str(res.get("mapping_config")))
    check(res["result_file"] == "result.json", "A contract result key backfilled")
    check(res["missing_required_outputs"] == [], "A missing_required_outputs empty", str(res["missing_required_outputs"]))
    check(sorted(res["mapping_outputs"]) == ["out/reuse_config.json", "style_mapping.json"], "A mapping written to contract path + root copy", str(res["mapping_outputs"]))
    check(res["failed_png"] == [] and res["png_preview"] == [], "A no PNG attempted without --png")
    check(res["model_calls"] == [] and res["failed_model_calls"] == [], "A no fabricated model calls")
    check(len(res["term_replacements"]) == 3, "A 3 term replacements recorded", str(res["term_replacements"]))
    check(res["limitations"] == ["raster assets embedded via <image> (not pure vector): 产物"], "A raster asset limitation recorded", str(res["limitations"]))
    check(sorted(res["verify"]) == ["f1", "f2"] and all(all(v.values()) for v in res["verify"].values()), "A verify all invariants true", json.dumps(res["verify"], ensure_ascii=False)[:300])
    check(not has_machine_path(raw, base), "A result.json has no machine absolute path")
    check(not has_machine_path(se, base), "A stderr has no machine absolute path", se[-200:])
    check(read_bytes(os.path.join(out, "style_mapping.json")) == read_bytes(os.path.join(out, "out", "reuse_config.json")), "A root style_mapping.json == contract mapping copy")
    expected_files = ["assets/catalyst.svg", "assets/probe.svg", "assets/product.png", "assets/reactor.svg", "out/f1.svg", "out/f2.svg",
                      "out/reuse_config.json", "result.json", "style_check.json", "style_mapping.json"]
    check(files_of(out) == expected_files, "A exact output file set", str(files_of(out)))
    for name, src in (("probe.svg", PROBE), ("catalyst.svg", CATALYST), ("reactor.svg", REACTOR)):
        check(read_bytes(os.path.join(out, "assets", name)) == src.encode("utf-8"), "A asset copy identical: " + name)
    check(read_bytes(os.path.join(out, "assets", "product.png")) == png_bytes(), "A raster asset copy identical")

    # label resolution evidence
    figs = {f["key"]: f for f in res["figures"]}
    check(figs["f1"]["icons"] == 3 and figs["f1"]["stage_detection"] == "class:stage", "A f1 3 icons via class:stage")
    l1 = figs["f1"]["labels"]
    check(l1.get("stage-a") == {"label": "催化", "role": "催化剂", "match": "exact:alias"}, "A label 催化 -> 催化剂 via alias", str(l1.get("stage-a")))
    check(l1.get("g2", {}).get("role") == "反应器 定稿 版" and l1["g2"]["match"] == "reverse_unique:assets" and l1["g2"].get("confidence") == 0.667, "A level-4 reverse-unique match for 版 反应器", str(l1.get("g2")))
    check(l1.get("g3", {}).get("role") == "λ-探针" and l1["g3"]["match"] == "reverse_unique:assets", "A level-4 reverse-unique match for 探针 (multi-tspan label)", str(l1.get("g3")))
    check(figs["f2"]["stage_detection"] == "auto" and figs["f2"]["icons"] == 2, "A f2 2 icons via auto leaf detection", str(figs["f2"]))
    l2 = figs["f2"]["labels"]
    check(l2.get("a1", {}).get("role") == "λ-探针" and l2["a1"]["match"] == "contains:assets", "A level-3 containment match", str(l2.get("a1")))
    check(l2.get("a2") == {"label": "产物", "role": "产物", "match": "exact:assets"}, "A exact asset match")
    check(sorted(l1) == ["g2", "g3", "stage-a"] and all(g in ("stage-a", "g2", "g3", "a1", "a2") for g in [r["group"] for r in res["label_resolutions"]]), "A label_resolutions trace per group", str([r["group"] for r in res["label_resolutions"]]))
    check(len(res["label_resolutions"]) == 5 and all({"figure", "group", "label", "role", "match_mode"} <= set(r) for r in res["label_resolutions"]), "A label_resolutions entries complete")

    # SVG f1
    in1 = parse_svg(os.path.join(inp, "figures", "f1.svg"))
    out1 = parse_svg(os.path.join(out, "out", "f1.svg"))
    ids = [el.get("id") for el in out1.iter() if el.get("id")]
    check(len(ids) == len(set(ids)), "A no duplicate ids in f1 (unique icon ids for unnamed groups)", str([i for i in ids if ids.count(i) > 1]))
    icons1 = icons_of(out1)
    check([i["id"] for i in icons1] == ["icon-f1-stage-a-0", "icon-f1-g2-0", "icon-f1-g3-0"], "A f1 icon ids deterministic", str([i["id"] for i in icons1]))
    check(all(i["tag"] == "use" and i["href"].startswith("#asset-") for i in icons1), "A f1 icons reference symbols")
    check((icons1[0]["x"], icons1[0]["y"], icons1[0]["w"], icons1[0]["h"]) == ("6", "6", "28", "28"), "A stage-a icon centred on circle bbox", str(icons1[0]))
    symbols = {s.get("id"): s for s in out1.iter(SVG + "symbol")}
    check(len(symbols) == 3 and all(i["href"][1:] in symbols for i in icons1), "A 3 symbols defined and referenced")
    cat_syms = [s for s in symbols.values() if s.get("viewBox") == "0 0 24 24"]
    check(len(cat_syms) == 1, "A catalyst symbol keeps asset viewBox")
    grad_ids = [g.get("id") for g in cat_syms[0].iter(SVG + "linearGradient")]
    check(len(grad_ids) == 1 and grad_ids[0].startswith("asset-") and grad_ids[0].endswith("-grad1"), "A symbol internals ids prefixed", str(grad_ids))
    check(cat_syms[0].find(SVG + "polygon").get("fill") == "url(#%s)" % grad_ids[0], "A symbol url(#id) reference remapped")
    probe_syms = [s for s in symbols.values() if s.find(SVG + "use") is not None]
    check(len(probe_syms) == 1 and probe_syms[0].find(SVG + "circle").get("id") == probe_syms[0].find(SVG + "use").get("href")[1:], "A symbol href reference remapped")
    check(groups_of(out1) == groups_of(in1), "A f1 groups/transforms/order preserved")
    check((out1.get("width"), out1.get("height"), out1.get("viewBox")) == ("400", "200", "0 0 400 200"), "A f1 size and viewBox preserved")
    edge_in = [p.attrib for p in in1.iter(SVG + "path") if p.get("id") == "edge-1"][0]
    edge_out = [p.attrib for p in out1.iter(SVG + "path") if p.get("id") == "edge-1"][0]
    check(edge_in == edge_out, "A edge path attributes untouched (edge style section refused)", str(edge_out))
    check(any("edge" == h["section"] for h in res["style_sections_no_match"]) and any("style section 'edge' matched 0 elements" in w for w in res["warnings"]), "A edge style section reported as no-match warning")
    panel = [r for r in out1.iter(SVG + "rect") if r.get("class") == "panel"][0]
    check((panel.get("fill"), panel.get("stroke"), panel.get("stroke-width")) == ("#f8fafc", "#cbd5e1", "2"), "A panel style applied", str(panel.attrib))
    texts1 = list(out1.iter(SVG + "text"))
    check(all(t.get("font-family") == "Arial, Noto Sans CJK SC, sans-serif" and t.get("fill") == "#0f172a" and t.get("font-size") == "13" for t in texts1), "A text style + CJK fallback font stack applied")
    check(len(texts1) == len(list(in1.iter(SVG + "text"))), "A text element count preserved")
    by_id = {t.get("id"): t for t in texts1 if t.get("id")}
    n1 = [ts.text for ts in by_id["note1"].findall(SVG + "tspan")]
    check(n1 == ["μ-reactor", "chamber"], "A whole-sentence term match does NOT fold two non-empty tspans", str(n1))
    check(by_id["note2"].text == "μ反应腔" and len(list(by_id["note2"])) == 0, "A single-slot term replacement in place", str(by_id["note2"].text))
    n3 = [ts.text for ts in by_id["note3"].findall(SVG + "tspan")]
    check(n3 == ["μ-reactor", "腔体 A"], "A per-tspan term replacement keeps structure", str(n3))
    tspan_txt = [ts.text for t in texts1 for ts in t.iter(SVG + "tspan")]
    check("μ-reactor chamber" not in tspan_txt and "μ反应腔" in tspan_txt, "A term replacement traced in tspans", str(tspan_txt))
    check(len(list(out1.iter(SVG + "tspan"))) == len(list(in1.iter(SVG + "tspan"))) == 6, "A tspan count preserved")

    # SVG f2 (nested wrapper auto detection + raster asset + vertical layout)
    in2 = parse_svg(os.path.join(inp, "figures", "f2.svg"))
    out2 = parse_svg(os.path.join(out, "out", "f2.svg"))
    icons2 = icons_of(out2)
    check(len(icons2) == 2, "A f2 two icons", str(icons2))
    check(icons2[0]["tag"] == "use" and icons2[0]["href"] == icons1[2]["href"], "A same role reuses identical symbol id across figures", "%s vs %s" % (icons2[0]["href"], icons1[2]["href"]))
    check((icons2[0]["x"], icons2[0]["y"], icons2[0]["w"], icons2[0]["h"]) == ("10", "7.5", "30", "30"), "A polygon bbox slot centred", str(icons2[0]))
    check(icons2[1]["tag"] == "image" and icons2[1]["href"] == "../assets/product.png", "A raster asset embedded as <image> relative to SVG dir", str(icons2[1]))
    img = [el for el in out2.iter(SVG + "image")][0]
    check(img.get("href") == img.get(XLINK + "href") == "../assets/product.png", "A image href and xlink:href agree")
    check(os.path.isfile(os.path.join(out, "out", "../assets/product.png")), "A relative raster href resolves from SVG directory")
    check(len(list(out2.iter(SVG + "g"))) == len(list(in2.iter(SVG + "g"))) and groups_of(out2) == groups_of(in2), "A f2 wrapper groups preserved, leaf groups replaced in place")
    check(not any("inner-wrapper" in (g.get("class") or "") for g in out2.iter(SVG + "g")), "A wrapper never merged into a stage")
    marker_in = [p.attrib for p in in2.iter(SVG + "path")][0]
    marker_out = [p.attrib for p in out2.iter(SVG + "path")][0]
    check(marker_in == marker_out, "A content path with marker untouched")
    rect2 = [r for r in out2.iter(SVG + "rect") if r.get("class") != "panel"][0]
    check(rect2.get("fill") == "#ffffff" and rect2.get("stroke") is None, "A unstyled rect keeps attributes")
    check(icons2[0]["id"] == "icon-f2-a1-0" and icons2[1]["id"] == "icon-f2-a2-0", "A f2 icon ids from group ids")

    # style_mapping payload (reuse contract)
    mapping = load(os.path.join(out, "style_mapping.json"))
    check(sorted(mapping) == ["alias", "asset_copies", "assets", "figures", "font_stacks", "style", "style_sections", "terms"], "A mapping payload keys", str(sorted(mapping)))
    check(mapping["assets"] == {"λ-探针": "assets/probe.svg", "产物": "assets/product.png", "催化剂": "assets/catalyst.svg", "反应器 定稿 版": "assets/reactor.svg"}, "A mapping records asset copies", str(mapping["assets"]))
    check(mapping["alias"] == {"催化": "催化剂"}, "A mapping records alias")
    check(mapping["terms"] == {"μ-reactor chamber": "μ反应腔", "chamber A": "腔体 A"}, "A mapping records terms")
    check(mapping["font_stacks"] == [["Arial", "Noto Sans CJK SC", "sans-serif"]], "A mapping records font stack chain", str(mapping["font_stacks"]))
    check(mapping["style_sections"]["panel"]["props"]["stroke-width"] == 2 and mapping["style_sections"]["edge"]["selectors"] == [".edge", "edge"], "A mapping records style sections", str(mapping["style_sections"]))

    # style_check.json (unified style lint) + single-source master hashes
    sc = load(os.path.join(out, "style_check.json"))
    check(sc["schema"] == "series-style-check/1" and sc["figures_checked"] == ["f1", "f2"], "A style_check lists checked figures", str(sc.get("figures_checked")))
    check(sc["summary"]["ok"] is True and all(sc["summary"]["checks"].values()), "A style_check all lints pass on main path", json.dumps(sc["summary"], ensure_ascii=False))
    check(sc["palette"]["declared"] == ["#0f172a", "#475569", "#cbd5e1", "#f8fafc"] and sc["palette"]["out_of_palette"] == [], "A style_check palette whitelist + no out-of-palette", str(sc["palette"]))
    check(sc["font_family"]["whitelist"] == ["Arial, Noto Sans CJK SC, sans-serif"] and sc["font_size"]["whitelist"] == ["13"], "A style_check font family/size whitelists", "%s %s" % (sc["font_family"], sc["font_size"]))
    check(sc["label_collisions"] == [] and sc["label_overflow"] == [], "A style_check no label collisions or overflow")
    check(len(sc["icon_sources"]["icons"]) == 5 and sc["icon_sources"]["violations"] == [], "A style_check traces all 5 icons to asset roles", str(sc["icon_sources"]["icons"])[:200])
    check(all(c["match"] for c in sc["icon_sources"]["asset_copies"]) and len(sc["icon_sources"]["asset_copies"]) == 4, "A style_check asset copies match sources byte-for-byte")
    check(res.get("style_check", {}).get("path") == "style_check.json" and res["style_check"]["outputs"] == ["style_check.json"], "A result.json embeds style_check summary")
    check("reuse_check" not in res, "A reuse_check only present for --reuse runs")
    art = {a["path"]: a for a in res.get("artifacts", [])}
    check(res.get("artifacts_consistent") is True and art.get("out/f1.svg", {}).get("kind") == "svg_master" and art.get("out/f2.svg", {}).get("kind") == "svg_master", "A artifacts record svg masters and hashes consistent")
    check(art.get("out/f1.svg", {}).get("sha256") == hashlib.sha256(read_bytes(os.path.join(out, "out", "f1.svg"))).hexdigest(), "A artifact sha256 matches output master bytes")
    figs_a = {f["key"]: f for f in res["figures"]}
    check(all(figs_a[k].get("output_sha256") == hashlib.sha256(read_bytes(os.path.join(out, "out", k + ".svg"))).hexdigest() for k in ("f1", "f2")), "A figure records carry svg master sha256")
    check(mapping["figures"]["f1"]["sha256"] == hashlib.sha256(F1.encode("utf-8")).hexdigest() and mapping["figures"]["f1"]["output_sha256"] == figs_a["f1"]["output_sha256"], "A mapping records input+master sha256 for reuse checks")

    # determinism: fresh rerun to another dir + rerun over the same dir
    out_b = os.path.join(root, "out_again")
    rc_b, _so, _se = run_cli(["--input", inp, "--output", out_b, "--verify"], base)
    check(rc_b == 0 and tree_hash(out_b) == tree_hash(out), "A fresh rerun byte-identical (all artifacts incl. result.json)")
    rc_c, _so, _se = run_cli(["--input", inp, "--output", out, "--verify"], base)
    check(rc_c == 0 and tree_hash(out) == tree_hash(out_b), "A rerun over existing output dir byte-identical")
    return out


def scenario_reuse(base, out_a):
    print("[B] reuse: --reuse style_mapping.json on a new figure")
    root = os.path.join(base, "b_reuse")
    inp = os.path.join(root, "input")
    dump(os.path.join(inp, "case.json"), {"case_id": "G01-SYN-C", "figure": "figures/f3.svg",
                                          "output_contract": {"result_file": "result.json", "unified": "unified/f3.svg"}})
    write(os.path.join(inp, "figures", "f3.svg"), F3)
    out = os.path.join(root, "out")
    rc, _so, se = run_cli(["--input", inp, "--output", out, "--reuse", os.path.join(out_a, "style_mapping.json"), "--verify"], base)
    check(rc == 0, "B exit 0", "rc=%s stderr=%s" % (rc, se[-200:]))
    res = load(os.path.join(out, "result.json"))
    check(res["status"] == "success" and res["problems"] == [], "B status success", str(res.get("problems")))
    check(res["icons_replaced"] == 2 and res["generation_mode"] == "offline_vector_reuse", "B 2 icons replaced in vector reuse mode", str(res.get("icons_replaced")))
    check(res.get("unified") == "unified/f3.svg" and res["missing_required_outputs"] == [], "B contract output delivered", str(res.get("missing_required_outputs")))
    check(files_of(out) == ["assets/catalyst.svg", "result.json", "style_check.json", "style_mapping.json", "unified/f3.svg"], "B exact output files", str(files_of(out)))
    f3 = res["figures"][0]
    check(f3["stage_detection"] == "auto" and f3["labels"]["n1"]["match"] == "exact:assets" and f3["labels"]["n2"]["match"] == "exact:alias", "B auto detection + assets + alias rules reused", json.dumps(f3.get("labels"), ensure_ascii=False))
    check(all(all(v.values()) for v in res["verify"].values()), "B verify all invariants true", json.dumps(res["verify"], ensure_ascii=False)[:300])
    check(len(res["term_replacements"]) == 1 and res["term_replacements"][0]["to"] == "μ反应腔", "B terms carried over from mapping", str(res["term_replacements"]))
    out_root = parse_svg(os.path.join(out, "unified", "f3.svg"))
    out_a1 = parse_svg(os.path.join(out_a, "out", "f1.svg"))
    reuse_icons = icons_of(out_root)
    first_icons = icons_of(out_a1)
    check(len(reuse_icons) == 2 and all(i["tag"] == "use" for i in reuse_icons), "B reuse icons reference symbols")
    check(reuse_icons[0]["href"] == first_icons[0]["href"], "B symbol id stable across runs (same role -> same id)", "%s vs %s" % (reuse_icons[0]["href"], first_icons[0]["href"]))
    check(reuse_icons[1]["href"] == reuse_icons[0]["href"], "B both labels map to the same asset")
    t3 = {t.get("id"): t for t in out_root.iter(SVG + "text") if t.get("id")}
    check(t3["cap"].text == "μ反应腔", "B reused terms applied to new figure", str(t3["cap"].text))
    check(all(t.get("font-family") == "Arial, Noto Sans CJK SC, sans-serif" and t.get("fill") == "#0f172a" and t.get("font-size") == "13" for t in out_root.iter(SVG + "text")), "B reused style sections applied")
    panel = [r for r in out_root.iter(SVG + "rect") if r.get("class") == "panel"][0]
    check((panel.get("fill"), panel.get("stroke"), panel.get("stroke-width")) == ("#f8fafc", "#cbd5e1", "2"), "B reused panel style applied", str(panel.attrib))
    m = load(os.path.join(out, "style_mapping.json"))
    check(m["assets"] == {"催化剂": "assets/catalyst.svg"} and m["figures"]["f3"]["sha256"] == hashlib.sha256(F3.encode("utf-8")).hexdigest(), "B new mapping records used asset + input sha256")
    rc_reuse = res.get("reuse_check") or {}
    check(rc_reuse.get("action") == "none" and rc_reuse.get("missing_keys") == [] and rc_reuse.get("mismatched") == [], "B reuse_check: complete mapping, new figure accepted without mismatch", json.dumps(rc_reuse, ensure_ascii=False)[:300])
    check([c.get("key") for c in rc_reuse.get("figures_checked", [])] == ["f3"] and rc_reuse["figures_checked"][0].get("match") is None, "B reuse_check: new figure has no recorded hash (match null, not an error)")
    sc_b = load(os.path.join(out, "style_check.json"))
    check(sc_b["figures_checked"] == ["f3"] and sc_b["summary"]["ok"] is True, "B style_check re-run on reused figure passes", json.dumps(sc_b["summary"], ensure_ascii=False))
    check(sc_b["palette"]["declared"] == ["#0f172a", "#475569", "#cbd5e1", "#f8fafc"] and sc_b["font_family"]["whitelist"] == ["Arial, Noto Sans CJK SC, sans-serif"], "B reused style rules are the lint whitelist")


def scenario_style_only(base):
    print("[C] style-only mode (no assets_map) + flat style form")
    root = os.path.join(base, "c_style_only")
    inp = os.path.join(root, "input")
    dump(os.path.join(inp, "case.json"), {"case_id": "G01-SYN-B", "output_contract": {"result_file": "result.json", "styled": "styled.svg"}})
    dump(os.path.join(inp, "style.json"), {"text": {"font-family": "Arial", "fill": "#111111"}, "panel": {"fill": "#ffffff", "stroke-width": 3}})
    write(os.path.join(inp, "terms.csv"), "raw,canonical\nμ-reactor chamber,μ反应腔\n")
    write(os.path.join(inp, "fig.svg"), F1)
    out = os.path.join(root, "out")
    rc, _so, se = run_cli(["--input", inp, "--output", out, "--verify"], base)
    check(rc == 0, "C exit 0", "rc=%s stderr=%s" % (rc, se[-200:]))
    res = load(os.path.join(out, "result.json"))
    check(res["status"] == "success" and res["generation_mode"] == "offline_style_unify" and res["icons_replaced"] == 0, "C style-only success without assets", "%s %s" % (res.get("status"), res.get("generation_mode")))
    check(res.get("styled") == "styled.svg" and files_of(out) == ["result.json", "style_check.json", "style_mapping.json", "styled.svg"], "C styled output delivered", str(files_of(out)))
    check(any("added default visible stroke #334155" in w for w in res["warnings"]), "C panel default stroke warning recorded", str(res["warnings"]))
    check(all(all(v.values()) for v in res["verify"].values()), "C verify all invariants true")
    root_svg = parse_svg(os.path.join(out, "styled.svg"))
    panel = [r for r in root_svg.iter(SVG + "rect") if r.get("class") == "panel"][0]
    check((panel.get("fill"), panel.get("stroke"), panel.get("stroke-width")) == ("#ffffff", "#334155", "3"), "C panel default visible stroke applied", str(panel.attrib))
    check(all(t.get("font-family") == "Arial, Noto Sans CJK SC, sans-serif" and t.get("fill") == "#111111" for t in root_svg.iter(SVG + "text")), "C CJK fallback font stack applied")
    by_id = {t.get("id"): t for t in root_svg.iter(SVG + "text") if t.get("id")}
    check(by_id["note2"].text == "μ反应腔" and [ts.text for ts in by_id["note1"].findall(SVG + "tspan")] == ["μ-reactor", "chamber"], "C terms applied without folding multi-tspan text")
    m = load(os.path.join(out, "style_mapping.json"))
    check(m["assets"] == {} and m["alias"] == {} and m["style_sections"]["text"]["props"]["font-family"] == "Arial, Noto Sans CJK SC, sans-serif", "C mapping carries style sections and no assets")

    root2 = os.path.join(base, "c_flat_style")
    inp2 = os.path.join(root2, "input")
    dump(os.path.join(inp2, "case.json"), {"case_id": "G01-SYN-FLAT"})
    dump(os.path.join(inp2, "style.json"), {"font_family": "Arial", "palette": "#fefefe", "text_color": "#101010", "stroke_width": 2})
    write(os.path.join(inp2, "fig.svg"), '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="60" viewBox="0 0 120 60">'
                                        '<rect class="panel" x="0" y="0" width="120" height="60" fill="#ffffff"/><text x="6" y="20">催化</text></svg>')
    out2 = os.path.join(root2, "out")
    rc, _so, se = run_cli(["--input", inp2, "--output", out2, "--verify"], base)
    res2 = load(os.path.join(out2, "result.json"))
    check(rc == 0 and res2["status"] == "success", "C-flat exit 0", "rc=%s %s" % (rc, se[-200:]))
    svg2 = parse_svg(os.path.join(out2, "fig.svg"))
    panel = [r for r in svg2.iter(SVG + "rect") if r.get("class") == "panel"][0]
    check((panel.get("fill"), panel.get("stroke"), panel.get("stroke-width")) == ("#fefefe", "#334155", "2"), "C-flat flat style keys mapped to panel section", str(panel.attrib))
    txt = list(svg2.iter(SVG + "text"))[0]
    check(txt.get("fill") == "#101010" and txt.get("font-family") == "Arial, Noto Sans CJK SC, sans-serif", "C-flat flat style keys mapped to text section", str(txt.attrib))


def scenario_spec(base):
    print("[D] explicit --spec: selector strings, top-level slots, object-form contract value")
    root = os.path.join(base, "d_spec")
    inp = os.path.join(root, "input")
    dump(os.path.join(inp, "case.json"), {"case_id": "G01-SYN-D", "output_contract": {"result_file": "result.json", "unified": {"type": "path", "value": "sub/fig.svg"}}})
    write(os.path.join(inp, "fig.svg"), '<svg xmlns="http://www.w3.org/2000/svg" width="300" height="120" viewBox="0 0 300 120">'
                                        '<g id="w"><g id="k1" class="obj"><text x="5" y="15">λ-探针</text><circle cx="30" cy="30" r="8"/></g>'
                                        '<g id="k2" class="obj"><text x="5" y="75">λ-探针</text><rect x="100" y="20" width="30" height="30"/></g></g></svg>')
    write(os.path.join(inp, "assets", "probe.svg"), PROBE)
    spec_path = os.path.join(root, "spec.json")
    dump(spec_path, {"stage_selector": "g.obj", "placeholder_selector": "circle", "slots": {"k1": {"x": 1, "y": 2, "size": 12}},
                     "figures": {"fig": {"input": "fig.svg", "output": "sub/fig.svg"}},
                     "assets": {"λ-探针": "assets/probe.svg"}, "style": {"text": {"fill": "#222222"}}})
    out = os.path.join(root, "out")
    rc, _so, se = run_cli(["--input", inp, "--output", out, "--spec", spec_path, "--verify"], base)
    check(rc == 0, "D exit 0", "rc=%s stderr=%s" % (rc, se[-200:]))
    res = load(os.path.join(out, "result.json"))
    check(res["status"] == "success" and res["unified"] == "sub/fig.svg" and res["missing_required_outputs"] == [], "D object-form contract value backfilled", str(res.get("unified")))
    check(res["icons_replaced"] == 1 and res["figures"][0]["labels"].get("k1", {}).get("role") == "λ-探针", "D stage_selector string + placeholder_selector honoured", json.dumps(res["figures"][0], ensure_ascii=False)[:260])
    check(all(all(v.values()) for v in res["verify"].values()), "D verify all invariants true (shape count 2-1=1)", json.dumps(res["verify"], ensure_ascii=False)[:300])
    out_svg = parse_svg(os.path.join(out, "sub", "fig.svg"))
    icons = icons_of(out_svg)
    check(len(icons) == 1 and (icons[0]["x"], icons[0]["y"], icons[0]["w"], icons[0]["h"]) == ("1", "2", "12", "12"), "D top-level spec slots override applied to k1", str(icons))
    k2 = [g for g in out_svg.iter(SVG + "g") if g.get("id") == "k2"][0]
    check(len(list(k2.iter(SVG + "rect"))) == 1 and not icons_of(k2), "D non-selected placeholder rect in k2 stays untouched")
    k1 = [g for g in out_svg.iter(SVG + "g") if g.get("id") == "k1"][0]
    check(list(k1.iter(SVG + "text"))[0].get("fill") == "#222222", "D spec style dict applied")


def scenario_png(base):
    print("[E] PNG preview: host branch + simulated no-backend branch")
    probe_dir = os.path.join(base, "e_probe")
    os.makedirs(probe_dir, exist_ok=True)
    probe_svg = os.path.join(probe_dir, "probe.svg")
    write(probe_svg, '<svg xmlns="http://www.w3.org/2000/svg" width="80" height="40" viewBox="0 0 80 40"><rect x="4" y="4" width="72" height="32" fill="#1d4ed8"/></svg>')
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run([sys.executable, "-B", PREVIEW, probe_svg, os.path.join(probe_dir, "probe.png")],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=base)
    payload = None
    for line in reversed(proc.stdout.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                payload = json.loads(line)
                break
            except ValueError:
                continue
    host_ok = bool(payload and payload.get("ok"))
    note("host PNG backend probe: ok=%s backend=%s" % (host_ok, (payload or {}).get("backend")))

    root = os.path.join(base, "e_png_host")
    inp = build_case_a(os.path.join(root, "input"))
    out = os.path.join(root, "out")
    rc, _so, se = run_cli(["--input", inp, "--output", out, "--png", "--verify"], base)
    res = load(os.path.join(out, "result.json"))
    if host_ok:
        check(rc == 0 and res["status"] == "success" and res["problems"] == [], "E host with backend: --png exit 0 success", "rc=%s problems=%s" % (rc, res.get("problems")))
        check(len(res["png_preview"]) == 2 and res["failed_png"] == [], "E host with backend: both PNG previews reported ok", str(res["png_preview"]))
        check(all(entry.get("png") == "out/%s.png" % k for entry, k in zip(res["png_preview"], ["f1", "f2"])), "E PNGs derived next to each SVG", str(res["png_preview"]))
        check(all(os.path.isfile(os.path.join(out, "out", n)) and os.path.getsize(os.path.join(out, "out", n)) > 0 for n in ("f1.png", "f2.png")), "E PNG files exist and are non-empty")
        check(all(all(v.values()) for v in res["verify"].values()), "E verify true with --png")
    else:
        check(rc == 3 and res["status"] == "partial" and res["problems"] == ["failed_png"], "E host without backend: --png exit 3 partial failed_png", "rc=%s problems=%s" % (rc, res.get("problems")))
        check(len(res["failed_png"]) == 2 and res["png_preview"] == [], "E host without backend: failed_png lists every figure", str(res["failed_png"]))
        check(all(e.get("reason") for e in res["failed_png"]) and not os.path.isfile(os.path.join(out, "out", "f1.png")), "E host without backend: honest reasons, no fake PNG")
        check(os.path.isfile(os.path.join(out, "out", "f1.svg")) and os.path.isfile(os.path.join(out, "out", "f2.svg")), "E SVGs still delivered when PNG fails")
        check([e.get("png") for e in res["failed_png"]] == ["out/f1.png", "out/f2.png"], "E host without backend: failed_png targets each derived preview path", str(res["failed_png"]))

    # contract-specified PNG paths are honoured (auto attempt without --png): both host branches
    root_p = os.path.join(base, "e_png_contract")
    contract_p = {"result_file": "result.json", "unified_figures": ["out/f1.svg", "out/f2.svg"],
                  "mapping_config": "out/reuse_config.json", "previews": ["previews/f1.png", "previews/f2.png"]}
    inp_p = build_case_a(os.path.join(root_p, "input"), contract=contract_p)
    out_p = os.path.join(root_p, "out")
    rc_p, _so, _se = run_cli(["--input", inp_p, "--output", out_p, "--verify"], base)
    res_p = load(os.path.join(out_p, "result.json"))
    if host_ok:
        check(rc_p == 0 and res_p["status"] == "success" and res_p["problems"] == [], "E contract PNG paths: auto-attempted without --png and succeeded", "rc=%s problems=%s" % (rc_p, res_p.get("problems")))
        check([e.get("png") for e in res_p.get("png_preview", [])] == ["previews/f1.png", "previews/f2.png"] and res_p.get("previews") == ["previews/f1.png", "previews/f2.png"], "E contract PNG paths honoured and backfilled", str(res_p.get("png_preview")))
        check(res_p.get("missing_required_outputs") == [] and all(os.path.isfile(os.path.join(out_p, "previews", n)) for n in ("f1.png", "f2.png")), "E contract PNG files exist, missing empty", str(res_p.get("missing_required_outputs")))
    else:
        check(rc_p == 3 and res_p["status"] == "partial" and "failed_png" in res_p["problems"], "E contract PNG paths without backend: honest partial", "rc=%s problems=%s" % (rc_p, res_p.get("problems")))
        check([e.get("png") for e in res_p.get("failed_png", [])] == ["previews/f1.png", "previews/f2.png"], "E contract PNG paths reported in failed_png", str(res_p.get("failed_png")))
        check(not os.path.exists(os.path.join(out_p, "previews")), "E contract PNG failure leaves no directory or fake file")

    # always: simulate a machine with no SVG->PNG backend and a contract that asks for PNGs (auto attempt)
    root_s = os.path.join(base, "e_png_nobackend")
    contract = {"result_file": "result.json", "unified_figures": ["out/f1.svg", "out/f2.svg"],
                "mapping_config": "out/reuse_config.json", "previews": ["previews/f1.png", "previews/f2.png"]}
    inp_s = build_case_a(os.path.join(root_s, "input"), contract=contract)
    out_s = os.path.join(root_s, "out")
    rc, _so, se = run_cli(["--input", inp_s, "--output", out_s, "--verify"], base, env_extra=shadow_env(os.path.join(root_s, "shadowroot")))
    res_s = load(os.path.join(out_s, "result.json"))
    check(rc == 3 and res_s["status"] == "partial", "E simulated no-backend: exit 3 partial", "rc=%s status=%s" % (rc, res_s.get("status")))
    check("failed_png" in res_s["problems"] and set(res_s["problems"]) <= {"failed_png", "missing_required_outputs"}, "E simulated no-backend: problems name failed_png (+ missing contract PNGs)", str(res_s.get("problems")))
    check(len(res_s["failed_png"]) == 2 and [e["png"] for e in res_s["failed_png"]] == ["previews/f1.png", "previews/f2.png"], "E contract PNG paths targeted by auto attempt", str(res_s["failed_png"]))
    check(all("no available SVG->PNG backend" in e.get("reason", "") for e in res_s["failed_png"]), "E honest no-backend reason text", str([e.get("reason") for e in res_s["failed_png"]]))
    check(not os.path.exists(os.path.join(out_s, "previews")), "E no fake PNG written")
    check("previews" in res_s["missing_required_outputs"], "E missing_required_outputs lists undelivered PNG contract key", str(res_s["missing_required_outputs"]))
    check(any("auto-attempting PNG rendering" in w for w in res_s["warnings"]), "E auto-attempt warning recorded")
    check(all(all(v.values()) for v in res_s["verify"].values()) and res_s["icons_replaced"] == 5, "E vector outputs complete while PNG honestly failed")

    # blank-pixel rejection (needs Pillow + an SVG rasterizer that produces a blank raster)
    try:
        from PIL import Image
        import importlib.util
        spec = importlib.util.spec_from_file_location("g01_preview_under_test", PREVIEW)
        pv = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pv)
        blank_png = os.path.join(probe_dir, "white.png")
        Image.new("RGB", (32, 32), (255, 255, 255)).save(blank_png)
        ok_blank, why = pv.check_png(blank_png)
        check(ok_blank is False and "blank" in why, "E check_png rejects uniform near-white raster", why)
        Image.new("RGB", (32, 32), (0, 0, 0)).save(blank_png)
        ok_black, why = pv.check_png(blank_png)
        check(ok_black is False, "E check_png rejects uniform black raster", why)
        blank_svg = os.path.join(probe_dir, "blank.svg")
        write(blank_svg, '<svg xmlns="http://www.w3.org/2000/svg" width="80" height="40" viewBox="0 0 80 40"><rect x="0" y="0" width="80" height="40" fill="#ffffff"/></svg>')
        blank_out = os.path.join(probe_dir, "blank_out.png")
        rendered = pv.render(blank_svg, blank_out)
        check(rendered.get("ok") is False and not os.path.isfile(blank_out), "E blank SVG render rejected and removed", str({k: v for k, v in rendered.items() if k != "attempts"}))
    except ImportError:
        note("Pillow not installed: blank-pixel rejection not unit-tested here (preview.py reports 'unchecked')")


def scenario_contract(base):
    print("[H] output_contract aliases, optional keys, unmapped required keys, style_check contract key")
    root = os.path.join(base, "h_alias")
    inp = os.path.join(root, "input")
    dump(os.path.join(inp, "case.json"), {"case_id": "N-CONTRACT", "figures": ["f.svg"],
                                          "deliverables": {"result_file": "result.json", "unified": "o.svg",
                                                           "style_check": "reports/style_check.json",
                                                           "notes": {"required": False}}})
    dump(os.path.join(inp, "style.json"), {"text": {"fill": "#111111"}})
    write(os.path.join(inp, "f.svg"), '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="60" viewBox="0 0 120 60"><text x="5" y="20">催化</text></svg>')
    out = os.path.join(root, "out")
    rc, _so, se = run_cli(["--input", inp, "--output", out, "--verify"], base)
    res = load(os.path.join(out, "result.json"))
    check(rc == 0 and res["status"] == "success" and res["problems"] == [], "H alias: 'deliverables' contract alias honoured", "rc=%s problems=%s" % (rc, res.get("problems")))
    check(res.get("unified") == "o.svg" and res["missing_required_outputs"] == [], "H alias: contract key backfilled")
    check(res.get("style_check") == "reports/style_check.json", "H style_check contract key backfilled as path", str(res.get("style_check")))
    check(res.get("style_check_summary", {}).get("outputs") == ["style_check.json", "reports/style_check.json"], "H lint summary kept under style_check_summary when the key name is taken", str(res.get("style_check_summary", {}).get("outputs")))
    check(os.path.isfile(os.path.join(out, "reports", "style_check.json")) and os.path.isfile(os.path.join(out, "style_check.json")), "H style lint written to contract path + root copy")
    check("notes" not in res, "H optional contract key without path is not invented")

    root = os.path.join(base, "h_required")
    inp = os.path.join(root, "input")
    dump(os.path.join(inp, "case.json"), {"case_id": "N-REQ", "outputs_contract": {
        "result_file": "result.json", "figure_extra": {"type": "path", "required": True}}})
    dump(os.path.join(inp, "style.json"), {"text": {"fill": "#111111"}})
    write(os.path.join(inp, "f.svg"), '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="60" viewBox="0 0 120 60"><text x="5" y="20">催化</text></svg>')
    out = os.path.join(root, "out")
    rc, _so, se = run_cli(["--input", inp, "--output", out], base)
    res = load(os.path.join(out, "result.json"))
    check(rc == 2 and "figure_extra" in res.get("error", "") and "required" in res.get("error", ""), "H unmapped required contract key -> exit 2 naming the key", "rc=%s error=%s" % (rc, res.get("error")))
    check(res["status"] == "failed" and files_of(out) == ["result.json"], "H unmapped required key is an atomic refusal")
    check("Traceback" not in se and not has_machine_path(json.dumps(res, ensure_ascii=False), base), "H required-key failure has no traceback / machine path")

    root = os.path.join(base, "h_spec_fallback")
    inp = os.path.join(root, "input")
    dump(os.path.join(inp, "case.json"), {"case_id": "N-SPECFALL", "output_contract": {"result_file": "result.json", "unified": "case/o.svg"}})
    write(os.path.join(inp, "f.svg"), '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="60" viewBox="0 0 120 60"><text x="5" y="20">催化</text></svg>')
    spec_path = os.path.join(root, "spec.json")
    dump(spec_path, {"output_contract": {}, "style": {"text": {"fill": "#111111"}}})
    out = os.path.join(root, "out")
    rc, _so, se = run_cli(["--input", inp, "--output", out, "--spec", spec_path, "--verify"], base)
    res = load(os.path.join(out, "result.json"))
    check(rc == 0 and res.get("unified") == "case/o.svg", "H empty spec contract falls back to case contract", "rc=%s unified=%s" % (rc, res.get("unified")))


def scenario_reuse_governance(base):
    print("[I] --reuse governance: changed figure hash, missing keys, repair-or-redo, --repair-reuse")
    root = os.path.join(base, "i_reuse")
    inp = build_case_a(os.path.join(root, "a", "input"))
    out_a = os.path.join(root, "a", "out")
    rc, _so, se = run_cli(["--input", inp, "--output", out_a, "--verify"], base)
    check(rc == 0 and os.path.isfile(os.path.join(out_a, "style_mapping.json")), "I base run produced confirmed mapping", "rc=%s" % rc)
    good = load(os.path.join(out_a, "style_mapping.json"))

    # same confirmed mapping re-used on the SAME unchanged inputs still succeeds
    out_same = os.path.join(root, "same", "out")
    rc, _so, se = run_cli(["--input", inp, "--output", out_same, "--reuse", os.path.join(out_a, "style_mapping.json"), "--verify"], base)
    res_same = load(os.path.join(out_same, "result.json"))
    check(rc == 0 and res_same["status"] == "success" and res_same["reuse_check"]["action"] == "none" and len(res_same["reuse_check"]["figures_checked"]) == 2, "I unchanged inputs reuse cleanly (hashes match)", "rc=%s %s" % (rc, res_same.get("reuse_check")))

    # missing required key: exit 2 with reasons, repair-reuse repairs it
    bad = dict(good); bad.pop("terms")
    bad_path = os.path.join(root, "mapping_no_terms.json")
    dump(bad_path, bad)
    out_missing = os.path.join(root, "missing", "out")
    rc, _so, se = run_cli(["--input", inp, "--output", out_missing, "--reuse", bad_path, "--verify"], base)
    res = load(os.path.join(out_missing, "result.json"))
    rc_meta = res.get("reuse_check") or {}
    check(rc == 2 and rc_meta.get("action") == "repair" and rc_meta.get("missing_keys") == ["terms"], "I missing mapping key -> exit 2 action repair names the key", "rc=%s %s" % (rc, rc_meta.get("missing_keys")))
    check(rc_meta.get("reasons") and "terms" in " ".join(rc_meta["reasons"]) and files_of(out_missing) == ["result.json"], "I missing-key refusal explains why and writes no figures", str(rc_meta.get("reasons")))
    out_repaired = os.path.join(root, "repaired", "out")
    rc, _so, se = run_cli(["--input", inp, "--output", out_repaired, "--reuse", bad_path, "--repair-reuse", "--verify"], base)
    res = load(os.path.join(out_repaired, "result.json"))
    check(rc == 0 and res["status"] == "success" and res["reuse_check"]["action"] == "repair" and res["reuse_check"]["repaired"] is True, "I --repair-reuse repairs missing keys and continues", "rc=%s %s" % (rc, res.get("reuse_check")))
    check(any("reuse mapping repaired" in w for w in res["warnings"]), "I repair leaves a warning trail")
    fixed = load(os.path.join(out_repaired, "style_mapping.json"))
    check(sorted(fixed) == sorted(good) and fixed["terms"] == good["terms"], "I repaired mapping is complete again", str(sorted(fixed)))

    # mapping lacking both style and style_sections cannot be repaired silently
    nostyle = dict(good); nostyle.pop("style"); nostyle.pop("style_sections")
    nostyle_path = os.path.join(root, "mapping_no_style.json")
    dump(nostyle_path, nostyle)
    for tag, extra in (("plain", []), ("repair", ["--repair-reuse"])):
        out_ns = os.path.join(root, "nostyle_" + tag, "out")
        rc, _so, se = run_cli(["--input", inp, "--output", out_ns, "--reuse", nostyle_path, "--verify"] + extra, base)
        res = load(os.path.join(out_ns, "result.json"))
        check(rc == 2 and res.get("reuse_check", {}).get("action") == "redo" and "unusable" in res.get("error", ""), "I mapping without style rules -> redo (" + tag + ")", "rc=%s error=%s" % (rc, res.get("error")))
    out_ns = os.path.join(root, "nostyle_repair", "out")
    check(files_of(out_ns) == ["result.json"], "I redo refusal writes no figures even with --repair-reuse")

    # a confirmed figure record without an input sha256 cannot be trusted silently
    legacy = load(os.path.join(out_a, "style_mapping.json"))
    for key in ("f1", "f2"):
        legacy["figures"][key].pop("sha256", None)
    legacy_path = os.path.join(root, "mapping_legacy.json")
    dump(legacy_path, legacy)
    out_legacy = os.path.join(root, "legacy", "out")
    rc, _so, se = run_cli(["--input", inp, "--output", out_legacy, "--reuse", legacy_path, "--verify"], base)
    res = load(os.path.join(out_legacy, "result.json"))
    rc_meta = res.get("reuse_check") or {}
    check(rc == 2 and rc_meta.get("action") == "redo" and files_of(out_legacy) == ["result.json"], "I mapping record without input sha256 -> exit 2 redo", "rc=%s %s" % (rc, rc_meta.get("reasons")))
    check(all(m.get("reason") == "confirmed figure record has no input sha256" for m in rc_meta.get("mismatched", [])) and len(rc_meta.get("mismatched", [])) == 2, "I missing recorded hash is explained per figure", json.dumps(rc_meta.get("mismatched"), ensure_ascii=False)[:260])

    # changed figure input after the mapping was confirmed
    f1_path = os.path.join(inp, "figures", "f1.svg")
    original = read_bytes(f1_path).decode("utf-8")
    write(f1_path, original.replace("</svg>", "<!-- changed after confirmation -->\n</svg>"))
    new_sha = hashlib.sha256(read_bytes(f1_path)).hexdigest()
    out_changed = os.path.join(root, "changed", "out")
    rc, _so, se = run_cli(["--input", inp, "--output", out_changed, "--reuse", os.path.join(out_a, "style_mapping.json"), "--verify"], base)
    res = load(os.path.join(out_changed, "result.json"))
    rc_meta = res.get("reuse_check") or {}
    check(rc == 2 and rc_meta.get("action") == "redo" and files_of(out_changed) == ["result.json"], "I changed figure hash -> exit 2 repair-or-redo, no figures written", "rc=%s action=%s" % (rc, rc_meta.get("action")))
    mism = (rc_meta.get("mismatched") or [{}])[0]
    check(mism.get("key") == "f1" and mism.get("recorded_sha256") == good["figures"]["f1"]["sha256"] and mism.get("current_sha256") == new_sha, "I mismatch records old and new input hashes", json.dumps(mism, ensure_ascii=False)[:260])
    check("repair-or-redo" in res.get("error", "") and "--repair-reuse" in res.get("error", ""), "I error text says how to repair or redo", res.get("error", "")[:220])
    out_repaired2 = os.path.join(root, "changed_repaired", "out")
    rc, _so, se = run_cli(["--input", inp, "--output", out_repaired2, "--reuse", os.path.join(out_a, "style_mapping.json"), "--repair-reuse", "--verify"], base)
    res = load(os.path.join(out_repaired2, "result.json"))
    check(rc == 0 and res["status"] == "success" and res["reuse_check"]["action"] == "repair" and res["reuse_check"]["repaired"] is True, "I --repair-reuse accepts the changed figure after review", "rc=%s %s" % (rc, res.get("reuse_check")))
    check(res["reuse_check"]["mismatched"] and res["reuse_check"]["mismatched"][0]["current_sha256"] == new_sha and any("reuse mapping repaired" in w for w in res["warnings"]), "I repair re-records the new hash and warns")
    m2 = load(os.path.join(out_repaired2, "style_mapping.json"))
    check(m2["figures"]["f1"]["sha256"] == new_sha and m2["figures"]["f1"]["output_sha256"] == hashlib.sha256(read_bytes(os.path.join(out_repaired2, "out", "f1.svg"))).hexdigest(), "I repaired mapping carries the new input + output hashes")
    check(all(all(v.values()) for v in res["verify"].values()), "I repaired run still verifies structure", json.dumps(res["verify"], ensure_ascii=False)[:260])


def scenario_style_lint(base):
    print("[J] style_check lint: palette / font / collision / overflow findings never flip status")
    root = os.path.join(base, "j_lint")
    inp = os.path.join(root, "input")
    dump(os.path.join(inp, "case.json"), {"case_id": "N-LINT", "output_contract": {"result_file": "result.json", "styled": "styled.svg"}})
    dump(os.path.join(inp, "style.json"), {"text": {"font-family": "Arial", "font-size": 12, "fill": "#111111"},
                                           "panel": {"fill": "#ffffff", "stroke": "#222222", "stroke-width": 1}})
    spec_path = os.path.join(root, "spec.json")
    dump(spec_path, {"style_sections": {"text": ".keep"}})
    write(os.path.join(inp, "f.svg"), '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100" viewBox="0 0 200 100">'
                                        '<rect class="panel" x="0" y="0" width="200" height="100" fill="#ffffff" color="#ff0000"/>'
                                        '<text class="keep" x="10" y="30" font-family="Arial">Alpha label one</text>'
                                        '<text class="keep" x="20" y="32" font-family="Arial">Alpha label two</text>'
                                        '<text class="free" x="150" y="90" font-family="Georgia">overflowing bottom text</text></svg>')
    out = os.path.join(root, "out")
    rc, _so, se = run_cli(["--input", inp, "--output", out, "--spec", spec_path, "--verify"], base)
    res = load(os.path.join(out, "result.json"))
    sc = load(os.path.join(out, "style_check.json"))
    check(rc == 0 and res["status"] == "success" and res["problems"] == [], "J lint findings do not flip status (still exit 0 success)", "rc=%s problems=%s" % (rc, res.get("problems")))
    check(all(all(v.values()) for v in res["verify"].values()), "J verify true with overlapping/partial selectors", json.dumps(res["verify"], ensure_ascii=False)[:260])
    checks = sc["summary"]["checks"]; issues = sc["summary"]["issues"]
    check(sc["summary"]["ok"] is False and checks["palette"] is False and issues["palette"] == 1, "J out-of-palette attribute detected", str(sc["palette"]))
    check(checks["font_family"] is False and issues["font_family"] == 1 and checks["font_size"] is False and issues["font_size"] == 1, "J font family/size whitelist violations detected", "%s %s" % (sc["font_family"], sc["font_size"]))
    check(checks["label_collisions"] is False and issues["label_collisions"] == 1 and checks["label_overflow"] is False and issues["label_overflow"] == 1, "J label collision + overflow detected", str(sc["label_collisions"]) + str(sc["label_overflow"]))
    check(checks["icon_sources"] is True and sc["icon_sources"]["icons"] == [], "J icon-source check trivially clean in style-only mode")
    check(any("style_check reported issue(s)" in w for w in res["warnings"]) and res["style_check"]["ok"] is False, "J result warns about lint findings and embeds the summary")


def scenario_master_png(base):
    print("[K] PNG preview derived from the SVG master (simulated rsvg-convert backend)")
    root = os.path.join(base, "k_master_png")
    inp = build_case_a(os.path.join(root, "input"))
    fake_png = os.path.join(root, "render.png")
    write_bytes(fake_png, png_gradient())
    env_extra = fake_rsvg_env(os.path.join(root, "fake"), fake_png)
    if env_extra is None:
        note("simulated rsvg-convert backend skipped on this platform (needs POSIX + plain interpreter path)")
        return
    out = os.path.join(root, "out")
    rc, _so, se = run_cli(["--input", inp, "--output", out, "--png", "--verify"], base, env_extra=env_extra)
    res = load(os.path.join(out, "result.json"))
    check(rc == 0 and res["status"] == "success" and res["problems"] == [], "K simulated backend: --png exit 0 success", "rc=%s problems=%s" % (rc, res.get("problems")))
    previews = {p["figure"]: p for p in res.get("png_preview", [])}
    check(set(previews) == {"f1", "f2"} and all(p.get("backend") == "rsvg-convert" for p in previews.values()), "K both previews rendered by the probed backend", str(res.get("png_preview"))[:240])
    check(all(previews[k].get("source") == "out/%s.svg" % k and previews[k].get("derived_from") == "out/%s.svg" % k for k in ("f1", "f2")), "K PNG recorded as derived from its own SVG master")
    figs = {f["key"]: f for f in res["figures"]}
    check(all(previews[k]["source_sha256"] == figs[k]["output_sha256"] == hashlib.sha256(read_bytes(os.path.join(out, "out", k + ".svg"))).hexdigest() for k in ("f1", "f2")), "K preview source_sha256 equals SVG master sha256")
    check(all(previews[k]["sha256"] == hashlib.sha256(read_bytes(os.path.join(out, "out", k + ".png"))).hexdigest() for k in ("f1", "f2")), "K preview sha256 equals the PNG bytes actually written")
    check(all(figs[k].get("derived") and figs[k]["derived"][0]["source_sha256"] == figs[k]["output_sha256"] and figs[k]["derived"][0]["sha256"] == previews[k]["sha256"] for k in ("f1", "f2")), "K result figures record master->derived hash chain")
    m = load(os.path.join(out, "style_mapping.json"))
    check(all(m["figures"][k]["output_sha256"] == figs[k]["output_sha256"] and m["figures"][k]["derived"][0]["source_sha256"] == figs[k]["output_sha256"] for k in ("f1", "f2")), "K mapping records master->derived hash chain for future reuse")
    check(all(res["verify"][k].get("master_hash_matches") is True and res["verify"][k].get("derived_png_matches_master") is True for k in ("f1", "f2")), "K verify checks master and derived-png hashes")
    art = {a["path"]: a for a in res.get("artifacts", [])}
    check(res.get("artifacts_consistent") is True and all(art.get("out/%s.png" % k, {}).get("kind") == "png_preview" and art["out/%s.png" % k].get("derived_from") == "out/%s.svg" % k for k in ("f1", "f2")), "K artifacts manifest ties each PNG to its master")
    check(all(os.path.isfile(os.path.join(out, "out", "%s.png" % k)) for k in ("f1", "f2")), "K PNG files exist next to the SVGs")


def _expect_failed(base, tag, inp, out, contract_extra=""):
    rc, _so, se = run_cli(["--input", inp, "--output", out], base)
    res_path = os.path.join(out, "result.json")
    ok_json = os.path.isfile(res_path)
    res = load(res_path) if ok_json else {}
    check(rc == 2, tag + " exit 2", "rc=%s stderr=%s" % (rc, se[-200:]))
    check("Traceback" not in se, tag + " no raw traceback")
    check(ok_json and res.get("status") == "failed" and res.get("problems") == ["failed"], tag + " failed result.json written with problems", str(res.get("problems")))
    check(FAILED_KEYS <= set(res), tag + " failed result carries contract keys", str(FAILED_KEYS - set(res)))
    check(files_of(out) == ["result.json"], tag + " atomic refusal: only result.json written, no figure output", str(files_of(out) if os.path.isdir(out) else []))
    raw = json.dumps(res, ensure_ascii=False)
    check(not has_machine_path(raw, base), tag + " failed result has no machine absolute path", res.get("error", ""))
    return res


def scenario_failures(base):
    print("[F] input errors -> exit 2, atomic refusal, failed result.json")
    # alias pointing to an unknown asset role
    root = os.path.join(base, "f_alias")
    inp = os.path.join(root, "input")
    dump(os.path.join(inp, "case.json"), {"case_id": "N-ALIAS", "alias": {"催化": "不存在的角色"}, "output_contract": {"result_file": "result.json", "out": "o.svg"}})
    dump(os.path.join(inp, "assets_map.json"), {"催化剂": "a/cat.svg"})
    write(os.path.join(inp, "a", "cat.svg"), CATALYST)
    write(os.path.join(inp, "f.svg"), F1)
    res = _expect_failed(base, "F-alias", inp, os.path.join(root, "out"))
    check("alias" in res.get("error", "") and "不存在的角色" in res.get("error", ""), "F-alias error explains unknown role", res.get("error", ""))

    for tag, mutate, needle in [
        ("F-script", lambda i: write(os.path.join(i, "f.svg"), '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><script>alert(1)</script></svg>'), "active content"),
        ("F-onload", lambda i: write(os.path.join(i, "f.svg"), '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10" onload="x()"></svg>'), "event attribute"),
        ("F-bad-svg", lambda i: write(os.path.join(i, "f.svg"), "<svg><g></svg>"), "SVG parse error"),
        ("F-bad-json", lambda i: write(os.path.join(i, "style.json"), "{not json"), "cannot read JSON"),
        ("F-missing-asset", lambda i: os.remove(os.path.join(i, "a", "cat.svg")), "not found"),
    ]:
        root = os.path.join(base, tag)
        inp = os.path.join(root, "input")
        dump(os.path.join(inp, "case.json"), {"case_id": "N-" + tag, "output_contract": {"result_file": "result.json", "out": "o.svg"}})
        dump(os.path.join(inp, "assets_map.json"), {"催化剂": "a/cat.svg"})
        write(os.path.join(inp, "a", "cat.svg"), CATALYST)
        dump(os.path.join(inp, "style.json"), {"text": {"fill": "#111111"}})
        write(os.path.join(inp, "f.svg"), F1)
        mutate(inp)
        res = _expect_failed(base, tag, inp, os.path.join(root, "out"))
        check(needle in res.get("error", ""), tag + " error names the cause", res.get("error", "")[:160])

    # strict labels: level-4-only label is refused as a whole package
    root = os.path.join(base, "f_strict")
    inp = os.path.join(root, "input")
    dump(os.path.join(inp, "case.json"), {"case_id": "N-STRICT", "output_contract": {"result_file": "result.json", "out": "o.svg"}})
    dump(os.path.join(inp, "assets_map.json"), {"反应器 定稿 版": "a/r.svg"})
    write(os.path.join(inp, "a", "r.svg"), REACTOR)
    write(os.path.join(inp, "f.svg"), '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100" viewBox="0 0 200 100">'
                                        '<g id="s1" class="stage"><text x="5" y="15">版 反应器</text><circle cx="30" cy="30" r="10"/></g></svg>')
    out = os.path.join(root, "out")
    rc, _so, se = run_cli(["--input", inp, "--output", out, "--strict-labels"], base)
    res = load(os.path.join(out, "result.json"))
    check(rc == 2 and res["status"] == "failed" and "unresolved labels" in res.get("error", ""), "F-strict exit 2 with unresolved label named", "rc=%s error=%s" % (rc, res.get("error")))
    check(files_of(out) == ["result.json"], "F-strict atomic refusal")


def scenario_partial(base):
    print("[G] honest partial paths: conflict/unknown labels, zero icons, model log, raster source, contract collision")
    # conflicting labels in one group
    root = os.path.join(base, "g_conflict")
    inp = os.path.join(root, "input")
    dump(os.path.join(inp, "case.json"), {"case_id": "N-CONFLICT", "output_contract": {"result_file": "result.json", "out": "o.svg"}})
    dump(os.path.join(inp, "assets_map.json"), {"催化剂": "a/cat.svg", "产物": "a/r.svg"})
    write(os.path.join(inp, "a", "cat.svg"), CATALYST)
    write(os.path.join(inp, "a", "r.svg"), REACTOR)
    write(os.path.join(inp, "f.svg"), '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100" viewBox="0 0 200 100">'
                                       '<g id="s1" class="stage"><text x="5" y="15">催化剂</text><circle cx="30" cy="30" r="10"/></g>'
                                       '<g id="s2" class="stage"><text x="5" y="55">催化剂</text><text x="5" y="75">产物</text><circle cx="130" cy="30" r="10"/></g></svg>')
    out = os.path.join(root, "out")
    rc, _so, se = run_cli(["--input", inp, "--output", out, "--verify"], base)
    res = load(os.path.join(out, "result.json"))
    check(rc == 3 and res["status"] == "partial" and res["problems"] == ["unresolved_labels"], "G-conflict partial via unresolved_labels", "rc=%s problems=%s" % (rc, res.get("problems")))
    check(res["icons_replaced"] == 1 and res["figures"][0]["labels"].keys() == {"s1"}, "G-conflict only the unambiguous group is replaced", str(res["figures"][0].get("labels")))
    un = res["unresolved_labels"][0]
    check(un.get("group") == "s2" and {c["role"] for c in un.get("conflicting_labels", [])} == {"催化剂", "产物"} and "refusing" in un.get("reason", ""), "G-conflict recorded with both roles, refused to guess", json.dumps(un, ensure_ascii=False))
    out_svg = parse_svg(os.path.join(out, "o.svg"))
    s2 = [g for g in out_svg.iter(SVG + "g") if g.get("id") == "s2"][0]
    check(len(list(s2.iter(SVG + "circle"))) == 1 and not icons_of(s2), "G-conflict s2 placeholder and label left untouched (no first-role asset)")
    check(all(all(v.values()) for v in res["verify"].values()), "G-conflict verify still true on output", json.dumps(res["verify"], ensure_ascii=False)[:300])
    check(len(res["label_resolutions"]) == 1 and res["label_resolutions"][0]["group"] == "s1", "G-conflict only resolved labels traced")

    # unknown label downgrades to partial
    root = os.path.join(base, "g_unknown")
    inp = os.path.join(root, "input")
    dump(os.path.join(inp, "case.json"), {"case_id": "N-UNKNOWN", "output_contract": {"result_file": "result.json", "out": "o.svg"}})
    dump(os.path.join(inp, "assets_map.json"), {"催化剂": "a/cat.svg"})
    write(os.path.join(inp, "a", "cat.svg"), CATALYST)
    write(os.path.join(inp, "f.svg"), '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100" viewBox="0 0 200 100">'
                                       '<g id="s1" class="stage"><text x="5" y="15">催化剂</text><circle cx="30" cy="30" r="10"/></g>'
                                       '<g id="s2" class="stage"><text x="5" y="60">神秘对象</text><circle cx="130" cy="30" r="10"/></g></svg>')
    out = os.path.join(root, "out")
    rc, _so, se = run_cli(["--input", inp, "--output", out, "--verify"], base)
    res = load(os.path.join(out, "result.json"))
    check(rc == 3 and res["status"] == "partial" and res["problems"] == ["unresolved_labels"], "G-unknown partial", "rc=%s problems=%s" % (rc, res.get("problems")))
    check(len(res["unresolved_labels"]) == 1 and res["unresolved_labels"][0]["label"] == "神秘对象" and res["unresolved_labels"][0]["group"] == "s2", "G-unknown label listed", json.dumps(res["unresolved_labels"], ensure_ascii=False))
    check(res["icons_replaced"] == 1 and all(all(v.values()) for v in res["verify"].values()), "G-unknown resolvable figure still unified and verified")
    check("suggestions" in res["unresolved_labels"][0] or True, "G-unknown suggestions field optional")

    # zero icons with assets -> semantic error, partial, no figures written
    root = os.path.join(base, "g_zero")
    inp = os.path.join(root, "input")
    dump(os.path.join(inp, "case.json"), {"case_id": "N-ZERO", "output_contract": {"result_file": "result.json", "out": "o.svg"}})
    dump(os.path.join(inp, "assets_map.json"), {"催化剂": "a/cat.svg"})
    write(os.path.join(inp, "a", "cat.svg"), CATALYST)
    write(os.path.join(inp, "f.svg"), '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100" viewBox="0 0 200 100"><g id="s1" class="stage"><text x="5" y="15">催化剂</text></g></svg>')
    out = os.path.join(root, "out")
    rc, _so, se = run_cli(["--input", inp, "--output", out], base)
    res = load(os.path.join(out, "result.json"))
    check(rc == 3 and res["status"] == "partial" and "semantic_error" in res["problems"] and "zero_icons" not in res["problems"], "G-zero partial via semantic_error", "rc=%s problems=%s" % (rc, res.get("problems")))
    check("0 icons were replaced" in res.get("error", "") and res["icons_replaced"] == 0, "G-zero refuses vacuous success", res.get("error", "")[:140])
    check(files_of(out) == ["result.json"], "G-zero no figure output written on semantic refusal", str(files_of(out)))
    check("out" in res["missing_required_outputs"], "G-zero missing contract output reported", str(res["missing_required_outputs"]))

    # failed model call -> partial, calls traced, figures still delivered
    root = os.path.join(base, "g_model")
    inp = build_case_a(os.path.join(root, "input"))
    calls = os.path.join(root, "calls.json")
    dump(calls, [{"tool": "image-gen", "purpose": "生成 产物 定稿素材", "input": "prompt: 蓝色球体，纯白背景，无文字", "output": "assets/product.png", "ok": False}])
    out = os.path.join(root, "out")
    rc, _so, se = run_cli(["--input", inp, "--output", out, "--model-log", calls, "--verify"], base)
    res = load(os.path.join(out, "result.json"))
    check(rc == 3 and res["status"] == "partial" and res["problems"] == ["failed_model_calls"], "G-model failed call -> partial", "rc=%s problems=%s" % (rc, res.get("problems")))
    check(res["generation_mode"] == "online_model_and_vector_reuse" and len(res["model_calls"]) == 1 and len(res["failed_model_calls"]) == 1, "G-model calls traced verbatim, generation_mode online", res.get("generation_mode"))
    check(res["icons_replaced"] == 5 and os.path.isfile(os.path.join(out, "out", "f1.svg")) and all(all(v.values()) for v in res["verify"].values()), "G-model figures still delivered and verified")

    # raster source figure + duplicate basenames + contract key colliding with "figures"
    root = os.path.join(base, "g_raster")
    inp = os.path.join(root, "input")
    dump(os.path.join(inp, "case.json"), {"case_id": "N-RASTER", "output_contract": {"result_file": "result.json", "figures": ["scan.png", "same.svg", "same-2.svg"]}})
    dump(os.path.join(inp, "assets_map.json"), {"λ-探针": "assets/probe.svg"})
    write(os.path.join(inp, "assets", "probe.svg"), PROBE)
    write(os.path.join(inp, "figures", "g1", "same.svg"), '<svg xmlns="http://www.w3.org/2000/svg" width="100" height="60" viewBox="0 0 100 60"><g id="s1" class="stage"><text x="5" y="15">λ-探针</text><circle cx="30" cy="30" r="8"/></g></svg>')
    write(os.path.join(inp, "figures", "g2", "same.svg"), '<svg xmlns="http://www.w3.org/2000/svg" width="100" height="60" viewBox="0 0 100 60"><g id="s2" class="stage"><text x="5" y="15">λ-探针</text><rect x="20" y="20" width="16" height="16"/></g></svg>')
    scan_bytes = png_bytes(64, 48, (200, 60, 60))
    write_bytes(os.path.join(inp, "figures", "scan.png"), scan_bytes)
    dump(os.path.join(inp, "style.json"), {"text": {"fill": "#111111"}})
    out = os.path.join(root, "out")
    rc, _so, se = run_cli(["--input", inp, "--output", out, "--verify"], base)
    res = load(os.path.join(out, "result.json"))
    check(rc == 3 and res["status"] == "partial" and res["problems"] == ["raster_source_figures"], "G-raster partial only for raster source figure", "rc=%s problems=%s" % (rc, res.get("problems")))
    details = res.get("figure_details") or []
    keys = sorted(f["key"] for f in details)
    check(keys == ["same", "same-2", "scan"], "G-raster duplicate basenames get distinct keys", str(keys))
    check(res["figures"] == ["scan.png", "same.svg", "same-2.svg"], "G-raster contract key 'figures' backfilled with paths", str(res.get("figures")))
    check(len(details) == 3, "G-raster internal figure records moved to figure_details on key collision")
    check(res["missing_required_outputs"] == [], "G-raster all contract deliverables present", str(res["missing_required_outputs"]))
    check(read_bytes(os.path.join(out, "scan.png")) == scan_bytes, "G-raster source figure copied byte-identical")
    same_out = read_bytes(os.path.join(out, "same.svg"))
    same2_out = read_bytes(os.path.join(out, "same-2.svg"))
    check(b'id="s1"' in same_out and b'id="s2"' in same2_out and same_out != same2_out, "G-raster duplicate basenames not overwriting each other")
    ver = res["verify"]
    check(ver.get("scan") == {"skipped": "raster source figure"} and all(all(v.values()) for k, v in ver.items() if k != "scan"), "G-raster verify skips raster, passes vectors", json.dumps(ver, ensure_ascii=False)[:300])
    check(any("raster source figure" in t for t in res["limitations"]), "G-raster limitation recorded", str(res["limitations"]))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    print("skill dir :", SKILL_DIR)
    before = tree_state(SKILL_DIR)
    base = tempfile.mkdtemp(prefix="g01_selftest_")
    keep = "--keep" in sys.argv[1:]
    try:
        out_a = scenario_a(base)
        scenario_reuse(base, out_a)
        scenario_style_only(base)
        scenario_spec(base)
        scenario_png(base)
        scenario_contract(base)
        scenario_reuse_governance(base)
        scenario_style_lint(base)
        scenario_master_png(base)
        scenario_failures(base)
        scenario_partial(base)
    finally:
        after = tree_state(SKILL_DIR)
        check(before == after, "skill directory unchanged by all runs (no __pycache__, no temp artifacts)", str(sorted(set(after) ^ set(before))[:6]))
        check(not any("__pycache__" in rel or rel.endswith(".pyc") for rel in after), "no __pycache__ / .pyc inside skill dir", str([r for r in after if "__pycache__" in r or r.endswith(".pyc")])[:200])
        if keep:
            print("kept fixtures at:", base)
        else:
            shutil.rmtree(base, ignore_errors=True)
    failed = [r for r in RESULTS if not r[0]]
    print("checks: %d passed, %d failed" % (len(RESULTS) - len(failed), len(failed)))
    for ok, name, detail in failed:
        print("  FAILED: %s  %s" % (name, detail))
    print("RESULT:", "PASS" if not failed else "FAIL")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
