"""Verification for SHA-256 handoffs, with opt-in copies to a new task output."""
from collections import Counter
import hashlib
import json
import re
import stat
import unicodedata
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile
from zlib import error as DeflateError

from .batch_handoff import MANIFEST
from .core import extended_path, param, report, safe_name, tool
from . import delivery_supplement as supplement
from .file_snapshot import read_stable_file
from . import folder_hash_manifest as folder


MAX_MANIFEST = 8 * 1024**2
MAX_ZIP_ENTRIES = 20_001
MAX_ZIP_DIRECTORY = 16 * 1024**2
MAX_DETAILS = 500
MAX_DETAIL_BYTES = 1024**2
CHUNK = 1024**2
CHANGED = '核验期间输入发生变化，未生成报告，请重试'
RESULT_COUNTS = ('matched', 'missing', 'size_mismatch', 'hash_mismatch', 'unreadable', 'extra')
BAD_MANIFEST = '不是有效的万象 SHA-256 清单'
SHA256 = re.compile(r'[0-9a-f]{64}\Z')


def portable_parts(name, maximum):
    if not isinstance(name, str) or not name or len(name) > maximum:
        raise ValueError(BAD_MANIFEST)
    parts = name.split('/')
    if len(parts) > 65:
        raise ValueError(BAD_MANIFEST)
    for part in parts:
        if part in ('', '.', '..') or any(unicodedata.category(c) in {'Cc', 'Cf', 'Cs', 'Zl', 'Zp'} for c in part):
            raise ValueError(BAD_MANIFEST)
        try:
            safe_name(part)
        except ValueError:
            raise ValueError(BAD_MANIFEST) from None
        if len(part.encode('utf-8')) > 255:
            raise ValueError(BAD_MANIFEST)
    return parts


def remember(aliases, parts):
    # Track implicit ancestor spelling as well as displayed entries.
    for length in range(1, len(parts) + 1):
        name = '/'.join(parts[:length])
        alias = unicodedata.normalize('NFC', name).casefold()
        if aliases.setdefault(alias, name) != name:
            raise ValueError('存在大小写或 Unicode 路径冲突，无法无歧义核验')


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(BAD_MANIFEST)
        result[key] = value
    return result


def parse_manifest(ctx, stream, *, zip_manifest, metadata=None):
    raw = stream.read(MAX_MANIFEST + 1)
    if len(raw) > MAX_MANIFEST:
        raise ValueError('校验清单超过 8 MiB')
    try:
        doc = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_object)
    except (ValueError, RecursionError):
        raise ValueError(BAD_MANIFEST) from None
    return validate_manifest(ctx, doc, zip_manifest=zip_manifest, metadata=metadata)


def validate_manifest(ctx, doc, *, zip_manifest, metadata=None):
    if (not isinstance(doc, dict) or doc.get('kind') == supplement.KIND
            or type(doc.get('version')) is not int or doc['version'] != 1
            or doc.get('algorithm') != 'sha256' or not isinstance(doc.get('files'), list)):
        raise ValueError(BAD_MANIFEST)
    rows = doc['files']
    limit = MAX_ZIP_ENTRIES - 1 if zip_manifest else folder.MAX_ENTRIES
    if len(rows) > limit:
        raise ValueError('清单条目超出核验上限')
    expected, aliases = {}, {}
    total = 0
    for row in rows:
        ctx.check()
        if not isinstance(row, dict) or not isinstance(row.get('sha256'), str) or not SHA256.fullmatch(row['sha256']):
            raise ValueError(BAD_MANIFEST)
        name, length = row.get('path'), row.get('bytes')
        parts = portable_parts(name, 16_384 if zip_manifest else 1024)
        if (name in expected or type(length) is not int or length < 0 or
                (zip_manifest and (len(parts) < 2 or parts[0] != 'files'))):
            raise ValueError(BAD_MANIFEST)
        remember(aliases, parts)
        total += length
        if total > folder.MAX_TOTAL_BYTES or length > folder.MAX_FILE_BYTES:
            raise ValueError('清单包含超出大小上限的文件（单个 2 GiB，合计 8 GiB）')
        expected[name] = (length, row['sha256'])
    for name in expected:
        parts = name.split('/')
        if any('/'.join(parts[:i]) in expected for i in range(1, len(parts))):
            raise ValueError(BAD_MANIFEST)
    if not zip_manifest and (type(doc.get('file_count')) is not int or doc['file_count'] != len(expected)
                             or type(doc.get('total_bytes')) is not int or doc['total_bytes'] != total):
        raise ValueError(BAD_MANIFEST)
    if metadata is not None and not zip_manifest:
        skipped = doc.get('skipped_special')
        if 'skipped_special' in doc and (type(skipped) is not int or not 0 <= skipped <= folder.MAX_ENTRIES):
            raise ValueError(BAD_MANIFEST)
        metadata['skipped_special'] = skipped
    return expected


