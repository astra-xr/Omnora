"""Non-mutating SRT / VTT readability audit, including malformed empty cues."""
import json
import unicodedata
from .core import extended_path, integer, number, param, tool
from .subtitles import MAX_FILE_BYTES, TIMING, convert_text, parse_time, text_blocks


def readable_count(text):
    return sum(not c.isspace() and unicodedata.category(c)[0] not in ('C','M')
               for c in convert_text(text, 'txt'))


@tool('subtitle.audit_health','字幕','字幕健康检查',[
    param('max_cps','最大可读字符 / 秒','20','number'),
    param('min_duration_ms','最短显示时长（毫秒，0 关闭）','0','number'),
    param('max_duration_ms','最长显示时长（毫秒，0 关闭）','0','number'),
    param('min_gap_ms','最小相邻间隔（毫秒，0 关闭）','0','number'),
],maximum=12,description='只读审计 SRT / WebVTT。检查空字幕、重叠、倒序和阅读速度，也可检查显示时长及字幕间隔。')
def audit_subtitles(ctx, inputs, params):
    limit=number(params,'max_cps',1,100)
    timing_limits = {key: integer(params, key, 0, 600_000) if key in params else 0
                     for key in ('min_duration_ms','max_duration_ms','min_gap_ms')}
    min_duration, max_duration, min_gap = timing_limits.values()
    if min_duration and max_duration and min_duration > max_duration:
        raise ValueError('最短显示时长不能大于最长显示时长')
    reports=[]
    for path in inputs:
        kind=path.suffix.lower()[1:]
        if kind not in ('srt','vtt') or not path.is_file():
            raise ValueError('请选择 SRT 或 WebVTT 文件')
        with extended_path(path).open('rb') as file:
            data=file.read(MAX_FILE_BYTES+1)
        if len(data)>MAX_FILE_BYTES: raise ValueError('字幕文件不能超过 8 MiB')
        coding='utf-16' if data.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig'
        text=data.decode(coding).replace('\r\n','\n').replace('\r','\n')
        if '\0' in text: raise ValueError('字幕包含空字符')
        blocks=iter(text_blocks(text))
        if kind=='vtt':
            line,header=next(blocks,(0,()))
            if line!=1 or header[0].split()[0]!='WEBVTT':
                raise ValueError('WebVTT 缺少文件头')
        issues=[]
        cue_count=0
        valid_intervals=[]
        previous_start=None
        for line,block in blocks:
            ctx.check()
            if kind=='vtt' and (block[0]=='NOTE' or block[0].startswith(('NOTE ','NOTE\t')) or block[0] in ('STYLE','REGION')):
                continue
            cue_count+=1
            if cue_count>50_000: raise ValueError('单份字幕最多 50,000 条')
            at=0 if '-->' in block[0] else 1
            timing=block[at] if len(block)>at else ''
            found=TIMING.fullmatch(timing.strip())
            record={'cue':cue_count,'line':line+at,'timing':timing}
            def issue(code,**fields):
                issues.append(dict(record,code=code,**fields))
            if not found:
                issue('invalid_timing')
                continue
            try:
                start,stop=(parse_time(value,kind) for value in found.groups()[:2])
            except ValueError:
                issue('invalid_timing')
                continue
            if previous_start is not None and start<previous_start:
                issue('backward_order')
            previous_start=start
            chars=readable_count('\n'.join(block[at+1:]))
            if not chars: issue('empty')
            if stop<=start:
                issue('nonpositive_duration')
                continue
            duration = stop - start
            if min_duration and duration < min_duration:
                issue('duration_too_short', duration_ms=duration)
            if max_duration and duration > max_duration:
                issue('duration_too_long', duration_ms=duration)
            valid_intervals.append((start,stop,record))
            rate=1000*chars/duration
            if rate>limit:
                issue('reading_speed',chars=chars,chars_per_second=round(rate,3))
        # Sorted chronological sweep catches overlaps even in a badly reordered source.
        active_end=-1
        active_cue=None
        for start,end,record in sorted(valid_intervals,key=lambda x:(x[0],x[2]['cue'])):
            ctx.check()
            if start<active_end:
                issues.append(dict(record,code='overlap',with_cue=active_cue,overlap_ms=min(end,active_end)-start))
            elif active_cue is not None and min_gap and start - active_end < min_gap:
                issues.append(dict(record,code='gap_too_short',with_cue=active_cue,gap_ms=start-active_end))
            if end>active_end:
                active_end, active_cue=end,record['cue']
        counts={}
        for item in issues:
            counts[item['code']]=counts.get(item['code'],0)+1
        reports.append(dict(file=path.name,cues=cue_count,counts=counts,issues=sorted(issues,key=lambda x:x['cue'])))
    output=ctx.path('字幕健康报告.json')
    with output.open('x',encoding='utf-8') as report:
        result = {'max_chars_per_second': limit, 'files': reports}
        if any(timing_limits.values()):
            result['timing_limits_ms'] = timing_limits
        json.dump(result,report,ensure_ascii=False,indent=2)
    return [output]
