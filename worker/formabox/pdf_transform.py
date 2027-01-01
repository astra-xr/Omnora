"""Fixed input and output names. The parent never reparses a returned PDF."""
from pathlib import Path
import os
from .core import Context, EngineFailed
from .pdf_raster import export_count, selected_pages

LIMIT = 1024**3
REJECT = '隔离 PDF 处理或复验未通过，未交付文件'
TOOLS = {'pdf.merge', 'pdf.split', 'pdf.split_groups', 'pdf.select', 'pdf.compress', 'pdf.text'}


def plan(tool, params, pages):
    if not 1 <= pages <= 10000:
        raise ValueError('本次 PDF 页数应在 1–10000 之间')
    if tool == 'pdf.merge':
        return [('merged.pdf', pages)]
    if tool == 'pdf.split':
        export_count(params['pages'], pages)
        return [(f'{i:04d}-page-{p+1}.pdf', 1)
                for i, p in enumerate(selected_pages(params['pages'], pages), 1)]
    if tool == 'pdf.split_groups':
        groups = str(params['groups']).split('|')
        if len(groups) > 10000 or not all(s.strip() for s in groups):
            raise ValueError('页码分组无效')
        result = [(f'group-{i:04d}.pdf', export_count(group, pages))
                  for i, group in enumerate(groups, 1)]
        if sum(n for _, n in result) > 10000:
            raise ValueError('每次最多交付 10000 页')
        return result
    if tool == 'pdf.select':
        return [('selected.pdf', export_count(params['pages'], pages))]
    if tool == 'pdf.compress':
        return [('0001-document.pdf', pages)]
    if tool == 'pdf.text':
        return [('0001-document.txt', 0)]
    raise ValueError(REJECT)


def slot(index):
    return Path('document.pdf' if not index else f'part-{index}.pdf')


def staged_transform(data):
    from pypdf import PdfReader
    from . import pdfops
    from .core import TOOLS as registry
    if data['action'] == 'check-transform':
        for index, count in enumerate(data['counts']):
            with slot(index).open('rb') as stream:
                doc = PdfReader(stream, strict=True)
                if doc.is_encrypted or len(doc.pages) != count:
                    raise ValueError(REJECT)
        return 'verified'
    tool = data['tool']
    if tool not in TOOLS or not 1 <= data['files'] <= 10000:
        raise ValueError(REJECT)
    paths = [slot(i) for i in range(data['files'])]
    pages = 0
    for path in paths:
        with path.open('rb') as stream:
            pages += len(pdfops.reader(stream).pages)
    expected = plan(tool, data['params'], pages)
    ctx = Context(Path('out'), progress=lambda *a, **kw: None)
    fn = registry[tool][1]
    result = fn(ctx, paths, data['params'])
    if [path.name for path in result] != [name for name, _ in expected]:
        raise ValueError(REJECT)
    return pages


def isolated_transform(ctx, broker, tool, paths, params):
    from .file_snapshot import transfer_stable_file, file_stamp
    from .pdf_sandbox import _workspace
    from .pdf_reader_sandbox import run_reader
    if tool not in TOOLS or not 1 <= len(paths) <= 10000:
        raise ValueError(REJECT)
    def stage_more(root, sources, identities):
        for i in range(1, len(sources)):
            with (root / slot(i)).open('xb') as sink:
                transfer_stable_file(ctx, sources[i], REJECT, expected=identities[i], sink=sink)

    snapshots = [p.lstat() for p in paths]
    results = []
    batches = [paths] if tool == 'pdf.merge' else [[p] for p in paths]
    for i, batch in enumerate(batches):
        ctx.check()
        info = snapshots if tool == 'pdf.merge' else [snapshots[i]]
        if sum(s.st_size for s in info) > LIMIT:
            raise ValueError('隔离输入超过 1 GiB，请分批处理')
        data = dict(action='transform', tool=tool, params=params, files=len(batch))
        outputs, stamps, hashes = [], [], []
        with _workspace(ctx, broker, batch[0], reader_action='transform', expected=info[0]) as root:
            stage_more(root, batch, info)
            count = run_reader(ctx, broker, root, data)
            if type(count) is not int:
                raise EngineFailed(REJECT)
            expected = plan(tool, params, count)
            total = 0
            for name, pages in expected:
                ctx.check()
                raw = root / 'out' / name
                stat = raw.lstat()
                total += stat.st_size
                if stat.st_nlink != 1 or stat.st_size <= 0 or total > LIMIT:
                    raise EngineFailed(REJECT)
                if tool in ('pdf.compress', 'pdf.text'):
                    name = f'{i+1:04d}-{batch[0].stem}{raw.suffix}'
                path = ctx.path(name)
                with path.open('xb') as stream:
                    hashes.append(transfer_stable_file(ctx, raw, REJECT, expected=stat,
                                                       sink=stream, hash_bytes=True))
                    stream.flush()
                    os.fsync(stream.fileno())
                outputs.append(path)
                stamps.append(path.lstat())
        if tool != 'pdf.text':
            with _workspace(ctx, broker, outputs[0], reader_action='check-transform', expected=stamps[0]) as root:
                stage_more(root, outputs, stamps)
                for j, digest in enumerate(hashes):
                    if transfer_stable_file(ctx, root / slot(j), REJECT, hash_bytes=True) != digest:
                        raise EngineFailed(REJECT)
                check = dict(action='check-transform', counts=[n for _, n in expected])
                if run_reader(ctx, broker, root, check) != 'verified':
                    raise EngineFailed(REJECT)
        for path, identity, digest in zip(outputs, stamps, hashes, strict=True):
            if transfer_stable_file(ctx, path, REJECT, expected=identity, hash_bytes=True) != digest:
                raise EngineFailed(REJECT)
        results.extend(outputs)
    if any(file_stamp(p.lstat()) != file_stamp(s) for p, s in zip(paths, snapshots, strict=True)):
        raise ValueError('处理期间 PDF 已变化，请重新选择')
    return results
