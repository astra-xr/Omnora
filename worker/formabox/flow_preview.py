"""Read-only workflow routing and format checks."""
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path

from .core import TOOLS, checked_path, output_path, regular_files
from .protocol import InvalidRequest


IMAGE = frozenset('bmp gif ico jpeg jpg png tif tiff webp avif heic heif'.split())
VIDEO = frozenset('avi m4v mkv mov mp4 mpeg mpg webm wmv'.split())
AUDIO = frozenset('aac flac m4a mp3 ogg opus wav wma'.split())
PDF = frozenset({'pdf'})
SUBTITLE = frozenset({'srt', 'vtt'})


def accepted_formats(tool):
    if tool == 'pdf.from_images':
        return IMAGE
    if tool in {'pdf.compose', 'pdf.clean_scan'}:
        return IMAGE | PDF
    if tool == 'subtitle.extract':
        return VIDEO
    if tool == 'subtitle.image_ocr':
        return IMAGE
    if tool == 'subtitle.embed':
        return SUBTITLE | VIDEO
    if tool == 'image.tile_join':
        return frozenset({'png'})
    if tool == 'subtitle.join_segments':
        return frozenset({'srt'})
    if tool == 'image.animation':
        return frozenset({'gif', 'webp', 'png'})
    if tool == 'audio.tags':
        return IMAGE | frozenset({'mp3', 'flac', 'm4a'})
    if tool in {'doc.epub', 'doc.epub_pdf'}:
        return frozenset({'epub'})
    if tool == 'doc.sheet_to_word':
        return frozenset({'xlsx'})
    if tool == 'privacy.docx_text':
        return frozenset({'docx'})
    if tool == 'file.index_search':
        return frozenset({'sqlite'})
    if tool in {'data.csv_compare', 'data.csv_split_rows', 'data.csv_duplicate_keys', 'data.csv_column_profile'}:
        return frozenset({'csv', 'tsv'})
    if tool in {'text.extract_lines', 'text.number_lines', 'text.find_context'}:
        return frozenset({'txt'})
    if tool in {'data.json_extract_pointer', 'data.json_compare'}:
        return frozenset({'json'})
    if tool == 'doc.pdf':
        return frozenset('docx doc xlsx xls pptx ppt odt ods odp rtf'.split())
    prefix = tool.split('.', 1)[0]
    return {'pdf': PDF, 'image': IMAGE, 'video': VIDEO, 'audio': AUDIO | VIDEO,
            'subtitle': SUBTITLE}.get(prefix)


def output_format(tool, params):
    if tool == 'pdf.from_images' and str(params.get('page_map', 'false')).lower() in ('true', '1', 'yes', 'on'):
        return None  # A PDF plus a JSON sidecar is not a single known downstream format.
    if tool in {'pdf.merge', 'pdf.split', 'pdf.ocr', 'pdf.compress', 'pdf.compress_target',
                'pdf.from_images', 'pdf.compose', 'pdf.select', 'pdf.clean_scan', 'pdf.split_groups',
                'pdf.number', 'pdf.watermark', 'pdf.crop', 'doc.pdf', 'doc.epub_pdf', 'pdf.split_parity', 'pdf.reverse_pages', 'pdf.insert_separators'}:
        return 'pdf'
    if tool in {'doc.sheet_to_word', 'privacy.docx_text', 'pdf.visual_docx'}:
        return 'docx'
    if tool in {'pdf.render', 'video.frames', 'video.snapshot', 'image.chroma_key', 'image.denoise',
                'image.subject_cutout', 'image.super_resolution', 'image.pad_canvas', 'image.tile_join'}:
        return 'png'
    if tool in {'image.ocr', 'pdf.text', 'subtitle.transcript', 'text.extract_lines', 'text.number_lines'}:
        return 'txt'
    if tool == 'data.csv_split_rows':
        return 'csv'
    if tool == 'image.tile_split':
        return 'png' if str(params.get('include_index', 'true')).lower() in ('false', '0', 'no', 'off') else None
    if tool == 'image.palette':
        return 'json' if str(params.get('swatch', 'true')).lower() in ('false', '0', 'no', 'off') else None
    if tool in {'subtitle.merge_duplicates', 'subtitle.clip_range'}:
        return None  # Emits its input format, which can be SRT or WebVTT.
    if tool == 'video.gif':
        return 'gif'
    if tool in {'file.hash', 'image.qr_scan', 'file.index_search', 'file.compare_versions',
                'pdf.binding_check', 'pdf.scan_quality', 'subtitle.audit_health', 'data.csv_compare', 'image.resolution_audit',
                'pdf.page_labels_index', 'data.csv_duplicate_keys', 'data.csv_column_profile',
                'data.json_extract_pointer', 'data.json_compare', 'folder.extension_summary', 'folder.file_hash_manifest',
                'pdf.duplicate_page_report', 'text.find_context'}:
        return 'json'
    if tool in {'subtitle.image_ocr', 'subtitle.join_segments'}:
        return 'srt'
    if tool == 'file.index':
        return 'sqlite'
    if tool in {'audio.mix', 'audio.center_cut'}:
        return 'wav'
    if tool == 'video.remux':
        return 'mkv'
    if tool == 'image.tiff_pages':
        return 'tiff'
    if tool == 'image.heic':
        return 'heic'
    if tool in {'image.compress', 'image.convert', 'video.convert', 'audio.convert',
                'image.animation', 'subtitle.extract', 'subtitle.embed', 'subtitle.convert'}:
        format_param = next(item for item in TOOLS[tool][0]['params'] if item['key'] == 'format')
        value = str(params.get('format', format_param['default'])).lower()
        return value if value in format_param['choices'] else None
    return None


