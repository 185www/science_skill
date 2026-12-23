# -*- coding: utf-8 -*-
"""Template model: layouts/masters/placeholders, effective geometry, theme lookup."""
import posixpath
import re
import sys

sys.dont_write_bytecode = True

import pptxlib as P
from pptxlib import Lazy, local

# placeholder types that are inherited chrome, never content
CHROME_PH = ('dt', 'ftr', 'sldNum', 'hdr')

ROLE = {
    'title': 'title', 'ctrTitle': 'ctrTitle', 'subTitle': 'subTitle',
    'body': 'body', 'obj': 'body', 'tbl': 'body', 'chart': 'body', 'dgm': 'body', 'media': 'body',
    'clipArt': 'body', 'pic': 'pic', 'sldImg': 'pic', 'sldTxt': 'body',
}

BODY_GROUP = ('body', 'obj', 'tbl', 'chart', 'dgm', 'media', 'clipArt', 'sldTxt',
              'sldImg', 'pic')
TITLE_GROUP = ('title', 'ctrTitle')
SUB_GROUP = ('subTitle',)

def ph_key(el):
    """(type, idx) of a shape element, or None."""
    ph = P.ph_of(el)
    if ph is None:
        return None
    t = ph.get('type') or 'obj'
    idx = ph.get('idx')
    if idx is None:
        idx = '0'
    return (t, str(idx))

def ph_type_el(el):
    ph = P.ph_of(el)
    if ph is None:
        return None
    return ph.get('type') or 'obj'

def ph_idx_el(el):
    ph = P.ph_of(el)
    if ph is None:
        return None
    idx = ph.get('idx')
    return str(idx) if idx is not None else '0'

def xfrm_box(shp):
    """(x, y, cx, cy) from spPr/a:xfrm or xfrm, else None."""
    for c in shp:
        if not isinstance(c.tag, str):
            continue
        l = local(c.tag)
        if l in ('spPr', 'grpSpPr', 'xfrm'):
            xf = None
            if l == 'xfrm':
                xf = c
            else:
                for x in c:
                    if isinstance(x.tag, str) and local(x.tag) == 'xfrm':
                        xf = x
                        break
            if xf is None:
                continue
            off = ext = None
            for x in xf:
                if not isinstance(x.tag, str):
                    continue
                if local(x.tag) == 'off':
                    off = x
                elif local(x.tag) == 'ext':
                    ext = x
            if off is not None and ext is not None:
                try:
                    return (int(off.get('x')), int(off.get('y')),
                            int(ext.get('cx')), int(ext.get('cy')))
                except Exception:
                    return None
            return None
    return None

def apply_transform(box, tr):
    """Parent-space box of a child box under group transform tuple."""
    if box is None or tr is None:
        return box
    ox, oy, sx, sy = tr
    return (int(round(ox + box[0] * sx)), int(round(oy + box[1] * sy)),
            int(round(box[2] * sx)), int(round(box[3] * sy)))

def default_size_of(el):
    """Inherited first-level font size (hundredths of a point) from a shape's
    own txBody/lstStyle/lvl1pPr/defRPr, or None."""
    for c in el:
        if not isinstance(c.tag, str) or local(c.tag) != 'txBody':
            continue
        for l in c:
            if not isinstance(l.tag, str) or local(l.tag) != 'lstStyle':
                continue
            for lvl in l:
                if not isinstance(lvl.tag, str) or local(lvl.tag) != 'lvl1pPr':
                    continue
                for d in lvl:
                    if isinstance(d.tag, str) and local(d.tag) == 'defRPr':
                        try:
                            return int(d.get('sz'))
                        except Exception:
                            return None
    return None


class PlaceholderSpec(object):
    def __init__(self, el, part, source):
        self.el = el
        self.part = part
        self.source = source  # 'layout' or 'master'
        self.type = ph_type_el(el) or 'obj'
        self.idx = ph_idx_el(el) or '0'
        self.name = P.shape_name(el)
        self.explicit_box = xfrm_box(el)
        self.default_size = default_size_of(el)

