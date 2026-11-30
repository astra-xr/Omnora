"""Layout-preserving Word export and OCR for timed subtitle images."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as XML
from zipfile import ZipFile, ZIP_DEFLATED
import re

from .core import integer, param, tool
from .imageops import load, ocr_engine, recognize_png
from .pdfconversion import WORD, write_word_package
from .pdfops import pages
from .pdfprocessing import open_pdf, render_page
from .subtitles import Cue, Subtitles, write_subtitles


REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG = 'http://schemas.openxmlformats.org/package/2006/relationships'
XML.register_namespace('wp', 'http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing')
XML.register_namespace('a', 'http://schemas.openxmlformats.org/drawingml/2006/main')
XML.register_namespace('pic', 'http://schemas.openxmlformats.org/drawingml/2006/picture')
XML.register_namespace('r', REL)
IMAGE_TEMPLATE = """
<w:p xmlns:w="{word}" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">
<w:pPr><w:spacing w:after="0" w:before="0"/></w:pPr>
<w:r><w:drawing><wp:inline><wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="{id}" name="PDF page {page}"/>
<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">
<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture" xmlns:r="{rel}">
<pic:nvPicPr><pic:cNvPr id="0" name="Page {page}"/><pic:cNvPicPr/></pic:nvPicPr>
<pic:blipFill><a:blip r:embed="rId{id}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>
<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>
<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>
</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>"""


@tool('pdf.visual_docx', 'PDF', 'PDF 原版式转 Word', [
    param('pages', '页码范围（空为全部）'),
    param('dpi', '页面渲染 DPI（96–220）', '144', 'number'),
], maximum=4, engines=['pypdfium2'],
      description='把 PDF 各页按原尺寸渲染后嵌入 Word，保留视觉布局。需编辑文字时使用「PDF 转可编辑 Word」。')
def visual_word(ctx, inputs, params):
    import pypdfium2 as pdfium

    dpi = integer(params, 'dpi', 96, 220)
    tag = f'{{{WORD}}}'
    results = []
    for index, source in enumerate(inputs, 1):
        selected = pages(params['pages'], len(open_pdf(source).pages))
        if len(selected) > 60:
            raise ValueError('每份 Word 最多保留 60 页')
        document = XML.Element(tag + 'document')
        body = XML.SubElement(document, tag + 'body')
        relations = XML.Element('Relationships', {'xmlns': PKG})
        assets = []
        with TemporaryDirectory(dir=ctx.root) as scratch, closing(pdfium.PdfDocument(str(source))) as pdf:
            previous_section = None
            for position, number in enumerate(selected, 1):
                ctx.tick(position - 1, len(selected), f'{source.name} · 第 {number+1} 页')
                if previous_section is not None:
                    paragraph = XML.SubElement(body, tag + 'p')
                    props = XML.SubElement(paragraph, tag + 'pPr')
                    XML.SubElement(props, tag + 'spacing', {tag+'line': '1', tag+'lineRule': 'exact'})
                    props.append(previous_section)
                with closing(pdf[number]) as page:
                    width, height = page.get_size()
                    # Word limits page dimensions to 22 inches.
                    scale = min(1, 1550 / max(width, height))
                    width, height = max(30, width * scale), max(30, height * scale)
                    asset = Path(scratch) / f'page-{position}.jpg'
                    with closing(render_page(page, 3200, dpi / 72)) as bitmap, bitmap.to_pil() as image:
                        image.convert('RGB').save(asset, format='JPEG', quality=92)
                previous_section = XML.Element(tag + 'sectPr')
                XML.SubElement(previous_section, tag + 'type', {tag+'val': 'nextPage'})
                XML.SubElement(previous_section, tag + 'pgSz', {tag+'w': str(round(width*20)), tag+'h': str(round(height*20))})
                XML.SubElement(previous_section, tag + 'pgMar', {tag+side: '0' for side in
                              ('top', 'bottom', 'left', 'right', 'header', 'footer', 'gutter')})
                body.append(XML.fromstring(IMAGE_TEMPLATE.format(
                    word=WORD, rel=REL, cx=int((width-4)*12700), cy=int((height-10)*12700), id=position, page=number+1)))
                XML.SubElement(relations, 'Relationship',
                               {'Id': f'rId{position}', 'Type': REL+'/image', 'Target': f'media/{asset.name}'})
                assets.append(asset)
            body.append(previous_section)
            output = ctx.path(f'{index:04d}-{source.stem}-原版式.docx')
            write_word_package(output, document, jpeg=True)
            with ZipFile(output, 'a', ZIP_DEFLATED) as archive:
                archive.writestr('word/_rels/document.xml.rels', XML.tostring(relations, encoding='utf-8'))
                for asset in assets:
                    ctx.check()
                    archive.write(asset, f'word/media/{asset.name}')
            results.append(output)
    return results


@tool('subtitle.image_ocr', '视频', '字幕图片识别为 SRT', [
    param('language', 'OCR 语言', 'chi_sim+eng'),
], maximum=200, engines=['tesseract', 'Pillow'],
      description='识别带时码的字幕图片。文件名写为 起点毫秒-终点毫秒，例如 1000-3250.png。')
def subtitle_image_ocr(ctx, inputs, params):
    language = str(params['language'])
    engine = ocr_engine(ctx, language)
    timed = []
    for path in inputs:
        match = re.fullmatch(r'([0-9]{1,8})-([0-9]{1,8})', path.stem)
        if not match:
            raise ValueError(f'{path.name}：文件名须为起点毫秒-终点毫秒')
        start, end = map(int, match.groups())
        if start >= end:
            raise ValueError(f'{path.name}：终点必须晚于起点')
        timed.append((start, end, path))
    cues = []
    with TemporaryDirectory(dir=ctx.root) as scratch:
        png, text = (Path(scratch) / name for name in ('subtitle.png', 'subtitle.txt'))
        for index, (start, end, path) in enumerate(sorted(timed), 1):
            ctx.tick(index - 1, len(timed), path.name)
            with load(path) as image:
                image.thumbnail((2400, 2400))
                rgba = image.convert('RGBA')
                from PIL import Image
                base = Image.new('RGB', rgba.size, 'white')
                base.paste(rgba, mask=rgba.getchannel('A'))
                base.save(png)
            recognize_png(ctx, engine, png, text, language)
            with text.open(encoding='utf-8', errors='replace') as stream:
                found = '\n'.join(line.strip() for line in stream.read(8192).splitlines() if line.strip())
            if not found:
                raise ValueError(f'{path.name}：没有识别到字幕文字')
            cues.append(Cue(start, end, found))
    output = ctx.path('图像字幕.srt')
    write_subtitles(ctx, Subtitles('srt', (), tuple(cues)), output, 'srt')
    return [output]
