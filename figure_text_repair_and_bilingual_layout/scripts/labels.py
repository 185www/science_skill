"""Offline compositor and read-back checks for approved labels. Pillow >= 9.2.

Modes: default edit/verify, plus optional diagnostics.

  --input DIR / --output DIR   case dir (case.json, figure, optional terms/rules) and result dir
  --terms FILE / --rules FILE  explicit terms table / font rules (default <input>/terms.json, font_rules.json)
  --source IMAGE               source figure (default <input>/original.png, else auto-discovered)
  --clean FILE --model NAME    aligned text-free plate from an image-edit tool + the model that made it
                               (FILE: absolute, cwd-relative, or relative to --input)
  --model-meta JSON            tool receipt for the clean plate (model_provenance)
  --verify                     replay from the inputs and check the files already written
  --probe [IMAGE]              write grid.png + probe.json into --output, then continue
  --extra-outputs JSON         map extra output_contract keys to files (or {"inline":true,"value":...})
  --strict                     stop at the first label that cannot be rendered; default keeps it and reports partial

Exit codes: 0 done/verified, 2 refused or failed (result.json with status "fail" is written when possible).
"""
import argparse, csv, io, json, hashlib, os, re, shutil, subprocess, sys
sys.dont_write_bytecode = True
from pathlib import Path
from statistics import median

try:
    from PIL import Image, ImageFont, ImageDraw, ImageChops, ImageColor
except ImportError as exc:  # the only third-party dependency
    print('Pillow >= 9.2 is required (python -m pip install Pillow): %s' % exc, file=sys.stderr)
    sys.exit(2)

from font_resolve import resolve, FontNotFound, default_index, coverage

IMAGE_EXTS = ('.png', '.jpg', '.jpeg', '.tif', '.tiff', '.bmp', '.webp')
FIGURE_KEYS = ('figure', 'figure_png', 'output_figure', 'updated_figure', 'edited_figure', 'result_figure',
               'figure_image', 'figure_file', 'figure_path', 'image', 'output_image', 'result_image')
LABEL_KEYS = ('labels_check', 'label_check', 'labels_audit', 'label_audit', 'labels_report', 'label_report',
              'audit', 'labels', 'labels_log')
# Language key aliases accepted in terms rows (canonical zh/en always win).
ZH_KEYS = ('zh', 'zh_cn', 'zh_hans', 'zh_text', 'cn', 'chinese',
           '中文', '中文文本', '中文译文', '汉语')
EN_KEYS = ('en', 'en_us', 'en_gb', 'en_text', 'english',
           '英文', '英文文本', '英文译文', '英语')
LANG_VALUES = {
    'zh': 'zh', 'zh_cn': 'zh', 'zh_hans': 'zh', 'cn': 'zh', 'chinese': 'zh', '中文': 'zh', '汉语': 'zh',
    'en': 'en', 'en_us': 'en', 'en_gb': 'en', 'english': 'en', '英文': 'en', '英语': 'en',
    'bilingual': 'bilingual', 'bi': 'bilingual', '双语': 'bilingual',
}


class LabelIssue(ValueError):
    """A per-label problem: the label is kept unchanged and reported as pending."""

    def __init__(self, message, glyph_coverage=None):
        super().__init__(message)
        self.glyph_coverage = glyph_coverage


def require(ok, why):
    if not ok:
        raise ValueError(why)


def soft(ok, why):
    if not ok:
        raise LabelIssue(why)


def read(path):
    return json.loads(Path(path).read_text('utf-8-sig'))


def read_json_arg(value, flag='JSON argument'):
    """Accept a JSON file path or an inline JSON string; None passes through."""
    if value is None:
        return None
    if not value.lstrip().startswith(('{', '[')) and len(value) < 4096:
        try:
            if Path(value).is_file():
                return read(value)
        except (OSError, ValueError):
            pass
    try:
        return json.loads(value)
    except json.JSONDecodeError as exc:
        raise ValueError('%s is neither a readable JSON file nor valid inline JSON (%s): %s'
                         % (flag, str(exc).split(':')[0], str(value)[:120]))


def expected_success_status(case, inp):
    for key in ('success_status', 'result_status', 'completion_status', 'status_on_completion'):
        if isinstance(case.get(key), str) and case[key].strip():
            return case[key].strip()
    item = (case.get('output_contract') or {}).get('status') if isinstance(case.get('output_contract'), dict) else None
    if isinstance(item, dict) and isinstance(item.get('value'), str) and item['value'].strip():
        return item['value'].strip()
    if isinstance(item, str) and item.strip():
        return item.strip()
    task = inp / 'task.md'
    if task.is_file():
        try:
            text = task.read_text('utf-8-sig')
        except OSError:
            text = ''
        for pat in (
            r"status[^\n。；;]{0,80}?(?:设为|设置为|写为|填为|应为|必须为|为)\s*[`\"']?([A-Za-z][A-Za-z0-9_-]*)",
            r"status[^\n.]{0,80}?(?:set to|should be|must be|is)\s*[`\"']?([A-Za-z][A-Za-z0-9_-]*)",
        ):
            m = re.search(pat, text, re.I)
            if m and m.group(1).lower() not in ('field', 'value', 'status'):
                return m.group(1)
    return 'success'


def expected_partial_status(case, inp):
    """Status to report when at least one label was kept unchanged (pending)."""
    for key in ('partial_status', 'status_on_partial', 'partial_result_status', 'incomplete_status'):
        if isinstance(case.get(key), str) and case[key].strip():
            return case[key].strip()
    item = (case.get('output_contract') or {}).get('status') if isinstance(case.get('output_contract'), dict) else None
    if isinstance(item, dict):
        vals = item.get('enum') or item.get('values') or item.get('allowed')
        if isinstance(vals, list):
            for v in vals:
                if str(v).lower() == 'partial':
                    return v
    return 'partial'


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), 'utf8')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def color(spec):
    if isinstance(spec, str):
        return ImageColor.getcolor(spec, 'RGBA')
    seq = tuple(spec)
    return seq + (255,) if len(seq) == 3 else seq


