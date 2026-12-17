"""Supplement orders and staged copies. Never use a submitted name as a disk path."""
from collections import Counter
import json
import unicodedata

from . import folder_hash_manifest as folder
from .core import checked_path, display_path, report
from .file_snapshot import transfer_stable_file
from .folder_hash_manifest import MAX_DEPTH, MAX_ENTRIES


NORMAL = '常规核验'
PREPARE = '生成补交单（含相对路径和摘要）'
RECHECK = '复核独立补交目录'
ASSEMBLE = '按补交单另存副本（不覆盖）'
MODES = [NORMAL, PREPARE, RECHECK, ASSEMBLE]
KIND = 'omnora.folder_supplement'
# The 8 MiB source manifest plus a bounded reason field per file and instructions.
MAX_ORDER = 12 * 1024**2
INVALID = '需要万象生成的有效补交单，不能用普通清单或核验报告代替'
REASONS = ('missing', 'size_mismatch', 'hash_mismatch')
SCOPE = ('补交单含预期文件名、大小和 SHA-256，不证明来源。核对请求后可选原始目录按单另存副本，'
         '不覆盖、不删除、不自动发送。补交复核只看独立目录，整批交付须用原清单重新核验。')


def _key(name):
    return unicodedata.normalize('NFC', name).casefold()


def _blocked(name, known):
    # A missing spelling may conceal a link, an occupied name, a file in
    # place of a directory, or case/normalization differences. Do not ask
    # anyone to replace such a path automatically.
    parts = name.split('/')
    if len(parts) > MAX_DEPTH + 1 or len(name.encode('utf-8')) > 1024:
        return True
    for i in range(1, len(parts) + 1):
        prefix = '/'.join(parts[:i])
        key = _key(prefix)
        if key in known and (i == len(parts) or known[key] != prefix):
            return True
    return False


def _notice(original):
    counts = original['counts']
    source = original['source_skipped_special']
    return (f"原核验：多余 {counts['extra']} 项，需人工核对路径或类型冲突 {original['manual_review']} 项，"
            f"跳过特殊项：源端 {'未知' if source is None else source}、接收端 {original['receiver_skipped_special']}。"
            "这些情况不计为已补齐。")


def occupied_paths(root, dirs, actual, specials):
    # Only names observed during the scan are used, including skipped link
    # prefixes. Never stat or open a path supplied by a manifest here.
    names = (path.relative_to(root).as_posix() for path, _ in dirs if path != root)
    known = {_key(name): name for name in names}
    known.update((_key(name), None) for name in actual)
    known.update((_key(name), None) for name in specials)
    return known


def prepare(ctx, expected, changes, known, counts, skips):
    if len(expected) + (skips['source_skipped_special'] or 0) > MAX_ENTRIES:
        raise ValueError('原清单中的普通文件与跳过项合计超过目录上限，无法生成补交单')
    requested = []
    manual = 0
    for name, reason in changes:
        ctx.check()
        if reason == 'missing' and _blocked(name, known):
            manual += 1
            continue
        length, sha256 = expected[name]
        requested.append(dict(path=name, reason=reason, bytes=length, sha256=sha256))
    original = dict(counts=counts, manual_review=manual, **skips)
    summary = '待补交' if requested else '需人工核对' if (
        manual or counts['extra'] or skips['skipped_special'] != 0) else '无需补交'
    data = dict(kind=KIND, version=1, summary=summary, request_count=len(requested),
                request_bytes=sum(row['bytes'] for row in requested), original=original,
                notice=_notice(original), scope=SCOPE,
                reasons=dict(missing='缺失', size_mismatch='大小不同', hash_mismatch='同大小内容不同'),
                requested=requested)
    payload = json.dumps(data, ensure_ascii=False, indent=2).encode('utf-8')
    if len(payload) > MAX_ORDER:
        raise ValueError('补交单超过 12 MiB，请分目录核验')
    path = ctx.path(f'补交单-{summary}.json')
    path.write_bytes(payload)
    return [path]


def checked_original(original):
    """Rebuild the trusted counts shared by orders and anonymous receipts."""
    from .delivery_verify import RESULT_COUNTS, skip_counts

    if not isinstance(original, dict):
        raise ValueError(INVALID)
    counts, manual = original.get('counts'), original.get('manual_review')
    source, receiver = original.get('source_skipped_special'), original.get('receiver_skipped_special')
    if (not isinstance(counts, dict) or set(counts) != set(RESULT_COUNTS)
            or not all(type(n) is int and 0 <= n <= MAX_ENTRIES for n in counts.values())
            or counts['unreadable'] or type(manual) is not int or not 0 <= manual <= counts['missing']
            or 'source_skipped_special' not in original
            or (source is not None and (type(source) is not int or not 0 <= source <= MAX_ENTRIES))
            or type(receiver) is not int or not 0 <= receiver <= MAX_ENTRIES
            or sum(counts.values()) - counts['extra'] + (source or 0) > MAX_ENTRIES
            or sum(counts.values()) - counts['missing'] + receiver > MAX_ENTRIES):
        raise ValueError(INVALID)
    skips = skip_counts(source, receiver)
    if ('skipped_special' not in original or type(original['skipped_special']) is not type(skips['skipped_special'])
            or original['skipped_special'] != skips['skipped_special']):
        raise ValueError(INVALID)
    # Do not repeat untrusted prose, filenames or arbitrary metadata.
    return dict(counts=counts, manual_review=manual, **skips)