class LayoutModel(object):
    """Parsed view of one layout + its master + theme."""
    def __init__(self, pkg, pres, layout_desc):
        self.pkg = pkg
        self.pres = pres
        self.part = layout_desc['part']
        self.name = layout_desc['name']
        self.master = layout_desc['master']
        self.xml = pkg.load(self.part)
        self.master_xml = pkg.load(self.master)
        self.layout_cache = {}
        if self.xml is not None:
            t = P.sp_tree(self.xml)
            for el in P.shape_elements(t):
                if P.is_placeholder(el):
                    spec = PlaceholderSpec(el, self.part, 'layout')
                    if spec.type not in CHROME_PH:
                        self.layout_cache[(spec.type, spec.idx)] = spec
        self.master_cache = self._parse_master()
        self.theme = self._theme_info()
        self.tx_sizes = self._text_style_sizes()
    def _parse_master(self):
        out = {}
        if self.master_xml is None:
            return out
        t = P.sp_tree(self.master_xml)
        for el in P.shape_elements(t):
            if P.is_placeholder(el):
                spec = PlaceholderSpec(el, self.master, 'master')
                out[(spec.type, spec.idx)] = spec
        return out
    def _text_style_sizes(self):
        """Sizes from the master txStyles (title/body/other lvl1 defRPr)."""
        out = {}
        if self.master_xml is None:
            return out
        for ch in self.master_xml.el:
            if not isinstance(ch.tag, str) or local(ch.tag) != 'txStyles':
                continue
            for style in ch:
                if not isinstance(style.tag, str):
                    continue
                key = local(style.tag)
                for lvl in style:
                    if not isinstance(lvl.tag, str) or local(lvl.tag) != 'lvl1pPr':
                        continue
                    for d in lvl:
                        if isinstance(d.tag, str) and local(d.tag) == 'defRPr':
                            try:
                                out[key] = int(d.get('sz'))
                            except Exception:
                                pass
        return out
    def placeholder_size(self, ph_tuple):
        """Inherited point size*100 for a placeholder key, from layout, master
        placeholder, master txStyles, else a conservative role default."""
        t, idx = ph_tuple
        spec = self.layout_cache.get((t, idx))
        if spec is not None and spec.default_size:
            return spec.default_size
        m = self.master_cache.get((t, idx))
        if m is not None and m.default_size:
            return m.default_size
        role = role_of(t)
        if role in TITLE_GROUP:
            return self.tx_sizes.get('titleStyle') or 2800
        if role in SUB_GROUP:
            return self.tx_sizes.get('bodyStyle') or 1800
        return self.tx_sizes.get('bodyStyle') or self.tx_sizes.get('otherStyle') or 1800
    def effective_box(self, ph_tuple):
        """(box, origin) for a (type, idx) placeholder key: layout xfrm, else master placeholder of same (type, idx), else master by role."""
        t, idx = ph_tuple
        spec = self.layout_cache.get((t, idx))
        if spec is not None and spec.explicit_box is not None:
            return spec.explicit_box, 'layout_placeholder'
        m = self.master_cache.get((t, idx))
        if m is not None and m.explicit_box is not None:
            return m.explicit_box, 'master_placeholder'
        # layout placeholders often omit xfrm and/or type: inherit from the
        # master placeholder with the same idx, then same role
        for (mt, mi), ms in self.master_cache.items():
            if ms.explicit_box is not None and mi == idx:
                return ms.explicit_box, 'master_placeholder_by_idx'
        for (mt, mi), ms in self.master_cache.items():
            if ms.explicit_box is None:
                continue
            if role_of(mt) == role_of(t) and role_of(t) != 'body':
                return ms.explicit_box, 'master_placeholder_by_role'
        if role_of(t) == 'body':
            for (mt, mi), ms in self.master_cache.items():
                if ms.explicit_box is not None and mt in ('body', 'obj'):
                    return ms.explicit_box, 'master_placeholder_by_role'
        return None, None
    # ---- theme
    def _theme_path(self, part):
        for r in self.pkg.rels(part):
            if P.kind_of(r['type']) == 'theme':
                return r['resolved']
        return None
    def _theme_info(self):
        """Return {major_font, minor_font, color_map, scheme_colors}."""
        out = {'major_font': None, 'minor_font': None, 'color_map': {}, 'scheme_colors': {}}
        if self.layout_xml_exists():
            # layout may override theme (rare); else master, else notes master
            pass
        theme_part = self._theme_path(self.master)
        if not theme_part:
            for r in self.pkg.rels('ppt/presentation.xml'):
                if P.kind_of(r['type']) == 'notesMaster':
                    theme_part = self._theme_path(r['resolved'])
        th = self.pkg.load(theme_part) if theme_part else None
        if th is not None:
            ts = th.find('themeElements', 'drawingml')
            if ts is not None:
                fs = ts.find('fontScheme', 'drawingml')
                if fs is not None:
                    mj = fs.find('majorFont', 'drawingml')
                    mn = fs.find('minorFont', 'drawingml')
                    out['major_font'] = _font_of(mj)
                    out['minor_font'] = _font_of(mn)
                cs = ts.find('clrScheme', 'drawingml')
                if cs is not None:
                    for c in cs.el:
                        if not isinstance(c.tag, str):
                            continue
                        lname = local(c.tag)
                        for x in c:
                            if isinstance(x.tag, str) and local(x.tag) in ('srgbClr', 'sysClr'):
                                out['scheme_colors'][lname] = x.get('val') or x.get('lastClr') or ''
                                break
        # color map from master
        if self.master_xml is not None:
            for c in self.master_xml.el:
                if isinstance(c.tag, str) and local(c.tag) == 'clrMap':
                    for k, v in c.attrib.items():
                        out['color_map'][local(k)] = v
                    break
        return out
    def layout_xml_exists(self):
        return self.xml is not None

