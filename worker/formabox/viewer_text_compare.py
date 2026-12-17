"""An exact, bounded line comparison of two explicitly selected local source files.

Only registered viewer text types are inputs. Source is never interpreted as
markup, a table, a patch to apply or executable code. The result is a transient
projection; no path, task, cache or output file is created.
"""

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path

from .core import display_path
from .document_viewer import _FILENAMES, _SUFFIXES, _local_file
from .file_snapshot import file_stamp, read_stable_file
from .viewer_encoding import TextEncodingError, decode_text


MAX_FILE_BYTES = 512 * 1024
MAX_LINES = 4000
MAX_ROWS = 600
MAX_HUNKS = 64
MAX_LINE_CHARS = 512
CONTEXT = 3
_CHANGED = '文件在比较期间发生变化，请重新比较。'
_SIDES = ('左侧文件', '右侧文件')


def _is_source(path):
    return (_SUFFIXES.get(path.suffix.lower()) or _FILENAMES.get(path.name.casefold())) == 'text'


def _paths(request):
    invalid = '请选择两个不同的已打开本机文本文件。'
    if not isinstance(request, dict) or set(request) - {'paths', 'protocol_version'}:
        raise ValueError('文本比较请求含不支持的字段。')
    inputs = request.get('paths')
    if (not isinstance(inputs, list) or len(inputs) != 2 or
            any(not isinstance(value, str) or not value or len(value) > 32767 for value in inputs) or
            inputs[0] == inputs[1]):
        raise ValueError(invalid)

    # Admit both inputs before reading either file body. Reapply the registry
    # check to the validated path as well as its initial spelling.
    sources = []
    for value, side in zip(inputs, _SIDES):
        path = Path(value)
        if not path.is_absolute() or value.replace('\\', '/').startswith('//'):
            raise ValueError(invalid)
        if not _is_source(path):
            raise ValueError(f'{side}不是可比较的已注册文本格式。')
        try:
            actual, info = _local_file(value)
        except (ValueError, OSError, RuntimeError):
            raise ValueError(f'{side}不存在、无法访问或不是可读取的本机普通文件。') from None
        if not _is_source(actual):
            raise ValueError(f'{side}不是可比较的已注册文本格式。')
        if info.st_size > MAX_FILE_BYTES:
            raise ValueError(f'{side}超过 512 KiB，未进行比较。')
        sources.append((value, actual, info))

    _, left, left_info = sources[0]
    _, right, right_info = sources[1]
    if left == right or (left_info.st_ino and os.path.samestat(left_info, right_info)):
        raise ValueError(invalid)
    return tuple(sources)


def _revalidate(path):
    # The reader may use an extended Windows path; local policy is defined on
    # its ordinary absolute spelling (mapped drives and links are rejected).
    return _local_file(str(display_path(Path(path))))


@dataclass(frozen=True)
class _Text:
    decoded: str
    lines: tuple[str, ...]
    meta: dict
    digest: bytes


def _read_bytes(source, error):
    _, path, info = source
    try:
        with read_stable_file(path, _CHANGED, expected=info, validate=_revalidate) as (stream, size):
            if size > MAX_FILE_BYTES:
                raise ValueError(_CHANGED)
            raw = stream.read(size + 1)
            if len(raw) != size:
                raise ValueError(_CHANGED)
    except ValueError:
        raise ValueError(_CHANGED) from None
    except (OSError, RuntimeError):
        raise ValueError(error) from None
    return raw


