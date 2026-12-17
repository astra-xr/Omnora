"""Offline review of saved delivery reports and directory manifests."""
from collections import Counter, defaultdict
from contextlib import ExitStack
import json

from . import delivery_supplement as supplement
from .core import choice, param, report, tool, truth
from .delivery_verify import (MAX_DETAILS, MAX_DETAIL_BYTES, RESULT_COUNTS, CHANGED,
                              parse_manifest, portable_parts, remember, skip_counts, unique_object,
                              verification_verdict)
from .file_snapshot import read_stable_file


MAX_REPORT_INPUT = 2 * 1024**2
MAX_REPORTS = 16
MAX_COUNT = 40_000  # Union of two supported 20,000-member ZIP inventories.
RECEIPT = '匿名补交回执（单份复核）'
FILTERS = {
    '匿名摘要': frozenset(),
    '全部差异': frozenset(RESULT_COUNTS[1:]),
    '只看缺失': {'missing'},
    '只看多余': {'extra'},
    '只看改动': {'size_mismatch', 'hash_mismatch'},
    '只看无法读取': {'unreadable'},
}
LABELS = dict(matched='一致', missing='缺失', size_mismatch='大小不同',
              hash_mismatch='内容不同', unreadable='无法读取', extra='多余')
VERDICTS = dict(match='一致', differences='有差异', incomplete='含未核验项')
TYPE_LABELS = dict(zip_handoff='交付 ZIP', folder_manifest='目录清单')
BAD_REPORT = '不是可汇总的万象交付核验报告，或报告计数不一致'


class DetailBudget:
    def __init__(self):
        self.rows = []
        self.bytes = 0

    def add(self, **row):
        size = len(json.dumps(row, ensure_ascii=False).encode('utf-8')) + 96
        if len(self.rows) < MAX_DETAILS and self.bytes + size <= MAX_DETAIL_BYTES:
            self.bytes += size
            self.rows.append(row)


def compare_manifests(ctx, before, after, details):
    gone = sorted(before.keys() - after.keys())
    new = sorted(after.keys() - before.keys())
    shared = sorted(before.keys() & after.keys())
    totals = dict(unchanged=0, changed=0, removed=0, added=0, possible_moves=0)
    before_counts, after_counts = Counter(before.values()), Counter(after.values())
    incoming = {}
    for name in new:
        ctx.check()
        signature = after[name]
        if signature[0] > 0 and before_counts[signature] == after_counts[signature] == 1:
            incoming[signature] = name
    moves = {}
    for name in gone:
        ctx.check()
        if found := incoming.get(before[name]):
            moves[name] = found
    moved_to = set(moves.values())
    for name in shared:
        ctx.check()
        if before[name] == after[name]:
            totals['unchanged'] += 1
        else:
            totals['changed'] += 1
            if details is not None:
                details.add(status='changed', path=name)
    for name in gone:
        ctx.check()
        if name in moves:
            totals['possible_moves'] += 1
            if details is not None:
                details.add(status='possible_move', old_path=name, new_path=moves[name])
        else:
            totals['removed'] += 1
            if details is not None:
                details.add(status='removed', path=name)
    for name in new:
        ctx.check()
        if name not in moved_to:
            totals['added'] += 1
            if details is not None:
                details.add(status='added', path=name)
    return totals


@tool('folder.compare_hash_manifests', '文件', '比对两份目录 SHA-256 清单', minimum=2, maximum=2,
      params=[param('include_paths', '在报告中附上差异文件的相对路径', False, kind='bool')],
      description='先选旧清单，再选新清单。无需原目录；识别增删、内容变更与可能的移动或重命名。默认只导出计数。')
def compare_folder_hash_manifests(ctx, inputs, params):
    before_path, after_path = inputs
    if not all(path.is_file() for path in inputs):
        raise ValueError('请选择两份目录 SHA-256 JSON 清单，先旧后新')
    older, newer = {}, {}
    keep_paths = truth(params['include_paths'])
    details = DetailBudget()
    with read_stable_file(before_path, CHANGED) as (first, _), read_stable_file(after_path, CHANGED) as (second, _):
        ctx.tick(0, 2, '正在读取旧清单')
        before = parse_manifest(ctx, first, zip_manifest=False, metadata=older)
        ctx.tick(1, 2, '正在读取新清单')
        after = parse_manifest(ctx, second, zip_manifest=False, metadata=newer)
        counts = compare_manifests(ctx, before, after, details if keep_paths else None)
        ctx.tick(2, 2, '正在整理清单差异')
    skipped = [older['skipped_special'], newer['skipped_special']]
    changes = sum(counts.values()) - counts['unchanged']
    verdict = 'differences' if changes else 'incomplete' if any(s != 0 for s in skipped) else 'match'
    return report(ctx, f'目录清单对比-{VERDICTS[verdict]}.json', dict(
        version=1, verdict=verdict, summary=VERDICTS[verdict], counts=counts,
        input_order=['旧清单', '新清单'], input_file_counts=[len(before), len(after)],
        skipped_special=skipped, relative_paths_included=keep_paths,
        details=details.rows, omitted_details=changes - len(details.rows),
        scope='仅比较旧、新清单；没有读取原目录。同内容一对一仅提示可能移动，不证明操作过程。',
    ))


