"""Read-only workflow routing and format checks."""
from dataclasses import dataclass
from fnmatch import fnmatchcase
from hashlib import sha256
from pathlib import Path

from .core import TOOLS, Context, checked_path, output_path, regular_files
from .file_snapshot import file_stamp, transfer_stable_file
from .input_contract import contracts
from .protocol import InvalidRequest


IMAGE = frozenset('bmp gif ico jpeg jpg png tif tiff webp avif heic heif'.split())
VIDEO = frozenset('avi m4v mkv mov mp4 mpeg mpg webm wmv'.split())
AUDIO = frozenset('aac flac m4a mp3 ogg opus wav wma'.split())
PDF = frozenset({'pdf'})
SUBTITLE = frozenset({'srt', 'vtt'})


def accepted_formats(tool):
    contract = contracts().get(tool)
    if contract:
        return frozenset(contract['suffixes']) or None
    if tool == 'pdf.clean_scan':
        return IMAGE | PDF
    if tool in {'subtitle.extract', 'subtitle.pgs_ocr'}:
        return VIDEO
    if tool == 'subtitle.image_ocr':
        return IMAGE
    if tool == 'subtitle.embed':
        return SUBTITLE | VIDEO
    if tool == 'image.animation':
        return frozenset({'gif', 'webp', 'png'})
    if tool == 'audio.tags':
        return IMAGE | frozenset({'mp3', 'flac', 'm4a'})
    if tool == 'audio.vocal_onnx':
        return AUDIO | VIDEO | {'onnx'}
    prefix = tool.split('.', 1)[0]
    return {'pdf': PDF, 'image': IMAGE, 'video': VIDEO, 'audio': AUDIO | VIDEO,
            'subtitle': SUBTITLE}.get(prefix)


def output_format(tool, params):
    if tool == 'doc.join_markdown':
        return 'md'
    if tool == 'doc.split_markdown':
        return 'md' if str(params.get('include_index', 'false')).lower() == 'false' else None
    if tool == 'folder.verify_hash_manifest':
        from .delivery_supplement import ASSEMBLE
        return None if params.get('mode') == ASSEMBLE else 'json'
    if tool in ('pdf.from_images', 'pdf.booklet', 'pdf.split_spread') and str(params.get('page_map', 'false')).lower() in ('true', '1', 'yes', 'on'):
        return None  # A PDF plus a JSON sidecar is not a single known downstream format.
    if tool in ('pdf.booklet', 'pdf.split_spread'):
        return 'pdf'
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
    if tool in ('data.csv_split_rows', 'data.csv_unpivot', 'data.csv_group'):
        return 'csv'
    if tool == 'data.csv_join':
        # The default includes a JSON counts sidecar, not a single CSV output.
        return 'csv' if str(params.get('include_report', 'true')).lower() == 'false' else None
    if tool == 'image.tile_split':
        return 'png' if str(params.get('include_index', 'true')).lower() in ('false', '0', 'no', 'off') else None
    if tool == 'image.palette':
        return 'json' if str(params.get('swatch', 'true')).lower() in ('false', '0', 'no', 'off') else None
    if tool in {'subtitle.merge_duplicates', 'subtitle.clip_range'}:
        return None  # Emits its input format, which can be SRT or WebVTT.
    if tool == 'video.gif':
        return 'gif'
    if tool == 'file.collect_delivery_reports':
        return str(params.get('format', 'txt')).lower() if str(params.get('format', 'txt')).lower() in ('txt', 'json') else None
    if tool == 'file.zip_handoff':
        return 'zip'
    if tool in {'file.hash', 'image.qr_scan', 'file.index_search', 'file.compare_versions',
                'pdf.binding_check', 'pdf.scan_quality', 'subtitle.audit_health', 'data.csv_compare', 'image.resolution_audit',
                'pdf.page_labels_index', 'data.csv_duplicate_keys', 'data.csv_column_profile',
                'data.json_extract_pointer', 'data.json_compare', 'folder.extension_summary', 'folder.file_hash_manifest',
                'pdf.duplicate_page_report', 'text.find_context', 'file.verify_zip_handoff', 'folder.compare_hash_manifests'}:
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


