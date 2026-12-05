"""Turn a batch of scans into searchable PDF copies and a portable index."""

import hashlib
import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from .core import (Cancelled, Context, checked_path, copy_file, digest, display_path, extended_path, param,
                   record_search_origin, report, search_origin, tool, truth)
from .local_index import MAX_TEXT, new_index, pdf_passages, register_index_file, scan_text
from .pdfprocessing import MAX_PDF_SIZE, add_ocr, open_pdf
from .studio_pdf import clean_scans


INDEX = '扫描资料索引.sqlite'
REPORT = '扫描入库记录.omnora-scan.json'
MAX_DOCUMENTS = 12
MAX_REPORT_BYTES = 2 * 1024**2
MAX_INDEX_TEXT_BYTES = 48 * 1024**2
SHA256 = re.compile(r'[0-9a-f]{64}')


def output_name(position, source):
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', Path(source).stem)[:80].strip(' .')
    return f'{position:02d}-{stem or "扫描件"}.pdf'


def retry_plan(path, selection, report_sha256):
    if path.name != REPORT or not path.is_file():
        raise ValueError('请选择万象生成的扫描入库记录')
    with path.open('rb') as stream:
        content = stream.read(MAX_REPORT_BYTES + 1)
    if report_sha256 and (not SHA256.fullmatch(str(report_sha256)) or
                          hashlib.sha256(content).hexdigest() != report_sha256):
        raise ValueError('扫描入库记录已变化，请恢复原记录后重试，或重新提交源 PDF')
    if len(content) > MAX_REPORT_BYTES:
        raise ValueError('扫描入库记录超过大小上限')
    plan = json.loads(content.decode('utf-8'))
    if (not isinstance(plan, dict) or plan.get('format') != 'omnora-scan-library-1' or
            not isinstance(plan.get('documents'), list) or not 1 <= len(plan['documents']) <= MAX_DOCUMENTS or
            not isinstance(plan.get('language'), str) or type(plan.get('shadow')) is not bool or
            plan.get('layout') not in ('3', '6')):
        raise ValueError('扫描入库记录格式无效')
    chosen = json.loads(str(selection))
    if (not isinstance(chosen, list) or not 1 <= len(chosen) <= MAX_DOCUMENTS or
            any(not isinstance(item, str) for item in chosen)):
        raise ValueError('请在任务结果里选择要重试的文件')
    targets = {os.path.normcase(item) for item in chosen}
    remaining = set(targets)
    seen = set()
    for position, entry in enumerate(plan['documents'], 1):
        if not isinstance(entry, dict) or 'output' not in entry:
            raise ValueError('扫描入库记录含无效文档')
        source, filename, checksum, original_hash = (
            entry.get(key) for key in ('source', 'output', 'sha256', 'source_sha256'))
        if not isinstance(source, str) or not Path(source).is_absolute() or Path(source).suffix.lower() != '.pdf':
            raise ValueError('扫描入库记录含无效 PDF 路径')
        key = os.path.normcase(source)
        if key in seen or type(entry.get('error', '')) is not str:
            raise ValueError('扫描入库记录含重复或无效文档')
        seen.add(key)
        if filename is None:
            remaining.discard(key)
        elif (filename != output_name(position, source) or
              not isinstance(checksum, str) or not SHA256.fullmatch(checksum) or
              (original_hash is not None and
               (not isinstance(original_hash, str) or not SHA256.fullmatch(original_hash)))):
            raise ValueError('扫描入库记录含无效副本或摘要')
    if remaining:
        raise ValueError('只可重试本批未完成的 PDF')
    return plan, targets


def fingerprint_pdf(ctx, source):
    if not source.is_file():
        raise ValueError('请选择 PDF 文件')
    before = source.stat()
    if before.st_size > MAX_PDF_SIZE:
        raise ValueError('此操作支持不超过 256 MiB 的 PDF')
    origin = search_origin(source, 'pdf', sha256=digest(source, ctx=ctx))
    after = source.stat()
    stamp = (before.st_size, before.st_mtime_ns, before.st_ino)
    if stamp != (after.st_size, after.st_mtime_ns, after.st_ino):
        raise ValueError('源 PDF 在读取期间发生变化')
    return origin


def carried_origin(ctx, source, expected_hash):
    if not expected_hash:
        return None
    try:
        original = checked_path(source)
        origin = fingerprint_pdf(ctx, original)
    except (OSError, ValueError):
        return None
    if origin['sha256'] == expected_hash:
        return origin
    return None


def prepare_document(ctx, raw_path, target, options, progress):
    source = checked_path(raw_path)
    before = source.stat()
    page_count = len(open_pdf(source).pages)
    _, text = pdf_passages(ctx, source)
    with TemporaryDirectory(prefix='scan-', dir=ctx.root) as folder:
        document = Context(Path(folder), ctx.cancel, progress)
        if not text:
            result, = clean_scans(document, [source], dict(
                ocr=True, language=options['language'], shadow=options['shadow'],
                quality=92, rotations='{}', remove=''), page_limit=300, ocr_layout=options['layout'])
        else:
            result = add_ocr(document, source, options['language'], '有文字的副本.pdf', layout=options['layout'])
        after = source.stat()
        if (after.st_size, after.st_mtime_ns, after.st_ino) != (before.st_size, before.st_mtime_ns, before.st_ino):
            raise ValueError('源 PDF 在识别期间发生变化')
        result.rename(target)
    return page_count