def _font_of(font_el):
    if font_el is None:
        return None
    for c in font_el:
        if isinstance(c.tag, str) and local(c.tag) in ('latin', 'ea'):
            # prefer latin
            if local(c.tag) == 'latin':
                return c.get('typeface')
    return None

def role_of(t):
    return ROLE.get(t, 'body')

def match_score(src_key, dst_key):
    """Higher is better. src/dst are (type, idx). Compatible placeholders inherit geometry from the target layout, so a picture/table/chart placeholder ma..."""
    st, si = src_key
    dt, di = dst_key
    if st == dt and si == di:
        return 100
    if st == dt:
        return 95
    if st in TITLE_GROUP and dt in TITLE_GROUP:
        return 88 if si == di else 84
    if st in SUB_GROUP and dt in SUB_GROUP:
        return 88 if si == di else 84
    if st in BODY_GROUP and dt in BODY_GROUP:
        score = 72 if si == di else 64
        if st in ('pic', 'sldImg') and dt in ('pic', 'sldImg'):
            score += 12
        elif st in ('tbl', 'chart', 'dgm') and dt in ('tbl', 'chart', 'dgm', 'obj', 'body'):
            score += 6
        return score
    if st in SUB_GROUP and dt in BODY_GROUP:
        return 52
    if st in BODY_GROUP and dt in SUB_GROUP:
        return 46
    return 0


def classify_shape(el):
    """Role of a non-placeholder layout/master shape: logo / title / body /
    figure / table / chart / decoration. Uses tag, media and shape name."""
    name = (P.shape_name(el) or '')
    low = name.casefold()
    tag = local(el.tag)
    if tag == 'pic':
        return 'figure'
    if tag == 'graphicFrame':
        for x in el.iter():
            if isinstance(x.tag, str):
                l = local(x.tag)
                if l == 'tbl':
                    return 'table'
                if l == 'chart':
                    return 'chart'
        return 'figure'
    if tag == 'cxnSp':
        return 'decoration'
    if any(k in low for k in ('logo', '校徽', '校标', '标志', 'emblem', 'brand')):
        return 'logo'
    if any(k in low for k in ('title', '标题')):
        return 'title'
    if any(k in low for k in ('body', 'content', '正文', '内容', 'text')):
        return 'body'
    return 'decoration'


