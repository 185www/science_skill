# -*- coding: utf-8 -*-
"""selftest.py: end-to-end checks for the academic-template-transfer skill.

Standard library only (zipfile + ElementTree; no python-pptx, no lxml import in
this process).  Synthetic 4-slide 4:3 starting decks and 16:9 target templates
(masters, layouts, theme, notes master, pictures, table, group) are generated
into a tempfile.mkdtemp() directory, scripts/verify.py runs as a subprocess with
PYTHONDONTWRITEBYTECODE=1, and the produced package / result.json are checked as
a black box.  Nothing is written into the skill directory.

Run:   python -B selftest.py
Exit:  0 when every executed check passed (SKIP lines may be present on hosts
       without lxml or without a suppressible PDF renderer), 1 otherwise.
"""
import base64
import copy
import hashlib
import json
import os
import posixpath
import shutil
import subprocess
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
VERIFY = os.path.join(HERE, 'scripts', 'verify.py')
CASE_ID = 'selftest-p3-001'
EXPECTED_LAYOUTS = ['Opening', 'Findings', 'Title Only', 'Picture with Caption']
DX_43_TO_169 = 1524000   # (12192000 - 9144000) / 2
PNG_RED = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAYAAADED76LAAAAFklEQVR42mP8z8Dwn4EIwDiq'
    'kKEKAAAmzQIB7Y2sFAAAAABJRU5ErkJggg==')
PNG_BLUE = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAYAAADED76LAAAAFklEQVR42mNkYPj/n4EIwDiq'
    'kKEKAAA7AQH7qXkFAAAAAElFTkSuQmCC')


# ============================================================ synthetic OOXML
A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
REL = 'http://schemas.openxmlformats.org/package/2006/relationships'
CT_NS = 'http://schemas.openxmlformats.org/package/2006/content-types'
ODX = 'application/vnd.openxmlformats-officedocument.'
DECL = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
SLIDE = ODX + 'presentationml.slide+xml'
LAYOUT = ODX + 'presentationml.slideLayout+xml'
MASTER = ODX + 'presentationml.slideMaster+xml'
THEME_CT = ODX + 'theme+xml'
NOTES_MASTER = ODX + 'presentationml.notesMaster+xml'
NOTES_SLIDE = ODX + 'presentationml.notesSlide+xml'
CORE_CT = 'application/vnd.openxmlformats-package.core-properties+xml'
CORE_REL = 'http://schemas.openxmlformats.org/package/2006/relationships/core-properties'
CORE = (DECL + '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><dc:title>Selftest synthetic deck</dc:title>'
        '<dc:creator>selftest</dc:creator><cp:lastModifiedBy>selftest</cp:lastModifiedBy></cp:coreProperties>')


def esc(s):
    return (s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
            .replace('"', '&quot;'))