def out_name(v, root):
    """Validate one output file name from the contract or a mapping."""
    require(isinstance(v, str) and v.strip(), 'missing file name')
    v = v.replace('\\', '/').removeprefix('/app/output/').lstrip('/')
    p = (root / v).resolve()
    require('..' not in Path(v).parts and ':' not in v and root.resolve() in p.parents
            and p != (root / 'result.json').resolve(), 'invalid output path ' + v)
    return p.relative_to(root.resolve()).as_posix()


def role_of(key):
    low = str(key).strip().lower()
    if low in FIGURE_KEYS:
        return 'figure'
    if low in LABEL_KEYS:
        return 'labels_check'
    return None


def paths(case, root, extra=None):
    """Resolve figure / labels_check plus any explicitly mapped contract keys.

    Returns (names, contract_names, extra_paths):
      names          canonical {'figure': rel, 'labels_check': rel}
      contract_names the same values under the key names the contract itself uses
      extra_paths    {'key': {'path': rel, 'value': v}} or {'key': {'inline': True, 'value': v}}
    """
    contract = case.get('output_contract')
    defaults = {'figure': 'figure.png', 'labels_check': 'labels_check.json'}
    extra = extra or {}
    if not isinstance(contract, dict) or not contract:
        return dict(defaults), dict(defaults), {}
    ans = {}; cnames = {}; extra_paths = {}
    for k, spec in contract.items():
        if k in ('status', 'case_id', 'mode', 'limitations'):
            continue
        role = role_of(k)
        if role:
            require(role not in ans, 'duplicate contract key for %s: %s' % (role, k))
            v = spec.get('value', spec.get('path', defaults[role])) if isinstance(spec, dict) else spec
            require(isinstance(v, str), 'missing file name for ' + str(k))
            name = out_name(v, root)
            require(Path(name).suffix.lower() == Path(defaults[role]).suffix, 'invalid output path ' + str(v))
            ans[role] = name; cnames[k] = name
        elif k in extra:
            entry = extra[k]
            if isinstance(entry, dict) and entry.get('inline'):
                require('value' in entry, 'inline extra output %s needs a "value"' % k)
                extra_paths[k] = {'inline': True, 'value': entry.get('value'), 'path': None}
                cnames[k] = entry.get('value')
            else:
                v = entry.get('path') if isinstance(entry, dict) else entry
                rel = out_name(v, root)
                extra_paths[k] = {'inline': False, 'path': rel,
                                  'value': entry.get('value') if isinstance(entry, dict) else None}
                cnames[k] = rel
        else:
            require(isinstance(spec, dict) and spec.get('required') is False,
                    'unmapped contract key %s: pass --extra-outputs or mark it optional' % k)
    require(ans.keys() == defaults.keys(), 'expected figure and labels_check in output_contract')
    return ans, cnames, extra_paths


def locate_source(inp, case, explicit=None):
    """Source figure: --source, then <input>/original.png, then case.json fields, then a lone image."""
    if explicit:
        p = Path(explicit)
        require(p.is_file(), 'source image not found: %s' % explicit)
        return p
    p = inp / 'original.png'
    if p.is_file():
        return p
    cands = []

    def consider(v):
        if isinstance(v, str) and v.lower().endswith(IMAGE_EXTS):
            q = Path(v)
            q = q if q.is_absolute() else inp / q
            if q.is_file() and all(q.resolve() != c.resolve() for c in cands):
                cands.append(q)

    def walk(obj, depth=0):
        if depth > 3:
            return
        if isinstance(obj, dict):
            for k, v in obj.items():
                if str(k).lower() in ('output_contract', 'expected_outputs'):
                    continue
                consider(v)
                if isinstance(v, (dict, list)):
                    walk(v, depth + 1)
        elif isinstance(obj, list):
            for v in obj:
                consider(v)
                if isinstance(v, (dict, list)):
                    walk(v, depth + 1)

    walk(case if isinstance(case, (dict, list)) else {})
    if len(cands) == 1:
        return cands[0]
    imgs = [q for q in sorted(inp.iterdir()) if q.is_file() and q.suffix.lower() in IMAGE_EXTS]
    if len(imgs) == 1:
        return imgs[0]
    if not imgs and not cands:
        require(False, 'no source figure in input dir (expected original.png): pass --source <file>')
    require(False, 'cannot pick the source figure (%s): pass --source <file>'
            % ', '.join(q.name for q in (cands or imgs))[:200])


def rect(box, size):
    soft(isinstance(box, list) and len(box) == 4 and all(type(i) == int for i in box),
         'box requires four pixel integers [x, y, width, height]')
    x, y, w, h = box
    soft(0 <= x < x + w <= size[0] and 0 <= y < y + h <= size[1], 'box outside canvas')
    return x, y, x + w, y + h


def overlap(a, b):
    return all(max(a[i], b[i]) < min(a[i + 2], b[i + 2]) for i in (0, 1))


def pixels(a, b):
    diff = ImageChops.difference(a, b)
    mask = diff.getchannel(0)
    for band in diff.split()[1:]:
        mask = ImageChops.lighter(mask, band)
    return mask


def old_ink_box(orig, base, threshold=12):
    """Bounding box of old label ink (orig vs clean plate/flat background).

    Ink that touches the tile border is still a valid tight crop, so it is kept.
    Sparse ink (frames, arrows, lines: < 6% of the ink box) or overwhelming ink
    (> 50% of the box, e.g. texture noise under a flat background) is rejected
    because it is not glyphs and must not drive baseline/alignment decisions.
    """
    diff = pixels(orig, base).point(lambda p: 255 if p >= threshold else 0)
    box = diff.getbbox()
    if not box:
        return None
    l, t, r, b = box; w, h = orig.size
    if r - l < 2 or b - t < 2:
        return None
    ink = diff.histogram()[255]
    if ink > 0.5 * w * h:
        return None
    if ink < 0.06 * (r - l) * (b - t):
        return None
    return box