def _decode(source, side):
    raw = _read_bytes(source, f'{side}已移动、无法读取或正被占用。')
    try:
        # An ASCII-only PDF can otherwise survive even strict text decoding
        # when given a false text suffix. Do not try a binary fallback.
        if raw.startswith((b'%PDF-', b'PK\x03\x04', b'%!PS-Adobe-', b'\x89PNG\r\n\x1a\n')):
            raise TextEncodingError()
        decoded, encoding = decode_text(raw)
    except TextEncodingError:
        raise ValueError(f'{side}包含二进制内容或无法用自动编码读取。') from None
    crlf = decoded.count('\r\n')
    endings = dict(crlf=crlf, lf=decoded.count('\n') - crlf, cr=decoded.count('\r') - crlf)
    final = decoded.endswith(('\r', '\n'))
    count = sum(endings.values()) + int(bool(decoded) and not final)
    if count > MAX_LINES:
        raise ValueError(f'{side}超过 4000 行，未进行比较。')
    if count:
        # splitlines() treats other Unicode controls as delimiters; comparison
        # normalizes only CRLF/CR and otherwise retains the literal characters.
        lines = decoded.replace('\r\n', '\n').replace('\r', '\n').split('\n', count - int(not final))
        if final:
            lines.pop()
    else:
        lines = []
    return _Text(decoded, tuple(lines), dict(encoding=encoding.codec, encodingLabel=encoding.label,
                                             lineCount=count, finalNewline=final, newlineCounts=endings),
                 hashlib.sha256(raw).digest())


def _check_pair(sources, documents):
    # The first file may have changed while reading the second or computing the
    # comparison. A second bounded read of both accounts for an in-place edit
    # with restored mtime on filesystems that lack a reliable change time.
    # This is still a snapshot, not a lock against a concurrent writer.
    for source, document in zip(sources, documents):
        if hashlib.sha256(_read_bytes(source, _CHANGED)).digest() != document.digest:
            raise ValueError(_CHANGED)
    for value, path, info in sources:
        try:
            current, after = _local_file(value)
        except (OSError, RuntimeError, ValueError):
            raise ValueError(_CHANGED) from None
        if current != path or file_stamp(info) != file_stamp(after):
            raise ValueError(_CHANGED)


def _matches(left, right):
    """Recover an exact longest common subsequence, including repeated lines.

    DP row i encodes the unit horizontal increments of LCS(i,j) as bits.
    A subtract-and-mask update computes those increments in parallel. The
    trace has at most 4001 rows of 4000 bits each (plus small Python overhead);
    each input line performs bounded-width integer operations. No heuristic
    drops an often-repeated line or degrades the edit to an approximate one.
    """
    prefix = 0
    left_end, right_end = len(left), len(right)
    while prefix < min(left_end, right_end) and left[prefix] == right[prefix]:
        prefix += 1
    # Equal ends are always safe LCS anchors, and retain local placement when
    # an identical line occurs hundreds of times throughout the document.
    while left_end > prefix and right_end > prefix and left[left_end - 1] == right[right_end - 1]:
        left_end -= 1
        right_end -= 1
    sequence = [(i, i) for i in range(prefix)]
    sequence.extend((a + prefix, b + prefix)
                    for a, b in _middle_matches(left[prefix:left_end], right[prefix:right_end]))
    sequence.extend(zip(range(left_end, len(left)), range(right_end, len(right))))
    return sequence


def _middle_matches(left, right):
    if not left or not right:
        return []
    masks = {}
    for j, line in enumerate(right):
        masks[line] = masks.get(line, 0) | (1 << j)
    trace = [0]
    row = 0
    for line in left:
        candidates = masks.get(line, 0) | row
        row = candidates & ~(candidates - ((row << 1) | 1))
        trace.append(row)

    i, j = len(left), len(right)
    sequence = []
    while i and j:
        if left[i - 1] == right[j - 1]:
            sequence.append((i - 1, j - 1))
            i -= 1
            j -= 1
        elif not ((trace[i] >> (j - 1)) & 1):
            # The value did not increase from LCS(i, j-1); move left on ties.
            j -= 1
        else:
            # At unequal last lines the recurrence is max(up, left).
            i -= 1
    sequence.reverse()
    return sequence


