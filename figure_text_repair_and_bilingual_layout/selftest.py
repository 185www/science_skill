#!/usr/bin/env python3
"""Self-test for the scientific-label-repair skill (scripts/labels.py).

Standard library + Pillow only.  Every synthetic figure, mask, terms table and
output is created under tempfile.mkdtemp(); nothing is written into the skill
directory (verified at the end).  Run:

    PYTHONDONTWRITEBYTECODE=1 python -B selftest.py          # exit 0 = all checks pass
    PYTHONDONTWRITEBYTECODE=1 python -B selftest.py --keep   # keep temp dirs for inspection

Branches that need a CJK font or glyph coverage that this machine lacks are
reported as SKIP instead of being silently treated as passed.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
SCRIPTS = HERE / "scripts"
LABELS = SCRIPTS / "labels.py"
sys.path.insert(0, str(SCRIPTS))

from PIL import Image, ImageChops, ImageDraw, ImageFont  # noqa: E402
import font_resolve  # noqa: E402

try:
    import fontTools  # noqa: F401
    HAS_FONTTOOLS = True
except ImportError:
    HAS_FONTTOOLS = False

KEEP = "--keep" in sys.argv
TMP = []
STATS = {"ok": 0, "fail": 0, "skip": 0}
TEXT_FILL = (25, 35, 45)
ARROW_FILL = (200, 30, 30)


def check(cond, name, detail=""):
    if cond:
        STATS["ok"] += 1
        print("  ok   " + name)
    else:
        STATS["fail"] += 1
        print("  FAIL " + name + (" | " + str(detail)[:300] if detail != "" else ""))
    return bool(cond)


def skip(name, why):
    STATS["skip"] += 1
    print("  skip " + name + " | " + why)


def section(title):
    print("\n== " + title)


def first_font(names):
    for n in names:
        try:
            return n, font_resolve.resolve(n)
        except font_resolve.FontNotFound:
            pass
    return None, None


LATIN_NAME, LATIN_PATH = first_font(["DejaVuSans.ttf", "arial.ttf", "LiberationSans-Regular.ttf",
                                     "NotoSans-Regular.ttf", "FreeSans.ttf"])
CJK_NAME, CJK_PATH = first_font(["NotoSansCJK-Regular.ttc", "msyh.ttc", "simhei.ttf", "wqy-zenhei.ttc",
                                 "NotoSansSC-Regular.otf", "simsun.ttc", "NotoSansCJKsc-Regular.otf"])


def covers(text):
    if not LATIN_PATH:
        return False
    got = font_resolve.covers(LATIN_PATH, font_resolve.default_index(LATIN_PATH, text), text)
    return True if got is None else got


def required_cps(text):
    """Unique non-whitespace codepoints in first-seen order, as U+XXXX strings."""
    out = []
    for ch in text or "":
        if ch.isspace():
            continue
        cp = "U+%04X" % ord(ch)
        if cp not in out:
            out.append(cp)
    return out


def stub_fonttools(case):
    """PYTHONPATH env that makes ``import fontTools`` raise ImportError."""
    stub = case.root / "stub" / "fontTools"
    stub.mkdir(parents=True, exist_ok=True)
    (stub / "__init__.py").write_text(
        "raise ImportError('No module named fontTools (simulated)')", encoding="utf8")
    return {"PYTHONPATH": str(case.root / "stub")}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def snapshot(root):
    out = {}
    for p in sorted(Path(root).rglob("*")):
        if p.is_file():
            out[p.relative_to(root).as_posix()] = sha(p)
    return out


def run(args, cwd=None, env_extra=None):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    env.update(env_extra or {})
    return subprocess.run([sys.executable, "-B", str(LABELS), *[str(a) for a in args]],
                          capture_output=True, text=True, cwd=cwd, env=env)


def maxdiff(a, b):
    d = ImageChops.difference(a.convert("RGBA"), b.convert("RGBA"))
    m = d.getchannel(0)
    for band in d.split()[1:]:
        m = ImageChops.lighter(m, band)
    return m


def outside_diff(orig, final, boxes):
    m = maxdiff(orig, final)
    for x, y, w, h in boxes:
        m.paste(0, (x, y, x + w, y + h))
    return m.getbbox()


class Case:
    """One synthetic case: figure + case.json + terms + font rules in a temp dir."""

    def __init__(self, tag, size=(640, 360), bg=(255, 255, 255), image_name="original.png", ext="PNG"):
        self.tag = tag
        self.root = Path(tempfile.mkdtemp(prefix="g04_selftest_%s_" % tag))
        TMP.append(self.root)
        self.inp = self.root / "in"; self.out = self.root / "out"
        self.inp.mkdir(); self.out.mkdir()
        self.image_name, self.ext = image_name, ext
        self.image = Image.new("RGB", size, bg)

    def text(self, s, xy, path=None, size=22, fill=TEXT_FILL):
        ImageDraw.Draw(self.image).text(xy, s, fill=fill, font=ImageFont.truetype(str(path or LATIN_PATH), size))
        return self

    def ink(self, region, bg=(255, 255, 255), tol=8):
        """Tight ink box [x, y, w, h] of whatever was drawn inside region."""
        c = self.image.crop(region)
        d = ImageChops.difference(c.convert("RGB"), Image.new("RGB", c.size, bg)).convert("L")
        bb = d.point(lambda p: 255 if p > tol else 0).getbbox()
        if not bb:
            return None
        return [region[0] + bb[0], region[1] + bb[1], bb[2] - bb[0], bb[3] - bb[1]]

    @staticmethod
    def padded(box, pad=6):
        return [box[0] - pad, box[1] - pad, box[2] + 2 * pad, box[3] + 2 * pad]

    def save(self):
        self.image.save(self.inp / self.image_name, self.ext)
        return self.inp / self.image_name

    def write_inputs(self, terms, rules=None, case=None, extra=None):
        base = {"font": LATIN_NAME, "size": 22, "min_size": 12, "max_lines": 2, "padding": 3,
                "color": "#14202A", "background": "#FFFFFF"}
        rule_data = dict(base, **(rules or {}))
        case_data = {"case_id": "selftest-" + self.tag, "output_contract":
                     {"figure": "figure.png", "labels_check": "labels_check.json"}}
        if case:
            case_data = case
            if "case_id" not in case_data:
                case_data["case_id"] = "selftest-case"
        self._dump("case.json", case_data)
        if rule_data is not None:
            self._dump("font_rules.json", rule_data)
        if terms is not None:
            self._dump("terms.json", terms)
        for name, val in (extra or {}).items():
            if isinstance(val, Image.Image):
                val.save(self.inp / name)
            elif isinstance(val, (bytes, bytearray)):
                (self.inp / name).write_bytes(bytes(val))
            elif isinstance(val, str):
                (self.inp / name).write_text(val, encoding="utf8")
            else:
                self._dump(name, val)
        return self

    def _dump(self, name, data):
        (self.inp / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")

    def run(self, *args, **kw):
        self.args = [a for a in args]
        return run(["--input", self.inp, "--output", self.out, *args], **kw)

    def verify(self, *extra):
        return run(["--input", self.inp, "--output", self.out, "--verify", *(extra or ())])

    def result(self):
        p = self.out / "result.json"
        return json.loads(p.read_text("utf8")) if p.is_file() else None

    def audit(self, name="labels_check.json"):
        p = self.out / name
        return json.loads(p.read_text("utf8")) if p.is_file() else None

    def figure(self, name="figure.png"):
        return Image.open(self.out / name).convert("RGBA")

    def original(self):
        return Image.open(self.inp / self.image_name).convert("RGBA")


# --------------------------------------------------------------------------- #
# scenarios
# --------------------------------------------------------------------------- #

def test_basic_english():
    section("A. English labels on a flat background: replace, replay, pixel domain")
    c = Case("english")
    c.text("Scale (mm)", (36, 36), size=22).text("Time (s)", (36, 96), size=22)
    b1, b2 = c.ink((0, 0, 300, 80)), c.ink((0, 80, 300, 150))
    c.save()
    boxes = [c.padded(b1), c.padded(b2)]
    terms = [{"id": "scale", "from": "Scale (mm)", "to": "Scale (µm)", "box": boxes[0]},
             {"id": "time", "from": "Time (s)", "to": "Time (min)", "box": boxes[1]}]
    c.write_inputs(terms)
    r = c.run()
    res, audit = c.result(), c.audit()
    check(r.returncode == 0, "edit exits 0", r.stderr)
    check(sorted(p.name for p in c.out.iterdir()) == ["figure.png", "labels_check.json", "result.json"],
          "only the three deliverables are written", sorted(p.name for p in c.out.iterdir()))
    check(res and res.get("status") == "success" and res.get("case_id") == "selftest-english"
          and res.get("figure") == "figure.png" and res.get("labels_check") == "labels_check.json",
          "result.json carries case_id, status and contract file names", res)
    v = c.verify()
    check(v.returncode == 0, "verify exits 0 after edit", v.stderr)
    orig, final = c.original(), c.figure()
    check(final.size == orig.size, "figure keeps the canvas size")
    check(outside_diff(orig, final, boxes) is None, "zero RGB difference outside the approved boxes")
    check(all(maxdiff(orig, final).crop((x, y, x + w, y + h)).getbbox() for x, y, w, h in boxes),
          "each approved box actually changed")
    labels = audit["labels"] if audit else []
    check(len(labels) == 2 and [l["operation"] for l in labels] == ["replace", "replace"], "two replace rows", labels)
    check(all(l["to"] == t["to"] and l["codepoints"] == ["U+%04X" % ord(ch) for ch in t["to"]]
              for l, t in zip(labels, terms)), "approved text and codepoints recorded verbatim")
    check(all(l.get("glyph_coverage", {}).get("required") == required_cps(l["to"])
              and l["glyph_coverage"].get("missing") == []
              and l["glyph_coverage"].get("font") == Path(LATIN_PATH).name
              and l["glyph_coverage"].get("font_index") == 0
              and l["glyph_coverage"].get("method") in ("cmap", "pillow_probe")
              for l in labels),
          "each row records required codepoints, resolved font and no missing glyphs",
          [l.get("glyph_coverage") for l in labels])
    gc = (audit or {}).get("glyph_coverage") or {}
    check(gc.get("labels_checked") == 2 and gc.get("missing_codepoints") == []
          and gc.get("fonts") == [{"font": Path(LATIN_PATH).name, "font_index": 0}]
          and gc.get("fonttools_available") is HAS_FONTTOOLS,
          "audit summarises glyph coverage (fonts, union of codepoints, missing=[])", gc)
    check(all(isinstance(l["font_size"], int) and 12 <= l["font_size"] <= 22 for l in labels),
          "font size stays inside [min_size, size]", [(l["id"], l["font_size"]) for l in labels])
    check(all(l["alignment"] and l["ink_box"] and l["changed_pixels"] > 0 for l in labels),
          "alignment, ink box and changed pixel count recorded")
    check(all("".join(x["line"] for x in l["lines"]) == l["to"].replace("\n", "") for l in labels),
          "rendered lines concatenate back to the approved text", [l["lines"] for l in labels])
    check(all(isinstance(l.get("warnings"), list) and isinstance(l.get("reason"), (str, type(None)))
              for l in labels), "each row carries warnings and reason fields")
    check(audit.get("outside_changed_pixels") == 0 and audit.get("status") == "success"
          and audit.get("mode") == "offline" and audit.get("pending_labels") == [],
          "audit records outside_changed_pixels=0, mode=offline, status=success", audit and audit.get("checks"))
    check("status=success" in r.stdout, "stdout prints a one-line summary", r.stdout)
    return c


def test_science_symbols():
    section("B. Scientific symbols, left alignment and descenders")
    need = "CO₂ flux (µmol m⁻² s⁻¹)"
    if not LATIN_PATH:
        skip("science symbols", "no Latin TrueType font on this machine")
        return None
    if not (covers(need) and covers("ΔT = −2.50 °C")):
        skip("science symbols", "%s / %s lack subscript or minus glyphs" % (LATIN_NAME, "DejaVuSans"))
        return None
    c = Case("symbols")
    c.text("CO₂ flux (µmol m⁻² s⁻¹)", (40, 40), size=20).text("ΔT = −2.5 °C", (40, 110), size=20)
    b1, b2 = c.ink((0, 0, 400, 90)), c.ink((0, 90, 300, 160))
    c.save()
    boxes = [c.padded(b1), c.padded(b2)]
    terms = [{"id": "flux", "from": "CO₂ flux (µmol m⁻² s⁻¹)", "to": "CO₂ flux (µmol m⁻² s⁻¹)", "box": boxes[0]},
             {"id": "dt", "from": "ΔT = −2.5 °C", "to": "ΔT = −2.50 °C", "box": boxes[1]}]
    c.write_inputs(terms)
    r = c.run()
    res, audit = c.result(), c.audit()
    check(r.returncode == 0, "edit exits 0", r.stderr)
    check(c.verify().returncode == 0, "verify exits 0")
    check(audit is not None and audit["status"] == "success", "status success")
    orig, final = c.original(), c.figure()
    check(outside_diff(orig, final, boxes) is None, "zero difference outside the two boxes")
    rows = audit["labels"] if audit else []
    check(all(r["operation"] == "replace" for r in rows), "both labels replaced", rows)
    check(rows and rows[0]["alignment"]["vertical"] == "original_baseline"
          and rows[0]["alignment"]["horizontal"] == "center", "single line keeps the old baseline", rows and rows[0]["alignment"])
    check(rows and rows[1]["alignment"]["horizontal"] == "center", "second label centred horizontally")
    check(all(not any(ch == "\u0302" for ch in r["to"]) for r in rows), "subscripts kept as Unicode, not TeX")
    return c


def test_bilingual_and_delete():
    section("C. Bilingual zh/en labels, CJK face index and authorised deletion")
    if not (CJK_PATH and CJK_NAME):
        skip("bilingual CJK", "no CJK TrueType font found on this machine")
        return None
    c = Case("bilingual")
    c.text("入口", (40, 40), path=CJK_PATH, size=22).text("出口", (40, 120), path=CJK_PATH, size=22)
    c.text("OBSOLETE", (40, 200), path=LATIN_PATH, size=22)
    b1, b2, b3 = c.ink((0, 0, 200, 100)), c.ink((0, 100, 200, 180)), c.ink((0, 180, 300, 260))
    c.save()
    boxes = [[b1[0] - 6, b1[1] - 6, 96, 70], c.padded(b2, 8), c.padded(b3, 6)]
    terms = [{"id": "inlet", "lang": "bilingual", "zh": "入口", "en": "Inlet port", "from": "入口", "box": boxes[0]},
             {"id": "outlet", "to": "出口 (outlet)", "box": boxes[1]},
             {"id": "obsolete", "to": "", "allow_empty": True, "box": boxes[2]}]
    c.write_inputs(terms, rules={"font": CJK_NAME, "size": 24, "min_size": 14, "max_lines": 3})
    r = c.run()
    res, audit = c.result(), c.audit()
    check(r.returncode == 0, "edit exits 0", r.stderr)
    check(c.verify().returncode == 0, "verify exits 0")
    check(res and res.get("status") == "success", "status success", res)
    rows = {x["id"]: x for x in (audit or {}).get("labels", [])}
    check(rows.get("inlet", {}).get("to") == "入口\nInlet port" and rows["inlet"]["operation"] == "replace",
          "bilingual target is zh line + en line", rows.get("inlet", {}).get("to"))
    want_index = font_resolve.default_index(CJK_PATH, "入口", None)
    check(rows.get("inlet", {}).get("font_index") == want_index,
          "font_index matches default_index for CJK text (%s)" % want_index, rows.get("inlet", {}).get("font_index"))
    cov = rows.get("inlet", {}).get("glyph_coverage") or {}
    check(cov.get("required") == required_cps("入口\nInlet port") and cov.get("missing") == []
          and cov.get("font_index") == want_index and cov.get("font") == Path(CJK_PATH).name
          and cov.get("method") in ("cmap", "pillow_probe"),
          "bilingual row records glyph coverage against the CJK face index", cov)
    check("".join(x["line"] for x in rows["outlet"]["lines"]) == "出口 (outlet)"
          and "".join(x["line"] for x in rows["inlet"]["lines"]) == "入口Inlet port",
          "wrapped bilingual lines keep every character in order",
          (rows["outlet"]["lines"], rows["inlet"]["lines"]))
    check(rows.get("obsolete", {}).get("operation") == "delete" and rows["obsolete"]["font_size"] is None
          and rows["obsolete"]["ink_box"] is None, "deletion row has operation=delete, no font size, no ink",
          rows.get("obsolete"))
    orig, final = c.original(), c.figure()
    check(outside_diff(orig, final, boxes) is None, "zero difference outside the three boxes")
    x, y, w, h = boxes[2]
    left = final.crop((x, y, x + w, y + h)).convert("RGB").getcolors(1 << 20)
    check(left == [(w * h, (255, 255, 255))], "deleted box is pure background", left[:3] if left else left)
    if CJK_NAME.lower().endswith((".ttc", ".otc")):
        faces = font_resolve.ttc_faces(CJK_PATH)
        print("       (CJK collection faces: %s)" % (faces or "metadata unavailable (fontTools missing)"))
    return c


def test_rotation():
    section("D. Vertical (rotation=90) label")
    c = Case("rotation")
    w, h = 30, 170
    lay = Image.new("RGBA", (h, w), (0, 0, 0, 0))
    ImageDraw.Draw(lay).text((6, 4), "Height (m)", fill=TEXT_FILL, font=ImageFont.truetype(str(LATIN_PATH), 18))
    rot = lay.rotate(90, expand=True)
    c.image.paste(rot, (10, 40), rot)
    c.text("Flow", (300, 60), size=20)
    c.save()
    boxes = [[10, 40, 30, 170], [290, 50, 110, 44]]
    terms = [{"id": "yaxis", "from": "Height (m)", "to": "Height (cm)", "box": boxes[0], "style": {"rotation": 90}},
             {"id": "flow", "from": "Flow", "to": "Flow rate", "box": boxes[1]}]
    c.write_inputs(terms, rules={"size": 20, "min_size": 10})
    r = c.run()
    audit = c.audit()
    check(r.returncode == 0, "edit exits 0", r.stderr)
    check(c.verify().returncode == 0, "verify exits 0", c.verify().stderr)
    rows = {x["id"]: x for x in (audit or {}).get("labels", [])}
    check(rows.get("yaxis", {}).get("alignment", {}).get("rotation") == 90
          and rows["yaxis"]["alignment"]["horizontal"] == "flow_center",
          "rotation recorded and old block centre used along the text flow", rows.get("yaxis", {}).get("alignment"))
    ib = rows.get("yaxis", {}).get("ink_box")
    bw, bh = boxes[0][2], boxes[0][3]
    check(ib and 0 <= ib[0] < ib[2] <= bw and 0 <= ib[1] < ib[3] <= bh,
          "rotated ink box (box-relative) stays inside its box", ib)
    orig, final = c.original(), c.figure()
    check(outside_diff(orig, final, boxes) is None, "zero difference outside the boxes")
    x, y, w, h = boxes[0]
    check(maxdiff(orig, final).crop((x, y, x + w, y + h)).getbbox() is not None, "rotated label was redrawn")
    return c


def test_mask_arrow():
    section("E. Mask next to an arrow: layout inside the writable region, arrow untouched")
    c = Case("mask")
    c.text("Inlet", (40, 60), size=22)
    d = ImageDraw.Draw(c.image)
    d.line((150, 20, 150, 140), fill=ARROW_FILL, width=4)
    d.polygon([(150, 140), (143, 124), (157, 124)], fill=ARROW_FILL)
    box = [30, 50, 150, 40]          # old label plus the arrow shaft at box x = 120
    mask = Image.new("L", (box[2], box[3]), 255)
    ImageDraw.Draw(mask).rectangle((150 - box[0] - 6, 0, box[2], box[3]), fill=0)
    c.save()
    c.write_inputs([{"id": "inlet", "from": "Inlet", "to": "Inlet port", "box": box, "mask": "mask_inlet.png"}],
                   extra={"mask_inlet.png": mask})
    r = c.run()
    audit = c.audit()
    check(r.returncode == 0, "edit exits 0 (mask does not cut the approved text)", r.stderr)
    check(c.verify().returncode == 0, "verify exits 0", c.verify().stderr)
    row = ((audit or {}).get("labels") or [{}])[0]
    check(row.get("masked") is True and row.get("operation") == "replace", "row flagged masked", row.get("masked"))
    orig, final = c.original(), c.figure()
    m = maxdiff(orig, final)
    arrow = (box[0] + 114, box[1], box[0] + box[2], box[1] + box[3])
    check(m.crop(arrow).getbbox() is None, "arrow columns inside the box are bit-identical to the source", arrow)
    check(outside_diff(orig, final, [box]) is None, "zero difference outside the box")
    ib = row.get("ink_box")
    check(ib and ib[0] >= 3 and ib[2] <= 114, "new text ink stays inside the writable region (box-relative)", ib)
    # a mask with a protected band in the middle: the text cannot be placed without crossing it
    c2 = Case("maskcut")
    c2.text("Inlet", (40, 60), size=22)
    c2.save()
    band = Image.new("L", (150, 40), 255)
    ImageDraw.Draw(band).rectangle((60, 0, 100, 40), fill=0)
    c2.write_inputs([{"id": "inlet", "from": "Inlet", "to": "Inlet port", "box": [30, 50, 150, 40], "mask": "m.png"}],
                    extra={"m.png": band})
    r2 = c2.run()
    a2 = c2.audit()
    check(r2.returncode == 0 and a2 and a2["status"] == "partial"
          and a2["labels"][0]["operation"] == "kept" and "mask would cut" in (a2["labels"][0].get("reason") or ""),
          "mask that would cut the text keeps the label unchanged and reports partial",
          (r2.returncode, a2 and a2["labels"][0].get("reason")))
    check(outside_diff(c2.original(), c2.figure(), [[30, 50, 150, 40]]) is None and
          maxdiff(c2.original(), c2.figure()).getbbox() is None, "kept label leaves the figure bit-identical")
    r3 = run(["--input", c2.inp, "--output", c2.out, "--strict"])
    check(r3.returncode == 2 and (c2.result() or {}).get("status") == "fail",
          "--strict turns the same label into a hard failure (exit 2, status fail)", r3.stderr)
    return c


def test_background_and_texture():
    section("F. background='auto', textured boxes and the flat-overwrite warning")
    import random
    c = Case("autobg", bg=(242, 244, 246))
    c.text("Flow (L/min)", (40, 40), size=20)
    c.save()
    c.write_inputs([{"id": "a", "to": "Flow (mL/min)", "box": [30, 30, 150, 40]}],
                   rules={"background": "auto"})
    r = c.run()
    check(r.returncode == 0 and (c.result() or {}).get("status") == "success", "auto background on a uniform box succeeds", r.stderr)
    fin = c.figure().convert("RGB")
    check(fin.getpixel((32, 32)) == (242, 244, 246) and fin.getpixel((170, 60)) == (242, 244, 246),
          "overwritten area uses the sampled background colour", (fin.getpixel((32, 32)), fin.getpixel((170, 60))))

    tex = Case("texture")
    rnd = random.Random(7)
    px = tex.image.load()
    for y in range(tex.image.height):
        for x in range(tex.image.width):
            v = 195 + rnd.randint(0, 60)
            px[x, y] = (v, v, v)
    tex.save()
    box = [30, 30, 150, 40]
    tex.write_inputs([{"id": "a", "to": "Flow", "box": box}], rules={"background": "auto"})
    r = tex.run()
    audit = tex.audit()
    check(r.returncode == 0 and audit and audit["status"] == "partial" and audit["labels"][0]["operation"] == "kept",
          "auto refuses a textured box: label kept, status partial", (r.returncode, audit and audit["status"]))
    check("non-uniform" in (audit["labels"][0].get("reason") or ""), "reason names the non-uniform edge",
          audit and audit["labels"][0].get("reason"))
    check(maxdiff(tex.original(), tex.figure()).getbbox() is None, "refused label leaves every pixel unchanged")
    r = run(["--input", tex.inp, "--output", tex.out, "--strict"])
    check(r.returncode == 2 and (tex.result() or {}).get("status") == "fail", "--strict refuses it with exit 2", r.stderr)

    rnd = random.Random(7)
    tex2 = Case("flatwarn")
    px = tex2.image.load()
    for y in range(tex2.image.height):
        for x in range(tex2.image.width):
            v = 195 + rnd.randint(0, 60)
            px[x, y] = (v, v, v)
    tex2.save()
    tex2.write_inputs([{"id": "a", "to": "Flow", "box": box}], rules={"background": "#F0F0F0"})
    r = tex2.run()
    audit = tex2.audit()
    check(r.returncode == 0 and audit and audit["status"] == "success"
          and any("non-uniform" in x for x in audit["limitations"]),
          "flat colour on a textured box runs but warns in limitations", audit and audit["limitations"])
    return c


def test_clean_plate():
    section("G. Clean-plate mode (--clean/--model/--model-meta) and provenance")
    c = Case("clean")
    c.text("Inlet", (40, 40), size=20)
    c.save()
    plate = Image.new("RGB", c.image.size, (255, 255, 255))
    args = ["--clean", "clean.png", "--model", "local-inpaint-test"]
    c.write_inputs([{"id": "a", "from": "Inlet", "to": "Inlet port", "box": [30, 30, 150, 42]}],
                   extra={"clean.png": plate})
    r = c.run(*args)
    audit = c.audit()
    check(r.returncode == 0, "clean plate + model exits 0", r.stderr)
    check(audit and audit["mode"] == "model_background" and audit["status"] == "success", "mode=model_background")
    check(audit and audit["model_provenance"]["provenance_verified"] is False
          and any("receipt" in x for x in audit["limitations"]), "no receipt: provenance_verified=false + limitation")
    check(c.verify(*args).returncode == 0, "verify with the same flags exits 0", c.verify(*args).stderr)
    meta = json.dumps({"tool": "local-inpaint-test", "request_id": "req-0001"})
    r = c.run(*args, "--model-meta", meta)
    audit = c.audit()
    check(r.returncode == 0 and audit["model_provenance"]["provenance_verified"] is True
          and audit["model_provenance"]["meta"]["request_id"] == "req-0001",
          "receipt metadata is recorded verbatim", audit and audit["model_provenance"])
    check(c.verify(*args, "--model-meta", meta).returncode == 0, "verify with the receipt exits 0")
    bad = c.run(*args, "--model-meta", "{not json")
    check(bad.returncode == 2 and "--model-meta" in bad.stderr, "malformed --model-meta is rejected with a clear message", bad.stderr)
    r = run(["--input", c.inp, "--output", c.out, "--clean", c.inp / "clean.png"])
    check(r.returncode == 2 and "model" in r.stderr, "--clean without --model is rejected", r.stderr)
    return c


def test_pending_and_partial():
    section("H. Pending / unfittable labels: kept pixels, partial status, verify")
    c = Case("partial")
    c.text("Inlet", (40, 40), size=22).text("Outlet", (40, 120), size=22)
    b1 = c.ink((0, 0, 300, 90))
    c.save()
    tiny = c.ink((0, 100, 300, 170))
    terms = [{"id": "ok", "from": "Inlet", "to": "Inlet port", "box": [b1[0] - 6, b1[1] - 6, 130, 46]},
             {"id": "notrans", "pending": True, "reason": "no approved translation supplied", "box": [220, 110, 150, 44]},
             {"id": "noident", "status": "unresolved", "reason": "label could not be located"},
             {"id": "toosmall", "from": "Outlet", "to": "Outlet (filtered)", "box": tiny}]
    c.write_inputs(terms)
    r = c.run()
    res, audit = c.result(), c.audit()
    check(r.returncode == 0, "edit exits 0 with pending labels", r.stderr)
    check(res and res.get("status") == "partial" and res.get("pending_labels") == ["notrans", "noident", "toosmall"],
          "status=partial and pending_labels listed", res and (res.get("status"), res.get("pending_labels")))
    rows = {x["id"]: x for x in (audit or {}).get("labels", [])}
    check(rows["ok"]["operation"] == "replace" and rows["ok"]["changed_pixels"] > 0, "the good label is still replaced")
    check(all(rows[k]["operation"] == "kept" and rows[k]["pending"] is True and rows[k]["changed_pixels"] == 0
              and rows[k]["font_size"] is None for k in ("notrans", "noident", "toosmall")),
          "kept rows: operation=kept, pending, zero changed pixels", {k: rows[k]["operation"] for k in rows})
    check(rows["notrans"]["reason"] == "no approved translation supplied"
          and "exceeds permitted" in rows["toosmall"]["reason"], "reasons are preserved / explained",
          (rows["notrans"]["reason"], rows["toosmall"]["reason"]))
    orig, final = c.original(), c.figure()
    m = maxdiff(orig, final)
    check(m.crop((220, 110, 370, 154)).getbbox() is None, "pending label box is bit-identical to the source")
    check(m.crop(tuple(tiny[:2]) + (tiny[0] + tiny[2], tiny[1] + tiny[3])).getbbox() is None,
          "unfittable label box is bit-identical to the source")
    check(outside_diff(orig, final, [[b1[0] - 6, b1[1] - 6, 130, 46]]) is None,
          "nothing changed outside the one rendered box")
    check(any("pending labels kept unchanged" in x for x in audit["limitations"]), "limitations list pending ids")
    check("pending labels kept unchanged: notrans, noident, toosmall" in r.stdout, "stdout lists pending ids", r.stdout)
    v = c.verify()
    check(v.returncode == 0, "verify replays the partial result", v.stderr)

    c2 = Case("partial2")
    c2.text("Inlet", (40, 40), size=22)
    c2.save()
    c2.write_inputs([{"id": "a", "pending": True, "reason": "x"}],
                    case={"success_status": "done", "partial_status": "incomplete",
                          "output_contract": {"figure": "figure.png", "labels_check": "labels_check.json"}})
    r = c2.run()
    check(r.returncode == 0 and (c2.result() or {}).get("status") == "incomplete",
          "case-specific partial_status is honoured", c2.result())
    return c


def test_failures():
    section("I. Hard failures: exit 2, status=fail, no fabricated figure")
    # unknown font
    c = Case("badfont"); c.text("Inlet", (40, 40), size=20); c.save()
    c.write_inputs([{"id": "a", "to": "Inlet port", "box": [30, 30, 150, 42]}], rules={"font": "NoSuchFont-XYZ.ttf"})
    r = c.run()
    check(r.returncode == 2 and (c.result() or {}).get("status") == "fail"
          and sorted(p.name for p in c.out.iterdir()) == ["result.json"], "unknown font: exit 2, fail result, no figure", r.stderr)
    check("NoSuchFont-XYZ" in (c.result() or {}).get("limitations", [""])[0], "failure reason names the font",
          c.result() and c.result().get("limitations"))

    # missing translation for a bilingual label
    c = Case("notrans"); c.text("Inlet", (40, 40), size=20); c.save()
    c.write_inputs([{"id": "a", "lang": "bilingual", "zh": "入口", "box": [30, 30, 150, 42]}])
    r = c.run()
    check(r.returncode == 2 and "missing en" in r.stderr and "label a" in r.stderr,
          "bilingual without en: exit 2 and the message names label and language", r.stderr)

    # missing glyph with the strictest policy
    c = Case("glyph"); c.text("Inlet", (40, 40), size=20); c.save()
    c.write_inputs([{"id": "a", "to": "入口", "box": [30, 30, 150, 42]}], rules={"font": LATIN_NAME})
    r = c.run("--strict")
    check(r.returncode == 2 and "missing glyph" in r.stderr and (c.result() or {}).get("status") == "fail",
          "--strict + missing glyph: exit 2, status fail", r.stderr)
    r2 = c.run()
    a2 = c.audit()
    check(r2.returncode == 0 and a2 and a2["status"] == "partial" and a2["labels"][0]["operation"] == "kept",
          "default policy + missing glyph: kept, partial", (r2.returncode, a2 and a2["status"]))

    # structural errors
    c = Case("structure"); c.text("Inlet", (40, 40), size=20); c.save()
    for tag, terms, needle in [
        ("box with 3 numbers", [{"id": "a", "to": "X", "box": [30, 30, 150]}], "four pixel integers"),
        ("box outside canvas", [{"id": "a", "to": "X", "box": [600, 300, 150, 42]}], "outside canvas"),
        ("overlapping boxes", [{"id": "a", "to": "X", "box": [30, 30, 150, 42]},
                               {"id": "b", "to": "Y", "box": [100, 30, 150, 42]}], "overlaps"),
        ("duplicate id", [{"id": "a", "to": "X", "box": [30, 30, 100, 42]},
                          {"id": "a", "to": "Y", "box": [200, 30, 100, 42]}], "duplicate id"),
        ("blank target without allow_empty", [{"id": "a", "to": "", "box": [30, 30, 150, 42]}], "blank target"),
    ]:
        c.write_inputs(terms)
        r = c.run()
        check(r.returncode == 2 and needle in r.stderr and (c.result() or {}).get("status") == "fail"
              and not (c.out / "figure.png").exists(), "rejects %s" % tag, r.stderr.strip()[:160])

    c.write_inputs([{"id": "a", "to": "X", "box": [30, 30, 150, 42]}], rules={"protected": [[0, 0, 60, 60]]})
    check(c.run().returncode == 2, "box overlapping a protected rect is rejected")

    # contract problems
    c.write_inputs([{"id": "a", "to": "X", "box": [30, 30, 150, 42]}],
                   case={"case_id": "x", "output_contract": {"figure": "figure.png", "labels_check": "labels_check.json",
                                                              "notes": {"required": True}}})
    r = c.run()
    check(r.returncode == 2 and "unmapped contract key notes" in r.stderr, "unmapped required contract key: exit 2", r.stderr)
    c.write_inputs([{"id": "a", "to": "X", "box": [30, 30, 150, 42]}],
                   case={"case_id": "x", "output_contract": {"figure": "../evil.png", "labels_check": "labels_check.json"}})
    r = c.run()
    check(r.returncode == 2 and "invalid output path" in r.stderr, "path traversal in contract is rejected", r.stderr)
    c.write_inputs([{"id": "a", "to": "X", "box": [30, 30, 150, 42]}],
                   extra={"case.json": {"output_contract": {"figure": "figure.png", "labels_check": "labels_check.json"}}})
    r = c.run()
    check(r.returncode == 2 and "case_id" in r.stderr and sorted(p.name for p in c.out.iterdir()) == ["result.json"],
          "missing case_id is rejected before any figure or audit is written", r.stderr)
    c.write_inputs([])
    r = c.run()
    check(r.returncode == 2 and "non-empty" in r.stderr, "empty terms table is rejected", r.stderr)
    c.write_inputs([{"id": "a", "to": "X", "box": [30, 30, 150, 42]}])
    (c.inp / "terms.json").unlink(missing_ok=True)
    r = c.run()
    check(r.returncode == 2 and "--terms" in r.stderr, "missing terms table points at --terms", r.stderr)

    # bad inputs
    c = Case("badimg"); c.save(); c.write_inputs([{"id": "a", "to": "X", "box": [30, 30, 150, 42]}])
    (c.inp / "original.png").write_bytes((c.inp / "original.png").read_bytes()[:60])
    r = c.run()
    check(r.returncode == 2 and (c.result() or {}).get("status") == "fail" and "Traceback" not in r.stderr,
          "truncated PNG: exit 2, fail result", r.stderr)
    check(str(c.root) not in json.dumps(c.result() or {}), "failure limitations do not leak absolute temp paths",
          c.result() and c.result().get("limitations"))

    c = Case("noimg"); c.save(); c.write_inputs([{"id": "a", "to": "X", "box": [30, 30, 150, 42]}])
    (c.inp / "original.png").unlink()
    check(c.run().returncode == 2 and "--source" in c.run().stderr, "missing figure suggests --source")
    r = run(["--input", c.inp, "--output", c.inp])
    check(r.returncode == 2 and "separate" in r.stderr, "input == output is rejected", r.stderr)
    r = run(["--input", c.inp, "--output", c.inp / "sub"])
    check(r.returncode == 2, "output inside input is rejected", r.stderr)
    return None


def test_probe():
    section("J. --probe diagnostics")
    c = Case("probe", size=(800, 500))
    c.text("Inlet", (40, 40), size=20)
    c.save()
    r = c.run("--probe")
    diag = json.loads((c.out / "probe.json").read_text("utf8")) if (c.out / "probe.json").is_file() else None
    check(r.returncode == 0 and diag is not None and (c.out / "grid.png").is_file(), "probe without case.json exits 0 and writes both files", r.stderr)
    check(diag and diag["size"] == [800, 500] and diag["mode"] == "RGB" and len(diag["sha256"]) == 64,
          "probe.json records size, mode, sha256", diag and {k: diag[k] for k in ("size", "mode")})
    check(diag and diag["grid"]["step_px"] % 25 == 0 and diag["grid"]["scale"] > 0 and diag["grid"]["file"] == "grid.png",
          "grid metadata: step is a multiple of 25 px", diag and diag["grid"])
    check(diag and (("ocr_candidates" in diag and diag.get("ocr") == "tesseract") or ("ocr_error" in diag)),
          "OCR is either reported or honestly recorded as ocr_error", diag and (diag.get("ocr"), diag.get("ocr_error")))
    g = Image.open(c.out / "grid.png")
    check(g.format == "PNG" and g.size == (800, 500), "grid.png is a readable PNG of the figure size", (g.format, g.size))
    r = c.run("--probe", c.inp / "original.png")
    check(r.returncode == 0 and (c.out / "probe.json").is_file(), "--probe with an explicit image path works", r.stderr)
    r = run(["--input", c.inp, "--output", c.out, "--probe", "nope.png"])
    check(r.returncode == 2 and "not found" in r.stderr, "missing probe image: exit 2", r.stderr)
    c2 = Case("probeonly")
    r = c2.run()
    check(r.returncode == 2 and "no case.json" in r.stderr, "no case.json and no --probe: exit 2", r.stderr)
    return c


def test_contract_and_extras():
    section("K. output_contract variants, extra outputs and input auto-discovery")
    c = Case("contract", image_name="plot_input.png")
    c.text("Inlet", (40, 40), size=22)
    c.save()
    c.write_inputs([{"id": "a", "from": "Inlet", "to": "Inlet port", "box": [30, 30, 150, 42]}],
                   case={"case_id": "contract-1", "figure": "plot_input.png",
                         "output_contract": {"image": {"path": "edited.png", "required": True},
                                             "labels_audit": "audit.json",
                                             "optional_note": {"required": False}}})
    r = c.run()
    res = c.result()
    check(r.returncode == 0 and (c.out / "edited.png").is_file() and (c.out / "audit.json").is_file(),
          "alias contract keys (image / labels_audit) map to the right files", (r.returncode, r.stderr))
    check(res and res.get("image") == "edited.png" and res.get("labels_audit") == "audit.json"
          and res.get("status") == "success", "result.json uses the contract's own key names", res)
    check(c.verify().returncode == 0, "verify exits 0 with alias keys", c.verify().stderr)

    c2 = Case("extras")
    c2.text("Inlet", (40, 40), size=22)
    c2.save()
    c2.write_inputs([{"id": "a", "to": "Inlet port", "box": [30, 30, 150, 42]}],
                    case={"case_id": "extras-1", "output_contract": {"figure": "figure.png", "labels_check": "labels_check.json",
                                                                     "notes": {"required": True}, "log": {"required": True}}})
    extra = json.dumps({"notes": {"inline": True, "value": "reviewed locally"},
                        "log": {"path": "log.json", "value": {"steps": 1}}})
    r = c2.run("--extra-outputs", extra)
    res = c2.result()
    check(r.returncode == 0 and res and res.get("notes") == "reviewed locally" and res.get("log") == "log.json"
          and (c2.out / "log.json").is_file(), "extra contract keys: inline value + mapped file", (r.stderr, res))
    check(c2.verify("--extra-outputs", extra).returncode == 0, "verify checks the extra outputs", c2.verify("--extra-outputs", extra).stderr)
    log = json.loads((c2.out / "log.json").read_text("utf8"))
    check(log.get("value") == {"steps": 1} and log.get("contract_key") == "log", "mapped file carries the value and hashes", log)

    c3 = Case("ambiguous", image_name="plot.png")
    c3.text("Inlet", (40, 40), size=22)
    c3.save()
    Image.new("RGB", (40, 40), (1, 2, 3)).save(c3.inp / "other.png")
    c3.write_inputs([{"id": "a", "to": "Inlet port", "box": [30, 30, 150, 42]}])
    r = c3.run()
    check(r.returncode == 2 and "--source" in r.stderr, "two candidate images without a hint: exit 2 asking for --source", r.stderr)
    r = c3.run("--source", c3.inp / "plot.png")
    check(r.returncode == 0 and (c3.result() or {}).get("status") == "success", "--source disambiguates", r.stderr)
    check(c3.verify("--source", c3.inp / "plot.png").returncode == 0, "verify with --source exits 0")
    return c


def test_determinism_and_tamper():
    section("L. Determinism, cwd independence, tamper detection")
    c = Case("determinism")
    c.text("Inlet", (40, 40), size=22).text("Outlet", (40, 120), size=22)
    c.save()
    c.write_inputs([{"id": "a", "from": "Inlet", "to": "Inlet port", "box": [30, 30, 150, 42]},
                    {"id": "b", "from": "Outlet", "to": "Outlet tube", "box": [30, 110, 150, 42]}])
    out2 = c.root / "out2"; out3 = c.root / "out3"
    r1 = c.run()
    r2 = run(["--input", c.inp, "--output", out2])
    r3 = run(["--input", c.inp, "--output", out3], cwd=tempfile.gettempdir())
    names = ("figure.png", "labels_check.json", "result.json")
    check(r1.returncode == r2.returncode == r3.returncode == 0, "three runs exit 0", (r1.returncode, r2.returncode, r3.returncode))
    check(all((c.out / n).read_bytes() == (out2 / n).read_bytes() for n in names),
          "two output dirs: figure, audit and result are byte-identical")
    check(all((c.out / n).read_bytes() == (out3 / n).read_bytes() for n in names),
          "different cwd: same bytes")
    h1 = sha(c.out / "figure.png")
    r4 = c.run()
    check(r4.returncode == 0 and sha(c.out / "figure.png") == h1 and c.verify().returncode == 0,
          "re-run in place is idempotent and verifies")
    check(c.verify().returncode == 0, "verify exits 0")

    orig_bytes = (c.out / "figure.png").read_bytes()
    tampered = bytearray(orig_bytes); tampered[-30] ^= 0xFF
    (c.out / "figure.png").write_bytes(bytes(tampered))
    v = c.verify()
    res = c.result()
    check(v.returncode == 2 and res and res.get("status") == "fail" and res.get("stage") == "verify",
          "tampered figure: verify exits 2 and result.json no longer claims success", (v.returncode, res and res.get("status")))
    (c.out / "figure.png").write_bytes(orig_bytes)
    c.run()
    a = c.audit()
    (c.out / "labels_check.json").write_text(json.dumps(dict(a, outside_changed_pixels=7)), encoding="utf8")
    check(c.verify().returncode == 2, "tampered audit is detected")
    c.run()
    a = c.audit() or {}
    g = dict(a.get("glyph_coverage") or {}, missing_codepoints=["U+0041"])
    (c.out / "labels_check.json").write_text(json.dumps(dict(a, glyph_coverage=g), ensure_ascii=False),
                                              encoding="utf8")
    v = c.verify()
    check(v.returncode == 2 and "glyph coverage mismatch" in v.stderr
          and (c.result() or {}).get("status") == "fail",
          "tampered glyph_coverage summary is detected and result.json is rewritten as fail",
          v.stderr.strip()[:160])
    c.run()
    empty = c.root / "empty"
    v = run(["--input", c.inp, "--output", empty, "--verify"])
    check(v.returncode == 2 and "run the edit step first" in v.stderr, "verify on an empty output dir explains what to do", v.stderr)
    return c


def test_language_aliases():
    section("N. Language-key aliases (中文/英文, zh_cn/en_us, 双语) and pending when a language is missing")
    if not (CJK_PATH and CJK_NAME):
        skip("language aliases", "no CJK TrueType font found on this machine")
        return None
    c = Case("aliases")
    c.text("入口", (40, 40), path=CJK_PATH, size=22).text("出口", (40, 140), path=CJK_PATH, size=22)
    c.text("Inlet", (320, 40), size=22).text("出口", (320, 140), path=CJK_PATH, size=22)
    b1 = c.ink((0, 0, 220, 110)); b2 = c.ink((0, 120, 220, 210))
    b3 = c.ink((280, 0, 520, 110)); b4 = c.ink((280, 120, 520, 210))
    c.save()
    boxes = [[b1[0] - 6, b1[1] - 6, 120, 68], c.padded(b2, 8),
             [b3[0] - 6, b3[1] - 6, 150, 46], [b4[0] - 6, b4[1] - 6, 120, 68]]
    terms = [{"id": "both", "中文": "入口", "英文": "Inlet port", "box": boxes[0]},
             {"id": "one", "中文": "出口", "box": boxes[1]},
             {"id": "en_alias", "lang": "en", "英文": "Inlet", "from": "Inlet", "box": boxes[2]},
             {"id": "lang_alias", "lang": "双语", "zh_cn": "出口", "en_us": "Outlet", "box": boxes[3]}]
    c.write_inputs(terms, rules={"font": CJK_NAME, "size": 24, "min_size": 14, "max_lines": 3})
    r = c.run()
    res, audit = c.result(), c.audit()
    rows = {x["id"]: x for x in (audit or {}).get("labels", [])}
    check(r.returncode == 0, "edit exits 0 with alias keys", r.stderr)
    check(res and res.get("status") == "partial" and res.get("pending_labels") == ["one"],
          "only the row missing a language is pending", res and (res.get("status"), res.get("pending_labels")))
    check(rows.get("both", {}).get("operation") == "replace"
          and rows["both"].get("to") == "入口\nInlet port",
          "中文/英文 without lang builds zh line + en line", rows.get("both", {}).get("to"))
    check(rows.get("lang_alias", {}).get("operation") == "replace"
          and rows["lang_alias"].get("to") == "出口\nOutlet",
          "lang:双语 with zh_cn/en_us aliases builds the bilingual target", rows.get("lang_alias", {}).get("to"))
    check(rows.get("en_alias", {}).get("operation") == "replace"
          and rows["en_alias"].get("to") == "Inlet",
          "single-language row reads the 英文 alias", rows.get("en_alias", {}).get("to"))
    one = rows.get("one", {})
    check(one.get("operation") == "kept" and one.get("pending") is True
          and "only zh" in (one.get("reason") or "") and "not specified" in (one.get("reason") or "")
          and one.get("changed_pixels") == 0,
          "row with only one language and no lang is kept unchanged, not guessed",
          (one.get("operation"), one.get("reason")))
    orig, final = c.original(), c.figure()
    m = maxdiff(orig, final)
    x, y, w, h = boxes[1]
    check(m.crop((x, y, x + w, y + h)).getbbox() is None, "pending-language box is bit-identical to the source")
    check(outside_diff(orig, final, boxes) is None, "zero difference outside the four boxes")
    top = (audit or {}).get("glyph_coverage") or {}
    check(top.get("missing_codepoints") == []
          and {"font": Path(CJK_PATH).name, "font_index": font_resolve.default_index(CJK_PATH, "入口", None)}
          in (top.get("fonts") or []),
          "audit glyph coverage lists the CJK face and no missing codepoints", top)
    check(c.verify().returncode == 0, "verify exits 0 with alias keys and a pending label", c.verify().stderr)

    c2 = Case("alias2")
    c2.text("入口", (40, 40), path=CJK_PATH, size=22)
    b = c2.ink((0, 0, 200, 100))
    c2.save()
    c2.write_inputs({"edits": [
        {"id": "zh", "lang": "zh", "中文": "入口", "from": "入口", "box": [b[0] - 6, b[1] - 6, 110, 46]},
        {"id": "en", "lang": "English", "english": "Inlet", "box": [220, 30, 140, 46]}]},
        rules={"font": CJK_NAME, "size": 24, "min_size": 14})
    r2 = c2.run()
    res2, a2 = c2.result(), c2.audit()
    rows2 = {x["id"]: x for x in (a2 or {}).get("labels", [])}
    check(r2.returncode == 0 and (res2 or {}).get("status") == "success"
          and rows2.get("zh", {}).get("to") == "入口" and rows2.get("zh", {}).get("operation") == "replace"
          and rows2.get("en", {}).get("to") == "Inlet" and rows2.get("en", {}).get("operation") == "replace",
          "wrapped {\"edits\": [...]} terms, lang:zh + 中文 alias and lang:English normalisation",
          (r2.returncode, r2.stderr, {k: v.get("to") for k, v in rows2.items()}))
    check(c2.verify().returncode == 0, "verify exits 0 with the wrapped terms table", c2.verify().stderr)
    return c


def test_fonttools_missing():
    section("O. fontTools unavailable: glyph coverage degrades to Pillow probe honestly")
    c = Case("noft")
    c.text("Inlet", (40, 40), size=22)
    c.save()
    c.write_inputs([{"id": "a", "from": "Inlet", "to": "Inlet port", "box": [30, 30, 160, 46]}])
    r = c.run(env_extra=stub_fonttools(c))
    audit = c.audit()
    row = ((audit or {}).get("labels") or [{}])[0]
    cov = row.get("glyph_coverage") or {}
    check(r.returncode == 0 and (c.result() or {}).get("status") == "success",
          "edit without fontTools exits 0", r.stderr)
    check(cov.get("method") == "pillow_probe" and cov.get("fonttools") is False
          and cov.get("missing") == [] and cov.get("required") == required_cps("Inlet port"),
          "row records pillow_probe coverage with no missing codepoints", cov)
    check("fontTools unavailable" in (cov.get("note") or ""),
          "coverage note states that fontTools was unavailable", cov.get("note"))
    top = (audit or {}).get("glyph_coverage") or {}
    check(top.get("methods") == ["pillow_probe"] and top.get("fonttools_available") is False
          and top.get("missing_codepoints") == [],
          "audit summary reports pillow_probe instead of a cmap check", top)

    c2 = Case("noftmissing")
    c2.text("Inlet", (40, 40), size=22)
    c2.save()
    c2.write_inputs([{"id": "a", "to": "入口", "box": [30, 30, 160, 46]}], rules={"font": LATIN_NAME})
    r2 = c2.run(env_extra=stub_fonttools(c2))
    a2 = c2.audit()
    row2 = ((a2 or {}).get("labels") or [{}])[0]
    cov2 = row2.get("glyph_coverage") or {}
    check(r2.returncode == 0 and a2 and a2.get("status") == "partial"
          and row2.get("operation") == "kept" and cov2.get("missing") == ["U+5165", "U+53E3"]
          and cov2.get("method") == "pillow_probe",
          "missing glyphs are still listed without fontTools", (row2.get("operation"), cov2))
    return c


def test_post_export_tamper():
    section("P. Post-export figure edit: --verify exits 2 and rewrites result.json as fail")
    c = Case("postexport")
    c.text("Inlet", (40, 40), size=22).text("Outlet", (40, 120), size=22)
    c.save()
    c.write_inputs([{"id": "a", "from": "Inlet", "to": "Inlet port", "box": [30, 30, 150, 42]},
                    {"id": "b", "from": "Outlet", "to": "Outlet tube", "box": [30, 110, 150, 42]}])
    r = c.run()
    check(r.returncode == 0 and (c.result() or {}).get("status") == "success" and c.verify().returncode == 0,
          "clean run edits and verifies", r.stderr)
    # valid PNG rewrite (not a corrupt byte flip): one pixel inside the first box
    img = c.figure()
    img.putpixel((70, 50), (255, 0, 255, 255))
    img.save(c.out / "figure.png", "PNG")
    v = c.verify()
    res = c.result()
    check(v.returncode == 2, "verify exits 2 after a valid-PNG edit of the exported figure", v.stderr)
    check(res is not None and res.get("status") == "fail" and res.get("stage") == "verify"
          and "success" not in json.dumps(res),
          "result.json is rewritten as status=fail, stage=verify", res)
    check("render mismatch" in v.stderr and (c.out / "labels_check.json").is_file(),
          "the failure names the changed box and leaves the audit file in place", v.stderr.strip()[:200])
    c.run()
    check(c.verify().returncode == 0, "re-running the edit restores success and verifies")
    return c


def test_pillow_missing():
    section("M. Missing Pillow degrades with a clear message (no traceback)")
    c = Case("nopil")
    c.text("Inlet", (40, 40), size=22)
    c.save()
    c.write_inputs([{"id": "a", "to": "Inlet port", "box": [30, 30, 150, 42]}])
    stub = c.root / "stub" / "PIL"
    stub.mkdir(parents=True)
    (stub / "__init__.py").write_text("raise ImportError('No module named PIL (simulated)')", encoding="utf8")
    r = run(["--input", c.inp, "--output", c.out], env_extra={"PYTHONPATH": str(c.root / "stub")})
    check(r.returncode == 2 and "Pillow" in r.stderr and "Traceback" not in r.stderr,
          "Pillow missing: exit 2 with install hint", r.stderr[:200])
    return c


def test_skill_directory():
    section("Z. Skill directory hygiene (checked after all scenarios)")
    files = sorted(p for p in HERE.rglob("*") if p.is_file())
    rel = [p.relative_to(HERE).as_posix() for p in files]
    check(not any("__pycache__" in r or r.endswith(".pyc") for r in rel), "no __pycache__ / .pyc in the skill dir", rel)
    binary = []
    for p in files:
        try:
            p.read_bytes().decode("utf8")
        except UnicodeDecodeError:
            binary.append(p.name)
    check(not binary, "every file in the skill dir is UTF-8 text", binary)
    check(len(files) <= 50, "file count <= 50 (%d)" % len(files), rel)
    big = [p.name for p in files if p.stat().st_size > 500 * 1024]
    check(not big, "no file over 500 KB", big)
    total = sum(p.stat().st_size for p in files)
    check(total <= 2 * 1024 * 1024, "total size <= 2 MB (%d bytes)" % total)


def main():
    print("skill dir : %s" % HERE)
    print("python    : %s ; Pillow %s" % (sys.version.split()[0], Image.__version__))
    print("latin font: %s (%s)" % (LATIN_NAME, LATIN_PATH))
    print("cjk font  : %s (%s)" % (CJK_NAME, CJK_PATH))
    if not LATIN_PATH:
        print("FATAL: no usable TrueType font found; cannot synthesise figures")
        return 2
    before = snapshot(HERE)
    test_basic_english()
    test_science_symbols()
    test_bilingual_and_delete()
    test_rotation()
    test_mask_arrow()
    test_background_and_texture()
    test_clean_plate()
    test_pending_and_partial()
    test_failures()
    test_probe()
    test_contract_and_extras()
    test_determinism_and_tamper()
    test_language_aliases()
    test_fonttools_missing()
    test_post_export_tamper()
    test_pillow_missing()
    section("Y. Skill directory unchanged by the test run")
    after = snapshot(HERE)
    check(before == after, "no file in the skill dir was created, modified or removed",
          sorted(set(before) ^ set(after)) or [k for k in before if before[k] != after.get(k)])
    test_skill_directory()
    print("\nRESULT ok=%d fail=%d skip=%d" % (STATS["ok"], STATS["fail"], STATS["skip"]))
    if not KEEP:
        for root in TMP:
            shutil.rmtree(root, ignore_errors=True)
    else:
        print("kept temp dirs:\n  " + "\n  ".join(str(t) for t in TMP))
    return 1 if STATS["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())