def effective_padding(cfg, old_box, w, h):
    """Padding per axis, relaxed when the old ink already sits closer to the box edge.

    A box cropped tight around the old label has no free margin; forcing the full
    padding there would shrink a same-length replacement for no reason.
    """
    pad = int(cfg.get('padding', 2))
    soft(pad >= 0, 'padding must be >= 0')
    if not old_box:
        return pad, pad
    l, t, r, b = old_box
    return max(0, min(pad, l, w - r)), max(0, min(pad, t, h - b))


def source_baseline(font, index, source, old_box):
    l, t, r, b = old_box
    if not source or not source.strip():
        return float(b)
    try:
        ref = ImageFont.truetype(font, 100, index=index)
        bb = ref.getbbox(source)
    except Exception:
        return float(b)
    if not bb or bb[3] <= bb[1]:
        return float(b)
    scale = (b - t) / float(bb[3] - bb[1])
    baseline = b + (ref.getmetrics()[0] - bb[3]) * scale
    return baseline if t <= baseline <= b + (b - t) else float(b)


def glyphs(face, text):
    def pattern(ch):
        m = face.getmask(ch, mode='L')
        return m.size, bytes(m)

    missing = {pattern('\uffff'), pattern('\U0010ffff')}
    for ch in set(text):
        if ch.isspace():
            continue
        shape = pattern(ch)
        soft(shape not in missing and any(shape[1]), 'missing glyph U+%04X (choose a font that covers it)' % ord(ch))


def split_lines(text, face, width):
    # Keep exact source spans including spaces. Do not split number-unit pairs.
    lines = []
    for para in text.split('\n'):
        soft(para.strip(), 'empty line in approved text')
        line = ''
        for token in re.findall(r'[^\u3400-\u9fff ]+ *|[\u3400-\u9fff] *| +', para):
            if (line and face.getlength(line + token) > width and
                    not re.search(r'\d +$', line) and token[0] not in '，。；：）】'):
                lines.append(line)
                line = ''
            line += token
        lines.append(line)
    soft(''.join(lines) == text.replace('\n', ''), 'lost characters while wrapping')
    return lines


def _block_metrics(text, face, width, max_lines):
    lines = split_lines(text, face, width)
    if len(lines) > max_lines:
        return None
    return lines, [face.getbbox(s) for s in lines]


def layout(text, font, index, rules, w, h, old_box=None, source=None):
    """Horizontal (angle 0) placement: baseline/ink-edge aware, shrinking to fit."""
    require('size' in rules and 'min_size' in rules, 'font rules need "size" and "min_size"')
    size = int(rules['size']); minimum = int(rules['min_size'])
    padx, pady = effective_padding(rules, old_box, w, h)
    require(0 < minimum <= size, 'font limits: need 0 < min_size <= size')
    glyphs(ImageFont.truetype(font, size, index=index), text)
    for n in range(size, minimum - 1, -1):
        face = ImageFont.truetype(font, n, index=index)
        got = _block_metrics(text, face, w - 2 * padx, rules.get('max_lines', 2))
        if not got:
            continue
        lines, bounds = got
        gap = max(2, round(n * .16))
        height = sum(b[3] - b[1] for b in bounds) + gap * (len(lines) - 1)
        if height > h - 2 * pady or any(b[2] - b[0] > w - 2 * padx for b in bounds):
            continue
        xs = []; hmode = 'center'
        for l, t, r, b in bounds:
            x = (w - (r - l)) // 2 - l; mode = 'center'
            if old_box:
                left, right = old_box[0], w - old_box[2]
                if abs(left - right) > max(4, round(w * .08)):
                    mode = 'left' if left < right else 'right'
                    x = old_box[0] - l if mode == 'left' else old_box[2] - r
                    x = max(padx - l, min(x, w - padx - r))
            xs.append(x)
            if mode != 'center':
                hmode = mode
        draw_ys = None; baseline_used = None; vertical = 'box_center'
        if len(lines) == 1 and old_box:
            baseline = source_baseline(font, index, source, old_box)
            dy = int(round(baseline - face.getmetrics()[0])); l, t, r, b = bounds[0]
            if dy + t >= pady and dy + b < h - pady:
                draw_ys = [dy]; vertical = 'original_baseline'; baseline_used = round(baseline, 2)
        if draw_ys is None:
            center = ((old_box[1] + old_box[3]) / 2.0) if old_box else (h / 2.0)
            top = int(round(center - height / 2.0))
            if top >= pady and top + height < h - pady:
                vertical = 'original_center' if old_box else 'box_center'
            else:
                top = (h - height) // 2; vertical = 'box_center'
            draw_ys = []; y = top
            for l, t, r, b in bounds:
                draw_ys.append(y - t); y += b - t + gap
        plan = [{'line': s, 'xy': [x, dy]} for s, x, dy in zip(lines, xs, draw_ys)]
        anchor = {'vertical': vertical, 'horizontal': hmode,
                  'source_ink_box': list(old_box) if old_box else None,
                  'source_baseline': baseline_used, 'rotation': 0}
        return n, plan, anchor
    raise LabelIssue('label exceeds permitted size/line limits (largest size does not fit the box)')


