"""Rebuild plain body text, never rewrite or redistribute an Office container."""
import json

from .core import param, tool, truth
from .office_sandbox import extract_body
from .privacystudio import SENSITIVE_NUMBERS
from .sheet_redaction import _redact_text


@tool('privacy.office_copy', '隐私', 'Office 正文脱敏为纯文本', [
    param('terms', '需要遮盖的原文，用 | 分隔', ''),
    param('numbers', '遮盖匹配的手机号、身份证号和车牌', 'true', 'bool'),
    param('preview', '仅生成统计报告，不导出正文', 'true', 'bool'),
], maximum=1, description='提取 DOCX 正文、XLSX 表格或 PPTX 幻灯片的常用文本。丢弃格式、公式、备注和附件，只生成统计或另存 TXT。无法识别所有隐藏样式，分享前逐行检查。')
def office_copy(ctx, inputs, params):
    terms = params['terms']
    if not isinstance(terms, str) or len(terms) > 4000:
        raise ValueError('遮盖词总长度最多 4000 字符')
    words = {w.strip() for w in terms.split('|') if w.strip()}
    if len(words) > 40:
        raise ValueError('最多输入 40 个遮盖词')
    patterns = [pattern for _, pattern in SENSITIVE_NUMBERS] if truth(params['numbers']) else []
    if not words and not patterns:
        raise ValueError('请填写遮盖词或启用号码匹配')
    preview = truth(params['preview'])
    ctx.tick(0, 2, '检查文档并提取正文')
    stats, blocks = extract_body(ctx, inputs[0])
    ctx.tick(1, 2, '按段落和单元格检查遮盖范围')
    changed = 0
    output = []
    for text in blocks:
        ctx.check()
        result = _redact_text(text, patterns, words)
        changed += int(result != text)
        if not preview:
            output.append(result)
    if not preview and not output:
        raise ValueError('未找到支持的正文，请改用仅报告模式查看排除范围')
    report = ctx.path('office-redaction-report.json')
    report.write_text(json.dumps(dict(preview=preview, blocks=len(blocks), changed_blocks=changed,
                                      sections=stats.pop('sections'), skipped=stats), indent=2), encoding='utf-8')
    if preview:
        return [report]
    target = ctx.path('脱敏正文.txt')
    target.write_text('\n'.join(output) + '\n', encoding='utf-8')
    return [target, report]
