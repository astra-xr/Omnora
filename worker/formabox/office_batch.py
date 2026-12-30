"""Office input policy and file-free progress/diagnostics shared by the two entry points."""
import errno
import re
import stat

from .protocol import EngineFailed, error_code


_TEXT = frozenset({'doc', 'docx', 'odt', 'rtf'})
_SHEET = frozenset({'xls', 'xlsx', 'ods'})
_SLIDES = frozenset({'ppt', 'pptx', 'odp'})
OFFICE_GROUPS = {
    'docx': _TEXT, 'odt': _TEXT,
    'xlsx': _SHEET, 'ods': _SHEET,
    'pptx': _SLIDES, 'odp': _SLIDES,
}
PDF_SUFFIXES = frozenset('.' + ext for ext in _TEXT | _SHEET | _SLIDES)

PREPARE = '准备临时目录'
READ = '读取原件'
INSPECT = '文档安全检查'
CONVERT = '引擎转换'
VERIFY = '核验并保存结果'
CLEANUP = '清理临时副本'
EMPTY_INPUT = '输入文件为 0 字节，请确认原件已保存完整'


def position(index, total):
    return f'Office 第 {index + 1}/{total} 份' if total > 1 else 'Office'


def check_office_inputs(ctx, inputs, target):
    """Reject obvious batch mistakes before starting even the first conversion."""
    for index, path in enumerate(inputs):
        ctx.check()
        label = position(index, len(inputs))
        suffix = path.suffix.lower()
        if target == 'pdf':
            if suffix not in PDF_SUFFIXES:
                raise ValueError(f'{label} · 输入检查：不支持该文档格式')
        elif suffix.removeprefix('.') not in OFFICE_GROUPS[target]:
            raise ValueError(f'{label} · 输入检查：与 {target.upper()} 不是同一文档类别')
        try:
            info = path.stat()
        except OSError as error:
            raise office_failure(label, READ, error) from None
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(f'{label} · 输入检查：请选择普通文件而不是文件夹')
        if not info.st_size:
            raise ValueError(f'{label} · 输入检查：{EMPTY_INPUT}')


def office_failure(label, phase, error):
    """Keep protocol categories, not OS paths, process output or arbitrary filenames."""
    prefix = f'{label} · {phase}：'
    if isinstance(error, OSError):
        if error_code(error) == 'insufficient_space':
            # The CLI maps this code to its own disk-space advice.
            return OSError(errno.ENOSPC, prefix + '磁盘空间不足或已达到配额')
        if isinstance(error, TimeoutError):
            return TimeoutError(prefix + '操作超时，请单独重试这一份')
        reason = {
            PREPARE: '请检查系统临时目录是否可写',
            READ: '请检查原件是否已移动、被占用或不可读，以及临时目录是否可写',
            INSPECT: '无法读取临时文档，请重试',
            CONVERT: '请在引擎设置中检查 LibreOffice 是否可运行',
            VERIFY: '请检查暂存文件和输出目录是否可读写',
            CLEANUP: '请检查系统临时目录是否可清理',
        }[phase]
        return type(error)(prefix + reason)
    if isinstance(error, ValueError):
        if phase == READ:
            reason = EMPTY_INPUT if str(error) == EMPTY_INPUT else '输入不是普通文件，或在复制期间已变化，请重新选择'
        else:
            reason = '请检查文档名及路径是否有效'
        return ValueError(prefix + reason)
    if phase == CONVERT:
        # Context.run embeds a tail of stdout/stderr. Retain only its numeric status.
        code = re.match(r'外部工具失败 \((-?\d{1,10})\):', str(error))
        status = f'（退出码 {code[1]}）' if code else ''
        return EngineFailed(prefix + f'LibreOffice 转换失败{status}，请检查引擎及原件能否正常打开')
    if isinstance(error, EngineFailed) and phase in (INSPECT, VERIFY, CLEANUP):
        # These messages are authored by our own format checks and cleanup code.
        return EngineFailed(prefix + str(error))
    return RuntimeError(prefix + '处理失败，请单独重试这一份')