def rotated_layer(text, font, index, cfg, w, h, old_box=None):
    """Vertical/other-angle placement on a transparent layer rotated back to box size.

    PIL rotate(angle, expand=True) maps a canvas (cw, ch) point (x, y) to box:
      90:  (y, cw-1-x)      -90: (ch-1-y, x)      180: (cw-1-x, ch-1-y)
    with (cw, ch) = (h, w) for +-90.  The old ink centre is converted through the
    same mapping so the new text keeps the old block's position along and across
    the text flow.
    """
    require('size' in cfg and 'min_size' in cfg, 'font rules need "size" and "min_size"')
    pad = int(cfg.get('padding', 2)); size = int(cfg['size']); minimum = int(cfg['min_size'])
    max_lines = int(cfg.get('max_lines', 2)); angle = int(cfg.get('rotation', 0))
    require(angle in (-90, 0, 90, 180), 'rotation must be 0, 90, -90 or 180')
    require(0 < minimum <= size and pad >= 0, 'font limits: need 0 < min_size <= size')
    padx_b, pady_b = effective_padding(cfg, old_box, w, h)
    cw, ch = (h, w) if abs(angle) == 90 else (w, h)
    padx, pady = (pady_b, padx_b) if abs(angle) == 90 else (padx_b, pady_b)
    glyphs(ImageFont.truetype(font, size, index=index), text)
    for n in range(size, minimum - 1, -1):
        face = ImageFont.truetype(font, n, index=index)
        got = _block_metrics(text, face, cw - 2 * padx, max_lines)
        if not got:
            continue
        lines, bounds = got
        gap = max(2, round(n * .16))
        height = sum(b[3] - b[1] for b in bounds) + gap * (len(lines) - 1)
        block_w = max(b[2] - b[0] for b in bounds)
        if height > ch - 2 * pady or block_w > cw - 2 * padx:
            continue
        if old_box:
            l, t, r, b = old_box
            if angle == 90:
                flow, cross = h - (t + b) / 2.0, (l + r) / 2.0
            elif angle == -90:
                flow, cross = (t + b) / 2.0, w - (l + r) / 2.0
            else:
                flow, cross = (l + r) / 2.0, (t + b) / 2.0
            left = int(round(flow - block_w / 2.0))
            left = max(padx, min(left, cw - padx - block_w))
            top = int(round(cross - height / 2.0))
            top = max(pady, min(top, ch - pady - height))
        else:
            left = (cw - block_w) // 2; top = (ch - height) // 2
        canvas = Image.new('RGBA', (cw, ch), (0, 0, 0, 0)); draw = ImageDraw.Draw(canvas)
        y = top; plan = []
        for s, (l, t, r, b) in zip(lines, bounds):
            x = left + (block_w - (r - l)) // 2 - l
            draw.text((x, y - t), s, fill=color(cfg.get('color', '#000000')), font=face)
            plan.append({'line': s, 'xy': [x, y - t]})
            y += b - t + gap
        layer = canvas.rotate(angle, expand=True) if angle else canvas
        require(layer.size == (w, h), 'rotated layer size mismatch')
        anchor = {'vertical': 'original_center' if old_box else 'box_center',
                  'horizontal': 'flow_center' if old_box else 'box_center',
                  'source_ink_box': list(old_box) if old_box else None,
                  'source_baseline': None, 'rotation': angle}
        return n, plan, layer, anchor
    raise LabelIssue('label exceeds permitted size/line limits (largest size does not fit the box)')


def edge_color(im, tol=14):
    w, h = im.size
    soft(min(w, h) >= 3, 'box too small for an automatic background')
    edge = [im.getpixel((x, y)) for x in range(w) for y in (0, h - 1)]
    edge.extend(im.getpixel((x, y)) for y in range(1, h - 1) for x in (0, w - 1))
    bg = tuple(int(median(c)) for c in zip(*edge))
    noise = sum(max(abs(a - b) for a, b in zip(p, bg)) > tol for p in edge)
    return bg, noise, len(edge)


def resolve_background(orig, cfg, has_clean):
    """Effective background plus warnings; 'auto' refuses a non-uniform edge."""
    spec = cfg.get('background', '#FFFFFF')
    if isinstance(spec, str) and spec.strip().lower() == 'auto':
        bg, noise, total = edge_color(orig)
        soft(not noise, 'non-uniform box edge (%d/%d px): refuse a flat "auto" background; '
                        'use a --clean plate, a mask or refine the box' % (noise, total))
        return tuple(bg[:3]) + (255,), []
    bg = color(spec); warns = []
    if not has_clean and not cfg.get('allow_nonuniform_bg'):
        try:
            _, noise, total = edge_color(orig)
        except LabelIssue:
            noise = total = 0
        if noise:
            warns.append('box edge is non-uniform (%d/%d px); flat colour overwrite may leave '
                         'texture. Verify the shade, set background="auto" or use --clean.' % (noise, total))
    return bg, warns


def foreign_ink_warning(diff_mask, w, h):
    """Warn when ink columns form clusters separated by a gap wider than the box height.

    One label is a single tight cluster of glyph columns; an arrow, frame or separate
    object inside the box shows up as a distant cluster that a flat background
    overwrite would erase.
    """
    cols = [x for x in range(w) if diff_mask.crop((x, 0, x + 1, h)).getbbox()]
    if not cols:
        return None
    clusters = [[cols[0], cols[0]]]
    for x in cols[1:]:
        if x - clusters[-1][1] - 1 >= max(16, h):
            clusters.append([x, x])
        else:
            clusters[-1][1] = x
    if len(clusters) < 2:
        return None
    counts = [diff_mask.crop((a, 0, b + 1, h)).histogram()[255] for a, b in clusters]
    if min(counts) < 12:
        return None
    gaps = [clusters[i + 1][0] - clusters[i][1] - 1 for i in range(len(clusters) - 1)]
    return ('possible separate graphic inside the box (%d ink clusters, gap %d px): a flat background '
            'overwrite erases it. Add a mask or use --clean if it is an arrow, frame or other object.'
            % (len(clusters), max(gaps)))


def load_mask(t, inp, size):
    ref = t.get('mask') or (t.get('style') or {}).get('mask')
    if not ref:
        return None
    p = Path(ref)
    if not p.is_absolute():
        cand = inp / ref
        p = cand if cand.is_file() else p
    require(p.is_file(), 'mask file not found: %s' % ref)
    with Image.open(p) as im:
        require(im.size == tuple(size), 'mask must match the label box size exactly')
        return im.convert('L').point(lambda v: 255 if v >= 128 else 0)


def norm_key(key):
    return str(key).strip().lower().replace('-', '_').replace(' ', '_')


def normalize_lang(value):
    if not isinstance(value, str):
        return value
    return LANG_VALUES.get(norm_key(value), value.strip().lower())


def pick_lang_text(t, lang):
    """Return (value, key, found) for zh/en; canonical zh/en win over aliases."""
    if lang in t:
        return t.get(lang), lang, True
    aliases = {norm_key(k) for k in (ZH_KEYS if lang == 'zh' else EN_KEYS)}
    for key in t:
        if norm_key(key) in aliases:
            return t.get(key), key, True
    return None, None, False


def _clean_text(s):
    return s.replace('\r\n', '\n').replace('\r', '\n').replace('\t', ' ')


