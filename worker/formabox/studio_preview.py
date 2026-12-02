"""Read-only previews prepared in the desktop's temporary directory."""
from contextlib import closing
from hashlib import sha256
import json

from .core import Context, TOOLS, checked_path, extended_path, integer, invoke, number, register_tools
from .imageops import load, save_png
from .studio_files import archive_revision, archive_rows, batch_plan
from .studio_media import detect_silence, probe, supported_encoders, video_still
from .studio_pdf import open_pdf, prepare_scan, scan_pages, scan_rotations, snapshot, table_rows
from .mediaworkbench import audio_range, caption_rows, media_info, waveform
from .docworkbench import epub_read, markdown_html, markdown_source
from .fileworkbench import duplicate_plan, preview_asset
from .privacystudio import preview_privacy


def batch_fingerprint(records):
    return sha256(json.dumps(records, ensure_ascii=False).encode('utf-8')).hexdigest()


def preview_tool(request):
    import pypdfium2 as pdfium
    from .mediaops import ff

    tool = request.get('tool')
    allowed = {'image.id_photo', 'image.region_ocr', 'pdf.redact', 'pdf.clean_scan', 'pdf.table_xlsx',
               'video.timeline', 'audio.silence', 'file.archive', 'folder.batch',
               'audio.timeline', 'subtitle.edit', 'doc.markdown', 'doc.epub',
               'file.dedupe_collection', 'file.inspect_asset', 'privacy.assist',
               'file.index_search', 'file.organize', 'file.compare_versions'}
    if not isinstance(tool, str) or tool not in allowed:
        raise ValueError('此工具没有交互预览')
    register_tools()
    values = request.get('inputs')
    spec = TOOLS[tool][0]
    if (not isinstance(values, list) or len(values) < spec['minimum'] or
            (spec['maximum'] and len(values) > spec['maximum'])):
        raise ValueError('预览输入数量不符合要求')
    paths = [checked_path(value) for value in values]
    params = {p['key']: p['default'] for p in spec['params']}
    configured = request.get('params', {})
    if not isinstance(configured, dict) or set(configured) - params.keys():
        raise ValueError('预览参数有误')
    params.update(configured)
    ctx = Context(extended_path(checked_path(request.get('output'))), progress=lambda *a, **fields: None)
    purpose = request.get('purpose', 'initial')
    if tool == 'file.index_search':
        from .local_index import find_matches

        matches = find_matches(ctx, paths[0], params)
        return dict(rows=matches['matches'], limited=matches['limited'])
    if tool == 'file.organize':
        from .organize import organize_plan

        rows, _, fingerprint = organize_plan(ctx, paths, params)
        return dict(rows=rows, fingerprint=fingerprint)
    if tool == 'file.compare_versions':
        from .file_compare import compare_versions

        return compare_versions(ctx, paths, params, 250)
    if tool == 'file.inspect_asset':
        return preview_asset(ctx, paths[0])
    if tool == 'file.dedupe_collection':
        files, groups, fingerprint = duplicate_plan(ctx, paths)
        return dict(groups=groups, fileCount=len(files), fingerprint=fingerprint)
    if tool == 'privacy.assist':
        return preview_privacy(ctx, paths[0], request, params)
    if tool == 'doc.markdown':
        draft = markdown_source(paths, params['draft'])
        return dict(markdown=draft, html=markdown_html(draft))
    if tool == 'doc.epub':
        return dict(chapters=epub_read(ctx, paths[0]))
    if tool == 'subtitle.edit':
        return dict(cues=caption_rows(ctx, paths[0]))
    if tool == 'audio.timeline':
        duration, tracks = media_info(ctx, paths[0])
        track = integer(params, 'track', 0, len(tracks['Audio']) - 1)
        if purpose == 'listen':
            start, length = audio_range(params, duration)
            gain = number(params, 'gain', -36, 18)
            ff(ctx, paths[0], ctx.path('sample.wav'), ['-ss', str(start), '-t', str(min(length, 8)),
               '-map', f'0:a:{track}', '-vn', '-af', f'volume={gain}dB', '-c:a', 'pcm_s16le'])
            return dict(sample='sample.wav')
        return dict(audioTracks=tracks['Audio'], duration=duration, peaks=waveform(ctx, paths[0], track, duration))
    if tool == 'folder.batch':
        _, records = batch_plan(ctx, paths, params)
        return dict(rows=[dict(name=name, bytes=size) for name, size, _ in records],
                    fingerprint=batch_fingerprint(records))
    if tool == 'file.archive':
        before = archive_revision(paths[0])
        rows = archive_rows(paths[0], integer(params, 'max_mib', 1, 8192)*1024**2)
        if before != archive_revision(paths[0]):
            raise ValueError('归档在预览期间发生变化')
        return dict(rows=rows, fingerprint=before)
    if tool == 'pdf.clean_scan':
        rows = []
        rotations = scan_rotations(params)
        selected = integer(request, 'page', 1, 100) if purpose == 'scan_page' else None
        for index, (image, label) in enumerate(scan_pages(paths, selected), selected or 1):
            with image:
                originals = f'original-{index}.jpg'
                before = image.copy()
                with before:
                    before.thumbnail((420, 460))
                    before.save(ctx.path(originals), quality=86)
                clean, blank, angle = prepare_scan(image, params, index, rotations)
                with clean:
                    filename = f'page-{index}.jpg'
                    clean.thumbnail((420, 460))
                    clean.save(ctx.path(filename), quality=85)
            rows.append(dict(name=label, page=index, blank=blank, angle=angle, thumbnail=filename, original=originals))
            if selected:
                return dict(rows=rows, replacePage=selected)
        if selected:
            raise ValueError('扫描页超出范围')
        return dict(rows=rows)
    if tool == 'video.timeline':
        if purpose == 'hardware':
            return dict(encoders=supported_encoders(ctx))
        if purpose == 'seek':
            index = integer(request, 'index', 0, len(paths)-1)
            duration, _ = probe(ctx, paths[index], 'v')
            seconds = number(request, 'position', 0, duration)
            video_still(ctx, paths[index], min(seconds, max(0, duration-.08)), ctx.path('frame.png'), width=600)
            return dict(frame='frame.png', position=seconds)
        if purpose == 'shot':
            index = integer(request, 'index', 0, len(paths)-1)
            duration, _ = probe(ctx, paths[index], 'v')
            start = number(request, 'start', 0, duration)
            end = number(request, 'end', 0, duration)
            if end-start < .04:
                raise ValueError('结束点应晚于开始点至少 0.04 秒')
            for name, position in (('start.png', start), ('end.png', max(start, end-.10))):
                video_still(ctx, paths[index], position, ctx.path(name))
            return dict(pictures=['start.png', 'end.png'])
        rows = []
        for index, path in enumerate(paths):
            duration, tracks = media_info(ctx, path)
            if not tracks['Video']:
                raise ValueError(f'{path.name}: 缺少视频轨')
            rows.append(dict(name=path.name, source=index, start=0, end=duration, duration=duration,
                             fps=tracks['Video'][0]['fps']))
        return dict(rows=rows)
    if tool == 'audio.silence':
        duration, spans = detect_silence(ctx, paths[0], params)
        if purpose == 'listen':
            index = integer(request, 'index', 0, len(spans)-1)
            start, end = spans[index]
            position = max(0, start-.6)
            ff(ctx, paths[0], ctx.path('sample.wav'), ['-ss', str(position), '-t', str(min(end+.7-position, 6)),
                                                     '-map', '0:a:0', '-vn', '-c:a', 'pcm_s16le'])
            return dict(sample='sample.wav')
        return dict(rows=[dict(start=a, end=b) for a, b in spans[:280]], total=len(spans), duration=duration)
    if tool == 'image.id_photo' and purpose == 'evaluate':
        jpeg, sheet = invoke(tool, paths, params, ctx)
        with closing(pdfium.PdfDocument(str(sheet))) as document, snapshot(document, 0, 860) as image:
            image.save(ctx.path('print.png'))
        with load(jpeg) as image:
            image.save(ctx.path('photo.png'))
            size = image.size
        return dict(pictures=['photo.png', 'print.png'], photoSize=list(size), jpegBytes=jpeg.stat().st_size)
    if tool == 'image.region_ocr' and purpose == 'evaluate':
        text, = invoke(tool, paths, params, ctx)
        value = text.read_text(encoding='utf-8', errors='replace')
        if len(value) > 500_000:
            raise ValueError('选区文字过长，请缩小选区')
        return dict(text=value)
    if tool == 'pdf.table_xlsx' and purpose == 'evaluate':
        return dict(cells=table_rows(paths[0], params))
    if tool in ('pdf.redact', 'pdf.table_xlsx'):
        path = extended_path(paths[0])
        count = len(open_pdf(path).pages)
        page = integer(request, 'page', 1, count)
        with closing(pdfium.PdfDocument(str(path))) as document, snapshot(document, page-1, 1024) as image:
            image.save(ctx.path('source.png'))
        return dict(image='source.png', pages=count, page=page)
    with load(paths[0]) as image:
        image.thumbnail((1200, 1050))
        save_png(image, ctx.path('source.png'))
    return dict(image='source.png')
