"""Create standalone PDFs by physical one-based page parity."""

from pypdf import PdfReader, PdfWriter

from .core import extended_path, tool
from .pdf_duplex_interleave import MAX_BYTES, MAX_PAGES, PDF_VERSIONS, add_scan_page, file_token


def make_parity_writer(ctx, pages, indexes, header, offset):
    writer = PdfWriter()
    if header in PDF_VERSIONS:
        writer.pdf_header = header
    for sequence, index in enumerate(indexes, offset):
        ctx.tick(sequence, len(pages), f'复制原第 {index + 1} 页')
        add_scan_page(writer, pages[index], False)
    return writer


@tool('pdf.split_parity', 'PDF', 'PDF 奇偶页分离', maximum=1, engines=['pypdf'],
      description='按原 PDF 的实际页序生成奇数页和偶数页两份 PDF，维持各自顺序。单页仅输出奇数页。不带原目录、附件、批注或交互表单。')
def split_pdf_parity(ctx, inputs, _params):
    source = extended_path(inputs[0])
    if source.suffix.lower() != '.pdf' or not source.is_file():
        raise ValueError('请选择一份普通 PDF 文件')
    token = file_token(source)
    if not 0 < token[2] <= MAX_BYTES:
        raise ValueError('请选择不超过 256 MiB 的非空 PDF')
    outputs = []
    offset = size = 0
    with source.open('rb') as stream:
        document = PdfReader(stream)
        if document.is_encrypted:
            raise ValueError('请先解密 PDF 再拆分奇偶页')
        declared = document.trailer['/Root']['/Pages'].get('/Count')
        if isinstance(declared, int) and declared > MAX_PAGES:
            raise ValueError('奇偶页分离最多支持 1500 页 PDF')
        count = len(document.pages)
        if not 1 <= count <= MAX_PAGES:
            raise ValueError('奇偶页分离支持 1–1500 页 PDF')
        for parity, name in enumerate(('odd', 'even')):
            indexes = range(parity, count, 2)
            if not indexes:
                continue
            writer = make_parity_writer(ctx, document.pages, indexes, document.pdf_header, offset)
            ctx.check()
            target = ctx.path(f'{name}-pages.pdf')
            with extended_path(target).open('xb') as dest:
                writer.write(dest)
            written = extended_path(target).stat().st_size
            size += written
            if written <= 0 or size > MAX_BYTES:
                raise ValueError('拆分输出为空或合计超过 256 MiB')
            ctx.result_details[target] = {'pdf_parity': {'parity': name, 'page_count': len(indexes)}}
            outputs.append(target)
            offset += len(indexes)
    if file_token(source) != token:
        raise ValueError('源 PDF 在处理期间发生变化，请重试')
    return outputs