def approved(t):
    tid = t.get('id', '?')
    lang = normalize_lang(t.get('lang', ''))
    if 'to' in t:
        s = t['to']
    elif lang == 'bilingual':
        zh_val, zh_key, has_zh = pick_lang_text(t, 'zh')
        en_val, en_key, has_en = pick_lang_text(t, 'en')
        need = [k for k, has in (('zh', has_zh), ('en', has_en)) if not has]
        require(not need, 'label %s: bilingual target needs both zh and en (missing %s)' % (tid, ', '.join(need)))
        require(isinstance(zh_val, str) and isinstance(en_val, str), 'label %s: zh/en must be strings' % tid)
        blanks = [k for k, v in (('zh', zh_val), ('en', en_val)) if not v.strip()]
        if blanks:
            raise LabelIssue('label %s: bilingual target is missing %s text (empty value); '
                             'target language not guessed, label kept unchanged' % (tid, ', '.join(blanks)))
        s = zh_val + '\n' + en_val
    elif lang in ('zh', 'en'):
        val, key, found = pick_lang_text(t, lang)
        require(found, 'label %s: approved %s text missing (no "%s" key)' % (tid, lang, lang))
        s = val
    else:
        zh_val, zh_key, has_zh = pick_lang_text(t, 'zh')
        en_val, en_key, has_en = pick_lang_text(t, 'en')
        if has_zh and has_en:
            require(isinstance(zh_val, str) and isinstance(en_val, str), 'label %s: zh/en must be strings' % tid)
            blanks = [k for k, v in (('zh', zh_val), ('en', en_val)) if not v.strip()]
            if blanks:
                raise LabelIssue('label %s: language field %s is empty and no lang is given; '
                                 'target language not guessed, label kept unchanged' % (tid, ', '.join(blanks)))
            s = zh_val + '\n' + en_val
            lang = 'bilingual'
        elif has_zh or has_en:
            val = zh_val if has_zh else en_val
            if isinstance(val, str) and val.strip():
                which = 'zh' if has_zh else 'en'
                raise LabelIssue('label %s: only %s text is supplied and no lang is given; '
                                 'target language version (zh/en/bilingual) is not specified, '
                                 'label kept unchanged' % (tid, which))
            require(False, 'label %s: missing language or approved target (need "to", or "lang" with zh/en)' % tid)
        else:
            require(False, 'label %s: missing language or approved target (need "to", or "lang" with zh/en)' % tid)
    require(isinstance(s, str) and (s.strip() or (s == '' and t.get('allow_empty') is True)),
            'label %s: blank target requires explicit deletion (allow_empty=true and an explicit delete instruction)' % tid)
    s = _clean_text(s)
    if s and lang == 'bilingual':
        require(re.search('[\u3400-\u9fff]', s) and re.search('[a-zA-Z]', s),
                'label %s: bilingual target needs Chinese and English text' % tid)
        for k in ('zh', 'en'):
            val, key, found = pick_lang_text(t, k)
            if found:
                require(isinstance(val, str) and _clean_text(val) in s,
                        'label %s: target is missing approved %s' % (tid, k))
    if lang in ('zh', 'en'):
        val, key, found = pick_lang_text(t, lang)
        if found:
            require(s == str(val).replace('\r\n', '\n').replace('\r', '\n').replace('\t', ' '),
                    'label %s: target differs from approved %s' % (tid, lang))
    if lang == 'en':
        require(not re.search('[\u3400-\u9fff]', s), 'label %s: unexpected Chinese text in an en target' % tid)
    return s


def draw_plan(layer, plan, cfg, face):
    draw = ImageDraw.Draw(layer)
    fill = color(cfg.get('color', '#000000'))
    for item in plan:
        draw.text(tuple(item['xy']), item['line'], fill=fill, font=face)
    return layer


def provenance(args, clean_file=None):
    """Structured record of how the clean plate was produced."""
    meta = read_json_arg(args.model_meta, '--model-meta')
    receipt = bool(isinstance(meta, dict) and any(
        meta.get(k) for k in ('tool', 'provider', 'request_id', 'response_id', 'receipt', 'calls')))
    require(not args.model_meta or isinstance(meta, dict), '--model-meta must be a JSON object')
    return {'model': args.model, 'clean_sha256': sha(clean_file) if clean_file else None,
            'provenance_verified': bool(meta) and receipt,
            'meta': meta if isinstance(meta, dict) else None}


def input_file(p, inp):
    """Resolve a file argument: as given (cwd/absolute), else relative to the input dir."""
    if p is None:
        return None
    p = Path(p)
    if p.is_file():
        return p
    alt = inp / p
    return alt if alt.is_file() else p


def probe(image_path, out, lang='eng', psm=11):
    """Coordinate grid plus optional OCR candidates; never fabricates OCR output."""
    out.mkdir(parents=True, exist_ok=True)
    with Image.open(image_path) as im:
        diag = {'image': Path(image_path).name, 'size': list(im.size), 'mode': im.mode,
                'sha256': sha(image_path),
                'purpose': 'diagnostic only: grid.png and probe.json are not deliverables'}
        scale = min(1.0, 1600 / max(im.size))
        grid = im.convert('RGB').resize((max(1, round(im.width * scale)),
                                         max(1, round(im.height * scale))))
        draw = ImageDraw.Draw(grid, 'RGBA')
        step = max(25, int(80 / scale / 25) * 25)
        for x in range(0, im.width, step):
            draw.line((x * scale, 0, x * scale, grid.height), fill=(255, 20, 60, 88))
            draw.text((x * scale + 2, 2), str(x), fill='#af003a', stroke_width=1, stroke_fill='white')
        for y in range(0, im.height, step):
            draw.line((0, y * scale, grid.width, y * scale), fill=(255, 20, 60, 88))
            draw.text((2, y * scale + 2), str(y), fill='#af003a', stroke_width=1, stroke_fill='white')
        grid.save(out / 'grid.png')
        diag['grid'] = {'file': 'grid.png', 'grid_size': list(grid.size), 'scale': round(scale, 4),
                        'step_px': step, 'box_units': 'origin top-left, x right, y down'}
    ocr = shutil.which('tesseract')
    if ocr:
        try:
            proc = subprocess.run([ocr, str(image_path), 'stdout', '-l', lang, '--psm', str(psm), 'tsv'],
                                  capture_output=True, timeout=90, check=True)
            rows = csv.DictReader(io.StringIO(proc.stdout.decode('utf8')), delimiter='\t',
                                  quoting=csv.QUOTE_NONE)
            diag['ocr_candidates'] = [{'text': r['text'], 'conf': r['conf'],
                                       'box': [int(r[k]) for k in ('left', 'top', 'width', 'height')]}
                                      for r in rows if (r.get('text') or '').strip()]
            diag['ocr'] = 'tesseract'
        except Exception as exc:
            diag['ocr_error'] = str(exc)[:200]
    else:
        diag['ocr_error'] = 'no tesseract on PATH: use the grid, the supplied geometry or an approved visual tool'
    write(out / 'probe.json', diag)
    return diag