def normalize_conditions(raw):
    if not isinstance(raw, list) or len(raw) > 8:
        raise InvalidRequest('条件节点最多包含 8 项条件')
    conditions = []
    for item in raw:
        if not isinstance(item, dict) or set(item) != {'field', 'op', 'value'}:
            raise InvalidRequest('条件需要 field、op 和 value')
        field, op, value = item['field'], item['op'], item['value']
        if field in ('bytes', 'pages'):
            if op not in ('gte', 'lte') or type(value) is not int or not 0 <= value <= 10**15:
                raise InvalidRequest('大小或页数需要大于等于或小于等于的整数')
        elif field == 'name':
            if op != 'glob' or not isinstance(value, str) or not 1 <= len(value) <= 128:
                raise InvalidRequest('文件名需要最长 128 字符的通配符')
        elif field == 'pdf_text':
            if op != 'eq' or type(value) is not bool:
                raise InvalidRequest('PDF 文字层需要布尔值')
        else:
            raise InvalidRequest('未知的文件条件')
        conditions.append(item)
    return conditions


def pdf_properties(path, need_text, cache):
    from pypdf import PdfReader
    key = (path, need_text)
    if key in cache:
        return cache[key]
    if not need_text and (path, True) in cache:
        return cache[path, True]
    if path.stat().st_size > 256 * 1024**2:
        raise InvalidRequest(f'用于条件检查的 PDF 超过 256 MiB：{path.name}')
    with path.open('rb') as file:
        document = PdfReader(file)
        if document.is_encrypted:
            raise InvalidRequest(f'无法检查加密 PDF：{path.name}')
        pages = len(document.pages)
        if need_text and pages > 300:
            raise InvalidRequest(f'PDF 文字层检查支持最多 300 页：{path.name}')
        cache[key] = (pages, any(page.extract_text().strip() for page in document.pages) if need_text else None)
    return cache[key]


def matches(node, suffix, path, pdf_cache):
    negate = node.get('match') == 'exclude'
    conditions = node.get('conditions', [])
    needs_text = any(item['field'] == 'pdf_text' for item in conditions)
    if suffix not in ('pdf', None) and any(item['field'] in ('pages', 'pdf_text') for item in conditions):
        return False
    uncertain = False
    if node.get('extensions'):
        if suffix is not None and suffix not in node['extensions']:
            return negate
        uncertain = suffix is None
    for item in sorted(conditions, key=lambda entry: entry['field'] in ('pages', 'pdf_text')):
        field, op, value = item['field'], item['op'], item['value']
        if path is None:
            uncertain = True
            continue
        if field == 'name':
            result = fnmatchcase(path.name.casefold(), value.casefold())
        else:
            if field == 'bytes':
                actual = path.stat().st_size
            else:
                pages, text = pdf_properties(path, needs_text, pdf_cache)
                actual = pages if field == 'pages' else text
            result = actual >= value if op == 'gte' else actual <= value if op == 'lte' else actual == value
        if not result:
            return negate
    return None if uncertain else not negate