@tool('pdf.scan_library', 'PDF', '扫描 PDF 一键入库', [
    param('language', 'OCR 语言（chi_sim 简体中文，eng 英文）', 'chi_sim'),
    param('layout', '文字版面（6 连续正文，3 自动分区）', '6', 'choice', ['6', '3']),
    param('shadow', '去除纯扫描件的阴影', 'false', 'bool'),
    param('retry_paths', '所选失败文档', '[]', 'internal'),
    param('retry_report_sha256', '历史记录摘要', '', 'internal'),
], maximum=MAX_DOCUMENTS, engines=['pypdfium2', 'tesseract'],
      description='逐份整理扫描 PDF、识别文字并建立同批索引。可从任务结果搜索跳页或单独重试。')
def scan_library(ctx, inputs, params):
    parent = None
    retrying = set()
    report_sha256 = params['retry_report_sha256']
    if len(inputs) == 1 and inputs[0].name == REPORT:
        parent = inputs[0].parent
        plan, retrying = retry_plan(inputs[0], params['retry_paths'], report_sha256)
    else:
        if any(path.suffix.lower() != '.pdf' for path in inputs):
            raise ValueError('请选择 PDF 文件')
        plan = dict(format='omnora-scan-library-1', language=str(params['language']), layout=str(params['layout']),
                    shadow=truth(params['shadow']), documents=[
                        dict(source=str(display_path(path)), output=None) for path in dict.fromkeys(inputs)
                    ])
    if not re.fullmatch(r'[A-Za-z0-9_]+(?:\+[A-Za-z0-9_]+)*', plan['language']):
        raise ValueError('OCR 语言代码无效')
    if plan['layout'] not in ('3', '6'):
        raise ValueError('OCR 版面选项无效')

    index = ctx.path(INDEX)
    copies, failures = [], []
    total_text = 0
    total_bytes = 0
    documents = plan['documents']

    with new_index(index, version=3) as database:
        for position, entry in enumerate(documents, 1):
            source = entry['source']
            filename = output_name(position, source)
            target = ctx.path(filename)
            ctx.tick(position - 1, len(documents), Path(source).name)
            try:
                expected_pages = None
                checksum = None
                origin = None
                source_hash = None
                if entry['output'] is not None:
                    previous = checked_path(str(parent / filename))
                    if not previous.is_file() or previous.stat().st_size > MAX_PDF_SIZE:
                        raise ValueError('历史副本不可读取')
                    copy_file(ctx, previous, target)
                    checksum = digest(target, ctx=ctx)
                    if checksum != entry['sha256']:
                        raise ValueError('历史副本已变化，请在下一次重试中重新处理原件')
                    if report_sha256:
                        source_hash = entry.get('source_sha256')
                        origin = carried_origin(ctx, source, source_hash)
                elif parent is None or os.path.normcase(source) in retrying:
                    original = checked_path(source)
                    origin = fingerprint_pdf(ctx, original)
                    def progress(event, current, total, message):
                        fraction = current / total if total > 0 else 0
                        ctx.tick(position - 1 + fraction, len(documents), f'{Path(source).name} · {message}')

                    expected_pages = prepare_document(ctx, source, target, plan, progress)
                    if fingerprint_pdf(ctx, original) != origin:
                        raise ValueError('源 PDF 在识别期间发生变化')
                    source_hash = origin['sha256']
                else:
                    failures.append(dict(path=source, reason=entry['error']))
                    continue
                info = target.stat()
                if info.st_size > MAX_PDF_SIZE:
                    raise ValueError('识别副本超过 256 MiB')
                count, passages = pdf_passages(ctx, target)
                passages = [(page, scan_text(text.replace('\0', ''))) for page, text in passages]
                passages = [(page, text) for page, text in passages if text.strip()]
                if expected_pages is not None and count != expected_pages:
                    raise ValueError('识别副本页数与原件不同')
                if not passages:
                    raise ValueError('没有识别到可用于搜索的正文')
                rows = [(filename, page, text, text.casefold()) for page, text in passages]
                size = sum(len(text) for _, text in passages)
                used_bytes = sum(len(text.encode('utf-8')) + len(folded.encode('utf-8'))
                                 for _, _, text, folded in rows)
                if total_text + size > MAX_TEXT or total_bytes + used_bytes > MAX_INDEX_TEXT_BYTES:
                    raise ValueError('本批索引达到正文容量上限，请把此文件另行入库')
                if checksum is None:
                    checksum = digest(target, ctx=ctx)
            except (Cancelled, MemoryError):
                raise
            except Exception as error:
                target.unlink(missing_ok=True)
                reason = ' '.join(str(error).split())[:240] or type(error).__name__
                documents[position - 1] = dict(source=source, output=None, error=reason)
                failures.append(dict(path=source, reason=reason))
                continue
            register_index_file(database, filename, target, info)
            database.executemany('INSERT INTO passages VALUES (?, ?, ?, ?)', rows)
            documents[position - 1] = dict(source=source, output=filename, sha256=checksum,
                                           pages=count, searchable_pages=len(passages))
            if source_hash is not None:
                documents[position - 1]['source_sha256'] = source_hash
            ctx.result_details[target] = dict(pages=count, searchable_pages=len(passages))
            if origin is not None:
                record_search_origin(ctx, target, extended_path(Path(origin['path'])), origin)
            total_text += size
            total_bytes += used_bytes
            copies.append(target)

    record, = report(ctx, REPORT, plan)
    ctx.result_details[record] = dict(scan_succeeded=len(copies), scan_failures=failures,
                                      scan_report_sha256=digest(record, ctx=ctx),
                                      scan_sources=[entry['source'] for entry in documents if 'source_sha256' in entry])
    if not copies:
        index.unlink()
        return [record]
    ctx.result_details[index] = dict(scan_index=True)
    return [index, record, *copies]