def glyph_warnings(orig, base):
    """Shape checks on the old label ink; returns warnings (never blocks)."""
    warns = []
    diff = pixels(orig, base).point(lambda p: 255 if p >= 12 else 0)
    wmsg = foreign_ink_warning(diff, orig.width, orig.height)
    if wmsg:
        warns.append(wmsg)
    return warns


def empty_coverage(method='not_applicable'):
    return {'required': [], 'font': None, 'font_index': None, 'missing': [],
            'method': method, 'fonttools': None, 'note': None}


def _cp_sort(cp):
    try:
        return int(str(cp)[2:], 16)
    except (TypeError, ValueError):
        return 0


def coverage_summary(rows):
    """Audit-level union of the per-row glyph_coverage records."""
    recs = [r.get('glyph_coverage') for r in rows if isinstance(r.get('glyph_coverage'), dict)]
    checked = [c for c in recs if c.get('method') in ('cmap', 'pillow_probe')]
    required = sorted({cp for c in recs for cp in (c.get('required') or [])}, key=_cp_sort)
    missing = sorted({cp for c in recs for cp in (c.get('missing') or [])}, key=_cp_sort)
    fonts = sorted({(str(c.get('font') or ''), c.get('font_index'))
                    for c in recs if c.get('font')},
                   key=lambda x: (x[0], -1 if x[1] is None else x[1]))
    ft = [c.get('fonttools') for c in checked if c.get('fonttools') is not None]
    return {'labels_checked': len(checked),
            'required_codepoints': required,
            'missing_codepoints': missing,
            'fonts': [{'font': f, 'font_index': i} for f, i in fonts],
            'methods': sorted({c.get('method') for c in recs if c.get('method')}),
            'fonttools_available': any(ft) if ft else None}


def compose_label(t, box, src, clean, rules, inp):
    """Render one approved label inside its box.

    Returns (row, roi).  Raises LabelIssue for per-label problems (missing glyph,
    text does not fit, mask would cut the text, invisible ink, overflow) and
    ValueError/FontNotFound for configuration errors (bad font, missing mask).
    Every rendered row carries ``glyph_coverage`` (required codepoints, resolved
    font, missing codepoints, inspection method).
    """
    tid = t.get('id', '?')
    text = approved(t)
    require(isinstance(t.get('style', {}), dict), 'label %s: style must be a JSON object' % tid)
    cfg = dict(rules, **t.get('style', {}))
    orig = src.crop(box)
    tile = clean.crop(box) if clean is not None else None
    mask = load_mask(t, inp, orig.size)
    sub = (0, 0, orig.width, orig.height)
    if mask is not None:
        mb = mask.getbbox()
        soft(mb is not None, 'mask has no writable area (no pixel >= 128)')
        sub = (mb[0], mb[1], mb[2] - mb[0], mb[3] - mb[1])
    sx, sy, sw, sh = sub
    subbox = (sx, sy, sx + sw, sy + sh)
    orig_l = orig.crop(subbox); base_l = None
    bg, bg_warn = resolve_background(orig_l, cfg, clean is not None)
    base = tile if tile is not None else Image.new('RGBA', orig.size, bg)
    base_l = base.crop(subbox)
    old_box = old_ink_box(orig_l, base_l)
    warns = list(bg_warn)
    if mask is None and tile is None:
        warns.extend(glyph_warnings(orig_l, base_l))
    layer = None; n = None; plan = []; anchor = None; font = None; index = None; cov = None
    try:
        if text:
            require(isinstance(cfg.get('font'), str) and cfg['font'].strip(),
                    'label %s: font rules need a "font" file name' % tid)
            local = inp / cfg['font']
            if local.is_file() and inp.resolve() in local.resolve().parents:
                font = str(local)
            else:
                font = resolve(cfg['font'])
            index = default_index(font, text, cfg.get('font_index'))
            cov = coverage(font, index, text)
            if cov.get('missing'):
                raise LabelIssue('missing glyph %s (choose a font that covers it)' % cov['missing'][0],
                                 glyph_coverage=cov)
            angle = int(cfg.get('rotation', 0) or 0)
            if angle:
                n, plan, layer_l, anchor = rotated_layer(text, font, index, cfg, sw, sh, old_box=old_box)
            else:
                n, plan, anchor = layout(text, font, index, cfg, sw, sh, old_box=old_box,
                                         source=t.get('from'))
                layer_l = draw_plan(Image.new('RGBA', (sw, sh), (0, 0, 0, 0)), plan, cfg,
                                    ImageFont.truetype(font, n, index=index))
            if sub != (0, 0, orig.width, orig.height):
                layer = Image.new('RGBA', orig.size, (0, 0, 0, 0))
                layer.paste(layer_l, (sx, sy))
            else:
                layer = layer_l
            if mask is not None:
                soft(ImageChops.subtract(layer.getchannel('A'), mask).getbbox() is None,
                     'mask would cut the approved text')
        roi = base.copy()
        if layer is not None:
            roi = Image.alpha_composite(base, layer)
        if mask is not None:
            roi = Image.composite(roi, orig, mask)
        changed = pixels(roi.crop(subbox), base_l)
        if mask is not None:
            changed = ImageChops.multiply(changed, mask.crop(subbox))
        ink = changed.getbbox()
        soft(not text or ink, 'invisible ink: text colour equals the background')
        padx, pady = effective_padding(cfg, old_box, sw, sh)
        if ink:
            soft(ink[0] >= padx and ink[1] >= pady and ink[2] <= sw - padx and ink[3] <= sh - pady,
                 'ink overflow: rendered text touches the box border')
        ink_box = [ink[0] + sx, ink[1] + sy, ink[2] + sx, ink[3] + sy] if ink else None
    except LabelIssue as exc:
        if getattr(exc, 'glyph_coverage', None) is None:
            exc.glyph_coverage = cov
        raise
    row = dict(t, to=text, operation='replace' if text else 'delete', pending=False, reason=None,
               font_size=None if not text else n,
               font_file=Path(font).name if font else None,
               font_index=None if not text else index,
               glyph_coverage=cov if text else empty_coverage(),
               lines=plan, ink_box=ink_box, alignment=anchor,
               masked=mask is not None, warnings=list(dict.fromkeys(warns)),
               codepoints=['U+%04X' % ord(c) for c in text],
               changed_pixels=orig.width * orig.height - pixels(orig, roi).histogram()[0])
    return row, roi


