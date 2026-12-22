from .core import *
from pypdf import PdfReader,PdfWriter

def reader(f,password=''):
    r=PdfReader(f)
    if r.is_encrypted and not r.decrypt(password): raise ValueError(f'{f.name}: 需要正确密码')
    return r

def save(w,ctx,name):
    out=ctx.path(name); w.write(out); return out

def page_intervals(value, count):
    """Validate and yield [start, stop) pairs; inspection never expands a page range."""
    if not str(value).strip():
        yield 0, count
        return
    for segment in str(value).split(','):
        match = re.fullmatch(r'\s*(\d+)\s*(?:-\s*(\d+)\s*)?', segment)
        if not match:
            raise ValueError('页码格式应为 1,3-5；请用英文逗号分隔')
        # Avoid expanding a range or formatting arbitrarily large decimal strings.
        lo, hi = (piece.lstrip('0') or '0' for piece in (match[1], match[2] or match[1]))
        label = segment.strip() if len(segment.strip()) <= 24 else '所选页码'
        if len(lo) > len(str(count)) or len(hi) > len(str(count)) or not 1 <= int(lo) <= int(hi) <= count:
            valid = '1' if count == 1 else f'1–{count}' if count else '无可用页面'
            raise ValueError(f'页码超出范围：这份 PDF 共 {count} 页，{label} 不在有效范围或起止倒置。有效页码：{valid}')
        yield int(lo) - 1, int(hi)


def pages(s, n):
    return [page for start, stop in page_intervals(s, n) for page in range(start, stop)]


@tool('pdf.merge','PDF','PDF 合并',minimum=2,engines=['pypdf'])
def merge(ctx,inputs,p):
    w=PdfWriter()
    for i,f in enumerate(inputs):
        ctx.tick(i,len(inputs),f.name); w.append(reader(f))
    return [save(w,ctx,'merged.pdf')]

@tool('pdf.split','PDF','PDF 按页拆分',[param('pages','页码范围（空=全部）','')],maximum=1)
def split(ctx,inputs,p):
    r=reader(inputs[0]); out=[]
    for i,j in enumerate(pages(p['pages'],len(r.pages))):
        ctx.check(); w=PdfWriter(); w.add_page(r.pages[j]); out.append(save(w,ctx,f'{i+1:04d}-page-{j+1}.pdf'))
    return out

@tool('pdf.split_groups','PDF','PDF 按组拆分',[param('groups','页码组，用 | 分隔','1-2|3')],maximum=1,
      description='如 1-3|5,4 会输出两份 PDF，第二份按第 5 页、第 4 页的顺序排列。')
def split_groups(ctx,inputs,p):
    source=reader(inputs[0])
    groups=str(p['groups']).split('|')
    if any(not group.strip() for group in groups):
        raise ValueError('每组都需要指定页码')
    selected=[pages(group,len(source.pages)) for group in groups]
    outputs=[]
    for i,group in enumerate(selected):
        ctx.tick(i,len(groups),f'第 {i+1} 组')
        writer=PdfWriter()
        for page in group:
            ctx.check(); writer.add_page(source.pages[page])
        outputs.append(save(writer,ctx,f'group-{i+1:04d}.pdf'))
    return outputs

@tool('pdf.select','PDF','PDF 页面选择与排序',[param('pages','保留页及顺序','1'),param('rotate','顺时针旋转','0','choice',['0','90','180','270'])],maximum=1)
def select(ctx,inputs,p):
    r=reader(inputs[0]); w=PdfWriter(); deg=int(choice(p,'rotate',['0','90','180','270']))
    for j in pages(p['pages'],len(r.pages)):
        ctx.check(); page=w.add_page(r.pages[j]); page.rotate(deg)
    return [save(w,ctx,'selected.pdf')]

@tool('pdf.compress','PDF','PDF 无损流压缩',description='重新压缩内容流；不保证缩小，不降低图片质量。')
def compress(ctx,inputs,p):
    out=[]
    for i,f in enumerate(inputs):
        ctx.tick(i,len(inputs),f.name); w=PdfWriter(clone_from=reader(f))
        for page in w.pages: ctx.check(); page.compress_content_streams()
        w.compress_identical_objects(remove_identicals=True,remove_orphans=True)
        out.append(save(w,ctx,f'{i+1:04d}-{f.stem}.pdf'))
    return out

@tool('pdf.encrypt','PDF','PDF AES-256 加密',[param('password','打开密码','','password')])
def encrypt(ctx,inputs,p):
    if not p['password']: raise ValueError('密码不能为空')
    out=[]
    for i,f in enumerate(inputs):
        ctx.check(); w=PdfWriter(clone_from=reader(f)); w.encrypt(str(p['password']),algorithm='AES-256'); out.append(save(w,ctx,f'{i+1:04d}-{f.stem}-locked.pdf'))
    return out