def _input_state(values, path_validator=checked_path):
    """Same ordered, deduplicated directory expansion as the executor."""
    from .workflow import MAX_INPUTS
    if not isinstance(values, list) or len(values) > MAX_INPUTS:
        raise InvalidRequest('预演最多接收 1000 个输入')
    state = {}
    for path in regular_files([path_validator(value) for value in values]):
        state[path] = path.stat()
        if len(state) > MAX_INPUTS:
            raise InvalidRequest('预演目录中有超过 1000 个文件')
    return state


def _preview_token(nodes, state, results):
    # Keep previews cheap for large media. This is a change detector, not a
    # content guarantee: order and identity for all paths, bounded extra hashing.
    from .workflow import encode
    budget = 16 * 1024**2
    files, hashed = [], 0
    for path, stat in state.items():
        stamp = file_stamp(stat)
        checksum = None
        if stamp[2] <= budget:
            _, checksum = transfer_stable_file(Context(path.parent), path, '预演过程中输入已变化，请重新预演。',
                                               expected=stat, hash_bytes=True)
            hashed += 1
            budget -= stamp[2]
        files.append((output_path(path), stamp, checksum))
    return sha256(encode([nodes, files, results])).hexdigest(), hashed


def preview_workflow(request, available):
    from .workflow import normalize_workflow
    nodes, _ = normalize_workflow(request.get('workflow'))
    values = request.get('inputs', [])
    path_validator = checked_path
    if any(node.get('tool') == 'doc.join_markdown' for node in nodes):
        from .join_markdown import local_path
        path_validator = local_path
    elif any(node.get('tool') == 'doc.split_markdown' for node in nodes):
        from .split_markdown import local_path
        path_validator = local_path
    elif any(node.get('tool') == 'text.normalize_newlines' for node in nodes):
        from .text_normalize_newlines import local_path
        path_validator = local_path
    state = _input_state(values, path_validator)
    files = [PreviewItem(path, path.suffix[1:].lower()) for path in state]
    cache, produced, results, predicted_outputs = {}, {'input': files}, [], {}
    # A zero-sized *estimate* is not proof. Only original files passing exact
    # filters, or branches already proven empty, have a fully known output set.
    exact_routes = {'input': True}
    all_sources = {item.source for item in files}
    routed, unresolved = set(), set()
    for node in nodes:
        incoming = list(dict.fromkeys(item for parent in node['from'] for item in produced[parent]))
        if len(incoming) > 4096:
            raise InvalidRequest('预演节点的输入组合超过 4096 项')
        exact_input = all(exact_routes[parent] for parent in node['from'])
        unused = exact_input and not incoming
        issues, next_items, predicted = [], [], []

        def report(code, message, action, blocking=False):
            issues.append(dict(code=code, message=message, action=action, blocking=blocking))

        if node['kind'] == 'approval':
            unresolved.update(item.source for item in incoming)
            next_items = [PreviewItem(item.source, item.suffix, item.stage, True) for item in incoming]
            report('approval', '实际产物需要批准后才能继续', '运行后到任务中心核对产物，再决定是否批准。')
        elif node['kind'] == 'filter':
            for item in incoming:
                try:
                    keep = matches(node, item.suffix, item.source if item.stage == 'input' else None, cache)
                except InvalidRequest as error:
                    raise InvalidRequest(f'{node["id"]}：{error}') from error
                if keep is not False:
                    next_items.append(PreviewItem(item.source, item.suffix, item.stage, item.uncertain or keep is None))
            if incoming and not next_items:
                report('empty_filter', '没有文件进入该分支', '核对上游连线、包含或排除方式、后缀及其它筛选条件。')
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
            if missing and unused:
                report('engine_idle', '本批次不会使用缺少的引擎：' + '、'.join(missing),
                       '当前筛选没有文件进入此节点，其他分支仍可运行；输入变化时需重新预演。')
            elif missing:
                report('engine', '缺少引擎：' + '、'.join(missing), '先在引擎设置中检查依赖，或更换处理工具。', True)
            contract = contracts().get(node['tool'], {})
            allowed = accepted_formats(node['tool'])
            incompatible = {item for item in incoming if allowed and item.suffix is not None and item.suffix not in allowed}
            if incompatible:
                kinds = '、'.join(sorted({item.suffix or '无后缀' for item in incompatible}))[:120]
                expected = '、'.join(sorted(allowed))
                if contract.get('strict') is False:
                    # A real decoder may still open a renamed source.
                    report('decoder', '输入扩展名与常见格式不匹配，需由处理引擎确认：' + kinds,
                           '常见格式：' + expected + '。确认实际内容后仍可运行。')
                    incompatible.clear()
                else:
                    # Only reviewed contracts and definite original inputs can
                    # block submission. Guesses about later outputs cannot.
                    definite = bool(contract.get('strict') and any(not item.uncertain for item in incompatible))
                    report('suffix', '输入格式不匹配：' + kinds,
                           '在上游添加后缀筛选或更换工具。可接受：' + expected + '。', definite)
            if contract.get('kind') == 'folder' or contract.get('one_file_one_folder'):
                # The graph expands input directories; unlike a linear preset
                # it passes their regular files, not the source folders.
                originals = [item for item in incoming if item.stage == 'input']
                if contract.get('one_file_one_folder') and len(originals) == 1 and len(incoming) > 1:
                    # A file (e.g. a manifest) can join an unexpanded folder
                    # produced by another node, such as file.copy_tree.
                    report('folder_pending', '需核对上游是否输出目录', '实际运行时需要一份清单和一个目录。')
                elif originals:
                    incompatible.update(originals)
                    report('folder', '此工具需要保留目录输入；图工作流已将输入目录展开为文件',
                           '请从全部工具直接选择该工具，并传入原目录。', True)
            if allowed and contract.get('strict') is not False:
                for parent in node['from']:
                    hints = predicted_outputs.get(parent)
                    if hints and not hints & allowed:
                        report('edge', f'{parent} → {node["id"]}：输出格式与工具不匹配',
                               '检查上游输出格式或改接其它节点；预估产物以实际结果为准。')
            if node['mode'] == 'batch' and incoming and not any(item.uncertain for item in incoming):
                count = len(incoming)
                if count < spec['minimum'] or (spec['maximum'] and count > spec['maximum']):
                    limit = str(spec['maximum']) if spec['maximum'] else '不限'
                    report('count', '预计输入数量不符合整批工具要求',
                           f'整批至少 {spec["minimum"]} 份，上限 {limit}。请调整输入数量或上游筛选。', True)
            if node['tool'] == 'text.normalize_newlines':
                next_items = [PreviewItem(item.source, item.suffix, node['id'], True)
                              for item in incoming if item not in incompatible]
                # This tool preserves each input suffix, rather than promising
                # one fixed format for the whole tool or for unknown upstreams.
                if next_items and all(item.suffix is not None for item in next_items):
                    predicted = sorted({item.suffix for item in next_items})
            else:
                suffix = output_format(node['tool'], node['params'])
                predicted = [suffix] if suffix else []
                next_items = [PreviewItem(item.source, suffix, node['id'], True)
                              for item in incoming if item not in incompatible]
        exact_routes[node['id']] = unused or (exact_input and node['kind'] == 'filter')
        produced[node['id']] = list(dict.fromkeys(next_items))
        predicted_outputs[node['id']] = set(predicted) if node['kind'] == 'tool' else (
            set(node['extensions']) if node.get('extensions') and node.get('match') == 'include' else set())
        results.append(dict(id=node['id'], kind=node['kind'], incoming=len(incoming),
                            matched=len(next_items), pending=sum(item.uncertain for item in next_items),
                            input_files=[output_path(item.source) for item in incoming[:12]],
                            incoming_estimates=sum(item.uncertain for item in incoming),
                            files=[output_path(item.source) for item in next_items[:12]],
                            issues=issues, messages=[issue['message'] for issue in issues],
                            formats=predicted))
    # Count unique original sources across all branches, independent of the
    # truncated display samples. An unresolved branch is never 'no route'.
    no_tool_route = all_sources - routed - unresolved
    snapshot, hashed = _preview_token(nodes, state, results)
    before = [(path, file_stamp(stat)) for path, stat in state.items()]
    if before != [(path, file_stamp(stat)) for path, stat in _input_state(values, path_validator).items()]:
        raise InvalidRequest('预演过程中输入已变化，请重新预演。')
    return dict(inputs=len(files), nodes=results, snapshot=snapshot, hashed=hashed,
                summary=dict(routed=len(routed - unresolved), uncertain=len(unresolved),
                             no_tool_route=len(no_tool_route)))