def read_order(ctx, stream):
    from .delivery_verify import unique_object, validate_manifest

    raw = stream.read(MAX_ORDER + 1)
    if len(raw) > MAX_ORDER:
        raise ValueError('补交单超过 12 MiB')
    try:
        doc = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_object)
    except (ValueError, RecursionError):
        raise ValueError(INVALID) from None
    if (not isinstance(doc, dict) or doc.get('kind') != KIND or type(doc.get('version')) is not int
            or doc['version'] != 1 or 'files' in doc):
        raise ValueError(INVALID)
    original = checked_original(doc.get('original'))
    counts, manual = original['counts'], original['manual_review']
    # Validate every relative path, ancestor, length, hash and total using
    # the verifier's normal rules. Never accept an order as a whole manifest.
    rows = doc.get('requested')
    expected = validate_manifest(ctx, dict(version=1, algorithm='sha256', files=rows,
                                            file_count=doc.get('request_count'),
                                            total_bytes=doc.get('request_bytes')), zip_manifest=False)
    reasons = Counter()
    for row in rows:
        ctx.check()
        if (row.get('reason') not in REASONS or len(row['path'].encode('utf-8')) > 1024
                or row['path'].count('/') > MAX_DEPTH):
            raise ValueError(INVALID)
        reasons[row['reason']] += 1
    if any(reasons[k] != counts[k] - (manual if k == 'missing' else 0) for k in REASONS):
        raise ValueError(INVALID)
    if not expected:
        raise ValueError('补交单没有可复核项，不能据此另存副本；请检查原核验结果或使用原清单做常规核验')
    return expected, original


def check_snapshot(ctx, dirs, files):
    for path, before in dirs:
        ctx.check()
        folder.require_same(path, before)
    for _, path, before in files:
        ctx.check()
        folder.require_same(path, before)


def assemble(ctx, root, expected, actual):
    """Only materialize verified matches inside the worker's private task staging area."""
    if display_path(ctx.root).is_relative_to(display_path(root)):
        raise ValueError('补交副本必须另存到来源目录之外')
    plan = []
    for ordinal, (name, wanted) in enumerate(expected.items(), 1):
        ctx.check()
        if name not in actual:
            raise ValueError(f'补交单第 {ordinal} 项未在来源目录找到同路径普通文件；请检查目录、名称或链接')
        path, info = actual[name]
        if info.st_size != wanted[0]:
            raise ValueError(f'补交单第 {ordinal} 项大小不符，未发布补交副本')
        plan.append((path, info, wanted))

    destination = ctx.path('补交副本')
    destination.mkdir()
    total = 2 * len(plan)
    stride = max(1, len(plan) // 100)
    for index, (path, info, wanted) in enumerate(plan):
        ctx.check()
        if index % stride == 0:
            ctx.tick(index, total, '正在按补交单复制并核对 SHA-256')
        # Both paths derive from a real directory entry, not the submitted key.
        target = destination / path.relative_to(root)
        checked_path(str(display_path(target)), allow_missing=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        checked_path(str(display_path(target.parent)))
        with target.open('xb') as sink:
            copied = transfer_stable_file(ctx, path, folder.CHANGED, expected=info, sink=sink, hash_bytes=True)
        if copied != wanted:
            raise ValueError(f'补交单第 {index + 1} 项 SHA-256 不符，未发布补交副本')

    # Reopen only the staged copies, not the originals. A short write, changed
    # copy, foreign file or link must not give the receiver a partial package.
    staged, dirs, skipped, _ = folder.collect(ctx, destination)
    if skipped or len(staged) != len(expected):
        raise ValueError('暂存补交目录内容不符，未发布补交副本')
    for index, (name, path, info) in enumerate(staged, len(plan)):
        if (index - len(plan)) % stride == 0:
            ctx.tick(index, total, '正在回读核验补交副本')
        if name not in expected or expected[name] != (info.st_size, folder.sha256(ctx, path, info)):
            raise ValueError('暂存补交文件核验失败，未发布补交副本')
    check_snapshot(ctx, dirs, staged)
    return [destination]


def recheck_result(differences, skipped):
    if differences:
        return 'subset_differences', '补交项有差异'
    if skipped:
        return 'subset_incomplete', '补交目录含未核验项'
    return 'subset_match', '补交项一致'


def write_recheck(ctx, summary, original, skipped):
    counts = summary.result_counts()
    differences = sum(counts.values()) - counts['matched']
    verdict, label = recheck_result(differences, skipped)
    return report(ctx, f'补交复核-{label}.json', dict(
        version=1, source='folder_supplement', verdict=verdict, summary=label, counts=counts,
        skipped_special=skipped, original=original, notice=_notice(original),
        details=summary.details, omitted_details=differences - len(summary.details),
        scope='仅复核独立补交目录。多余文件只计数，不列文件名；不重新核验原交付。' + SCOPE,
    ))