@tool('pdf.decrypt','PDF','PDF 已知密码解密',[param('password','原密码','','password')])
def decrypt(ctx,inputs,p):
    out=[]
    for i,f in enumerate(inputs):
        ctx.check(); w=PdfWriter(clone_from=reader(f,str(p['password']))); out.append(save(w,ctx,f'{i+1:04d}-{f.stem}-unlocked.pdf'))
    return out

@tool('pdf.text','PDF','PDF 提取文本')
def text(ctx,inputs,p):
    out=[]
    for i,f in enumerate(inputs):
        r=reader(f); dest=ctx.path(f'{i+1:04d}-{f.stem}.txt')
        with dest.open('w',encoding='utf-8') as stream:
            for j,page in enumerate(r.pages): ctx.check(); stream.write(f'\n--- Page {j+1} ---\n'+(page.extract_text() or ''))
        out.append(dest)
    return out

@tool('pdf.render','PDF','PDF 转 PNG',[param('dpi','DPI','144','number'),param('pages','页码范围（空=全部）','')],engines=['pypdfium2'])
def render(ctx,inputs,p):
    try:
        import pypdfium2 as pdfium
    except ImportError:
        raise RuntimeError('PDF 渲染需要 pypdfium2') from None
    scale=integer(p,'dpi',36,300)/72; out=[]
    for i,f in enumerate(inputs):
        doc=pdfium.PdfDocument(str(f))
        try:
            for k,j in enumerate(pages(p['pages'],len(doc))):
                ctx.check(); page=doc[j]
                try:
                    w,h=page.get_size()
                    if w*h*scale**2>80_000_000: raise ValueError('页面渲染像素过大')
                    bmp=page.render(scale=scale)
                    try:
                        path=ctx.path(f'{i+1:04d}-{f.stem}-{k+1:04d}.png'); bmp.to_pil().save(path); out.append(path)
                    finally: bmp.close()
                finally: page.close()
        finally: doc.close()
    return out

@tool('pdf.from_images', 'PDF', '图片转 PDF', [param('page_map', '附带 PDF 页码对照表', 'false', 'bool')],
      engines=['Pillow', 'pypdf'], description='按输入顺序组合图片，多页 TIFF 按原帧顺序展开；可保存逐页对照。')
def from_images(ctx, inputs, p):
    import json
    from io import BytesIO

    from PIL import Image, ImageOps
    from .imageops import open_image

    writer = PdfWriter()
    mapping = []
    for source, path in enumerate(inputs, 1):
        with open_image(path) as image:
            count = getattr(image, 'n_frames', 1)
            if count > 1 and image.format != 'TIFF':
                raise ValueError('仅多页 TIFF 支持展开，请先拆分其他多帧图片')
            if len(mapping) + count > 512:
                raise ValueError('图片转 PDF 最多 512 页')
            for index in range(count):
                ctx.check()
                image.seek(index)
                if image.width * image.height > 80_000_000:
                    raise ValueError('图片像素数过大')
                with ImageOps.exif_transpose(image) as oriented, oriented.convert('RGBA') as rgba, \
                     Image.new('RGB', oriented.size, 'white') as rgb, BytesIO() as page_data:
                    rgb.paste(rgba, mask=rgba.getchannel('A'))
                    rgb.save(page_data, format='PDF', resolution=72)
                    page_data.seek(0)
                    writer.add_page(PdfReader(page_data).pages[0])
                    mapping.append({'pdf_page': len(mapping)+1, 'input': source, 'name': path.name,
                                    'frame': index+1, 'width': oriented.width, 'height': oriented.height})
    result = [save(writer, ctx, 'images.pdf')]
    if truth(p.get('page_map', False)):
        path = ctx.path('images-pages.json')
        path.write_text(json.dumps({'pages': mapping}, ensure_ascii=False, indent=2), encoding='utf-8')
        result.append(path)
    return result


@tool('pdf.compose', 'PDF', 'PDF 页面工作台', [param('pages', '页面顺序（JSON）', '[]')],
      maximum=32, engines=['pypdf', 'pypdfium2', 'Pillow'],
      description='预览、排序、旋转和组合 PDF 与图片页面。')
def compose(ctx, inputs, params):
    from .pdfworkbench import write_pages

    return [write_pages(ctx, inputs, params['pages'])]


@tool('pdf.compress_target', 'PDF', 'PDF 按大小压缩',
      [param('target_kib', '目标大小（KiB）', '4882', 'number')],
      engines=['pypdf', 'Pillow'],
      description='优先压缩嵌入图片，保留 PDF 文字和矢量内容。未达目标会显示实际大小。')
