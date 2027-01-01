"""Metadata sanitization and local redaction suggestions."""

from collections import defaultdict
from contextlib import closing
import json
from pathlib import Path
import re
import stat
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as XML
from zipfile import ZipFile, ZIP_DEFLATED

from PIL import ImageDraw
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject

from .core import MissingDependency, choice, copy_content, extended_path, integer, param, tool
from .imageops import load, ocr_engine
from .pdfconversion import ocr_word_rows
from .pdfprocessing import open_pdf, render_page
from .studio_files import safe_members
from .studio_images import pixel_rectangle, rectangle
from .studio_pdf import redact_pdf

OFFICE_PROPS = {
    'docProps/core.xml': 'http://schemas.openxmlformats.org/package/2006/metadata/core-properties',
    'docProps/app.xml': 'http://schemas.openxmlformats.org/officeDocument/2006/extended-properties',
    'docProps/custom.xml': 'http://schemas.openxmlformats.org/officeDocument/2006/custom-properties',
}
SENSITIVE_NUMBERS = (
    ('手机号', re.compile(r'(?<!\d)(?:\+86)?1[3-9]\d{9}(?!\d)')),
    ('身份证号', re.compile(r'(?<!\d)\d{17}[\dXx](?!\d)')),
    ('车牌号', re.compile(r'[京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼][A-Z][A-Z0-9]{5,6}', re.I)),
)


@tool('privacy.doc_metadata', '隐私', '清理 PDF 与 Office 元数据', maximum=24, engines=['pypdf'],
      description='清理 PDF 文档信息和 XMP，或 DOCX/XLSX/PPTX 文档属性。原件保留。')
def clean_metadata(ctx, inputs, params):
    result = []
    for index, path in enumerate(inputs, 1):
        ctx.tick(index - 1, len(inputs), path.name)
        path = extended_path(path)
        suffix = path.suffix.lower()
        target = ctx.path(f'{index:03d}-{path.stem}-元数据清理{suffix}')
        if suffix == '.pdf':
            writer = PdfWriter(clone_from=open_pdf(path))
            writer.metadata = {}
            for item in [writer.root_object, *writer._objects]:
                if isinstance(item, DictionaryObject):
                    for key in ('/Metadata', '/PieceInfo', '/LastModified'):
                        item.pop(NameObject(key), None)
            from .core import remove_unused_pdf_objects
            remove_unused_pdf_objects(writer)
            writer.metadata = None
            writer.write(target)
        elif suffix in ('.docx', '.xlsx', '.pptx'):
            clean_openxml(ctx, path, target)
        else:
            raise ValueError('支持 PDF、DOCX、XLSX 和 PPTX')
        result.append(target)
    return result


def clean_openxml(ctx, source, target):
    with ZipFile(source) as original:
        records = []
        total = 0
        for name, size, directory, entry in safe_members(
            (entry.filename, entry.file_size, entry.is_dir(), entry) for entry in original.infolist()
        ):
            mode = stat.S_IFMT(entry.external_attr >> 16)
            if mode not in (0, stat.S_IFREG, stat.S_IFDIR) or entry.external_attr & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError('Office 文档含链接或特殊项')
            total += size
            if total > 256 * 1024**2:
                raise ValueError('Office 展开体积超过 256 MiB')
            records.append((name, directory, entry))
        if not any(name == '[Content_Types].xml' for name, _, _ in records):
            raise ValueError('Office 文档缺少内容类型清单')
        with ZipFile(target, 'x', ZIP_DEFLATED) as clean:
            for name, directory, entry in records:
                ctx.check()
                if directory:
                    clean.writestr(name + '/', b'')
                elif name in OFFICE_PROPS:
                    tag = 'coreProperties' if name.endswith('core.xml') else 'Properties'
                    clean.writestr(name, XML.tostring(XML.Element('{' + OFFICE_PROPS[name] + '}' + tag),
                                                      encoding='utf-8', xml_declaration=True))
                else:
                    with original.open(entry) as source_stream, clean.open(name, 'w') as target_stream:
                        copy_content(ctx, source_stream, target_stream)


def source_stamp(path):
    info = path.stat()
    return f'{info.st_size}:{info.st_mtime_ns}:{info.st_ino}'