def _opcodes(left, right, matches):
    # Half-open internal spans. Only a literal matched line gets an equal tag;
    # delete/insert blocks are never arbitrarily paired as replacement rows.
    changes = []

    def add(kind, i, end, j, stop):
        if i == end and j == stop:
            return
        if changes and changes[-1][0] == kind:
            _, i, _, j, _ = changes.pop()
        changes.append((kind, i, end, j, stop))

    i, j = 0, 0
    for old, new in matches:
        add('delete', i, old, j, j)
        add('insert', old, old, j, new)
        add('equal', old, old + 1, new, new + 1)
        i, j = old + 1, new + 1
    add('delete', i, len(left), j, j)
    add('insert', len(left), len(left), j, len(right))
    return changes


def _groups(changes):
    """Unified hunks, without manufacturing an all-context hunk for equality."""
    if not any(code[0] != 'equal' for code in changes):
        return
    group = []
    for slot, (kind, i, end, j, stop) in enumerate(changes):
        if kind != 'equal':
            group.append((kind, i, end, j, stop))
        elif slot == 0:
            take = min(end - i, CONTEXT)
            group.append((kind, end - take, end, stop - take, stop))
        elif slot == len(changes) - 1:
            take = min(end - i, CONTEXT)
            group.append((kind, i, i + take, j, j + take))
        elif end - i > 2 * CONTEXT:
            group.append((kind, i, i + CONTEXT, j, j + CONTEXT))
            yield group
            group = [(kind, end - CONTEXT, end, stop - CONTEXT, stop)]
        else:
            group.append((kind, i, end, j, stop))
    if group:
        yield group


def _visible_rows(left, right, groups):
    total = sum(max(end - i, stop - j) for group in groups for _, i, end, j, stop in group)
    rows = []
    data_rows = 0
    clipped = False
    previous = None

    for hunk, group in enumerate(groups[:MAX_HUNKS], 1):
        if len(rows) + int(previous is not None) >= MAX_ROWS:
            break  # A gap is useful only if at least one following row fits.
        if previous is not None:
            _, i, _, j, _ = group[0]
            rows.append(dict(kind='gap', oldLine=0, newLine=0, text='', clipped=False, hunk=hunk,
                             skippedOld=i - previous[0], skippedNew=j - previous[1]))
        for kind, i, end, j, stop in group:
            for step in range(min(max(end - i, stop - j), MAX_ROWS - len(rows))):
                old = i + step + 1 if kind != 'insert' else 0
                new = j + step + 1 if kind != 'delete' else 0
                line = left[old - 1] if old else right[new - 1]
                cut = len(line) > MAX_LINE_CHARS
                clipped |= cut
                rows.append(dict(kind=kind, oldLine=old, newLine=new, text=line[:MAX_LINE_CHARS],
                                 clipped=cut, hunk=hunk))
                data_rows += 1
            if len(rows) == MAX_ROWS:
                break
        _, _, end, _, stop = group[-1]
        previous = end, stop
    return rows, total - data_rows, clipped


def compare_text(request):
    """Compare entire admitted texts, displaying only bounded context and rows."""
    sources = _paths(request)
    a, b = (_decode(source, side) for source, side in zip(sources, _SIDES))
    matched = _matches(a.lines, b.lines)
    groups = list(_groups(_opcodes(a.lines, b.lines, matched)))
    rows, omitted, clipped = _visible_rows(a.lines, b.lines, groups)
    _check_pair(sources, (a, b))
    all_lines_equal = len(matched) == len(a.lines) == len(b.lines)
    return dict(kind='raw-text-lines', schemaVersion=1, left=a.meta, right=b.meta,
                sameNormalizedText=all_lines_equal and a.meta['finalNewline'] == b.meta['finalNewline'],
                sameDecodedText=a.decoded == b.decoded,
                added=len(b.lines) - len(matched), removed=len(a.lines) - len(matched),
                rows=rows, totalHunks=len(groups), omittedRows=omitted, limited=bool(omitted or clipped))