def skip_counts(source, receiver):
    """Count observations on each side, not unique files; null means unknown."""
    return dict(source_skipped_special=source, receiver_skipped_special=receiver,
                skipped_special=None if source is None else source + receiver)


def verification_verdict(differences, skipped):
    if differences:
        return 'differences'
    return 'match' if skipped == 0 else 'incomplete'


class Verification:
    def __init__(self, kind):
        self.kind = kind
        self.counts = Counter()
        self.details = []
        self.detail_bytes = 0

    def result_counts(self):
        return {key: self.counts[key] for key in RESULT_COUNTS}

    def add(self, name, status):
        self.counts[status] += 1
        if self.kind == 'folder_supplement' and status == 'extra':
            return
        if status != 'matched' and len(self.details) < MAX_DETAILS:
            needed = len(name.encode('utf-8')) + 160
            if self.detail_bytes + needed <= MAX_DETAIL_BYTES:
                self.details.append(dict(path=name, status=status))
                self.detail_bytes += needed

    def write(self, ctx, *, source_skipped=0, receiver_skipped=0):
        differences = sum(v for k, v in self.counts.items() if k != 'matched')
        skips = skip_counts(source_skipped, receiver_skipped)
        status = verification_verdict(differences, skips['skipped_special'])
        scope = '仅核验普通文件与清单是否一致；不核验空目录、来源身份或签名。'
        if self.kind == 'folder_manifest':
            scope += '跳过特殊项按源端清单、接收端目录分别计次，不去重。'
            if source_skipped is None:
                scope += '旧清单未记录源端跳过数，源端及合计为未知（null）。'
        label = {'differences': '有差异', 'incomplete': '含未核验项', 'match': '一致'}[status]
        counts = self.result_counts()
        return report(ctx, f'交付核验-{label}.json', dict(
            version=1, source=self.kind, verdict=status, summary=label, counts=counts,
            **skips, details=self.details, omitted_details=differences - len(self.details), scope=scope,
        ))


class BoundedZipReader:
    """Bound any single zipfile read, including its central-directory allocation."""
    def __init__(self, stream):
        self.stream = stream

    def read(self, size=-1):
        if size < 0:
            start = self.stream.tell()
            size = self.stream.seek(0, 2) - start
            self.stream.seek(start)
        if not 0 <= size <= MAX_ZIP_DIRECTORY:
            raise ValueError('ZIP 目录记录超出 16 MiB')
        return self.stream.read(size)

    def seek(self, *args):
        return self.stream.seek(*args)

    def tell(self):
        return self.stream.tell()

    def seekable(self):
        return self.stream.seekable()


def zip_entries(ctx, archive):
    infos = archive.infolist()
    if len(infos) > MAX_ZIP_ENTRIES:
        raise ValueError('ZIP 条目超出核验上限')
    entries, aliases, seen, folders = {}, {}, set(), set()
    marker = None
    for info in infos:
        ctx.check()
        raw = info.orig_filename
        if raw == MANIFEST:
            if marker is not None:
                raise ValueError('ZIP 有重复的 SHA-256 清单')
            marker = info
            continue
        mode = stat.S_IFMT(info.external_attr >> 16)
        directory = raw.endswith('/')
        if (info.filename != raw or mode not in (0, stat.S_IFDIR if directory else stat.S_IFREG)
                or (directory and info.file_size)
                or (info.create_system == 0 and info.external_attr & 0x400)):
            raise ValueError('ZIP 含不支持的链接或特殊条目')
        name = raw[:-1] if directory else raw
        parts = portable_parts(name, 16_384)
        if len(parts) < 2 or parts[0] != 'files' or name in seen:
            raise ValueError('ZIP 的交付路径无效或重复')
        seen.add(name)
        remember(aliases, parts)
        if not directory:
            entries[name] = info
        folders.update('/'.join(parts[:i]) for i in range(1, len(parts)))
    if folders.intersection(entries):
        raise ValueError('ZIP 文件与目录重名')
    if (marker is None or marker.file_size > MAX_MANIFEST or marker.flag_bits & 1
            or marker.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
            or stat.S_IFMT(marker.external_attr >> 16) not in (0, stat.S_IFREG)):
        raise ValueError('ZIP 缺少可读取的万象 SHA-256 清单')
    return marker, entries


def zip_digest(ctx, archive, info, size):
    digest = hashlib.sha256()
    read = 0
    with archive.open(info) as stream:
        while True:
            ctx.check()
            data = stream.read(CHUNK)
            if not data:
                break
            read += len(data)
            if read > size:
                raise BadZipFile('wrong size')
            digest.update(data)
    if read != size:
        raise BadZipFile('wrong size')
    return digest.hexdigest()


