"""Opt-in independent transactions. Aggregate tools and workflow node semantics never enter here."""
import shutil

from .protocol import EngineFailed, InvalidRequest, MissingDependency, error_code
from .task_feedback import safe_failure

MAX_ITEMS = 2048
# Each entry takes one ordinary file; output bytes do not depend on neighbouring
# inputs or batch position. Sensitive/path/compound/review tasks are not opted in.
INDEPENDENT_TOOLS = frozenset("""
    data.json data.convert data.csv_json data.json_csv text.encoding text.clean
    image.convert image.compress image.resize image.transform image.crop image.denoise
    image.animation image.heic pdf.compress pdf.text pdf.render pdf.number pdf.crop
    video.convert video.compress video.trim video.gif video.snapshot video.frames video.remux
    audio.convert audio.trim audio.volume audio.denoise audio.center_cut
    subtitle.convert subtitle.shift subtitle.transcript doc.pdf doc.office_convert
    image.ocr image.chroma_key pdf.ocr pdf.compress_target pdf.docx pdf.visual_docx
    pdf.annotations_markdown video.contact_sheet privacy.image_clean privacy.image_redact privacy.doc_metadata
""".split())
_RANGED_MEDIA = frozenset(('audio.trim', 'video.trim', 'video.gif', 'video.snapshot'))


class AllFilesFailed(ValueError):
    def __init__(self, batch):
        self.batch = batch
        first = batch['failures'][0]
        super().__init__(f"成功 0 项，失败 {batch['failed']} 项。第 {first['index'] + 1} 项：{first['message']}")


def validate_request_shape(req, spec):
    if 'independent_batch' not in req:
        return False
    params = req.get('params', {})
    count = len(req['inputs'])
    maximum = spec[0]['maximum'] if spec else 0
    if (req['independent_batch'] is not True or not spec or req.get('tool') not in INDEPENDENT_TOOLS
            or not 2 <= count <= min(MAX_ITEMS, maximum or MAX_ITEMS)
            or not isinstance(params, dict) or params.get('retry_sources', '') != ''):
        raise InvalidRequest('此工具、参数或数量不支持逐文件批处理；请检查输入数量及处理模式')
    return True


def validated_parameters(spec, params):
    # Check the options shared by all files once, rather than enqueueing a
    # per-file failure for an invalid codec, numeric range, or unknown option.
    from .tool_preflight import Rejected, parameters
    try:
        return parameters(spec, params)
    except Rejected as exc:
        raise InvalidRequest(str(exc)) from None


def row_name(value):
    if not isinstance(value, str):
        return ''
    return ''.join(c for c in value.replace('\\', '/').rsplit('/', 1)[-1] if c.isprintable())[:128]


def rolled_back(total, failures):
    return dict(total=total, succeeded=0, failed=len(failures), cancelled=True,
                uncommitted=total-len(failures), failures=failures)


def failure_row(exc, raw, index, item_dir, params):
    name = row_name(raw)
    safe = safe_failure(exc, dict(inputs=[raw] if isinstance(raw, str) else [], output=str(item_dir), params=params))
    reason = safe['reason']
    # These parsers include the raw field name/time-code in their legacy
    # exception. Keep structural context without saving a fragment of a private
    # document in the JSONL or release ledger.
    if reason.startswith('字段重复：'):
        reason = '结构化文档存在重复字段，请核对字段名。'
    elif '无效时间码' in reason:
        reason = reason.partition('无效时间码')[0] + '无效字幕时间码，请核对起止时间格式。'
    return dict(index=index, name=name, code=safe['code'], message=reason[:260])


def media_failure(error, tool_id, source, params, item_ctx):
    if tool_id in _RANGED_MEDIA and isinstance(error, EngineFailed):
        # FFmpeg refuses empty output. For *failed* clips, check whether the
        # actual input and the shared time range explain the failed invocation.
        # No extra probe on success, no logs or clipboard data in the result.
        from .preflight_media import Rejected, inspect_document
        try:
            inspect_document(tool_id, source, params, context=item_ctx)
        except Rejected as exc:
            return exc
        except (EngineFailed, MissingDependency, ImportError, OSError, ValueError):
            pass  # an inconclusive probe cannot replace the real diagnosis
    return error


def run(ctx, raw_inputs, params, tool_id, validate_path, invoke):
    from .core import Cancelled, Context
    failures, outputs = [], []
    total = len(raw_inputs)
    try:
        for index, raw in enumerate(raw_inputs):
            ctx.tick(index, total, f'正在处理第 {index + 1}/{total} 项')
            item_dir = ctx.root / f'{index + 1:04d}'
            item_dir.mkdir()
            source = item_ctx = None
            try:
                if isinstance(raw, str):
                    raw.encode('utf-8')  # incompatible paths must not break the final JSONL response
                source = validate_path(raw)
                if not source.is_file():
                    raise ValueError('逐文件处理只接受普通文件')
                def progress(event, current, total, message):
                    ctx.tick(index + (max(0, min(1, current / total)) if total else 0), len(raw_inputs),
                             f'正在处理第 {index + 1}/{len(raw_inputs)} 项')
                item_ctx = Context(item_dir, ctx.cancel, progress)
                made = invoke(tool_id, [source], params, item_ctx)
                outputs.extend(made)
                ctx.result_details.update(item_ctx.result_details)
            except (Cancelled, MemoryError):
                raise
            except Exception as exc:
                # A shared disk failure cannot be made safe by continuing writes.
                if error_code(exc) == 'insufficient_space':
                    raise
                if source is not None and item_ctx is not None:
                    exc = media_failure(exc, tool_id, source, params, item_ctx)
                shutil.rmtree(item_dir)  # cleanup failure must abort the whole transaction
                failures.append(failure_row(exc, raw, index, item_dir, params))
            ctx.check()
    except Cancelled as error:
        error.omnora_batch_rollback = rolled_back(total, failures)
        raise
    batch = dict(total=total, succeeded=total - len(failures), failed=len(failures), failures=failures)
    if not outputs:
        raise AllFilesFailed(batch)
    return outputs, batch