def kept_row(t, reason, glyph_coverage=None):
    """Row for a label whose pixels were left untouched (pending or not renderable)."""
    return dict(t, to=t.get('to'), operation='kept', pending=True, reason=reason,
                font_size=None, font_file=None, font_index=None,
                glyph_coverage=glyph_coverage if isinstance(glyph_coverage, dict)
                else empty_coverage('not_rendered'),
                lines=[], ink_box=None, alignment=None,
                masked=bool(t.get('mask') or (t.get('style') or {}).get('mask')), warnings=[],
                codepoints=[], changed_pixels=0)


def process(args):
    inp = args.input; out = args.output
    case = read(inp / 'case.json')
    require(isinstance(case, dict), 'case.json must be a JSON object')
    require(isinstance(case.get('case_id'), str) and case['case_id'].strip(), 'case.json missing case_id')
    names, cnames, extra = paths(case, out, read_json_arg(args.extra_outputs, '--extra-outputs'))
    status_ok = expected_success_status(case, inp)
    status_partial = expected_partial_status(case, inp)
    terms_path, rules_path = input_file(args.terms, inp) or inp / 'terms.json', input_file(args.rules, inp) or inp / 'font_rules.json'
    require(Path(terms_path).is_file(), 'terms table not found: pass --terms <edits.json> '
                                        '(fields: id, from, box, to/zh/en, lang, style, mask, pending)')
    require(Path(rules_path).is_file(), 'font rules not found: pass --rules <rules.json> '
                                        '(fields: font, size, min_size, max_lines, padding, color, background)')
    terms = read(terms_path)
    if isinstance(terms, dict):
        for k in ('labels', 'edits', 'terms', 'items'):
            if isinstance(terms.get(k), list):
                terms = terms[k]; break
    rules = read(rules_path)
    require(isinstance(rules, dict), 'font rules must be a JSON object')
    original = locate_source(inp, case, input_file(getattr(args, 'source', None), inp))
    src = Image.open(original).convert('RGBA')
    clean_file = input_file(args.clean, inp)
    require(clean_file is None or clean_file.is_file(), 'clean plate not found: %s' % args.clean)
    clean = Image.open(clean_file).convert('RGBA') if clean_file else None
    require(clean is None or (clean.size == src.size and args.model), 'need model name and aligned clean plate')
    require(not args.model or clean is not None, 'missing clean plate')
    require(isinstance(terms, list) and terms, 'terms must be a non-empty JSON array')
    on_error = 'fail' if getattr(args, 'strict', False) else rules.get('on_label_error', 'keep')
    require(on_error in ('keep', 'fail'), 'on_label_error must be "keep" or "fail"')
    prov = provenance(args, clean_file)
    seen = set(); boxes = []; rows = []; checked = []; canvas = src.copy(); warnings = []; pending = []
    protected = [rect(b, src.size) for b in rules.get('protected', [])]
    for t in terms:
        require(isinstance(t, dict), 'each term must be a JSON object')
        tid = t.get('id')
        require(isinstance(tid, str) and tid.strip(), 'each term needs a non-empty id')
        require(tid not in seen, 'duplicate id ' + tid)
        seen.add(tid)
        is_pending = t.get('pending') is True or str(t.get('status', '')).lower() in ('pending', 'unresolved')
        if 'box' not in t:
            require(is_pending, 'label %s needs a pixel box' % tid)
        else:
            try:
                box = rect(t['box'], src.size)
            except LabelIssue as exc:
                raise ValueError('label %s: %s' % (tid, exc))
            require(not any(overlap(box, p) for p in boxes + protected),
                    'label %s overlaps another label box or a protected rect' % tid)
            boxes.append(box)
        if is_pending:
            row = kept_row(t, t.get('reason') or 'marked pending in the terms table; original pixels kept')
            rows.append(row); pending.append(tid)
            if 'box' in t:
                checked.append((row, box))
            continue
        try:
            row, roi = compose_label(t, box, src, clean, rules, inp)
        except LabelIssue as exc:
            if on_error == 'fail':
                raise ValueError('label %s: %s' % (tid, exc))
            row = kept_row(t, 'not rendered, original pixels kept: %s' % exc,
                           glyph_coverage=getattr(exc, 'glyph_coverage', None))
            rows.append(row); pending.append(tid); checked.append((row, box))
            continue
        canvas.paste(roi, box)
        rows.append(row); checked.append((row, box))
        warnings.extend(row.get('warnings') or [])
    status = status_partial if pending else status_ok
    glyph_summary = coverage_summary(rows)
    figure = out / names['figure']; audit = out / names['labels_check']
    if args.verify:
        require(audit.is_file() and (out / 'result.json').is_file(),
                'nothing to verify: %s or result.json missing, run the edit step first' % names['labels_check'])
        previous = read(audit)
        require(previous['source_sha256'] == sha(original) and
                previous['labels'] == json.loads(json.dumps(rows)), 'audit or source mismatch')
        require(previous.get('outside_changed_pixels') == 0 and previous.get('status') == status
                and previous.get('pending_labels', []) == pending, 'audit fields mismatch')
        require(previous.get('glyph_coverage') == glyph_summary, 'glyph coverage mismatch')
        result = read(out / 'result.json')
        require(result.get('case_id') == case['case_id'] and result.get('status') == status
                and all(k in result and result[k] == v for k, v in cnames.items()), 'result contract mismatch')
        require(previous['clean_sha256'] == (sha(clean_file) if clean is not None else None)
                and previous['model'] == args.model, 'background or model mismatch')
        require(previous['model_provenance'] == prov, 'model provenance mismatch')
        for k, v in extra.items():
            if v['inline']:
                require(result.get(k) == v['value'], 'extra output mismatch ' + k)
            else:
                require(result.get(k) == v['path'] and (out / v['path']).is_file(),
                        'extra output mismatch ' + k)
    else:
        figure.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(figure, 'PNG')
    with Image.open(figure) as png:
        require(png.format == 'PNG' and png.size == src.size, 'invalid PNG dimensions')
        final = png.convert('RGBA')
    diff = pixels(src, final)
    for row, box in checked:
        if row.get('operation') == 'kept':
            require(pixels(final.crop(box), src.crop(box)).getbbox() is None, 'kept label changed ' + str(row['id']))
        require(pixels(final.crop(box), canvas.crop(box)).getbbox() is None, 'render mismatch ' + str(row['id']))
        diff.paste(0, box)
    require(diff.getbbox() is None, 'unauthorized pixel differences outside the approved boxes')
    if args.verify:
        require(sha(figure) == previous['figure_sha256'], 'hash mismatch')
        print('verified: status=%s labels=%d figure_sha256=%s' % (status, len(rows), previous['figure_sha256']))
        return
    mode = 'model_background' if clean is not None else 'offline'
    limitations = ['Pixel replay is not OCR. Inspect arrow associations, language and background visually.']
    if prov['model'] and not prov['provenance_verified']:
        limitations.append('clean plate has no tool receipt metadata: record the image-model call '
                           '(--model-meta) or state provenance_verified=false when reporting.')
    limitations.extend(name for name in dict.fromkeys(warnings))
    if pending:
        limitations.append('pending labels kept unchanged (original pixels): ' + ', '.join(pending))
    for k, spec in extra.items():
        if spec['inline']:
            continue
        write(out / spec['path'], {'case_id': case['case_id'], 'contract_key': k,
                                   'value': spec['value'], 'source_sha256': sha(original),
                                   'figure_sha256': sha(figure),
                                   'note': 'Written from an explicit --extra-outputs mapping; no placeholder values.'})
    write(audit, dict(labels=rows, outside_changed_pixels=0, mode=mode, model=args.model,
                      model_provenance=prov, status=status, pending_labels=pending,
                      source_sha256=sha(original), figure_sha256=sha(figure),
                      clean_sha256=sha(clean_file) if clean is not None else None,
                      glyph_coverage=glyph_summary,
                      checks={'png_readback': True, 'outside_rgba_exact': True,
                              'inside_boxes_replayed': True, 'glyph_coverage_recorded': True,
                              'ocr': 'not_run'},
                      limitations=limitations))
    write(out / 'result.json', dict(cnames, case_id=case['case_id'], status=status, mode=mode,
                                    pending_labels=pending, limitations=limitations))
    print('status=%s replaced=%d deleted=%d pending=%d figure=%s labels_check=%s mode=%s'
          % (status, sum(r['operation'] == 'replace' for r in rows), sum(r['operation'] == 'delete' for r in rows),
             len(pending), names['figure'], names['labels_check'], mode))
    if pending:
        print('pending labels kept unchanged: ' + ', '.join(pending))