def zip_write(path, files):
    """Deterministic zip (fixed timestamp) so synthetic inputs are reproducible."""
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            if isinstance(data, str):
                data = data.encode('utf-8')
            info = zipfile.ZipInfo(filename=name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0x20 << 16
            z.writestr(info, data)


def theme_xml(name, major, minor, accent1):
    return (DECL +
            '<a:theme xmlns:a="%s" name="%s"><a:themeElements>' % (A, esc(name)) +
            '<a:clrScheme name="%s">' % esc(name) +
            '<a:dk1><a:srgbClr val="111111"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1>'
            '<a:dk2><a:srgbClr val="223344"/></a:dk2><a:lt2><a:srgbClr val="EEEEEE"/></a:lt2>'
            '<a:accent1><a:srgbClr val="%s"/></a:accent1><a:accent2><a:srgbClr val="C0504D"/></a:accent2>' % accent1 +
            '<a:accent3><a:srgbClr val="9BBB59"/></a:accent3><a:accent4><a:srgbClr val="8064A2"/></a:accent4>'
            '<a:accent5><a:srgbClr val="4BACC6"/></a:accent5><a:accent6><a:srgbClr val="F79646"/></a:accent6>'
            '<a:hlink><a:srgbClr val="0000FF"/></a:hlink><a:folHlink><a:srgbClr val="800080"/></a:folHlink>'
            '</a:clrScheme>' +
            '<a:fontScheme name="%s"><a:majorFont><a:latin typeface="%s"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont>'
            '<a:minorFont><a:latin typeface="%s"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont></a:fontScheme>'
            % (esc(name), esc(major), esc(minor)) +
            '<a:fmtScheme name="%s">' % esc(name) +
            '<a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst>'
            '<a:lnStyleLst><a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:prstDash val="solid"/></a:ln><a:ln w="19050"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:prstDash val="solid"/></a:ln><a:ln w="28575"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:prstDash val="solid"/></a:ln></a:lnStyleLst>'
            '<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>'
            '<a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst>'
            '</a:fmtScheme></a:themeElements><a:objectDefaults/><a:extraClrSchemeLst/></a:theme>')


def xfrm(x, y, cx, cy):
    return '<a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm>' % (x, y, cx, cy)


def run_el(text, rpr=''):
    return '<a:r>%s<a:t>%s</a:t></a:r>' % (rpr, esc(text))


def para(runs, ppr=''):
    return '<a:p>%s%s</a:p>' % (ppr, runs)


def ph_sp(sid, name, ph, box, paras, lst_style='<a:lstStyle/>', body_pr='<a:bodyPr/>'):
    sp_pr = xfrm(*box) if box else ''
    return ('<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr>%s</p:nvPr></p:nvSpPr>'
            '<p:spPr>%s</p:spPr><p:txBody>%s%s%s</p:txBody></p:sp>'
            % (sid, esc(name), ph, sp_pr, body_pr, lst_style, paras))


def layout_sp(sid, name, ph_attrs, box):
    return ('<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph %s/></p:nvPr></p:nvSpPr>'
            '<p:spPr>%s</p:spPr><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="en-US"/></a:p></p:txBody></p:sp>'
            % (sid, esc(name), ph_attrs, xfrm(*box)))


def _tree(inner):
    return ('<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
            + inner + '</p:spTree>')


def layout_xml(name, ltype, placeholders):
    return (DECL + '<p:sldLayout xmlns:a="%s" xmlns:r="%s" xmlns:p="%s" type="%s" preserve="1"><p:cSld name="%s">%s</p:cSld>'
            '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>'
            % (A, R, P, ltype, esc(name), _tree(''.join(placeholders))))


def layouts_for(W, H):
    """Four target layouts shared by source (4:3) and template (16:9) decks."""
    return [
        ('Opening', 'title', [
            layout_sp(2, 'Title 1', 'type="ctrTitle"', (685800, 1828800, W - 1371600, 1371600)),
            layout_sp(3, 'Subtitle 2', 'type="subTitle" idx="1"', (1371600, 3474720, W - 2743200, 1371600)),
        ]),
        ('Findings', 'obj', [
            layout_sp(2, 'Title 1', 'type="title"', (457200, 274320, W - 914400, 1143000)),
            layout_sp(3, 'Content Placeholder 2', 'type="body" idx="1"', (457200, 1600200, W - 914400, H - 2286000)),
        ]),
        ('Title Only', 'titleOnly', [
            layout_sp(2, 'Title 1', 'type="title"', (457200, 274320, W - 914400, 1143000)),
        ]),
        ('Picture with Caption', 'picTx', [
            layout_sp(2, 'Title 1', 'type="title"', (2286000, H - 2057400, W - 4572000, 731520)),
            layout_sp(3, 'Picture Placeholder 2', 'type="pic" idx="1"', (2286000, 685800, W - 4572000, H - 2926080)),
            layout_sp(4, 'Text Placeholder 3', 'type="body" idx="2"', (2286000, H - 1280160, W - 4572000, 1097280)),
        ]),
    ]


def master_xml(W, H, layouts):
    ph = [
        ('<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title Placeholder 1"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>'
         '<p:spPr>%s<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
         '<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US"/><a:t>Master title style</a:t></a:r></a:p></p:txBody></p:sp>'
         % xfrm(457200, 274320, W - 914400, 1143000)),
        ('<p:sp><p:nvSpPr><p:cNvPr id="3" name="Text Placeholder 2"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>'
         '<p:spPr>%s<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
         '<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US"/><a:t>Master body style</a:t></a:r></a:p></p:txBody></p:sp>'
         % xfrm(457200, 1600200, W - 914400, H - 2286000)),
    ]
    ids = ''.join('<p:sldLayoutId id="%d" r:id="rId%d"/>' % (2147483649 + i, i + 1) for i in range(len(layouts)))
    return (DECL + '<p:sldMaster xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"><p:cSld>%s</p:cSld>'
            '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
            '<p:sldLayoutIdLst>%s</p:sldLayoutIdLst></p:sldMaster>' % (A, R, P, _tree(''.join(ph)), ids))


def notes_master_xml():
    sp = ('<p:sp><p:nvSpPr><p:cNvPr id="2" name="Slide Image Placeholder 1"/><p:cNvSpPr><a:spLocks noGrp="1" noRot="1" noChangeAspect="1"/></p:cNvSpPr><p:nvPr><p:ph type="sldImg" idx="2"/></p:nvPr></p:nvSpPr>'
          '<p:spPr><a:xfrm><a:off x="1016000" y="889000"/><a:ext cx="4572000" cy="3429000"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
          '<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="en-US"/></a:p></p:txBody></p:sp>'
          '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Notes Placeholder 2"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="3" sz="quarter"/></p:nvPr></p:nvSpPr>'
          '<p:spPr><a:xfrm><a:off x="685800" y="4572000"/><a:ext cx="6858000" cy="3657600"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
          '<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="en-US"/></a:p></p:txBody></p:sp>')
    return (DECL + '<p:notesMaster xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"><p:cSld>%s</p:cSld>'
            '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
            '</p:notesMaster>' % (A, R, P, _tree(sp)))


def notes_slide_xml(text):
    sp = ('<p:sp><p:nvSpPr><p:cNvPr id="2" name="Slide Image Placeholder 1"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="sldImg" idx="2"/></p:nvPr></p:nvSpPr><p:spPr/></p:sp>'
          '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Notes Placeholder 2"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="3" sz="quarter"/></p:nvPr></p:nvSpPr><p:spPr/>'
          '<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US"/><a:t>%s</a:t></a:r></a:p></p:txBody></p:sp>' % esc(text))
    return (DECL + '<p:notes xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"><p:cSld>%s</p:cSld>'
            '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>' % (A, R, P, _tree(sp)))


def slide_xml(shapes):
    return (DECL + '<p:sld xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"><p:cSld>%s</p:cSld>'
            '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>' % (A, R, P, _tree(''.join(shapes))))


def table_xml(sid, name, box, data):
    rows = []
    for r in data:
        cells = ''.join('<a:tc><a:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="1200"/><a:t>%s</a:t></a:r></a:p></a:txBody><a:tcPr/></a:tc>' % esc(c) for c in r)
        rows.append('<a:tr h="609600">%s</a:tr>' % cells)
    ncol = len(data[0])
    grid = ''.join('<a:gridCol w="%d"/>' % (box[2] // ncol) for _ in range(ncol))
    return ('<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="%d" name="%s"/><p:cNvGraphicFramePr><a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr><p:nvPr/></p:nvGraphicFramePr>'
            '<p:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></p:xfrm>'
            '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table"><a:tbl><a:tblPr firstRow="1" bandRow="1"/><a:tblGrid>%s</a:tblGrid>%s</a:tbl></a:graphicData></a:graphic></p:graphicFrame>'
            % (sid, esc(name), box[0], box[1], box[2], box[3], grid, ''.join(rows)))


def pic_xml(sid, name, ph, box, rid, crop=''):
    return ('<p:pic><p:nvPicPr><p:cNvPr id="%d" name="%s"/><p:cNvPicPr><a:picLocks noGrp="1" noChangeAspect="1"/></p:cNvPicPr><p:nvPr>%s</p:nvPr></p:nvPicPr>'
            '<p:blipFill><a:blip r:embed="%s"/>%s<a:stretch><a:fillRect/></a:stretch></p:blipFill>'
            '<p:spPr>%s<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
            % (sid, esc(name), ph, rid, ('<a:srcRect %s/>' % crop) if crop else '', xfrm(*box)))


def textbox_xml(sid, name, box, text, sz=1400):
    return ('<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
            '<p:spPr>%s<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
            '<p:txBody><a:bodyPr wrap="none"/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="%d"/><a:t>%s</a:t></a:r></a:p></p:txBody></p:sp>'
            % (sid, esc(name), xfrm(*box), sz, esc(text)))


def group_xml(sid, name, box, children):
    return ('<p:grpSp><p:nvGrpSpPr><p:cNvPr id="%d" name="%s"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/><a:chOff x="0" y="0"/><a:chExt cx="%d" cy="%d"/></a:xfrm></p:grpSpPr>'
            '%s</p:grpSp>' % (sid, esc(name), box[0], box[1], box[2], box[3], box[2], box[3], ''.join(children)))


def app_xml(slides, notes, fmt):
    return (DECL + '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
            '<TotalTime>1</TotalTime><Words>0</Words><Application>Selftest</Application><PresentationFormat>%s</PresentationFormat><Paragraphs>0</Paragraphs><Slides>%d</Slides><Notes>%d</Notes><HiddenSlides>0</HiddenSlides><MMClips>0</MMClips><ScaleCrop>false</ScaleCrop><Company></Company><LinksUpToDate>false</LinksUpToDate><SharedDoc>false</SharedDoc><HyperlinksChanged>false</HyperlinksChanged><AppVersion>16.0000</AppVersion></Properties>'
            % (esc(fmt), slides, notes))


def rels_xml(items):
    out = [DECL + '<Relationships xmlns="%s">' % REL]
    for rid, typ, tgt in items:
        full = typ if typ.startswith('http') else 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/' + typ
        out.append('<Relationship Id="%s" Type="%s" Target="%s"/>' % (rid, full, tgt))
    out.append('</Relationships>')
    return ''.join(out)


def ctypes(overrides, with_png=True):
    out = [DECL + '<Types xmlns="%s">' % CT_NS,
           '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
           '<Default Extension="xml" ContentType="application/xml"/>']
    if with_png:
        out.append('<Default Extension="png" ContentType="image/png"/>')
    for name, ct in overrides:
        out.append('<Override PartName="/%s" ContentType="%s"/>' % (name, ct))
    out.append('</Types>')
    return ''.join(out)


NOTE_TEXTS = [
    '开场备注：说明研究背景与问题。σ = 1.25 mS/cm',
    '方法备注：比较三种表征手段，注意 82% 这一数字。η = 91.5%',
    'Result notes: mention Table 1 and Fig. 1 error bars (±0.05 °C).',
    '结论备注：限制条件包括高温循环与量产放大。',
]
SRC_W, SRC_H = 9144000, 6858000
TPL_W, TPL_H = 12192000, 6858000


def build_source_deck(path, overflow=False):
    W, H = SRC_W, SRC_H
    layouts = layouts_for(W, H)
    files = {}
    ov = [('ppt/presentation.xml', ODX + 'presentationml.presentation.main+xml'),
          ('ppt/slideMasters/slideMaster1.xml', MASTER),
          ('ppt/theme/theme1.xml', THEME_CT),
          ('ppt/notesMasters/notesMaster1.xml', NOTES_MASTER),
          ('docProps/app.xml', ODX + 'extended-properties+xml'),
          ('docProps/core.xml', CORE_CT)]
    ov += [('ppt/slideLayouts/slideLayout%d.xml' % (i + 1), LAYOUT) for i in range(len(layouts))]
    for i in range(1, 5):
        ov += [('ppt/slides/slide%d.xml' % i, SLIDE), ('ppt/notesSlides/notesSlide%d.xml' % i, NOTES_SLIDE)]
    files['[Content_Types].xml'] = ctypes(ov)
    files['_rels/.rels'] = rels_xml([
        ('rId1', 'officeDocument', 'ppt/presentation.xml'),
        ('rId2', CORE_REL, 'docProps/core.xml'),
        ('rId3', 'extended-properties', 'docProps/app.xml')])
    files['docProps/app.xml'] = app_xml(4, 4, 'On-screen Show (4:3)')
    files['docProps/core.xml'] = CORE
    files['ppt/presentation.xml'] = (DECL +
        '<p:presentation xmlns:a="%s" xmlns:r="%s" xmlns:p="%s" saveSubsetFonts="1">' % (A, R, P) +
        '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        '<p:notesMasterIdLst><p:notesMasterId r:id="rId6"/></p:notesMasterIdLst>'
        '<p:sldIdLst><p:sldId id="256" r:id="rId2"/><p:sldId id="257" r:id="rId3"/><p:sldId id="258" r:id="rId4"/><p:sldId id="259" r:id="rId5"/></p:sldIdLst>'
        '<p:sldSz cx="%d" cy="%d" type="screen4x3"/><p:notesSz cx="6858000" cy="9144000"/>'
        '<p:defaultTextStyle><a:defPPr><a:defRPr lang="en-US"/></a:defPPr></p:defaultTextStyle></p:presentation>' % (W, H))
    files['ppt/_rels/presentation.xml.rels'] = rels_xml([
        ('rId1', 'slideMaster', 'slideMasters/slideMaster1.xml'),
        ('rId2', 'slide', 'slides/slide1.xml'), ('rId3', 'slide', 'slides/slide2.xml'),
        ('rId4', 'slide', 'slides/slide3.xml'), ('rId5', 'slide', 'slides/slide4.xml'),
        ('rId6', 'notesMaster', 'notesMasters/notesMaster1.xml')])
    files['ppt/theme/theme1.xml'] = theme_xml('Selftest Source Theme 4x3', 'Cambria', 'Calibri', '4F81BD')
    files['ppt/slideMasters/slideMaster1.xml'] = master_xml(W, H, layouts)
    files['ppt/slideMasters/_rels/slideMaster1.xml.rels'] = rels_xml(
        [('rId%d' % (i + 1), 'slideLayout', '../slideLayouts/slideLayout%d.xml' % (i + 1)) for i in range(len(layouts))] +
        [('rId5', 'theme', '../theme/theme1.xml')])
    for i, (name, ltype, phs) in enumerate(layouts):
        files['ppt/slideLayouts/slideLayout%d.xml' % (i + 1)] = layout_xml(name, ltype, phs)
        files['ppt/slideLayouts/_rels/slideLayout%d.xml.rels' % (i + 1)] = rels_xml([('rId1', 'slideMaster', '../slideMasters/slideMaster1.xml')])
    files['ppt/notesMasters/notesMaster1.xml'] = notes_master_xml()
    files['ppt/notesMasters/_rels/notesMaster1.xml.rels'] = rels_xml([('rId1', 'theme', '../theme/theme1.xml')])

    # slide 1: Opening (ctrTitle + subTitle), geometry inherited from the layout
    s1 = [
        ph_sp(2, 'Title 1', '<p:ph type="ctrTitle"/>', None, para(run_el('Solid-state battery interfaces', '<a:rPr lang="en-US"/>'))),
        ph_sp(3, 'Subtitle 2', '<p:ph type="subTitle" idx="1"/>', None, para(run_el('A. Researcher | 2026', '<a:rPr lang="en-US"/>'))),
    ]
    # slide 2: Findings with explicit geometry + visual overrides on both placeholders
    title2 = ('<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title 1"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>'
              '<p:spPr>%s</p:spPr><p:txBody><a:bodyPr anchor="t"/><a:lstStyle/>'
              '<a:p><a:pPr algn="ctr"/><a:r><a:rPr lang="en-US" sz="1800" b="1" dirty="0"><a:solidFill><a:srgbClr val="C00000"/></a:solidFill><a:latin typeface="Arial"/></a:rPr><a:t>Research question and methods</a:t></a:r></a:p></p:txBody></p:sp>'
              % xfrm(182880, 91440, 8778240, 457200))
    body2 = ('<p:sp><p:nvSpPr><p:cNvPr id="3" name="Content Placeholder 2"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>'
             '<p:spPr>%s</p:spPr><p:txBody><a:bodyPr><a:normAutofit/></a:bodyPr><a:lstStyle/>'
             '<a:p><a:pPr lvl="0" marL="285750"/><a:r><a:rPr lang="en-US" sz="1400" b="1"><a:solidFill><a:srgbClr val="008000"/></a:solidFill></a:rPr><a:t>Li dendrites grow at 2.5 mA/cm2</a:t></a:r></a:p>'
             '<a:p><a:pPr lvl="1" marL="571500"/><a:r><a:rPr lang="en-US" sz="1400" b="1"><a:solidFill><a:srgbClr val="008000"/></a:solidFill></a:rPr><a:t>Capacity retention 82%% after 500 cycles</a:t></a:r></a:p></p:txBody></p:sp>'
             % xfrm(365760, 1371600, 8412480, 5029200))
    if overflow:
        long_paras = ''.join(
            '<a:p><a:r><a:rPr lang="en-US" sz="1400"/><a:t>Overflow body line %d keeps tested evidence wording.</a:t></a:r></a:p>' % j
            for j in range(1, 25))
        body2 = body2.replace('</p:txBody></p:sp>', long_paras + '</p:txBody></p:sp>', 1)
    s2 = [title2, body2]
    # slide 3: Title Only + free table, cropped picture, textbox, group
    s3 = [
        ph_sp(2, 'Title 1', '<p:ph type="title"/>', None, para(run_el('Results: table and figure', '<a:rPr lang="en-US"/>'))),
        table_xml(4, 'Table 3', (457200, 1645920, 4114800, 1828800),
                  [['Sample', 'σ (mS/cm)', 'η (%)'], ['A1', '1.25', '91.5'], ['B2', '0.88', '87.0']]),
        pic_xml(5, 'Picture 4', '', (5120640, 1463040, 2194560, 1645920), 'rId2', 'l="10000" t="0" r="10000" b="0"'),
        textbox_xml(6, 'TextBox 5', (457200, 3840480, 6858000, 731520), 'Table 1. Ionic conductivity and efficiency (n = 3).'),
        group_xml(7, 'Group 6', (5303520, 4160520, 3200400, 1097280), [
            textbox_xml(8, 'TextBox 7', (0, 0, 3200400, 502920), 'Grouped note A'),
            textbox_xml(9, 'TextBox 8', (0, 594360, 3200400, 502920), 'Grouped note B'),
        ]),
    ]
    if overflow:
        s3.append(
            '<p:sp><p:nvSpPr><p:cNvPr id="10" name="Overflow Note"/>'
            '<p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
            '<p:spPr>%s<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
            '<p:txBody><a:bodyPr wrap="square"/><a:lstStyle/>'
            '<a:p><a:r><a:rPr lang="en-US" sz="1800"/><a:t>%s</a:t></a:r></a:p>'
            '</p:txBody></p:sp>'
            % (xfrm(457200, 4700000, 3657600, 914400),
               esc('Overflow note: this deliberately long sentence must shrink step by step '
                   'down the readability ladder instead of being clipped by the text box.')))
    # slide 4: Picture with Caption (title + picture placeholder + body placeholder idx 2)
    s4 = [
        ph_sp(2, 'Title 1', '<p:ph type="title"/>', None, para(run_el('Conclusion and limits', '<a:rPr lang="en-US"/>'))),
        pic_xml(3, 'Picture Placeholder 2', '<p:ph type="pic" idx="1"/>', (1828800, 685800, 5486400, 4114800), 'rId2'),
        ph_sp(4, 'Text Placeholder 3', '<p:ph type="body" idx="2"/>', (1828800, 4434840, 5486400, 1188720),
              para(run_el('Open questions remain at 4.5 V.', '<a:rPr lang="en-US" sz="1600" b="1"/>'))),
    ]
    slides = [(s1, 1, []), (s2, 2, []), (s3, 3, [('rId2', 'image', '../media/image1.png')]),
              (s4, 4, [('rId2', 'image', '../media/image2.png')])]
    for i, (shapes, lay_no, extra) in enumerate(slides, 1):
        files['ppt/slides/slide%d.xml' % i] = slide_xml(shapes)
        files['ppt/slides/_rels/slide%d.xml.rels' % i] = rels_xml(
            [('rId1', 'slideLayout', '../slideLayouts/slideLayout%d.xml' % lay_no)] + extra +
            [('rId9', 'notesSlide', '../notesSlides/notesSlide%d.xml' % i)])
        files['ppt/notesSlides/notesSlide%d.xml' % i] = notes_slide_xml(NOTE_TEXTS[i - 1])
        files['ppt/notesSlides/_rels/notesSlide%d.xml.rels' % i] = rels_xml([
            ('rId1', 'notesMaster', '../notesMasters/notesMaster1.xml'),
            ('rId2', 'slide', '../slides/slide%d.xml' % i)])
    files['ppt/media/image1.png'] = PNG_RED
    files['ppt/media/image2.png'] = PNG_BLUE
    zip_write(path, files)


def build_template(path, with_sample=False):
    """16:9 target template; zero slides by default, optional sample slide variant."""
    W, H = TPL_W, TPL_H
    layouts = layouts_for(W, H)
    files = {}
    ov = [('ppt/presentation.xml', ODX + 'presentationml.presentation.main+xml'),
          ('ppt/slideMasters/slideMaster1.xml', MASTER),
          ('ppt/theme/theme1.xml', THEME_CT),
          ('docProps/app.xml', ODX + 'extended-properties+xml'),
          ('docProps/core.xml', CORE_CT)]
    ov += [('ppt/slideLayouts/slideLayout%d.xml' % (i + 1), LAYOUT) for i in range(len(layouts))]
    if with_sample:
        ov += [('ppt/slides/slide1.xml', SLIDE), ('ppt/notesSlides/notesSlide1.xml', NOTES_SLIDE)]
    files['[Content_Types].xml'] = ctypes(ov, with_png=False)
    files['_rels/.rels'] = rels_xml([
        ('rId1', 'officeDocument', 'ppt/presentation.xml'),
        ('rId2', CORE_REL, 'docProps/core.xml'),
        ('rId3', 'extended-properties', 'docProps/app.xml')])
    files['docProps/app.xml'] = app_xml(1 if with_sample else 0, 1 if with_sample else 0, 'Widescreen')
    files['docProps/core.xml'] = CORE
    sld_ids = '<p:sldIdLst><p:sldId id="256" r:id="rId3"/></p:sldIdLst>' if with_sample else ''
    files['ppt/presentation.xml'] = (DECL +
        '<p:presentation xmlns:a="%s" xmlns:r="%s" xmlns:p="%s" saveSubsetFonts="1">' % (A, R, P) +
        '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>' + sld_ids +
        '<p:sldSz cx="%d" cy="%d" type="screen16x9"/><p:notesSz cx="6858000" cy="9144000"/>'
        '<p:defaultTextStyle><a:defPPr><a:defRPr lang="en-US"/></a:defPPr></p:defaultTextStyle></p:presentation>' % (W, H))
    prels = [('rId1', 'slideMaster', 'slideMasters/slideMaster1.xml'),
             ('rId2', 'theme', 'theme/theme1.xml')]
    if with_sample:
        prels.append(('rId3', 'slide', 'slides/slide1.xml'))
    files['ppt/_rels/presentation.xml.rels'] = rels_xml(prels)
    files['ppt/theme/theme1.xml'] = theme_xml('Selftest Template Theme 16x9', 'Times New Roman', 'Arial', '0B6E4F')
    files['ppt/slideMasters/slideMaster1.xml'] = master_xml(W, H, layouts)
    files['ppt/slideMasters/_rels/slideMaster1.xml.rels'] = rels_xml(
        [('rId%d' % (i + 1), 'slideLayout', '../slideLayouts/slideLayout%d.xml' % (i + 1)) for i in range(len(layouts))] +
        [('rId5', 'theme', '../theme/theme1.xml')])
    for i, (name, ltype, phs) in enumerate(layouts):
        lx = layout_xml(name, ltype, phs)
        if name == 'Opening':
            logo = ('<p:sp><p:nvSpPr><p:cNvPr id="20" name="University Logo"/>'
                    '<p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                    '<p:spPr>%s<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                    '<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="en-US"/></a:p></p:txBody></p:sp>'
                    % xfrm(W - 1000000, 120000, 700000, 500000))
            lx = lx.replace('</p:spTree>', logo + '</p:spTree>')
        files['ppt/slideLayouts/slideLayout%d.xml' % (i + 1)] = lx
        files['ppt/slideLayouts/_rels/slideLayout%d.xml.rels' % (i + 1)] = rels_xml([('rId1', 'slideMaster', '../slideMasters/slideMaster1.xml')])
    if with_sample:
        files['ppt/slides/slide1.xml'] = slide_xml([
            ph_sp(2, 'Title 1', '<p:ph type="ctrTitle"/>', None, para(run_el('TEMPLATE SAMPLE SLIDE - MUST NOT APPEAR', '<a:rPr lang="en-US"/>'))),
            ph_sp(3, 'Subtitle 2', '<p:ph type="subTitle" idx="1"/>', None, para(run_el('sample subtitle', '<a:rPr lang="en-US"/>'))),
        ])
        files['ppt/slides/_rels/slide1.xml.rels'] = rels_xml([('rId1', 'slideLayout', '../slideLayouts/slideLayout1.xml')])
        files['ppt/notesSlides/notesSlide1.xml'] = notes_slide_xml('template sample notes must not leak')
        files['ppt/notesSlides/_rels/notesSlide1.xml.rels'] = rels_xml([
            ('rId2', 'slide', '../slides/slide1.xml')])
    zip_write(path, files)


# ============================================================ black-box helpers
def q(ns, tag):
    return '{%s}%s' % (ns, tag)


def local(tag):
    return tag.split('}', 1)[1] if '}' in tag else tag


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def rels_of(z, part):
    """Relationships of a part ('': package root) as a list of dicts."""
    if part == '':
        rn = '_rels/.rels'
    else:
        rn = posixpath.join(posixpath.dirname(part), '_rels', posixpath.basename(part) + '.rels')
    if rn not in z.namelist():
        return []
    base = posixpath.dirname(part)
    out = []
    for rel in ET.fromstring(z.read(rn)):
        if local(rel.tag) != 'Relationship':
            continue
        tgt = rel.get('Target', '')
        ext = rel.get('TargetMode') == 'External'
        resolved = tgt if ext else posixpath.normpath(posixpath.join(base, tgt)).lstrip('/')
        out.append({'id': rel.get('Id'), 'type': rel.get('Type', '').rsplit('/', 1)[-1],
                    'target': tgt, 'external': ext, 'resolved': resolved})
    return out


def slide_parts(z):
    pres = ET.fromstring(z.read('ppt/presentation.xml'))
    rmap = {r['id']: r for r in rels_of(z, 'ppt/presentation.xml')}
    out = []
    lst = pres.find(q(P, 'sldIdLst'))
    if lst is None:
        return out
    for sid in lst:
        if local(sid.tag) == 'sldId':
            out.append(rmap[sid.get(q(R, 'id'))]['resolved'])
    return out


def slide_texts(z, part):
    root = ET.fromstring(z.read(part))
    return [t.text or '' for t in root.iter(q(A, 't')) if (t.text or '')]


def notes_text(z, part):
    for r in rels_of(z, part):
        if r['type'] == 'notesSlide' and r['resolved'] in z.namelist():
            root = ET.fromstring(z.read(r['resolved']))
            for sp in root.iter(q(P, 'sp')):
                ph = sp.find('.//' + q(P, 'ph'))
                if ph is not None and (ph.get('type') or 'body') == 'body':
                    return '\n'.join(''.join(t.text or '' for t in p.iter(q(A, 't')))
                                     for p in sp.iter(q(A, 'p')))
    return ''


def slide_layout_part(z, slide_part):
    for r in rels_of(z, slide_part):
        if r['type'] == 'slideLayout':
            return r['resolved']
    return None


def layout_name(z, layout_part):
    root = ET.fromstring(z.read(layout_part))
    cs = root.find(q(P, 'cSld'))
    return cs.get('name') if cs is not None else ''


# ============================================================ reporting
class Report(object):
    def __init__(self):
        self.passed = 0
        self.skipped = []
        self.failed = []

    def ok(self, cond, name, detail=''):
        if cond:
            self.passed += 1
            print('PASS  ' + name)
        else:
            self.failed.append(name)
            print('FAIL  ' + name + ((' [' + str(detail)[:300] + ']') if detail != '' else ''))
        return bool(cond)

    def skip(self, name, why):
        self.skipped.append(name + ': ' + why)
        print('SKIP  ' + name + ' (' + why + ')')


def snapshot_dir(root):
    snap = {}
    for dp, dn, fn in os.walk(root):
        rel = os.path.relpath(dp, root).replace('\\', '/')
        for d in dn:
            snap['dir:' + posixpath.join(rel, d).lstrip('./') + '/'] = ''
        for f in fn:
            full = os.path.join(dp, f)
            snap[posixpath.join(rel, f).lstrip('./')] = sha256_file(full)
    return snap


def base_env():
    env = dict(os.environ)
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env.pop('PYTHONPATH', None)
    return env


# ============================================================ deck assertions
def check_deck(rep, tag, out_pptx, src_pptx, tpl_pptx, expected_layouts=None,
               expect_notes=True, dx=DX_43_TO_169):
    expected_layouts = expected_layouts or EXPECTED_LAYOUTS
    zo, zs, zt = zipfile.ZipFile(out_pptx), zipfile.ZipFile(src_pptx), zipfile.ZipFile(tpl_pptx)
    onames, tnames, snames = set(zo.namelist()), set(zt.namelist()), set(zs.namelist())

    # 1. template master / layout / theme parts copied byte-for-byte, nothing added
    key_prefix = ('ppt/slideMasters/', 'ppt/slideLayouts/', 'ppt/theme/')
    tpl_key = sorted(n for n in tnames if n.startswith(key_prefix))
    rep.ok(len(tpl_key) >= 6 and all(n in onames and zo.read(n) == zt.read(n) for n in tpl_key),
           tag + ': %d template master/layout/theme parts preserved byte-for-byte' % len(tpl_key))
    out_ml = sorted(n for n in onames if n.startswith(('ppt/slideMasters/', 'ppt/slideLayouts/')) and n.endswith('.xml'))
    tpl_ml = sorted(n for n in tnames if n.startswith(('ppt/slideMasters/', 'ppt/slideLayouts/')) and n.endswith('.xml'))
    rep.ok(out_ml == tpl_ml, tag + ': output adds no extra masters/layouts', '%s vs %s' % (out_ml, tpl_ml))

    # 2. slides: count, text, notes, layout inheritance
    sp_out, sp_src = slide_parts(zo), slide_parts(zs)
    rep.ok(len(sp_out) == 4, tag + ': output has 4 slides in source order', str(len(sp_out)))
    layouts = []
    for i, (op, sp) in enumerate(zip(sp_out, sp_src), 1):
        rep.ok(slide_texts(zo, op) == slide_texts(zs, sp),
               '%s: slide %d text verbatim (%d runs)' % (tag, i, len(slide_texts(zs, sp))))
        nt_out, nt_src = notes_text(zo, op), notes_text(zs, sp)
        rep.ok((not expect_notes) or (nt_out == nt_src and nt_out != ''),
               '%s: slide %d notes verbatim' % (tag, i), '%r vs %r' % (nt_out, nt_src))
        lp = slide_layout_part(zo, op)
        layouts.append(layout_name(zo, lp) if lp in onames else None)
        rep.ok(lp in tnames and zo.read(lp) == zt.read(lp),
               '%s: slide %d rels point to a template layout (%s)' % (tag, i, lp))
    rep.ok(layouts == expected_layouts, tag + ': layout per page %s' % layouts, str(expected_layouts))

    # 3. no dangling internal relationships anywhere in the output package
    dangling = []
    seen_rels = set()
    for n in sorted(onames):
        if not n.endswith('.rels'):
            continue
        owner = '' if n == '_rels/.rels' else n.replace('/_rels/', '/').rsplit('.rels', 1)[0]
        seen_rels.add(owner)
        for r in rels_of(zo, owner):
            if not r['external'] and r['resolved'] not in onames:
                dangling.append((owner, r['id'], r['resolved']))
    rep.ok(not dangling, tag + ': no dangling relationships in output package', str(dangling[:4]))

    # 4. canvas, slide-size type, app.xml metadata, presentation.xml child order
    pres = ET.fromstring(zo.read('ppt/presentation.xml'))
    order = [local(c.tag) for c in pres]
    idx = dict((n, i) for i, n in enumerate(order))
    need = ('sldMasterIdLst', 'notesMasterIdLst', 'sldIdLst', 'sldSz', 'notesSz')
    rep.ok(all(n in idx for n in need) and [idx[n] for n in need] == sorted(idx[n] for n in need),
           tag + ': presentation.xml child order is schema-valid', str(order))
    sz = pres.find(q(P, 'sldSz'))
    rep.ok(sz is not None and (sz.get('cx'), sz.get('cy')) == ('12192000', '6858000')
           and sz.get('type') == 'screen16x9',
           tag + ': canvas 16:9 (12192000 x 6858000 EMU, type=screen16x9)',
           '' if sz is None else dict(sz.attrib))
    app = ET.fromstring(zo.read('docProps/app.xml'))
    av = dict((local(c.tag), c.text or '') for c in app)
    rep.ok(av.get('Slides') == '4' and av.get('Notes') == ('4' if expect_notes else '0'),
           tag + ': app.xml Slides=%s Notes=%s synced' % (av.get('Slides'), av.get('Notes')))
    rep.ok('widescreen' in av.get('PresentationFormat', '').lower(),
           tag + ': app.xml PresentationFormat=%r' % av.get('PresentationFormat'))

    # 5. placeholder inheritance: explicit geometry / style / direct character
    #    formatting cleared so the target layout + theme win
    defects = []
    for i, op in enumerate(sp_out, 1):
        root = ET.fromstring(zo.read(op))
        tree = root.find('.//' + q(P, 'spTree'))
        for sp in list(tree.findall(q(P, 'sp'))):
            nv = sp.find(q(P, 'nvSpPr'))
            ph = nv.find('./' + q(P, 'nvPr') + '/' + q(P, 'ph')) if nv is not None else None
            if ph is None:
                continue
            if sp.find(q(P, 'style')) is not None:
                defects.append((i, 'p:style'))
            sp_pr = sp.find(q(P, 'spPr'))
            if sp_pr is not None and len(list(sp_pr)):
                defects.append((i, 'spPr:' + ','.join(local(x.tag) for x in sp_pr)))
            for tname in ('rPr', 'endParaRPr', 'defRPr'):
                for rp in sp.iter(q(A, tname)):
                    for attr in ('sz', 'b', 'i', 'u'):
                        if rp.get(attr) is not None:
                            defects.append((i, tname + '@' + attr))
                    for ch in rp:
                        if local(ch.tag) in ('solidFill', 'gradFill', 'pattFill', 'latin', 'ea', 'cs', 'sym', 'highlight', 'ln'):
                            defects.append((i, tname + '/' + local(ch.tag)))
    rep.ok(not defects, tag + ': placeholder geometry/style/font/colour overrides removed', str(defects[:6]))

    # 6. pictures: media bytes and crop rectangle unchanged
    def pics(root):
        return [el for el in root.iter(q(P, 'pic'))]
    for slide_no, blob, crop in ((3, PNG_RED, {'l': '10000', 't': '0', 'r': '10000', 'b': '0'}),
                                 (4, PNG_BLUE, {})):
        ro = ET.fromstring(zo.read(sp_out[slide_no - 1]))
        rs = ET.fromstring(zs.read(sp_src[slide_no - 1]))
        po, ps = pics(ro), pics(rs)
        ok = len(po) == len(ps) == 1
        got_crop = {}
        if ok:
            blip = po[0].find('.//' + q(A, 'blip'))
            rmap = {r['id']: r for r in rels_of(zo, sp_out[slide_no - 1])}
            rid = blip.get(q(R, 'embed')) if blip is not None else None
            media_ok = bool(rid in rmap and rmap[rid]['resolved'] in onames
                            and zo.read(rmap[rid]['resolved']) == blob)
            sr = po[0].find('.//' + q(A, 'srcRect'))
            got_crop = dict(sr.attrib) if sr is not None else {}
            ssr = ps[0].find('.//' + q(A, 'srcRect'))
            src_crop = dict(ssr.attrib) if ssr is not None else {}
            ok = media_ok and got_crop == src_crop == crop
        rep.ok(ok, '%s: slide %d picture media bytes + srcRect preserved' % (tag, slide_no),
               'crop=%s' % got_crop)

    # 7. free objects keep aspect: uniform scale + centring offset.  The free
    #    table (graphicFrame, p:xfrm) and the group are the regression targets.
    s3 = ET.fromstring(zo.read(sp_out[2]))
    gf = s3.find('.//' + q(P, 'graphicFrame'))
    xf = gf.find(q(P, 'xfrm')) if gf is not None else None
    if xf is not None:
        off, ext = xf.find(q(A, 'off')), xf.find(q(A, 'ext'))
        got = (int(off.get('x')), int(off.get('y')), int(ext.get('cx')), int(ext.get('cy')))
    else:
        got = None
    rep.ok(got == (457200 + dx, 1645920, 4114800, 1828800),
           tag + ': free table (graphicFrame p:xfrm) shifted/scaled uniformly', str(got))
    grp = s3.find('.//' + q(P, 'grpSp'))
    gx = grp.find(q(P, 'grpSpPr')).find(q(A, 'xfrm')) if grp is not None else None
    if gx is not None:
        goff, gext = gx.find(q(A, 'off')), gx.find(q(A, 'ext'))
        ggot = (int(goff.get('x')), int(goff.get('y')), int(gext.get('cx')), int(gext.get('cy')))
    else:
        ggot = None
    rep.ok(ggot == (5303520 + dx, 4160520, 3200400, 1097280),
           tag + ': free group box shifted/scaled uniformly', str(ggot))

    # 8. unique cNvPr ids per slide
    dup = []
    for i, op in enumerate(sp_out, 1):
        root = ET.fromstring(zo.read(op))
        ids = [e.get('id') for e in root.iter() if local(e.tag) == 'cNvPr']
        if len(ids) != len(set(ids)):
            dup.append(i)
    rep.ok(not dup, tag + ': cNvPr ids unique on every slide', str(dup))

    # 9. template sample slide / notes never leak into the output
    leaks = [n for n in sorted(onames) if b'MUST NOT APPEAR' in zo.read(n) or b'template sample notes' in zo.read(n)]
    rep.ok(not leaks, tag + ': no template sample slide/notes content in output', str(leaks))
    zo.close(); zs.close(); zt.close()
    return layouts


def check_partial_status(rep, tag, code, so, se, res):
    """Renderer-less host: partial + exit 3 + honest flags, editable deck kept."""
    rep.ok(code == 3, tag + ': exit code 3 without renderer', str(code))
    rep.ok(res.get('status') == 'partial', tag + ': status=partial without renderer', res.get('status'))
    rep.ok(res.get('editable_source') == 'presentation.pptx', tag + ': editable source kept')
    rep.ok(res.get('export_artifact') is None and res.get('export_engine') is None,
           tag + ': export_artifact null, engine null (no fabricated PDF)')
    cc = res.get('compliance_checks') or {}
    rep.ok(cc.get('pdf_export') is False and cc.get('pdf_pages') is False,
           tag + ': compliance pdf_export/pdf_pages false')
    ex = res.get('exceptions') or []
    rep.ok(sum(1 for e in ex if e.startswith('renderer_unavailable:')) == 1,
           tag + ': single renderer_unavailable exception', str(ex)[:200])
    cm = res.get('content_map') or []
    rep.ok(len(cm) == 4 and all(p['checks'].get('rendered_text') == 'not_applicable' for p in cm),
           tag + ': rendered_text=not_applicable on every page')
    rep.ok(all(v is True for p in cm for k, v in p['checks'].items() if k != 'rendered_text'),
           tag + ': content-layer checks unaffected by missing renderer')


# ============================================================ scenarios
def make_en_input(tmp, tag, sample=False, status_token='success', contract=None,
                  case_id=CASE_ID, write_wo=True, extra_case=None, overflow=False):
    base = os.path.join(tmp, tag)
    inp = os.path.join(base, 'input')
    out = os.path.join(base, 'out')
    os.makedirs(inp, exist_ok=True)
    src = os.path.join(inp, 'starting-deck.pptx')
    tpl = os.path.join(inp, 'target-template.pptx')
    build_source_deck(src, overflow=overflow)
    build_template(tpl, with_sample=sample)
    case = {'case_id': case_id,
            'task': 'Adapt the synthetic starting deck onto the synthetic target template.',
            'inputs': {'starting_deck': 'starting-deck.pptx', 'target_template': 'target-template.pptx',
                       'workorder': 'workorder.json'},
            'output_contract': {'required': contract or [
                'case_id', 'status', 'editable_source', 'export_artifact', 'content_map',
                'compliance_checks', 'exceptions', 'sources']}}
    if extra_case:
        case.update(extra_case)
    with open(os.path.join(inp, 'case.json'), 'w', encoding='utf-8') as f:
        json.dump(case, f, ensure_ascii=False, indent=2)
    wo = {'starting_deck': 'starting-deck.pptx', 'target_template': 'target-template.pptx',
          'slide_count': 4, 'total_seconds': 105, 'completion_status': status_token,
          'pages': [{'page': i + 1, 'layout': lay, 'seconds': sec,
                     'sources': ['starting-deck.pptx#slide=%d' % (i + 1)]}
                    for i, (lay, sec) in enumerate(zip(EXPECTED_LAYOUTS, [15, 30, 35, 25]))]}
    if write_wo:
        with open(os.path.join(inp, 'workorder.json'), 'w', encoding='utf-8') as f:
            json.dump(wo, f, ensure_ascii=False, indent=2)
    return base, inp, out, src, tpl, os.path.join(inp, 'case.json'), wo


def load_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def run_verify(case_path, out_dir, extra=(), env=None, cwd=None):
    args = [sys.executable, '-B', VERIFY, '--case', case_path, '--out', out_dir] + list(extra)
    r = subprocess.run(args, capture_output=True, text=True, encoding='utf-8', errors='replace',
                       env=env or base_env(), cwd=cwd)
    return r.returncode, r.stdout or '', r.stderr or ''


def scenario_normal(rep, tmp):
    base, inp, out, src, tpl, case_path, wo = make_en_input(tmp, 'normal')
    code, so, se = run_verify(case_path, out)
    rp = os.path.join(out, 'result.json')
    if not rep.ok(os.path.isfile(rp), 'normal: result.json written', se[-300:]):
        return
    res = load_json(rp)
    raw = open(rp, encoding='utf-8').read()
    has_pdf = os.path.isfile(os.path.join(out, 'presentation.pdf'))
    rep.ok(os.path.isfile(os.path.join(out, 'presentation.pptx')), 'normal: presentation.pptx written')
    rep.ok(os.path.isfile(os.path.join(out, 'plan.json')), 'normal: plan.json written')

    if has_pdf:
        rep.ok(code == 0 and res.get('status') == 'success',
               'normal: exit 0 + status=success with real renderer', '%s %s' % (code, res.get('exceptions')))
        rep.ok(res.get('export_artifact') == 'presentation.pdf' and res.get('export_engine') in ('libreoffice-soffice', 'powerpoint-com'),
               'normal: export_artifact=presentation.pdf, engine=%s' % res.get('export_engine'))
        cc = res.get('compliance_checks') or {}
        rep.ok(bool(cc) and all(v is True for v in cc.values()),
               'normal: all global compliance checks true', str(cc))
        rep.ok(all(p['checks'].get('rendered_text') is True for p in res.get('content_map', [])),
               'normal: rendered_text verified on all pages')
        rep.ok(all(v is True for p in res.get('content_map', []) for v in p['checks'].values()),
               'normal: all per-page checks true')
        pngs = sorted(f for f in os.listdir(out) if f.startswith('page-') and f.endswith('.png'))
        rep.ok(len(pngs) == 4, 'normal: 4 page preview PNGs written', str(pngs))
    else:
        check_partial_status(rep, 'normal', code, so, se, res)
        rep.ok(not [f for f in os.listdir(out) if f.endswith('.pdf') or f.endswith('.png')],
               'normal: no PDF/PNG fabricated')

    rep.ok(res.get('case_id') == CASE_ID, 'normal: case_id preserved', res.get('case_id'))
    rep.ok(res.get('required_status') == 'success' and res.get('required_status_source') == 'workorder.completion_status',
           'normal: required status resolved from workorder')
    cm = res.get('content_map') or []
    rep.ok(len(cm) == 4, 'normal: content_map has 4 pages')
    rep.ok([p.get('layout') for p in cm] == EXPECTED_LAYOUTS, 'normal: layouts from workorder applied',
           str([p.get('layout') for p in cm]))
    rep.ok([p.get('seconds') for p in cm] == [15, 30, 35, 25] and sum(p.get('seconds') or 0 for p in cm) == 105,
           'normal: per-page seconds sum to total_seconds=105')
    rep.ok(all(p.get('sources') == ['starting-deck.pptx#slide=%d' % (i + 1)] for i, p in enumerate(cm)),
           'normal: declared per-page sources kept')
    rep.ok(all(set(('page', 'sources', 'seconds', 'changes', 'checks', 'limitations', 'layout', 'objects')) <= set(p) for p in cm),
           'normal: content_map pages carry evidence/checks fields')
    rep.ok(isinstance(res.get('sources'), list) and len(res['sources']) == 4 and
           all(s.get('page') == i + 1 and s.get('sources') for i, s in enumerate(res['sources'])),
           'normal: top-level contract field sources populated')
    rep.ok(res.get('editable_source') == 'presentation.pptx', 'normal: editable_source=presentation.pptx')

    plan = load_json(os.path.join(out, 'plan.json'))
    rep.ok(plan == res.get('plan'), 'normal: plan.json equals result.plan')
    rep.ok(plan.get('slide_count') == 4 and plan.get('total_seconds') == 105 and len(plan.get('pages', [])) == 4,
           'normal: plan records slide_count/total_seconds/pages')
    rep.ok(plan.get('starting_deck') == 'starting-deck.pptx' and plan.get('target_template') == 'target-template.pptx',
           'normal: plan uses input-relative POSIX paths', str((plan.get('starting_deck'), plan.get('target_template'))))

    h = res.get('hashes') or {}
    pptx_path = os.path.join(out, 'presentation.pptx')
    rep.ok(h.get('output') == sha256_file(pptx_path), 'normal: hashes.output == sha256(presentation.pptx)')
    rep.ok(h.get('source') == sha256_file(src) and h.get('template') == sha256_file(tpl),
           'normal: hashes.source/template match input files')
    rep.ok(tmp not in raw and ':\\' not in raw and ':/' not in raw.replace('http://', ''),
           'normal: result.json carries no absolute host path')
    ts = res.get('template_spec') or {}
    tspec_path = os.path.join(out, 'template_spec.json')
    rep.ok(os.path.isfile(tspec_path) and ts.get('schema') == 'template_spec/1' and
           ts.get('layouts') == ['Opening', 'Findings', 'Title Only', 'Picture with Caption'],
           'template_spec: template_spec.json written with all layouts', str(ts)[:200])
    tspec = load_json(tspec_path) if os.path.isfile(tspec_path) else {}
    laymap = dict((l.get('name'), l) for l in tspec.get('layouts', []))
    phs_ok = all(p.get('type') and p.get('role') and p.get('idx') is not None and
                 isinstance(p.get('geometry'), list) and len(p['geometry']) == 4 and
                 p.get('font', {}).get('size_pt')
                 for l in tspec.get('layouts', []) for p in l.get('placeholders', []))
    rep.ok(bool(laymap) and phs_ok,
           'template_spec: every placeholder has type/idx/role/geometry/font')
    rec = tspec.get('recommended_layouts') or {}
    rep.ok(rec.get('cover') == 'Opening' and rec.get('content') == 'Findings' and
           rec.get('figure') == 'Picture with Caption' and rec.get('title_only') == 'Title Only',
           'template_spec: recommended layouts per page role', str(rec))
    rep.ok(tspec.get('theme', {}).get('major_font') == 'Times New Roman' and
           tspec.get('theme', {}).get('scheme_colors', {}).get('accent1') == '0B6E4F',
           'template_spec: theme fonts and scheme colours captured', str(tspec.get('theme'))[:200])
    rep.ok(any(s.get('role') == 'logo' and s.get('name') == 'University Logo'
               for s in laymap.get('Opening', {}).get('shapes', [])),
           'template_spec: non-placeholder shapes classified by role (logo)')
    dests = [o.get('destination') or {} for p in cm for o in (p.get('objects') or [])]
    rep.ok(any(d.get('kind') == 'placeholder' for d in dests) and
           all(d.get('role') for d in dests if d.get('kind') == 'placeholder'),
           'template_spec: placeholder mapping records roles, not raw shape ids')
    rep.ok((res.get('ooxml_validation') or {}).get('ok') is True and
           (res.get('compliance_checks') or {}).get('ooxml_valid') is True,
           'ooxml: post-adapt validation passed and is a compliance check',
           str(res.get('ooxml_validation'))[:200])
    rcheck = res.get('render_check') or {}
    if has_pdf:
        rep.ok(rcheck.get('text_coverage_complete') is True and
               rcheck.get('pdf_pages') == 4 and rcheck.get('text_pages_verified') == 4,
               'render: page count and per-page text cross-check recorded', str(rcheck))
    rep.ok(all('text_fit' in p.get('checks', {}) and 'fit_actions' in p and 'fit_summary' in p
               for p in cm),
           'fit: every page records text_fit / fit_actions / fit_summary')

    check_deck(rep, 'normal', pptx_path, src, tpl)

    # determinism: same inputs -> identical editable deck, plan and result
    out_b = os.path.join(base, 'out_b')
    code_b, so_b, se_b = run_verify(case_path, out_b)
    rb = load_json(os.path.join(out_b, 'result.json'))
    rep.ok(sha256_file(pptx_path) == sha256_file(os.path.join(out_b, 'presentation.pptx')),
           'determinism: presentation.pptx byte-identical across runs')
    rep.ok(open(os.path.join(out, 'plan.json'), 'rb').read() == open(os.path.join(out_b, 'plan.json'), 'rb').read(),
           'determinism: plan.json byte-identical across runs')
    ra, rc = copy.deepcopy(res), copy.deepcopy(rb)
    (ra.get('hashes') or {}).pop('pdf', None)
    (rc.get('hashes') or {}).pop('pdf', None)
    ra.pop('export_log', None); rc.pop('export_log', None)
    rep.ok(ra == rc, 'determinism: result.json identical apart from hashes.pdf/export_log',
           str([k for k in ra if ra.get(k) != rc.get(k)])[:200])
    return base, inp, out, src, tpl, case_path, res


def scenario_sample_template(rep, tmp):
    base, inp, out, src, tpl, case_path, wo = make_en_input(tmp, 'sample_tpl', sample=True)
    code, so, se = run_verify(case_path, out)
    rp = os.path.join(out, 'result.json')
    if not rep.ok(os.path.isfile(rp), 'sample-template: result.json written', se[-300:]):
        return
    res = load_json(rp)
    has_pdf = os.path.isfile(os.path.join(out, 'presentation.pdf'))
    rep.ok((has_pdf and code == 0 and res.get('status') == 'success') or
           (not has_pdf and code == 3 and res.get('status') == 'partial'),
           'sample-template: status %s / exit %s matches renderer availability' % (res.get('status'), code),
           res.get('exceptions'))
    check_deck(rep, 'sample-template', os.path.join(out, 'presentation.pptx'), src, tpl)
    av = dict((local(c.tag), c.text or '') for c in ET.fromstring(zipfile.ZipFile(os.path.join(out, 'presentation.pptx')).read('docProps/app.xml')))
    rep.ok(av.get('Slides') == '4' and av.get('Notes') == '4',
           'sample-template: template sample slide dropped, 4 source slides + 4 notes reported')


def scenario_structural(rep, tmp):
    base, inp, out, src, tpl, case_path, wo = make_en_input(tmp, 'structural', write_wo=False)
    code, so, se = run_verify(case_path, out, ['--source', src, '--template', tpl])
    rp = os.path.join(out, 'result.json')
    if not rep.ok(os.path.isfile(rp), 'structural: result.json written', se[-300:]):
        return
    res = load_json(rp)
    has_pdf = os.path.isfile(os.path.join(out, 'presentation.pdf'))
    cm = res.get('content_map') or []
    rep.ok([p.get('layout') for p in cm] == EXPECTED_LAYOUTS,
           'structural: placeholder matching picks the 4 semantically right layouts',
           str([(p.get('layout'), p.get('layout_selection', {}).get('score')) for p in cm]))
    rep.ok(all((p.get('layout_selection') or {}).get('how') == 'structural-similarity' for p in cm),
           'structural: selection recorded as structural-similarity')
    if has_pdf:
        rep.ok(code == 0 and res.get('status') == 'success' and res.get('exceptions') == [],
               'structural: exit 0 + success, no demotions', str(res.get('exceptions')))
    else:
        rep.ok(code == 3 and res.get('status') == 'partial', 'structural: partial without renderer')
        rep.ok(all(e.startswith('renderer_unavailable:') or e.startswith('Global checks failed') for e in res.get('exceptions', [])),
               'structural: only renderer-related exceptions', str(res.get('exceptions'))[:200])
    rep.ok(res.get('plan', {}).get('total_seconds') is None and all(p.get('seconds') is None for p in cm),
           'structural: no total_seconds in inputs -> seconds recorded as null, not invented')
    check_deck(rep, 'structural', os.path.join(out, 'presentation.pptx'), src, tpl)


def scenario_missing_layout(rep, tmp):
    base, inp, out, src, tpl, case_path, wo = make_en_input(tmp, 'missing_layout')
    wo['pages'][1]['layout'] = 'NoSuchLayout'
    with open(os.path.join(inp, 'workorder.json'), 'w', encoding='utf-8') as f:
        json.dump(wo, f, ensure_ascii=False, indent=2)
    code, so, se = run_verify(case_path, out)
    res = load_json(os.path.join(out, 'result.json'))
    rep.ok(code == 3 and res.get('status') == 'partial',
           'missing-layout: exit 3 + status=partial', '%s %s' % (code, res.get('exceptions')))
    cm = res.get('content_map') or []
    rep.ok(len(cm) == 4 and cm[1].get('layout') == 'Findings' and
           (cm[1].get('layout_selection') or {}).get('how') == 'recipe-missing-fallback',
           'missing-layout: page 2 falls back to structurally closest layout (Findings)',
           str(cm[1].get('layout_selection') if len(cm) > 1 else None))
    rep.ok(cm[1]['checks'].get('layout') is False and
           all(cm[j]['checks'].get('layout') is True for j in (0, 2, 3)),
           'missing-layout: only page 2 layout check fails')
    ex = ' | '.join(res.get('exceptions') or [])
    rep.ok('Check page 2: layout' in ex and 'requested=NoSuchLayout' in ex and 'fallback=Findings' in ex,
           'missing-layout: exception identifies page, requested and fallback layout', ex[:200])
    rep.ok(res.get('editable_source') == 'presentation.pptx',
           'missing-layout: editable deck still produced')
    check_deck(rep, 'missing-layout', os.path.join(out, 'presentation.pptx'), src, tpl)


def scenario_demotion(rep, tmp):
    base, inp, out, src, tpl, case_path, wo = make_en_input(tmp, 'demote')
    wo['pages'][1]['layout'] = 'Title Only'
    with open(os.path.join(inp, 'workorder.json'), 'w', encoding='utf-8') as f:
        json.dump(wo, f, ensure_ascii=False, indent=2)
    code, so, se = run_verify(case_path, out)
    res = load_json(os.path.join(out, 'result.json'))
    rep.ok(code == 3 and res.get('status') == 'partial',
           'demotion: exit 3 + status=partial', '%s %s' % (code, res.get('exceptions')))
    cm = res.get('content_map') or []
    page2 = cm[1] if len(cm) > 1 else {}
    rep.ok(page2.get('layout') == 'Title Only', 'demotion: page 2 uses requested Title Only layout')
    objs = page2.get('objects') or []
    dem = [o for o in objs if (o.get('destination') or {}).get('kind') == 'demoted_shape']
    rep.ok(len(dem) == 1 and (dem[0].get('destination') or {}).get('box_to'),
           'demotion: body placeholder recorded as demoted_shape with mapped geometry', str(dem)[:220])
    rep.ok(any('demoted' in c for c in page2.get('changes') or []),
           'demotion: recorded in page changes')
    rep.ok(any('placeholder_demoted: page 2' in e for e in res.get('exceptions') or []),
           'demotion: flagged in exceptions with page number')
    check_deck(rep, 'demotion', os.path.join(out, 'presentation.pptx'), src, tpl,
               expected_layouts=['Opening', 'Title Only', 'Title Only', 'Picture with Caption'])
    # the demoted body text must still be on slide 2 verbatim (no silent drop)
    z = zipfile.ZipFile(os.path.join(out, 'presentation.pptx'))
    rep.ok('Li dendrites grow at 2.5 mA/cm2' in slide_texts(z, slide_parts(z)[1]),
           'demotion: demoted body text still present verbatim on slide 2')


def scenario_layout_case(rep, tmp):
    """Requested layout name differing only in case/whitespace resolves to the
    template layout and stays compliant (same normalisation as the lookup)."""
    base, inp, out, src, tpl, case_path, wo = make_en_input(tmp, 'layout_case')
    wo['pages'][2]['layout'] = '  title   only '
    with open(os.path.join(inp, 'workorder.json'), 'w', encoding='utf-8') as f:
        json.dump(wo, f, ensure_ascii=False, indent=2)
    code, so, se = run_verify(case_path, out)
    res = load_json(os.path.join(out, 'result.json'))
    has_pdf = os.path.isfile(os.path.join(out, 'presentation.pdf'))
    cm = res.get('content_map') or []
    rep.ok((has_pdf and code == 0 and res.get('status') == 'success') or
           (not has_pdf and code == 3 and res.get('status') == 'partial'),
           'layout-case: normalised requested layout name accepted (exit %d, status=%s)' % (code, res.get('status')),
           str(res.get('exceptions')))
    rep.ok(len(cm) == 4 and cm[2].get('layout') == 'Title Only' and
           (cm[2].get('layout_selection') or {}).get('how') in ('recipe-exact', 'recipe-case-insensitive') and
           cm[2]['checks'].get('layout') is True,
           'layout-case: page 3 resolved case/whitespace-insensitively and layout check passes',
           str(cm[2].get('layout_selection') if len(cm) > 2 else None))
    if not has_pdf:
        rep.ok(all(v is True for p in cm for k, v in p['checks'].items() if k != 'rendered_text'),
               'layout-case: content checks unaffected by missing renderer')
    elif len(cm) == 4:
        rep.ok(all(v is True for p in cm for v in p['checks'].values()) and not res.get('exceptions'),
               'layout-case: all per-page checks true, no exceptions', str(res.get('exceptions')))


def scenario_rendererless(rep, tmp):
    base, inp, out, src, tpl, case_path, wo = make_en_input(tmp, 'no_renderer')
    emptybin = os.path.join(base, 'emptybin')
    os.makedirs(emptybin, exist_ok=True)
    env = base_env()
    env['PATH'] = emptybin
    code, so, se = run_verify(case_path, out, env=env)
    res = load_json(os.path.join(out, 'result.json'))
    if (res.get('compliance_checks') or {}).get('pdf_export') is True:
        rep.skip('renderer-less degradation', 'renderer still reachable without PATH on this host')
        return
    check_partial_status(rep, 'renderer-less', code, so, se, res)
    rep.ok(os.path.isfile(os.path.join(out, 'presentation.pptx')) and
           not [f for f in os.listdir(out) if f.endswith('.pdf') or f.endswith('.png')],
           'renderer-less: editable PPTX kept, no fabricated PDF/PNG')
    rep.ok(any('not found' in l or 'skipping LibreOffice' in l for l in res.get('export_log') or []),
           'renderer-less: export_log records the missing converter', str(res.get('export_log'))[:200])
    check_deck(rep, 'renderer-less', os.path.join(out, 'presentation.pptx'), src, tpl)


def scenario_chinese(rep, tmp):
    base = os.path.join(tmp, 'chinese')
    inp, out = os.path.join(base, 'input'), os.path.join(base, 'out')
    os.makedirs(inp, exist_ok=True)
    build_source_deck(os.path.join(inp, '起始演示稿.pptx'))
    build_template(os.path.join(inp, '目标模板.pptx'))
    cid = '自检-中文-001'
    case = {'案例ID': cid, '任务': '把起始演示稿套进目标模板并核验导出。',
            '输入文件': {'起始稿': '起始演示稿.pptx', '模板': '目标模板.pptx', '工单': '工单.json'},
            '评标': {'必填字段': ['案例ID', '状态', '可编辑文件', '导出文件', '页级证据映射', '异常', '来源']}}
    with open(os.path.join(inp, 'case.json'), 'w', encoding='utf-8') as f:
        json.dump(case, f, ensure_ascii=False, indent=2)
    wo = {'起始演示稿': '起始演示稿.pptx', '目标模板': '目标模板.pptx', '总秒数': 105, '成功状态值': 'completed_ok',
          '页': [{'页码': i + 1, '版式': lay, '秒数': sec, '来源': ['起始演示稿.pptx#slide=%d' % (i + 1)]}
                 for i, (lay, sec) in enumerate(zip(EXPECTED_LAYOUTS, [15, 30, 35, 25]))]}
    with open(os.path.join(inp, '工单.json'), 'w', encoding='utf-8') as f:
        json.dump(wo, f, ensure_ascii=False, indent=2)
    code, so, se = run_verify(os.path.join(inp, 'case.json'), out)
    rp = os.path.join(out, 'result.json')
    if not rep.ok(os.path.isfile(rp), 'chinese: result.json written', se[-300:]):
        return
    res = load_json(rp)
    has_pdf = os.path.isfile(os.path.join(out, 'presentation.pdf'))
    want = 'completed_ok' if has_pdf else 'partial'
    want_code = 0 if has_pdf else 3
    rep.ok(code == want_code and res.get('status') == want,
           'chinese: Chinese keys/filenames run end-to-end (exit %d, status=%s)' % (code, res.get('status')),
           str(res.get('exceptions')))
    rep.ok(res.get('required_status') == 'completed_ok' and res.get('required_status_source') == 'workorder.成功状态值',
           'chinese: workorder 成功状态值=completed_ok honoured', '%s / %s' % (res.get('required_status'), res.get('required_status_source')))
    if has_pdf:
        rep.ok(all(v is True for v in (res.get('compliance_checks') or {}).values()) and not res.get('exceptions'),
               'chinese: all compliance checks true, no exceptions')
        cm = res.get('content_map') or []
        rep.ok([p.get('layout') for p in cm] == EXPECTED_LAYOUTS and [p.get('seconds') for p in cm] == [15, 30, 35, 25],
               'chinese: 版式/秒数 parsed from Chinese workorder keys')
    cm = res.get('content_map') or []
    rep.ok([p.get('seconds') for p in cm] == [15, 30, 35, 25], 'chinese: per-page seconds 15/30/35/25')
    rep.ok(res.get('案例ID') == cid, 'chinese: contract alias 案例ID mirrored')
    rep.ok(res.get('状态') == res.get('status') and res.get('可编辑文件') == 'presentation.pptx'
           and res.get('导出文件') == res.get('export_artifact'),
           'chinese: contract aliases 状态/可编辑文件/导出文件 mirrored')
    rep.ok(res.get('来源') == res.get('sources') and len(res.get('来源') or []) == 4,
           'chinese: alias 来源 mirrored from populated sources')
    rep.ok(res.get('plan', {}).get('target_template') == '目标模板.pptx' and
           res.get('inputs', {}).get('workorder') == '工单.json',
           'chinese: plan/inputs keep original Chinese filenames')
    check_deck(rep, 'chinese', os.path.join(out, 'presentation.pptx'),
               os.path.join(inp, '起始演示稿.pptx'), os.path.join(inp, '目标模板.pptx'))


def scenario_unknown_contract(rep, tmp):
    base, inp, out, src, tpl, case_path, wo = make_en_input(
        tmp, 'unknown_contract', contract=['case_id', 'status', 'editable_source', 'export_artifact', 'mystery_field'])
    code, so, se = run_verify(case_path, out)
    res = load_json(os.path.join(out, 'result.json'))
    rep.ok(code == 2 and res.get('status') == 'failed',
           'contract: unmapped required field -> exit 2 + failed', '%s %s' % (code, res.get('exceptions')))
    rep.ok('mystery_field' in res and res.get('mystery_field') is None,
           'contract: unknown field kept in result as null')
    rep.ok(any('Additional contract field requires explicit mapping: mystery_field' in e for e in res.get('exceptions') or []),
           'contract: unmapped field reported in exceptions')
    rep.ok(res.get('unmapped_contract_fields') == ['mystery_field'] and
           res.get('editable_source') == 'presentation.pptx',
           'contract: unmapped field listed and produced deck is still named',
           '%s / %s' % (res.get('unmapped_contract_fields'), res.get('editable_source')))


def scenario_failures(rep, tmp):
    # truncated pptx
    base, inp, out, src, tpl, case_path, wo = make_en_input(tmp, 'truncated')
    data = open(src, 'rb').read()
    open(src, 'wb').write(data[:len(data) // 3])
    code, so, se = run_verify(case_path, out)
    res = load_json(os.path.join(out, 'result.json'))
    rep.ok(code == 2 and res.get('status') == 'failed', 'failure: truncated pptx -> exit 2 + failed', str(code))
    rep.ok(res.get('case_id') == CASE_ID and res.get('editable_source') is None and res.get('export_artifact') is None,
           'failure: truncated pptx keeps case_id, null artifacts')
    rep.ok(bool(res.get('exceptions')) and 'Traceback' not in se + so and
           not os.path.isfile(os.path.join(out, 'presentation.pptx')),
           'failure: truncated pptx has structured reason, no traceback, no partial deck')

    # missing starting deck
    base, inp, out, src, tpl, case_path, wo = make_en_input(tmp, 'missing_deck')
    os.remove(src)
    code, so, se = run_verify(case_path, out)
    res = load_json(os.path.join(out, 'result.json'))
    ex = ' | '.join(res.get('exceptions') or [])
    rep.ok(code == 2 and res.get('status') == 'failed' and 'starting_deck=missing' in ex and 'target_template=found' in ex,
           'failure: missing starting deck -> exit 2 + failed naming the missing input', ex[:160])
    rep.ok(res.get('case_id') == CASE_ID and res.get('editable_source') is None,
           'failure: missing deck keeps case_id, editable_source null')

    # bad JSON case
    base, inp, out, src, tpl, case_path, wo = make_en_input(tmp, 'bad_json')
    open(case_path, 'w', encoding='utf-8').write('{not json')
    code, so, se = run_verify(case_path, out)
    res = load_json(os.path.join(out, 'result.json'))
    rep.ok(code == 2 and res.get('status') == 'failed' and res.get('editable_source') is None and
           'JSONDecodeError' in ' | '.join(res.get('exceptions') or []),
           'failure: malformed case.json -> exit 2 + failed', str(code))

    # empty case, nothing discoverable
    base = os.path.join(tmp, 'empty_case')
    inp, out = os.path.join(base, 'input'), os.path.join(base, 'out')
    os.makedirs(inp, exist_ok=True)
    open(os.path.join(inp, 'case.json'), 'w', encoding='utf-8').write('{}')
    code, so, se = run_verify(os.path.join(inp, 'case.json'), out)
    res = load_json(os.path.join(out, 'result.json'))
    rep.ok(code == 2 and res.get('status') == 'failed' and res.get('case_id') == 'unknown'
           and res.get('editable_source') is None and bool(res.get('exceptions')),
           'failure: empty case with no decks -> exit 2 + failed (case_id unknown)', str(code))
    rep.ok('Traceback' not in se + so, 'failure: empty case emits no traceback')

    # missing lxml (shadow package raising ImportError)
    base, inp, out, src, tpl, case_path, wo = make_en_input(tmp, 'no_lxml')
    shadow = os.path.join(base, 'shadow')
    os.makedirs(os.path.join(shadow, 'lxml'), exist_ok=True)
    open(os.path.join(shadow, 'lxml', '__init__.py'), 'w', encoding='utf-8').write(
        'raise ImportError("simulated missing lxml")\n')
    env = base_env()
    env['PYTHONPATH'] = shadow
    code, so, se = run_verify(case_path, out, env=env)
    res = load_json(os.path.join(out, 'result.json'))
    ex = ' | '.join(res.get('exceptions') or [])
    rep.ok(code == 2 and res.get('status') == 'failed' and res.get('editable_source') is None and
           res.get('export_artifact') is None,
           'failure: missing lxml -> exit 2 + failed + null artifacts', str(code))
    rep.ok('lxml' in ex and 'pip install' in ex and res.get('dependency_check', {}).get('lxml') == 'missing',
           'failure: missing lxml reports install command in result.json', ex[:200])
    rep.ok('Traceback' not in se + so, 'failure: missing lxml emits no raw traceback', se[-200:])


def scenario_hosted_env(rep, tmp):
    """If PyMuPDF is present on this host, a real material PDF is also exercised
    (page matching + declared source cross-check). Skipped otherwise; the core
    selftest above never needs it."""
    try:
        import pymupdf  # optional, only to build a synthetic material PDF
    except Exception:
        rep.skip('material PDF page matching', 'PyMuPDF not importable on this host')
        return
    base = os.path.join(tmp, 'paper')
    inp, out = os.path.join(base, 'input'), os.path.join(base, 'out')
    os.makedirs(inp, exist_ok=True)
    build_source_deck(os.path.join(inp, 'starting-deck.pptx'))
    build_template(os.path.join(inp, 'target-template.pptx'))
    pages = [
        'Solid-state battery interfaces A. Researcher 2026',
        'Introduction and background only.',
        'Research question and methods Li dendrites grow at 2.5 mA/cm2 Capacity retention 82% after 500 cycles',
        'Results table and figure Sample A1 1.25 91.5 B2 0.88 87.0 Table 1 Ionic conductivity efficiency',
        'Conclusion and limits Open questions remain at 4.5 V',
    ]
    doc = pymupdf.open()
    for text in pages:
        pg = doc.new_page(width=595, height=842)
        pg.insert_text((50, 72), text, fontsize=9)
    doc.save(os.path.join(inp, 'paper.pdf'))
    doc.close()
    case = {'case_id': 'selftest-p3-paper', 'task': 'synthetic paper matching',
            'inputs': {'starting_deck': 'starting-deck.pptx', 'target_template': 'target-template.pptx', 'workorder': 'workorder.json'},
            'output_contract': {'required': ['case_id', 'status', 'sources']}}
    with open(os.path.join(inp, 'case.json'), 'w', encoding='utf-8') as f:
        json.dump(case, f, ensure_ascii=False)
    wo = {'starting_deck': 'starting-deck.pptx', 'target_template': 'target-template.pptx',
          'slide_count': 4, 'total_seconds': 105, 'completion_status': 'success',
          'pages': [{'page': 1, 'layout': 'Opening', 'seconds': 15, 'sources': ['paper.pdf#p.1']},
                    {'page': 2, 'layout': 'Findings', 'seconds': 30, 'sources': ['paper.pdf#p.3']},
                    {'page': 3, 'layout': 'Title Only', 'seconds': 35, 'sources': ['paper.pdf#p.4']},
                    {'page': 4, 'layout': 'Picture with Caption', 'seconds': 25, 'sources': ['paper.pdf#p.5']}]}
    with open(os.path.join(inp, 'workorder.json'), 'w', encoding='utf-8') as f:
        json.dump(wo, f, ensure_ascii=False)
    code, so, se = run_verify(os.path.join(inp, 'case.json'), out)
    res = load_json(os.path.join(out, 'result.json'))
    cm = res.get('content_map') or []
    sv = [p.get('source_verified') for p in cm]
    rep.ok(len(cm) == 4 and all(isinstance(x, list) and x and 'verified' in x[0] for x in sv),
           'paper: declared *.pdf#p.N sources cross-checked per page')
    if len(cm) == 4:
        rep.ok([x[0]['verified'] for x in sv] == [True, True, True, True],
               'paper: all four declared pages confirmed by conservative token coverage',
               str([(x[0].get('verified'), x[0].get('coverage')) for x in sv]))
    rep.ok(all('paper.pdf#p.%d' % n in (cm[i].get('sources') or []) for i, n in enumerate([1, 3, 4, 5])),
           'paper: declared per-page sources preserved in content_map')


# ============================================================ new R8 scenarios
def py_eval(code):
    r = subprocess.run([sys.executable, '-B', '-c', code], capture_output=True,
                       text=True, encoding='utf-8', errors='replace', env=base_env())
    lines = [l for l in (r.stdout or '').strip().splitlines() if l.strip()]
    try:
        data = json.loads(lines[-1])
    except Exception:
        data = {'raw': (r.stdout or '')[-300:], 'err': (r.stderr or '')[-300:]}
    return r.returncode, data


def scenario_material_only(rep, tmp):
    """Paper PDF + template only (no starting deck): the skill generates a
    text-only draft into template layouts and still delivers an editable deck."""
    try:
        import pymupdf
    except Exception:
        rep.skip('material-only draft generation', 'PyMuPDF not importable on this host')
        return
    base = os.path.join(tmp, 'material_only')
    inp, out = os.path.join(base, 'input'), os.path.join(base, 'out')
    os.makedirs(inp, exist_ok=True)
    tpl = os.path.join(inp, 'target-template.pptx')
    build_template(tpl)
    pages = [
        ['Solid-state battery interfaces', 'A. Researcher 2026'],
        ['Introduction and background only.',
         'Solid-state batteries face interfacial resistance at high voltage.'],
        ['Research question and methods',
         'Li dendrites grow at 2.5 mA/cm2 Capacity retention 82% after 500 cycles'],
        ['Conclusion and limits', 'Open questions remain at 4.5 V.'],
    ]
    doc = pymupdf.open()
    for lines in pages:
        pg = doc.new_page(width=595, height=842)
        y = 72
        for line in lines:
            pg.insert_text((50, y), line, fontsize=9)
            y += 16
    doc.save(os.path.join(inp, 'paper.pdf'))
    doc.close()
    case = {'case_id': 'selftest-p3-material',
            'task': 'Build the deck from the paper and the target template.',
            'inputs': {'target_template': 'target-template.pptx', 'paper': 'paper.pdf',
                       'workorder': 'workorder.json'},
            'output_contract': {'required': ['case_id', 'status', 'editable_source',
                                             'export_artifact', 'content_map', 'sources']}}
    with open(os.path.join(inp, 'case.json'), 'w', encoding='utf-8') as f:
        json.dump(case, f, ensure_ascii=False)
    wo = {'target_template': 'target-template.pptx', 'slide_count': 4,
          'total_seconds': 80, 'completion_status': 'success',
          'pages': [{'page': i + 1, 'layout': lay, 'seconds': 20,
                     'sources': ['paper.pdf#p.%d' % (i + 1)]}
                    for i, lay in enumerate(['Opening', 'Findings', 'Findings', 'Findings'])]}
    with open(os.path.join(inp, 'workorder.json'), 'w', encoding='utf-8') as f:
        json.dump(wo, f, ensure_ascii=False)
    code, so, se = run_verify(os.path.join(inp, 'case.json'), out)
    rp = os.path.join(out, 'result.json')
    if not rep.ok(os.path.isfile(rp), 'material: result.json written', se[-300:]):
        return
    res = load_json(rp)
    raw = open(rp, encoding='utf-8').read()
    has_pdf = os.path.isfile(os.path.join(out, 'presentation.pdf'))
    rep.ok(code == (0 if has_pdf else 3) and res.get('status') in ('success', 'partial'),
           'material: paper+template only completes (exit %d, status=%s)' % (code, res.get('status')),
           str(res.get('exceptions')))
    rep.ok(res.get('editable_source') == 'presentation.pptx' and
           os.path.isfile(os.path.join(out, 'presentation.pptx')),
           'material: editable presentation.pptx produced without a starting deck')
    draft = os.path.join(out, 'starting-draft.pptx')
    rep.ok(os.path.isfile(draft) and len(slide_parts(zipfile.ZipFile(draft))) == 4,
           'material: text-only starting-draft.pptx generated into template layouts')
    plan = res.get('plan') or {}
    rep.ok(plan.get('starting_deck_generated') is True and
           plan.get('starting_deck') == 'starting-draft.pptx' and
           plan.get('generated_from_material') == 'paper.pdf',
           'material: plan records generated draft and material provenance', str(plan)[:200])
    rep.ok((res.get('inputs') or {}).get('starting_deck_generated') is True,
           'material: inputs marks the generated starting deck')
    cm = res.get('content_map') or []
    rep.ok([p.get('layout') for p in cm] == ['Opening', 'Findings', 'Findings', 'Findings'],
           'material: requested layouts applied to generated pages',
           str([p.get('layout') for p in cm]))
    rep.ok(len(cm) == 4 and all(
        p.get('sources') == ['paper.pdf#p.%d' % (i + 1)] for i, p in enumerate(cm)),
        'material: per-page sources point to the declared paper pages',
        str([p.get('sources') for p in cm]))
    rep.ok(all(any(x.get('verified') is True for x in (p.get('source_verified') or []))
               for p in cm),
           'material: generated slide text confirmed against the cited PDF pages')
    zo = zipfile.ZipFile(os.path.join(out, 'presentation.pptx'))
    zt = zipfile.ZipFile(tpl)
    txt = '\n'.join(t for part in slide_parts(zo) for t in slide_texts(zo, part))
    rep.ok('Solid-state battery interfaces' in txt and 'Li dendrites grow at 2.5 mA/cm2' in txt and
           'Open questions remain at 4.5 V' in txt,
           'material: slide text comes verbatim from the paper, nothing invented')
    tpl_key = [n for n in zt.namelist()
               if n.startswith(('ppt/slideMasters/', 'ppt/slideLayouts/', 'ppt/theme/'))]
    rep.ok(bool(tpl_key) and all(n in zo.namelist() and zo.read(n) == zt.read(n) for n in tpl_key),
           'material: template master/layout/theme parts preserved byte-for-byte')
    zo.close(); zt.close()
    rep.ok((res.get('ooxml_validation') or {}).get('ok') is True,
           'material: generated+adapted deck passes OOXML validation')
    rep.ok(any('text-only draft deck' in x for x in (res.get('limitations') or [])),
           'material: draft-generation limits recorded honestly')
    rep.ok(tmp not in raw and ':/' not in raw.replace('http://', ''),
           'material: result.json carries no absolute host path')


def scenario_fit(rep, tmp):
    """Overflowing body placeholder and free textbox: font shrink ladder must
    respect the readability floor and record fit_action evidence."""
    base, inp, out, src, tpl, case_path, wo = make_en_input(tmp, 'fit', overflow=True)
    code, so, se = run_verify(case_path, out)
    rp = os.path.join(out, 'result.json')
    if not rep.ok(os.path.isfile(rp), 'fit: result.json written', se[-300:]):
        return
    res = load_json(rp)
    cm = res.get('content_map') or []
    rep.ok(code in (0, 3) and res.get('status') in ('success', 'partial'),
           'fit: overflowing deck still produces editable output (exit %d)' % code,
           str(res.get('exceptions'))[:200])
    rep.ok(len(cm) == 4 and all('fit_actions' in p and 'fit_summary' in p for p in cm),
           'fit: every page carries fit_actions and fit_summary')
    p2 = [a for a in cm[1].get('fit_actions', []) if a.get('role') in ('body', 'title')]
    p3 = [a for a in cm[2].get('fit_actions', []) if a.get('shape') == 'Overflow Note']
    rep.ok(bool(p2) and all(a.get('font_scale_pct', 100) < 100 for a in p2) and
           all(a.get('to_pt', 0) >= a.get('floor_pt', 0) - 0.06 for a in p2),
           'fit: overflowing placeholder body shrinks on a ladder above the floor',
           str(p2)[:300])
    rep.ok(bool(p3) and p3[0].get('from_pt') == 18.0 and
           p3[0].get('font_scale_pct', 100) <= 80 and
           p3[0].get('to_pt', 0) >= p3[0].get('floor_pt', 0) - 0.06,
           'fit: overflowing free textbox reduced stepwise to >= 12pt floor', str(p3)[:300])
    zo = zipfile.ZipFile(os.path.join(out, 'presentation.pptx'))
    s2 = ET.fromstring(zo.read(slide_parts(zo)[1]))
    has_autofit = False
    explicit_sz = []
    for sp in s2.iter(q(P, 'sp')):
        nv = sp.find(q(P, 'nvSpPr'))
        ph = nv.find('./' + q(P, 'nvPr') + '/' + q(P, 'ph')) if nv is not None else None
        if ph is None:
            continue
        tx = sp.find(q(P, 'txBody'))
        if tx is not None:
            for ch in tx.find(q(A, 'bodyPr')):
                if local(ch.tag) == 'normAutofit' and int(ch.get('fontScale', '100000')) < 100000:
                    has_autofit = True
            for rp in tx.iter(q(A, 'rPr')):
                if rp.get('sz') is not None:
                    explicit_sz.append(rp.get('sz'))
    rep.ok(has_autofit, 'fit: placeholder overflow uses normAutofit fontScale (inheritance kept)')
    rep.ok(not explicit_sz, 'fit: placeholder runs still carry no direct font size', str(explicit_sz))
    zo.close()
    unresolved = any(a.get('overflow_remains') for p in cm for a in p.get('fit_actions', []))
    if unresolved:
        rep.ok(all(p.get('checks', {}).get('text_fit') is False for p in cm
                   if any(a.get('overflow_remains') for a in p.get('fit_actions', []))),
               'fit: unresolved overflow sets text_fit=false on that page')
    else:
        rep.ok(all(p.get('checks', {}).get('text_fit') is True for p in cm),
               'fit: all overflow resolved above the floor -> text_fit=true')


def scenario_verify_replay(rep, tmp):
    base, inp, out, src, tpl, case_path, wo = make_en_input(tmp, 'replay')
    code, so, se = run_verify(case_path, out, ['--verify'])
    res = load_json(os.path.join(out, 'result.json'))
    vr = res.get('verify_replay') or {}
    pptx = os.path.join(out, 'presentation.pptx')
    rep.ok(code in (0, 3) and res.get('status') in ('success', 'partial') and
           vr.get('equal') is True and vr.get('stage') == 'adapt' and
           vr.get('expected_sha256') == vr.get('replay_sha256') == res.get('hashes', {}).get('output')
           == sha256_file(pptx) and vr.get('plan_equal') is True,
           'verify: --verify replay is byte-identical and plan-equal', str(vr)[:200])
    scripts = os.path.join(HERE, 'scripts')
    rc, data = py_eval(
        "import sys,json; sys.path.insert(0,%r); import verify as V;"
        "print(json.dumps({'a': V.replay_compare('aaa','bbb',True),"
        " 'p': V.replay_compare('aaa','aaa',False)}))" % scripts)
    rep.ok(rc == 0 and data.get('a', {}).get('equal') is False and
           data.get('p', {}).get('equal') is False and data.get('p', {}).get('stage') == 'plan',
           'verify: hash or plan mismatch is reported by replay_compare', str(data))


def scenario_aliases(rep, tmp):
    base, inp, out, src, tpl, case_path, wo = make_en_input(
        tmp, 'aliases', contract=['case_id', 'status', 'editable_pptx', 'export_pdf',
                                  'page_map', 'checks', 'exceptions', 'evidence_sources',
                                  'template_contract'])
    code, so, se = run_verify(case_path, out)
    res = load_json(os.path.join(out, 'result.json'))
    rep.ok(code in (0, 3) and res.get('status') in ('success', 'partial') and
           not res.get('unmapped_contract_fields'),
           'aliases: extended contract aliases resolve without unmapped keys',
           '%s %s' % (code, res.get('exceptions')))
    rep.ok(res.get('editable_pptx') == 'presentation.pptx' and
           res.get('page_map') == res.get('content_map') and
           res.get('checks') == res.get('compliance_checks') and
           res.get('evidence_sources') == res.get('sources') and
           isinstance(res.get('template_contract'), dict) and
           res.get('template_contract', {}).get('schema') == 'template_spec/1',
           'aliases: editable_pptx/page_map/checks/evidence_sources/template_contract mirrored')


def scenario_ooxml_negative(rep, tmp):
    base, inp, out, src, tpl, case_path, wo = make_en_input(tmp, 'ooxml')
    run_verify(case_path, out)
    pptx = os.path.join(out, 'presentation.pptx')
    scripts = os.path.join(HERE, 'scripts')
    rc, data = py_eval(
        "import sys,json; sys.path.insert(0,%r); import verify as V;"
        "print(json.dumps(V.validate_ooxml(%r)))" % (scripts, pptx))
    rep.ok(rc == 0 and data.get('ok') is True and data.get('slides') == 4,
           'ooxml: validator accepts the adapted deck', str(data)[:200])
    bad = os.path.join(base, 'broken.pptx')
    with zipfile.ZipFile(pptx) as z:
        files = {n: z.read(n) for n in z.namelist() if n != 'ppt/slides/slide1.xml'}
    with zipfile.ZipFile(bad, 'w', zipfile.ZIP_DEFLATED) as z:
        for n, d in files.items():
            z.writestr(n, d)
    rc, data = py_eval(
        "import sys,json; sys.path.insert(0,%r); import verify as V;"
        "print(json.dumps(V.validate_ooxml(%r)))" % (scripts, bad))
    rep.ok(rc == 0 and data.get('ok') is False and
           any('dangling' in i or 'slide1' in i or 'missing' in i for i in data.get('issues', [])),
           'ooxml: validator rejects a package with a missing slide / dangling rel',
           str(data.get('issues'))[:200])


# ============================================================ main
def has_lxml():
    r = subprocess.run([sys.executable, '-B', '-c', 'import lxml.etree'], capture_output=True)
    return r.returncode == 0


def check_skill_dir(rep):
    """Submission hygiene: text only, no caches, size/count within the contract."""
    allowed = {'.md', '.py', '.txt', '.json', '.csv', '.tsv', '.svg', '.yaml', '.yml'}
    files, total, bad = [], 0, []
    for dp, dn, fn in os.walk(HERE):
        for d in dn:
            if d == '__pycache__':
                bad.append('dir:' + d)
        for f in fn:
            full = os.path.join(dp, f)
            rel = os.path.relpath(full, HERE).replace('\\', '/')
            files.append(rel)
            total += os.path.getsize(full)
            ext = os.path.splitext(f)[1].lower()
            if ext not in allowed:
                bad.append(rel + ' (extension)')
            else:
                try:
                    open(full, 'rb').read().decode('utf-8')
                except UnicodeDecodeError:
                    bad.append(rel + ' (not UTF-8)')
    rep.ok(not bad, 'hygiene: skill dir holds only UTF-8 text files, no __pycache__/.pyc', str(bad[:5]))
    rep.ok(len(files) <= 50, 'hygiene: %d files <= 50' % len(files))
    big = [f for f in files if os.path.getsize(os.path.join(HERE, f)) > 500 * 1024]
    rep.ok(not big, 'hygiene: no file over 500KB', str(big))
    rep.ok(total <= 2 * 1024 * 1024, 'hygiene: total %.1f KB <= 2MB' % (total / 1024.0))


def main():
    print('skill dir : ' + HERE)
    rep = Report()
    tmp = tempfile.mkdtemp(prefix='p3-skill-selftest-')
    pre = snapshot_dir(HERE)
    try:
        rep.ok(not any(k.startswith('dir:__pycache__') or '__pycache__' in k or k.endswith('.pyc') for k in pre),
               'pre-run: skill dir has no __pycache__ or .pyc')
        if has_lxml():
            scenario_normal(rep, tmp)
            scenario_sample_template(rep, tmp)
            scenario_structural(rep, tmp)
            scenario_missing_layout(rep, tmp)
            scenario_demotion(rep, tmp)
            scenario_layout_case(rep, tmp)
            scenario_chinese(rep, tmp)
            scenario_unknown_contract(rep, tmp)
            scenario_rendererless(rep, tmp)
            scenario_hosted_env(rep, tmp)
            scenario_material_only(rep, tmp)
            scenario_fit(rep, tmp)
            scenario_verify_replay(rep, tmp)
            scenario_aliases(rep, tmp)
            scenario_ooxml_negative(rep, tmp)
            scenario_failures(rep, tmp)
        else:
            rep.skip('normal path', 'lxml not importable on this host; running failure path only')
            scenario_failures(rep, tmp)
        post = snapshot_dir(HERE)
        rep.ok(pre == post, 'isolation: skill directory unchanged after all runs (no files added/modified)',
               str(sorted(set(post) ^ set(pre))[:5]))
        check_skill_dir(rep)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print('-' * 60)
    print('passed=%d failed=%d skipped=%d' % (rep.passed, len(rep.failed), len(rep.skipped)))
    for s in rep.skipped:
        print('  skip: ' + s)
    for f in rep.failed:
        print('  FAILED: ' + f)
    return 0 if not rep.failed else 1


if __name__ == '__main__':
    sys.exit(main())
