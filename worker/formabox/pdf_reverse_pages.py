"""Reverse the physical pages of each PDF without combining the inputs."""

from pypdf import PdfReader, PdfWriter

from .core import choice, extended_path, param, tool
from .pdf_duplex_interleave import MAX_BYTES, MAX_PAGES, PDF_VERSIONS, add_scan_page, file_token


@tool('pdf.reverse_pages', 'PDF', 'PDF 页序倒转', [
    param('rotate', '额外顺时针旋转', '0', 'choice', ['0', '90', '180', '270']),
], maximum=16, engines=['pypdf'],
      description='将每份 PDF 的实际页序首尾反转，分别生成副本而不合并。默认保留原页方向，可额外旋转。'
                  '保留页面内容和纸型，不带原目录、附件、批注或交互表单。')
def reverse_pdf_pages(ctx, inputs, params):
    rotation = int(choice(params, 'rotate', ('0', '90', '180', '270')))
    sources = [extended_path(path) for path in inputs]
    if any(path.suffix.lower() != '.pdf' or not path.is_file() for path in sources):
        raise ValueError('请选择普通 PDF 文件')
    opened = [file_token(path) for path in sources]
    if any(token[2] <= 0 for token in opened) or sum(token[2] for token in opened) > MAX_BYTES:
        raise ValueError('PDF 不能为空，输入合计不得超过 256 MiB')

    outputs = []
    total_pages = total_bytes = 0
    for index, source in enumerate(sources):
        ctx.tick(index, len(sources), f'处理第 {index + 1} 份 PDF')
        with source.open('rb') as stream:
            document = PdfReader(stream)
            if document.is_encrypted:
                raise ValueError(f'第 {index + 1} 份 PDF 已加密，请先解密')
            declared = document.trailer['/Root']['/Pages'].get('/Count')
            if isinstance(declared, int) and declared + total_pages > MAX_PAGES:
                raise ValueError('PDF 合计最多支持 1500 页')
            count = len(document.pages)
            if not count or count + total_pages > MAX_PAGES:
                raise ValueError('每份 PDF 至少需要一页，合计最多 1500 页')
            total_pages += count
            writer = PdfWriter()
            if document.pdf_header in PDF_VERSIONS:
                writer.pdf_header = document.pdf_header
            for page_index in range(count - 1, -1, -1):
                ctx.check()
                add_scan_page(writer, document.pages[page_index], False)
                if rotation:
                    page = writer.pages[-1]
                    page.rotation = (page.rotation + rotation) % 360
            ctx.check()
            target = ctx.path(f'{index + 1:04d}-reversed.pdf')
            destination = extended_path(target)
            with destination.open('xb') as dest:
                writer.write(dest)
            size = destination.stat().st_size
            total_bytes += size
            if size <= 0 or total_bytes > MAX_BYTES:
                raise ValueError('倒转输出为空或合计超过 256 MiB')
            ctx.result_details[target] = {'pdf_reverse': {
                'input_ordinal': index + 1, 'page_count': count, 'rotation_added': rotation,
            }}
            outputs.append(target)
    if opened != [file_token(path) for path in sources]:
        raise ValueError('源 PDF 在处理期间发生变化，请重试')
    return outputs