def template_spec(pkg, pres):
    """Machine-readable fill contract for a target template.

    Per layout: placeholders with (type, idx, role, geometry, inherited font
    family/size), non-placeholder shape roles, and an explicit recommendation
    of which layout to use for cover / section / content / figure / title-only
    pages.  Downstream mapping (adapt.py) selects placeholders by type/role
    groups, never by hard-coded shape index."""
    layouts = []
    theme = {}
    for lay in pres.layout_parts():
        lm = LayoutModel(pkg, pres, lay)
        if not theme:
            theme = dict(lm.theme)
        root = pkg.load(lay['part'])
        ltype = ''
        if root is not None:
            ltype = root.el.get('type') or ''
        phs, shapes = [], []
        if lm.xml is not None:
            tree = P.sp_tree(lm.xml)
            for el in P.shape_elements(tree):
                if P.is_placeholder(el):
                    continue
                shapes.append({
                    'name': P.shape_name(el),
                    'tag': local(el.tag),
                    'role': classify_shape(el),
                    'geometry': list(xfrm_box(el)) if xfrm_box(el) else None,
                })
        for (t, idx), spec in sorted(lm.layout_cache.items()):
            box, origin = lm.effective_box((t, idx))
            role = role_of(t)
            phs.append({
                'type': t,
                'idx': idx,
                'role': role,
                'name': spec.name,
                'geometry': list(box) if box else None,
                'geometry_origin': origin,
                'font': {
                    'theme': 'major' if role in TITLE_GROUP else 'minor',
                    'size_pt': round(lm.placeholder_size((t, idx)) / 100.0, 1),
                    'family': lm.theme.get('major_font') if role in TITLE_GROUP
                    else lm.theme.get('minor_font'),
                },
            })
        roles = sorted(set(p['role'] for p in phs))
        layouts.append({
            'name': lay['name'],
            'part': lay['part'],
            'master': lay['master'],
            'layout_type': ltype,
            'placeholders': phs,
            'shapes': shapes,
            'roles': roles,
        })
    # ---- recommended layout per page role
    def hint(lay, words):
        n = (lay['name'] or '').casefold() + ' ' + (lay.get('layout_type') or '').casefold()
        return 12 if any(w in n for w in words) else 0

    def pick(kind):
        best = None
        for lay in layouts:
            roles = set(lay['roles'])
            names = [p['name'].casefold() for p in lay['placeholders']]
            score = 0
            if kind == 'cover':
                if 'ctrTitle' in roles:
                    score += 30
                if 'subTitle' in roles:
                    score += 5
                if 'body' in roles:
                    score -= 8
                score += hint(lay, ('title slide', 'cover', 'opening', '封面', '首页'))
            elif kind == 'section':
                if 'subTitle' in roles and ({'title', 'ctrTitle'} & roles):
                    score += 22
                if 'body' in roles:
                    score -= 10
                score += hint(lay, ('section', 'chapter', 'divider', '目录', '章节'))
            elif kind == 'content':
                if 'title' in roles:
                    score += 10
                if 'body' in roles:
                    score += 20
                if 'pic' in roles:
                    score -= 8
                score += hint(lay, ('content', 'body', 'text', '正文', '内容', 'bullet'))
            elif kind == 'figure':
                if 'title' in roles:
                    score += 8
                if 'pic' in roles:
                    score += 25
                score += hint(lay, ('picture', 'figure', 'image', 'caption', '图'))
            elif kind == 'title_only':
                if 'title' in roles and not ({'body', 'pic', 'subTitle'} & roles):
                    score += 25
                score += hint(lay, ('title only', '仅标题', 'section header'))
            if score > 0 and (best is None or score > best[0]):
                best = (score, lay['name'])
        return best[1] if best else None

    return {
        'schema': 'template_spec/1',
        'canvas': {'cx': pres.size[0], 'cy': pres.size[1]},
        'theme': {
            'major_font': theme.get('major_font'),
            'minor_font': theme.get('minor_font'),
            'scheme_colors': theme.get('scheme_colors') or {},
            'color_map': theme.get('color_map') or {},
        },
        'layouts': layouts,
        'recommended_layouts': {k: pick(k) for k in
                                ('cover', 'section', 'content', 'figure', 'title_only')},
        'mapping_policy': 'placeholders are matched by type/role groups '
                          '(title/ctrTitle, subTitle, body/obj/pic/tbl/chart), '
                          'same type+idx preferred; shape ids are never used as keys',
    }