def proposal(kind, box, size):
    x, y, w, h = box
    width, height = size
    margin = max(3, min(w, h) // 8)
    left, top = max(0, x-margin), max(0, y-margin)
    right, bottom = min(width, x+w+margin), min(height, y+h+margin)
    if right <= left or bottom <= top:
        return None
    return dict(kind=kind, region=[left/width, top/height, (right-left)/width, (bottom-top)/height])


def number_proposals(rows, size):
    lines = defaultdict(list)
    suggestions = []
    for row in rows:
        lines[tuple(row['line'])].append(row)
    for members in lines.values():
        merged = ''
        spans = []
        for item in members:
            start = len(merged)
            merged += re.sub(r'\s', '', item['text'])
            spans.append((start, len(merged), item['box']))
        for label, pattern in SENSITIVE_NUMBERS:
            for match in pattern.finditer(merged):
                boxes = [box for start, end, box in spans if start < match.end() and end > match.start()]
                x, y = min(p[0] for p in boxes), min(p[1] for p in boxes)
                right, bottom = max(p[0]+p[2] for p in boxes), max(p[1]+p[3] for p in boxes)
                found = proposal(label, (x, y, right-x, bottom-y), size)
                if found and found not in suggestions:
                    suggestions.append(found)
    return suggestions


def face_proposals(image):
    try:
        import cv2
        import numpy
    except ImportError:
        raise MissingDependency('人脸候选需要 OpenCV 本地组件') from None
    cascade = Path(cv2.data.haarcascades) / 'haarcascade_frontalface_default.xml'
    model = cv2.CascadeClassifier(str(cascade))
    if model.empty():
        raise MissingDependency('未找到 OpenCV 正面人脸模型')
    frame = numpy.asarray(image.convert('L'))
    boxes = model.detectMultiScale(frame, scaleFactor=1.1, minNeighbors=5, minSize=(30, 30))
    return [item for box in boxes if (item := proposal('人脸', tuple(map(int, box)), image.size))]


def preview_privacy(ctx, path, request, params):
    path = extended_path(path)
    stamp = source_stamp(path)
    is_pdf = path.suffix.lower() == '.pdf'
    total = 1
    if is_pdf:
        import pypdfium2 as pdfium
        open_pdf(path)
        with closing(pdfium.PdfDocument(str(path))) as document:
            total = len(document)
            index = integer(request, 'page', 1, total)
            with closing(document[index-1]) as page, closing(render_page(page, 2500, 240/72)) as bitmap, \
                    bitmap.to_pil() as rendered:
                image = rendered.convert('RGB')
    else:
        index = 1
        with load(path) as source:
            source.thumbnail((2500, 2500))
            image = source.convert('RGB')
    try:
        image.save(ctx.path('privacy.png'))
        found = []
        if request.get('purpose') == 'evaluate':
            mode = choice(params, 'detection', ('号码', '人脸', '全部'))
            if mode in ('号码', '全部'):
                language = str(params['language'])
                engine = ocr_engine(ctx, language)
                with TemporaryDirectory(dir=ctx.root) as folder:
                    rows = ocr_word_rows(ctx, ctx.root/'privacy.png', Path(folder)/'regions.tsv',
                                         engine, language, '11')
                found.extend(number_proposals(rows, image.size))
            if mode in ('人脸', '全部'):
                found.extend(face_proposals(image))
        if stamp != source_stamp(path):
            raise ValueError('源文件已变化，请重新打开')
        return dict(image='privacy.png', page=index, pages=total, suggestions=found[:100], fingerprint=stamp)
    finally:
        image.close()


@tool('privacy.assist', '隐私', '人脸、号码与车牌辅助遮盖',
      [param('detection', '检测内容', '号码', 'choice', ['号码', '人脸', '全部']),
       param('language', 'OCR 语言', 'chi_sim+eng'), param('regions', '确认遮盖范围', '[]', 'internal'),
       param('fingerprint', '源文件校验', '', 'internal')], maximum=1, engines=['Pillow'],
      description='本地标出候选区，人工确认后重新渲染图片或 PDF 生成遮盖副本。')
def apply_redactions(ctx, inputs, params):
    path = extended_path(inputs[0])
    stamp = source_stamp(path)
    if params['fingerprint'] and params['fingerprint'] != stamp:
        raise ValueError('源文件已变化，请重新预览')
    if path.suffix.lower() == '.pdf':
        output = redact_pdf(ctx, inputs, params)
    else:
        raw = str(params['regions'])
        if len(raw) > 24576:
            raise ValueError('遮盖选区过多')
        regions = json.loads(raw)
        if not isinstance(regions, list) or not 1 <= len(regions) <= 128:
            raise ValueError('请确认至少一处遮盖范围')
        with load(path) as source, source.convert('RGB') as image:
            painter = ImageDraw.Draw(image)
            for entry in regions:
                if not isinstance(entry, dict) or entry.get('page') != 1:
                    raise ValueError('图片遮盖选区无效')
                painter.rectangle(pixel_rectangle(rectangle(entry.get('region')), image.size), fill='black')
            image.info.clear()
            target = ctx.path('已遮盖.png')
            image.save(target)
        output = [target]
    if stamp != source_stamp(path):
        raise ValueError('导出期间源文件已变化')
    return output