def read_skips(doc, differences):
    # R4/R5 wrote receiver-only counts. Check the original verdict before
    # downgrading a historical folder match to "incomplete".
    legacy = 'source_skipped_special' not in doc and 'receiver_skipped_special' not in doc
    is_zip = doc['source'] == 'zip_handoff'
    if legacy:
        source = 0 if is_zip else None
        receiver = doc.get('skipped_special')
    else:
        if 'source_skipped_special' not in doc:
            raise ValueError(BAD_REPORT)
        source = doc['source_skipped_special']
        receiver = doc.get('receiver_skipped_special')
    if (type(receiver) is not int or not 0 <= receiver <= 10_000
            or (source is not None and (type(source) is not int or not 0 <= source <= 10_000))
            or (is_zip and (source != 0 or receiver != 0))):
        raise ValueError(BAD_REPORT)
    skips = skip_counts(source, receiver)
    recorded = receiver if legacy else skips['skipped_special']
    if ('skipped_special' not in doc or type(doc['skipped_special']) is not type(recorded)
            or doc['skipped_special'] != recorded
            or doc.get('verdict') != verification_verdict(differences, recorded)):
        raise ValueError(BAD_REPORT)
    return skips


def read_report(ctx, stream, file_size, *, subset=False):
    if file_size > MAX_REPORT_INPUT:
        raise ValueError('单份交付核验报告超过 2 MiB')
    raw = stream.read(MAX_REPORT_INPUT + 1)
    if len(raw) > MAX_REPORT_INPUT:
        raise ValueError('单份交付核验报告超过 2 MiB')
    try:
        doc = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_object)
    except (ValueError, RecursionError):
        raise ValueError(BAD_REPORT) from None
    if (not isinstance(doc, dict) or type(doc.get('version')) is not int or doc['version'] != 1
            or not isinstance(doc.get('source'), str) or 'kind' in doc or 'requested' in doc or 'files' in doc):
        raise ValueError(BAD_REPORT)
    if subset:
        if doc['source'] != 'folder_supplement':
            raise ValueError('匿名补交回执只能使用一份独立补交目录的复核报告')
    elif doc['source'] == 'folder_supplement':
        raise ValueError('补交复核报告不能当作整批报告；请单独选一份并选择「' + RECEIPT + '」')
    elif doc['source'] not in TYPE_LABELS or 'original' in doc:
        raise ValueError(BAD_REPORT)
    counts, details, omitted = (doc.get(k) for k in ('counts', 'details', 'omitted_details'))
    if (not isinstance(counts, dict) or set(counts) != set(RESULT_COUNTS)
            or not all(type(n) is int and 0 <= n <= MAX_COUNT for n in counts.values())
            or sum(counts.values()) > MAX_COUNT
            or not isinstance(details, list) or len(details) > MAX_DETAILS
            or type(omitted) is not int or omitted < 0):
        raise ValueError(BAD_REPORT)
    differences = sum(counts[k] for k in RESULT_COUNTS[1:])
    if len(details) + omitted != differences:
        raise ValueError(BAD_REPORT)
    seen, illustrated, aliases = set(), Counter(), {}
    for row in details:
        ctx.check()
        code = row.get('status') if isinstance(row, dict) else None
        if not isinstance(code, str) or code not in RESULT_COUNTS[1:]:
            raise ValueError(BAD_REPORT)
        name = row.get('path')
        try:
            pieces = portable_parts(name, 16_384 if doc['source'] == 'zip_handoff' else 1024)
            if subset:
                if (code not in supplement.REASONS or len(pieces) > supplement.MAX_DEPTH + 1
                        or len(name.encode('utf-8')) > 1024):
                    raise ValueError(BAD_REPORT)
                remember(aliases, pieces)
        except ValueError:
            raise ValueError(BAD_REPORT) from None
        if name in seen or (doc['source'] == 'zip_handoff' and (len(pieces) < 2 or pieces[0] != 'files')):
            raise ValueError(BAD_REPORT)
        seen.add(name)
        illustrated[code] += 1
        if illustrated[code] > counts[code]:
            raise ValueError(BAD_REPORT)
    if subset:
        for name in seen:
            parts = name.split('/')
            if any('/'.join(parts[:i]) in seen for i in range(1, len(parts))):
                raise ValueError(BAD_REPORT)
    return doc, differences


