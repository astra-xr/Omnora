"""Rebuild redacted text or a fresh, restricted DOCX. Never redistribute source parts."""
import json
from array import array
from io import BytesIO
from unicodedata import normalize
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED

from .core import param, tool, truth
from .office_sandbox import extract_body
from .office_extract import BASE, W, valid_layout
from .privacystudio import SENSITIVE_NUMBERS
from .sheet_redaction import _redact_text, _redaction_ends


def _fold(char):
    # Fold full-width text and whitespace. Do not grow the matching buffer
    # with multi-character compatibility decompositions.
    value = normalize('NFKC', char)
    return value if len(value) == 1 else char


def redact_blocks(ctx, blocks, patterns, words):
    # Keep offsets in the untouched source. Matching the concatenation alone
    # loses number boundaries when the neighbouring cell also contains digits.
    original = ''.join(blocks)
    starts = array('I', (i for i, c in enumerate(original) if not c.isspace()))
    compact = ''.join(_fold(original[i]) for i in starts)
    folded = {''.join(_fold(c) for c in term if not c.isspace()) for term in words}
    ctx.check()
    projected = array('I', [0]) * len(original)
    for start, end in enumerate(_redaction_ends(compact, patterns, folded)):
        if end:
            projected[starts[start]] = starts[end-1] + 1
    offset = covered = 0
    for block in blocks:
        ctx.check()
        ends = _redaction_ends(block, patterns, words)
        if covered > offset:
            ends[0] = max(ends[0], min(len(block), covered - offset))
        for pos in range(len(block)):
            end = projected[offset + pos]
            if end:
                covered = max(covered, end)
                ends[pos] = max(ends[pos], min(len(block), end - offset))
        yield _redact_text(block, patterns, words, ends=ends)
        offset += len(block)


def _clean_docx(ctx, output, layout):
    if not valid_layout(layout, len(output)):
        raise ValueError('文档版式信息无效')
    page, paragraphs = layout
    doc = ET.Element(W+'document')
    body = ET.SubElement(doc, W+'body')
    for text, (align, split, before, after) in zip(output, paragraphs, strict=True):
        ctx.check()
        para = ET.SubElement(body, W+'p')
        props = ET.SubElement(para, W+'pPr')
        if split:
            ET.SubElement(props, W+'pageBreakBefore')
        ET.SubElement(props, W+'spacing', {W+'before': str(before), W+'after': str(after)})
        ET.SubElement(props, W+'jc', {W+'val': align})
        ET.SubElement(ET.SubElement(para, W+'r'), W+'t').text = text
    section = ET.SubElement(body, W+'sectPr')
    ET.SubElement(section, W+'pgSz', {W+'w': str(page[0]), W+'h': str(page[1])})
    margins = {W+k: str(v) for k, v in zip(('left', 'right', 'top', 'bottom'), page[2:])}
    ET.SubElement(section, W+'pgMar', {**margins, W+'header': '0', W+'footer': '0', W+'gutter': '0'})
    parts = {
        '[Content_Types].xml': (f'<Types xmlns="{BASE}package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.'
            'wordprocessingml.document.main+xml"/></Types>').encode(),
        '_rels/.rels': (f'<Relationships xmlns="{BASE}package/2006/relationships">'
            f'<Relationship Id="rId1" Type="{BASE}officeDocument/2006/relationships/officeDocument" '
            'Target="word/document.xml"/></Relationships>').encode(),
        'word/document.xml': ET.tostring(doc, encoding='utf-8', xml_declaration=True),
    }
    # Read back only the freshly constructed in-memory document, before it can
    # be replaced on disk. No source container or XML enters this code path.
    buffer = BytesIO()
    with ZipFile(buffer, 'w', compression=ZIP_DEFLATED) as archive:
        for name, content in parts.items():
            archive.writestr(name, content)
    with ZipFile(buffer) as archive:
        if (archive.namelist() != list(parts) or any(archive.read(k) != v for k, v in parts.items())
                or [t.text or '' for t in ET.fromstring(archive.read('word/document.xml')).iter(W+'t')] != output):
            raise ValueError('脱敏副本复核失败')
    return buffer.getvalue()


@tool('privacy.office_copy', '隐私', 'Office 正文脱敏副本', [
    param('terms', '需要遮盖的原文，用 | 分隔', ''),
    param('numbers', '遮盖匹配的手机号、身份证号和车牌', 'true', 'bool'),
    param('preview', '仅生成统计报告，不导出正文', 'true', 'bool'),
    param('layout', '简单 DOCX 重建段落对齐、段距、分页和页边距', 'false', 'bool'),
], maximum=1, description='提取 DOCX、XLSX、PPTX 正文。默认只统计，关闭仅报告后输出 TXT 或重建简单 DOCX。排除公式、备注和附件，复杂结构可能漏检，分享前逐行复核。')
def office_copy(ctx, inputs, params):
    terms = params['terms']
    if not isinstance(terms, str) or len(terms) > 4000:
        raise ValueError('遮盖词总长度最多 4000 字符')
    words = {w.strip() for w in terms.split('|') if w.strip()}
    if len(words) > 40:
        raise ValueError('最多输入 40 个遮盖词')
    patterns = [pattern for _, pattern in SENSITIVE_NUMBERS] if truth(params['numbers']) else []
    if not words and not patterns:
        raise ValueError('请填写遮盖词或启用号码匹配')
    preview = truth(params['preview'])
    ctx.tick(0, 2, '检查文档并提取正文')
    keep_layout = truth(params.get('layout', False))
    stats, blocks, layout = extract_body(ctx, inputs[0], include_layout=True)
    if keep_layout and (inputs[0].suffix.lower() != '.docx' or layout is None):
        raise ValueError('版式重建仅支持不超过 4096 个非空简单段落的单节 DOCX，请关闭版式重建改用纯文本')
    ctx.tick(1, 2, '检查段落、单元格和跨段遮盖范围')
    changed = 0
    output = []
    for text, result in zip(blocks, redact_blocks(ctx, blocks, patterns, words)):
        changed += int(result != text)
        if not preview:
            output.append(result)
    if not preview and not output:
        raise ValueError('未找到支持的正文，请改用仅报告模式查看排除范围')
    report = ctx.path('office-redaction-report.json')
    report.write_text(json.dumps(dict(preview=preview, blocks=len(blocks), changed_blocks=changed,
                                      sections=stats.pop('sections'), skipped=stats), indent=2), encoding='utf-8')
    if preview:
        return [report]
    if keep_layout:
        data = _clean_docx(ctx, output, layout)
        target = ctx.path('脱敏正文.docx')
        with target.open('xb') as stream:
            if stream.write(data) != len(data):
                raise ValueError('脱敏副本写入不完整')
        return [target, report]
    target = ctx.path('脱敏正文.txt')
    target.write_text('\n'.join(output) + '\n', encoding='utf-8')
    return [target, report]