@dataclass(frozen=True)
class PreviewItem:
    source: Path
    suffix: str | None
    stage: str = 'input'
    uncertain: bool = False


def preview_workflow(request, available):
    from .workflow import MAX_INPUTS, normalize_workflow
    nodes, _ = normalize_workflow(request.get('workflow'))
    values = request.get('inputs', [])
    if not isinstance(values, list) or len(values) > MAX_INPUTS:
        raise InvalidRequest('预演最多接收 1000 个输入')
    files = []
    for path in regular_files([checked_path(value) for value in values]):
        files.append(PreviewItem(path, path.suffix[1:].lower()))
        if len(files) > MAX_INPUTS:
            raise InvalidRequest('预演目录中有超过 1000 个文件')
    cache, produced, results, predicted_outputs = {}, {'input': files}, [], {}
    all_sources = {item.source for item in files}
    routed, unresolved = set(), set()
    for node in nodes:
        incoming = list(dict.fromkeys(item for parent in node['from'] for item in produced[parent]))
        if len(incoming) > 4096:
            raise InvalidRequest('预演节点的输入组合超过 4096 项')
        messages, next_items, predicted = [], [], []
        if node['kind'] == 'approval':
            unresolved.update(item.source for item in incoming)
            next_items = [PreviewItem(item.source, item.suffix, item.stage, True) for item in incoming]
            messages.append('实际产物需要批准后才能继续')
        elif node['kind'] == 'filter':
            for item in incoming:
                keep = matches(node, item.suffix, item.source if item.stage == 'input' else None, cache)
                if keep is not False:
                    next_items.append(PreviewItem(item.source, item.suffix, item.stage, item.uncertain or keep is None))
        else:
            # Only report whether a route reaches a tool. Suffix hints,
            # engine availability and predicted outputs are not proof of
            # successful processing or a reason to mark a source skipped.
            for item in incoming:
                if item.stage == 'input' and not item.uncertain:
                    routed.add(item.source)
                else:
                    unresolved.add(item.source)
            spec = TOOLS[node['tool']][0]
            missing = [engine for engine in spec['engines'] if not available.get(engine, False)]
            if missing:
                messages.append('缺少引擎：' + '、'.join(missing))
            allowed = accepted_formats(node['tool'])
            incompatible = [item for item in incoming if allowed and item.suffix is not None and item.suffix not in allowed]
            if incompatible:
                messages.append('输入格式不匹配：' + '、'.join(sorted({item.suffix or '无后缀' for item in incompatible})))
            if allowed:
                for parent in node['from']:
                    hints = predicted_outputs.get(parent)
                    if hints and not hints & allowed:
                        messages.append(f'{parent} → {node["id"]}：输出格式与工具不匹配')
            if node['mode'] == 'batch' and incoming and not any(item.uncertain for item in incoming):
                count = len(incoming)
                if count < spec['minimum'] or (spec['maximum'] and count > spec['maximum']):
                    messages.append('预计输入数量不符合整批工具要求')
            suffix = output_format(node['tool'], node['params'])
            predicted = [suffix] if suffix else []
            next_items = [PreviewItem(item.source, suffix, node['id'], True)
                          for item in incoming if item not in incompatible]
        produced[node['id']] = list(dict.fromkeys(next_items))
        predicted_outputs[node['id']] = set(predicted) if node['kind'] == 'tool' else (
            set(node['extensions']) if node.get('extensions') and node.get('match') == 'include' else set())
        results.append(dict(id=node['id'], kind=node['kind'], incoming=len(incoming),
                            matched=len(next_items), pending=sum(item.uncertain for item in next_items),
                            input_files=[output_path(item.source) for item in incoming[:12]],
                            incoming_estimates=sum(item.uncertain for item in incoming),
                            files=[output_path(item.source) for item in next_items[:12]], messages=messages,
                            formats=predicted))
    # Count unique original sources across all branches, independent of the
    # truncated display samples. An unresolved branch is never 'no route'.
    no_tool_route = all_sources - routed - unresolved
    return dict(inputs=len(files), nodes=results,
                summary=dict(routed=len(routed - unresolved), uncertain=len(unresolved),
                             no_tool_route=len(no_tool_route)))