def read_verification(ctx, stream, file_size):
    doc, differences = read_report(ctx, stream, file_size)
    skips = read_skips(doc, differences)
    verdict = verification_verdict(differences, skips['skipped_special'])
    return doc['source'], verdict, doc['counts'], skips, doc['details']


def skip_label(row):
    source = row['source_skipped_special']
    if source is None:
        source = '未知（旧报告或旧清单未记录源端跳过数）'
    return f"跳过特殊项：源端 {source}、接收端 {row['receiver_skipped_special']}"


def render_text(payload):
    counts = payload['counts']
    lines = ['交付核验汇总 · ' + payload['summary'], '',
             f"已整理 {len(payload['reports'])} 份报告；条目数按报告累计，不是唯一文件数。",
             '只汇总已有报告，没有重新核验文件或认证来源。',
             '项目：' + '、'.join(f'{LABELS[k]} {counts[k]}' for k in RESULT_COUNTS) +
             '；' + skip_label(payload)]
    if payload['unknown_source_reports']:
        lines.append(f"有 {payload['unknown_source_reports']} 份报告的源端跳过数未知，不能据此确认全部一致。")
        if payload['known_source_skipped_special']:
            lines.append(f"其余报告已记录的源端跳过数：{payload['known_source_skipped_special']}。")
    lines.append('')
    for row in payload['reports']:
        lines.append(f"报告 {row['report']}（{TYPE_LABELS[row['source']]}）：{VERDICTS[row['verdict']]}；"
                     + '、'.join(f'{LABELS[k]} {row["counts"][k]}' for k in RESULT_COUNTS)
                     + '；' + skip_label(row))
    if payload['filter'] != '匿名摘要':
        lines.extend(['', f"筛选：{payload['filter']}，符合 {payload['filtered_count']} 项，未显示 {payload['omitted_details']} 项。"])
        for row in payload['details']:
            lines.append(f"报告 {row['report']}  {LABELS[row['status']]}  {row['path']}")
    else:
        lines.extend(['', '匿名摘要不含输入文件名、目录、正文或校验值。'])
    return '\n'.join(lines) + '\n'


def write_receipt(ctx, inputs, output_format):
    """One independent recheck, never a whole-delivery verdict or another input report."""
    if len(inputs) != 1:
        raise ValueError('一份补交回执只对应一份复核报告，请勿合并或重复计算')
    with read_stable_file(inputs[0], CHANGED) as (stream, size):
        ctx.tick(0, 1, '正在核对补交范围')
        doc, differences = read_report(ctx, stream, size, subset=True)
        try:
            original = supplement.checked_original(doc.get('original'))
        except ValueError:
            raise ValueError('补交复核报告缺少有效的原核验范围') from None
        counts, skipped = doc['counts'], doc.get('skipped_special')
        requested = sum(original['counts'][k] for k in supplement.REASONS) - original['manual_review']
        # Rechecks never list extras. At most 1024 UTF-8 bytes per path, so
        # even 500 rows fit the writer's byte budget; missing rows are invalid.
        if (not requested or requested != sum(counts.values()) - counts['extra']
                or type(skipped) is not int or skipped < 0 or counts['unreadable']
                or sum(counts.values()) - counts['missing'] + skipped > supplement.MAX_ENTRIES
                or len(doc['details']) != min(MAX_DETAILS, differences - counts['extra'])
                or 'source_skipped_special' in doc or 'receiver_skipped_special' in doc):
            raise ValueError(BAD_REPORT)
        verdict, label = supplement.recheck_result(differences, skipped)
        if doc.get('verdict') != verdict or doc.get('summary') != label:
            raise ValueError(BAD_REPORT)
        ctx.tick(1, 1, '正在生成匿名补交回执')

    # Only validated counts and local constants. Even free-form "notice" and
    # "scope" in the source can contain names or claims of successful delivery.
    scope = ('仅转述一份独立补交目录的复核结果，不代表整批通过，不认证来源或身份。'
             '若要确认整批，请使用原清单和完整接收目录重新核验。')
    outstanding = dict(extra=original['counts']['extra'], manual_review=original['manual_review'],
                       source_skipped_special=original['source_skipped_special'],
                       receiver_skipped_special=original['receiver_skipped_special'])
    filename = '匿名补交回执-' + label
    if output_format == 'json':
        return report(ctx, filename + '.json', dict(
            version=1, kind='omnora.folder_supplement_receipt', verdict=verdict, summary=label,
            requested_count=requested, counts={k: counts[k] for k in RESULT_COUNTS}, skipped_special=skipped,
            original_exceptions=outstanding, whole_delivery_verified=False, scope=scope))
    items = '、'.join(f'{LABELS[k]} {counts[k]}' for k in ('matched', *supplement.REASONS))
    lines = ['匿名补交回执 · ' + label, scope, '', f'补交单共 {requested} 项：' + items,
             f"独立补交目录另有：多余 {counts['extra']} 项，跳过特殊项 {skipped} 项。",
             f"原核验另有：多余 {outstanding['extra']} 项，需人工核对 {outstanding['manual_review']} 项；"
             + skip_label(outstanding) + '。上述情况未重新核验。']
    path = ctx.path(filename + '.txt')
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return [path]