def clean_msg(msg, inp, out):
    """Keep machine-specific absolute paths out of result.json limitations."""
    s = str(msg)
    for path, label in ((inp, '/input'), (out, '/app/output')):
        for p in {str(path), str(path).replace('\\', '\\\\'), str(path) + os.sep}:
            if p:
                s = s.replace(p, label)
    s = s.replace('/input\\', '/input/').replace('/app/output\\', '/app/output/')
    return s[:400]


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--input', type=Path, default=Path('/input'))
    p.add_argument('--output', type=Path, default=Path('/app/output'))
    for name in ['terms', 'rules', 'clean', 'source']:
        p.add_argument('--' + name, type=Path)
    p.add_argument('--model'); p.add_argument('--verify', action='store_true')
    p.add_argument('--probe', nargs='?', const=True, default=None)
    p.add_argument('--model-meta'); p.add_argument('--extra-outputs')
    p.add_argument('--strict', action='store_true')
    args = p.parse_args()
    inp, out = args.input.resolve(), args.output.resolve()
    try:
        require(inp != out and inp not in out.parents, 'use separate input and output directories')
        if args.probe is not None:
            if isinstance(args.probe, str):
                target = Path(args.probe)
            else:
                case = {}
                if (inp / 'case.json').is_file():
                    try:
                        case = read(inp / 'case.json')
                    except Exception:
                        case = {}
                target = locate_source(inp, case if isinstance(case, dict) else {}, None)
            require(target.is_file(), 'probe image not found: %s' % target)
            probe(target, out)
        if (inp / 'case.json').is_file():
            args.input, args.output = inp, out
            process(args)
        else:
            require(args.probe is not None, 'no case.json in input and no --probe requested')
    except (ValueError, KeyError, TypeError, OSError, FontNotFound, json.JSONDecodeError) as exc:
        msg = clean_msg(exc, inp, out)
        if inp != out and inp not in out.parents and (inp / 'case.json').is_file():
            try:
                case = read(inp / 'case.json')
            except Exception:
                case = {}
            notes = [msg]
            if args.verify:
                notes.append('verification failed: the files written earlier do not replay from the inputs')
            write(out / 'result.json', dict(case_id=case.get('case_id') if isinstance(case, dict) else None,
                                            status='fail', stage='verify' if args.verify else 'edit',
                                            limitations=notes))
        print(msg, file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