@tool('file.verify_zip_handoff', '文件', '核验万象交付 ZIP', maximum=1,
      description='不解压，核对交付 ZIP 与内置 SHA-256 清单，列出缺失、多余、变更或无法读取的文件。')
def verify_zip_handoff(ctx, inputs, params):
    summary = Verification('zip_handoff')
    try:
        with read_stable_file(inputs[0], CHANGED) as (stream, _):
            with ZipFile(BoundedZipReader(stream)) as archive:
                marker, entries = zip_entries(ctx, archive)
                with archive.open(marker) as manifest:
                    expected = parse_manifest(ctx, manifest, zip_manifest=True)
                names = sorted(expected.keys() | entries.keys())
                for index, name in enumerate(names, 1):
                    ctx.tick(index, len(names), '正在核验 ZIP 条目')
                    item = expected.get(name)
                    info = entries.get(name)
                    if item is None:
                        status = 'extra'
                    elif info is None:
                        status = 'missing'
                    elif item[0] != info.file_size:
                        status = 'size_mismatch'
                    elif info.flag_bits & 1 or info.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
                        status = 'unreadable'
                    else:
                        try:
                            status = 'matched' if zip_digest(ctx, archive, info, item[0]) == item[1] else 'hash_mismatch'
                        except (BadZipFile, DeflateError, NotImplementedError, RuntimeError, EOFError):
                            status = 'unreadable'
                    summary.add(name, status)
    except (BadZipFile, DeflateError, EOFError):
        raise ValueError('ZIP 结构或内置清单损坏，未生成核验报告') from None
    return summary.write(ctx)


@tool('folder.verify_hash_manifest', '文件', '按 SHA-256 清单核验目录', minimum=2, maximum=2,
      params=[param('mode', '核验方式', supplement.NORMAL, 'choice', supplement.MODES)],
      description='目录加万象 JSON：接收方按原清单核验或开补交单；发送方核对单据后选择来源目录，按单另存副本。可独立复核，不改原件。')
def verify_folder_manifest(ctx, inputs, params):
    roots = [path for path in inputs if path.is_dir()]
    manifests = [path for path in inputs if path.is_file()]
    if len(roots) != 1 or len(manifests) != 1:
        raise ValueError('请选择一个目录和一份 SHA-256 JSON 清单')
    mode = params['mode']
    if mode not in supplement.MODES:
        raise ValueError('请选择有效的核验方式')
    preparing = mode == supplement.PREPARE
    rechecking = mode == supplement.RECHECK
    assembling = mode == supplement.ASSEMBLE
    summary = Verification('folder_supplement' if rechecking else 'folder_manifest')
    changes, specials = [], []
    root = extended_path(roots[0])
    with read_stable_file(manifests[0], CHANGED) as (stream, size):
        if rechecking or assembling:
            expected, original = supplement.read_order(ctx, stream)
        else:
            if size > MAX_MANIFEST:
                raise ValueError('校验清单超过 8 MiB')
            metadata = {}
            expected = parse_manifest(ctx, stream, zip_manifest=False, metadata=metadata)
        files, dirs, skipped, _ = folder.collect(ctx, root, special_names=specials if preparing else None)
        actual = {name: (path, info) for name, path, info in files}
        if assembling:
            copies = supplement.assemble(ctx, root, expected, actual)
            supplement.check_snapshot(ctx, dirs, files)
            return copies
        aliases = {}
        for name in actual:
            remember(aliases, name.split('/'))
        names = sorted(expected.keys() | actual.keys())
        for index, name in enumerate(names, 1):
            ctx.tick(index, len(names), '正在核验目录文件')
            item = expected.get(name)
            if item is None:
                status = 'extra'
            elif name not in actual:
                status = 'missing'
            else:
                path, info = actual[name]
                status = 'size_mismatch' if item[0] != info.st_size else (
                    'matched' if folder.sha256(ctx, path, info) == item[1] else 'hash_mismatch'
                )
            summary.add(name, status)
            if preparing and status in supplement.REASONS:
                changes.append((name, status))
        supplement.check_snapshot(ctx, dirs, files)
    if preparing:
        known = supplement.occupied_paths(root, dirs, actual, specials)
        return supplement.prepare(ctx, expected, changes, known, summary.result_counts(),
                                  skip_counts(metadata['skipped_special'], skipped))
    if rechecking:
        return supplement.write_recheck(ctx, summary, original, skipped)
    return summary.write(ctx, source_skipped=metadata['skipped_special'], receiver_skipped=skipped)