def compress_target(ctx, inputs, params):
    from .pdfprocessing import best_pdf

    limit = integer(params, 'target_kib', 1, 262144) * 1024
    outputs = []
    for index, path in enumerate(inputs, 1):
        destination = ctx.path(f'{index:04d}-{path.stem}-compressed.pdf')
        size = best_pdf(ctx, path, destination, limit)
        if size > limit:
            raise ValueError(f'{path.name}：试压后为 {size / 1024:.1f} KiB，未达到 {limit / 1024:.0f} KiB。'
                             '可在 PDF 页面工作台预览并保存试压结果。')
        ctx.result_details[destination] = dict(original_bytes=extended_path(path).stat().st_size, target_bytes=limit)
        outputs.append(destination)
    return outputs


@tool('pdf.ocr', 'PDF', '扫描 PDF 转可搜索 PDF',
      [param('language', 'Tesseract 语言', 'chi_sim+eng')],
      engines=['pypdfium2', 'tesseract'],
      description='保留原页外观，为没有可提取文字的页面添加可搜索的文字层。')
def searchable_pdf(ctx, inputs, params):
    from .core import record_search_origin, search_origin
    from .pdfprocessing import add_ocr

    outputs = []
    for index, source in enumerate(inputs, 1):
        origin = search_origin(source, 'pdf')
        output = add_ocr(ctx, source, str(params['language']), f'{index:04d}-{source.stem}-searchable.pdf')
        record_search_origin(ctx, output, source, origin)
        outputs.append(output)
    return outputs


_PAGE_RANGE = param('pages', '页码范围（空=全部）', '')
_NUMBER_POSITIONS = ['底部居中', '左下角', '右下角', '顶部居中', '左上角', '右上角']


@tool('pdf.number', 'PDF', 'PDF 添加页码',
      [_PAGE_RANGE, param('start', '起始编号', '1', 'number'),
       param('position', '位置', '底部居中', 'choice', _NUMBER_POSITIONS),
       param('size', '字号（pt）', '12', 'number'), param('margin', '距页边（毫米）', '8', 'number')],
      maximum=32, engines=['pypdf'],
      description='按文档页序为选中页连续编号。每份 PDF 从起始编号重新计数，页码可选中复制。')
def add_page_numbers(ctx, inputs, params):
    from .pdfedits import edit_documents, merge_stamp, number_layer

    start = integer(params, 'start', 1, 999999)
    size = integer(params, 'size', 6, 72)
    margin = number(params, 'margin', 0, 100)
    position = choice(params, 'position', _NUMBER_POSITIONS)

    def edit(page, index):
        merge_stamp(page, number_layer(start + index, size), position, margin)

    return edit_documents(ctx, inputs, params['pages'], 'numbered', edit)


@tool('pdf.watermark', 'PDF', 'PDF 文字水印',
      [param('text', '水印文字', 'Omnora'), _PAGE_RANGE,
       param('position', '位置', '页面居中', 'choice', ['页面居中', *_NUMBER_POSITIONS]),
       param('size', '字号（pt）', '36', 'number'), param('opacity', '不透明度（%）', '30', 'number')],
      maximum=32, engines=['pypdf', 'Pillow'],
      description='叠加半透明文字水印，保留原页文字和矢量内容。Windows 支持系统字体中的中文。')
def add_watermark(ctx, inputs, params):
    from .pdfedits import edit_documents, merge_stamp, watermark_layer

    size = integer(params, 'size', 8, 144)
    opacity = integer(params, 'opacity', 5, 100)
    position = choice(params, 'position', ['页面居中', *_NUMBER_POSITIONS])
    layer = watermark_layer(params['text'], size, opacity)

    def edit(page, index):
        merge_stamp(page, layer, position, 0 if position == '页面居中' else 8)

    return edit_documents(ctx, inputs, params['pages'], 'watermarked', edit, min_version='%PDF-1.5')


@tool('pdf.crop', 'PDF', 'PDF 裁白边',
      [_PAGE_RANGE, param('top', '上（毫米）', '5', 'number'),
       param('right', '右（毫米）', '5', 'number'), param('bottom', '下（毫米）', '5', 'number'),
       param('left', '左（毫米）', '5', 'number')],
      maximum=32, engines=['pypdf'],
      description='按页面显示方向裁去指定边距。只改变可见范围，裁去的内容仍保留在 PDF 内。')
def crop_margins(ctx, inputs, params):
    from .pdfedits import crop_page, edit_documents

    margins = tuple(number(params, edge, 0, 1000) for edge in ('top', 'right', 'bottom', 'left'))
    if not any(margins):
        raise ValueError('请至少设置一个大于 0 的裁切边距')

    def edit(page, index):
        crop_page(page, margins)

    return edit_documents(ctx, inputs, params['pages'], 'cropped', edit)