@tool('file.collect_delivery_reports', '文件', '汇总交付核验报告', minimum=1, maximum=MAX_REPORTS,
      params=[param('detail', '明细范围（默认不带任何文件名）', '匿名摘要', 'choice', [*FILTERS, RECEIPT]),
              param('format', '输出格式', 'txt', 'choice', ['txt', 'json'])],
      description='汇总最多 16 份整批核验 JSON，默认匿名。单独选择一份独立补交目录的复核报告，可改选匿名补交回执，不代表整批通过。')
def collect_delivery_reports(ctx, inputs, params):
    if not all(path.is_file() for path in inputs) or len(set(inputs)) != len(inputs):
        raise ValueError('请选择不同的交付核验报告文件')
    selection = params['detail']
    output_format = choice(params, 'format', ('txt', 'json'))
    if selection == RECEIPT:
        return write_receipt(ctx, inputs, output_format)
    if not isinstance(selection, str) or selection not in FILTERS:
        raise ValueError('无效的核验明细范围')
    categories = FILTERS[selection]
    totals, reports, budget = Counter(), [], DetailBudget()
    source_skips = receiver_skips = unknown_sources = 0
    with ExitStack() as opened:
        for index, path in enumerate(inputs, 1):
            ctx.tick(index, len(inputs), f'正在整理第 {index} 份核验报告')
            stream, size = opened.enter_context(read_stable_file(path, CHANGED))
            source, verdict, counts, skips, details = read_verification(ctx, stream, size)
            reports.append(dict(report=index, source=source, verdict=verdict, counts=counts, **skips))
            totals.update(counts)
            receiver_skips += skips['receiver_skipped_special']
            if skips['source_skipped_special'] is None:
                unknown_sources += 1
            else:
                source_skips += skips['source_skipped_special']
            for row in details:
                ctx.check()
                if row['status'] in categories:
                    budget.add(report=index, path=row['path'], status=row['status'])
    skips = skip_counts(None if unknown_sources else source_skips, receiver_skips)
    verdict = verification_verdict(any(totals[key] for key in RESULT_COUNTS[1:]), skips['skipped_special'])
    scope = '仅整理已有报告，按报告累计，未重新读取原件；不校验来源或签名。跳过特殊项分源端和接收端计次，不去重。'
    if unknown_sources:
        scope += '旧报告或旧清单未记录源端跳过数，源端及合计为未知（null），已知源端小计仅含有记录的报告。'
    filtered = sum(totals[k] for k in categories)
    label = VERDICTS[verdict]
    payload = dict(version=1, verdict=verdict, summary=label, counts=dict(totals), reports=reports,
                   filter=selection, relative_paths_included=bool(categories), **skips,
                   unknown_source_reports=unknown_sources, known_source_skipped_special=source_skips,
                   filtered_count=filtered, details=budget.rows, omitted_details=filtered - len(budget.rows),
                   scope=scope)
    if output_format == 'json':
        return report(ctx, f'交付核验汇总-{label}.json', payload)
    path = ctx.path(f'交付核验汇总-{label}.txt')
    path.write_text(render_text(payload), encoding='utf-8')
    return [path]
