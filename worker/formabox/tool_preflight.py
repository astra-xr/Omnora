"""Admission for a selected tool / linear recipe. Never writes a task, source or destination.

Reading optional content headers is time/size limited. Passing is not a guarantee:
the worker rechecks inputs and owns output transaction safety.
"""
import math
import os
import shutil
import stat
import time
from pathlib import Path
from .core import TOOLS, checked_path, display_path, integer, number, register_tools
from .input_contract import contracts
from .preflight_media import IMAGE_INPUTS, PDF_INPUTS, Rejected, inspect_document
from .preflight_numeric import BOUNDS
from .protocol import error_code

INPUT_HINT = '请重新选择可读取的原文件；若正被独占使用，请先关闭占用程序。'
OUTPUT_HINT = '请选择本机可写的文件夹；不要选择文件、输入文件夹内部或只读磁盘。'
NUMBER_HINT = '请修改此参数后重新执行。'


def denial(exc, index=None, step=None):
    if isinstance(exc,Rejected):
        field, reason, suggestion, code = exc.field, str(exc), exc.suggestion, exc.code
    else:
        code=error_code(exc)
        reason={'file_not_found':'输入不存在或已移动。','permission_denied':'无法读取输入：权限不足或文件被独占。',
                'insufficient_space':'磁盘空间不足或配额已用完。','missing_dependency':'所需读取组件不可用。'}.get(code,'无法安全读取选定输入。')
        field,suggestion='inputs',INPUT_HINT
    context=(f'第 {step+1} 步：' if step is not None else '') + (f'第 {index+1} 项：' if index is not None else '')
    return dict(error=context+reason,field=field,code=code,suggestion=suggestion)


def parameters(spec,provided):
    if not isinstance(provided,dict): raise Rejected('params','参数必须为键值对象。',NUMBER_HINT)
    fields={f['key']:f for f in spec['params']}
    if set(provided)-set(fields):
        raise Rejected('params','当前版本不支持部分传入参数。','请重新打开工具，从当前参数面板选择。')
    p={key:f['default'] for key,f in fields.items()} | provided
    for key,f in fields.items():
        value=p[key]
        if f['kind']=='choice' and not any(str(value).casefold()==str(c).casefold() for c in f['choices']):
            raise Rejected(key, f'{f["label"]}不支持所选值。','请选择：'+'、'.join(map(str,f['choices']))+'。')
        if f['kind']=='bool' and str(value).lower() not in ('true','false','1','0','yes','no','on','off',''):
            raise Rejected(key,f'{f["label"]}需要是开或关。','请重新选择此开关。')
        if f['kind']=='number':
            bounds=BOUNDS.get(spec['id'],{}).get(key)
            # Modes whose numeric controls can be inactive are intentionally not rejected.
            if key in {'digits','start'} and spec['id']=='file.rename' and p.get('mode')!='number': continue
            if spec['id']=='audio.silence' and key=='keep' and p.get('mode')!='缩短选中': continue
            if spec['id']=='image.id_photo' and key in ('width_mm','height_mm') and p.get('size')!='自定义': continue
            if spec['id']=='pdf.insert_separators' and key=='every_pages' and p.get('mode')!='interval': continue
            try:
                if isinstance(value,bool): raise ValueError()
                if bounds:
                    kind,lo,hi=bounds
                    (integer if kind=='integer' else number)(p,key,lo,hi)
                elif not math.isfinite(float(value)):
                    raise ValueError()
            except (TypeError,ValueError,OverflowError):
                if bounds:
                    kind,lo,hi=bounds; expected=f'{lo:g}–{hi:g} 范围内的'+('整数' if kind=='integer' else '数字')
                else: expected='有限数字'
                raise Rejected(key,f'{f["label"]}需要填写{expected}。',NUMBER_HINT) from None
    tool=spec['id']
    if tool=='audio.convert':
        fmt=str(p['format']).casefold()
        if fmt=='opus' and str(p['sample_rate']) not in ('0','16000','48000'):
            raise Rejected('sample_rate','Opus 不支持所选采样率。','请选自动、16000 或 48000 Hz。')
        if fmt=='mp3' and str(p['sample_rate'])=='96000':
            raise Rejected('sample_rate','MP3 不支持 96000 Hz。','请选自动或较低采样率。')
    if tool=='image.resize' and int(p['width'])*int(p['height'])>80_000_000:
        raise Rejected('width','指定宽高乘积超过 8000 万像素。','请减小宽度或高度。')
    if tool=='image.resolution_audit':
        for axis in ('width','height'):
            lo,hi=int(p['min_'+axis]),int(p['max_'+axis])
            if hi and lo>hi: raise Rejected('min_'+axis,'最小尺寸不能超过最大尺寸。','调整上下限，或将不限制的一端设为 0。')
    if tool=='subtitle.audit_health':
        lo,hi=int(p['min_duration_ms']),int(p['max_duration_ms'])
        if lo and hi and lo>hi: raise Rejected('min_duration_ms','最短显示时长不能大于最长显示时长。',NUMBER_HINT)
    if tool=='subtitle.clip_range':
        from .subtitle_clip import parse_boundary
        values=[]
        for field, label in (('start','开始时间'),('end','结束时间')):
            try: values.append(parse_boundary(p[field],label))
            except ValueError as exc: raise Rejected(field,str(exc),'请使用秒数或 HH:MM:SS.mmm。') from exc
        if values[1]<=values[0]: raise Rejected('end','结束时间须晚于开始时间。',NUMBER_HINT)
    if tool=='pdf.encrypt' and not p['password']:
        raise Rejected('password','打开密码不能为空。','请在密码栏输入新密码。')
    return p


def destination(raw):
    out=Path(raw).expanduser() if isinstance(raw,str) and raw.strip() else None
    if not out or not out.is_absolute(): raise Rejected('output','请选择明确的输出目录。',OUTPUT_HINT)
    if str(out).replace('\\','/').casefold().startswith(('//?/unc/','//')):
        return None,dict(directoryKnown=False,freeKnown=False,estimateKnown=False,warning='网络目录未探测；运行时才校验访问权限')
    try:
        out=checked_path(raw,allow_missing=True)
        anchor=out
        while not anchor.exists() and anchor.parent!=anchor: anchor=anchor.parent
        if not anchor.is_dir() or not os.access(anchor,os.W_OK|os.X_OK): raise PermissionError()
    except (ValueError,OSError) as exc:
        raise Rejected('output','输出位置或现有父目录不可写，或所选路径不是普通目录。',OUTPUT_HINT,'permission_denied') from exc
    d=dict(directoryKnown=True,directoryExists=out.is_dir(),freeKnown=False)
    try: d.update(freeKnown=True,freeBytes=shutil.disk_usage(anchor).free)
    except OSError: pass
    if d.get('freeKnown') and d['freeBytes']==0:
        raise Rejected('output','输出磁盘没有可用空间。','请释放空间或更换输出目录。','insufficient_space')
    return out,d


def parallel_merge_checks():
    from .pdf_sandbox import packaged_broker
    from .workflow import branch_capacity
    return branch_capacity() >= 2 and packaged_broker() is not None


def inspect_merge_pair(pending, params):
    """One read-only AppContainer per document. Report errors in input order."""
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks = [(index, pool.submit(inspect_document, 'pdf.merge', path, params))
                 for index, path in pending]
        for index, future in tasks:
            try:
                if future.result():
                    raise RuntimeError('PDF preflight incomplete')
            except (Rejected, OSError, ValueError, RuntimeError) as exc:
                return denial(exc, index)
    return None


def inspect_request(request,availability=None):
    register_tools()
    steps=request.get('steps'); paths=request.get('inputs')
    if not isinstance(paths,list) or not isinstance(steps,list) or not 1<=len(steps)<=32:
        return denial(Rejected('inputs','需要明确的输入列表和 1–32 个工具步骤。','请重新选择工具和输入。'))
    prepared=[]
    try: out,status=destination(request.get('output'))
    except Rejected as exc: return denial(exc)
    for index,step in enumerate(steps):
        try:
            if not isinstance(step,dict) or not isinstance(step.get('tool'),str) or step['tool'] not in TOOLS:
                raise Rejected('tool','找不到此工具。','请从当前工具列表重新选择。')
            spec=TOOLS[step['tool']][0]; p=parameters(spec,step.get('params',{})); prepared.append((spec,p))
            if availability:
                missing=[e for e in spec['engines'] if not availability.get(e,False)]
                if missing: raise Rejected('engines','缺少引擎：'+'、'.join(missing),'请在设置中的引擎管理检查安装或路径。','missing_dependency')
        except Rejected as exc: return denial(exc,step=index if len(steps)>1 else None)
    spec,p=prepared[0]; tool=spec['id']; n=len(paths); maximum=spec['maximum']; lo=spec['minimum']
    if n<lo or (maximum and n>maximum):
        need=f'{lo}–{maximum} 项' if maximum and lo!=maximum else f'{lo} 项' if maximum else f'至少 {lo} 项'
        return denial(Rejected('inputs',f'此工具需要{need}输入，当前为 {n} 项。','请添加或移除文件后重试。'))
    contract=contracts().get(tool,{})
    if contract.get('kind')=='none' and paths:
        return denial(Rejected('inputs','此工具不使用输入文件。','清空输入或选择文件处理工具。'))
    from .independent_batch import INDEPENDENT_TOOLS,MAX_ITEMS
    independent=(request.get('independent_batch') is True and len(steps)==1 and tool in INDEPENDENT_TOOLS
                 and 2<=n<=MAX_ITEMS and not p.get('retry_sources'))
    any_directory=False; any_file=False; estimate=n>0; total=0; failures=[]; deferred=0; scanned=0
    pending=[]
    try:
        pair_checks = tool == 'pdf.merge' and n > 1 and parallel_merge_checks()
    except (OSError, ValueError, RuntimeError) as exc:
        return denial(exc)
    begin=time.monotonic(); header_bytes=0
    for ix,raw in enumerate(paths):
        if ix>=2048 or time.monotonic()-begin>6:
            deferred+=n-ix; estimate=False; break
        try:
            if not isinstance(raw,str) or not raw.strip() or not Path(raw).expanduser().is_absolute():
                raise Rejected('inputs','输入路径无效。',INPUT_HINT)
            # Network shares may hang indefinitely on Windows; let the normal worker open them.
            if raw.replace('\\','/').startswith('//'):
                deferred+=1; estimate=False; continue
            path=checked_path(raw); info=path.stat()
            if stat.S_ISDIR(info.st_mode):
                if contract.get('kind')=='file': raise Rejected('inputs','此处需要文件，而非文件夹。',INPUT_HINT)
                if out and display_path(out).is_relative_to(display_path(path)):
                    raise Rejected('output','输出目录不能位于输入文件夹内部。',OUTPUT_HINT)
                if not os.access(path, os.R_OK|os.X_OK): raise PermissionError()
                any_directory=True; estimate=False; continue
            if not stat.S_ISREG(info.st_mode): raise Rejected('inputs','需要普通文件或目录。',INPUT_HINT)
            if contract.get('kind')=='folder': raise Rejected('inputs','此处需要文件夹，而非文件。','请选择一个文件夹。')
            if contract.get('strict') and contract.get('suffixes') and path.suffix.lower().lstrip('.') not in contract['suffixes']:
                raise Rejected('inputs','输入格式不兼容。','此工具支持：'+'、'.join(contract['suffixes'])+'。')
            any_file=True; total+=info.st_size
            # Opening, not just access(), detects many permissions and Windows sharing violations.
            with path.open('rb'): pass
            probes=(tool in PDF_INPUTS or tool in IMAGE_INPUTS or tool in ('audio.trim','audio.timeline','audio.transcribe','subtitle.extract','video.trim','video.gif','video.snapshot'))
            if not probes: continue
            if scanned>=32 or info.st_size>64*1024**2 or header_bytes+info.st_size>192*1024**2:
                deferred+=1; continue
            scanned+=1; header_bytes+=info.st_size
            if pair_checks:
                pending.append((ix,path))
                if len(pending)==2:
                    issue=inspect_merge_pair(pending,p)
                    if issue: return issue
                    pending.clear()
                continue
            if inspect_document(tool,path,p): deferred+=1
        except (Rejected,OSError,ValueError,RuntimeError) as exc:
            issue=denial(exc,ix)
            if not independent or issue['field']=='output': return issue
            failures.append(dict(index=ix, message=issue['error'], code=issue['code'], field=issue['field']))
            if len(failures)==1: first=issue
            estimate=False
    if pending:
        issue=inspect_merge_pair(pending,p)
        if issue: return issue
    failed=len(failures)
    if contract.get('one_file_one_folder') and not deferred and not (any_directory and any_file):
        return denial(Rejected('inputs','需要一份清单文件和一个文件夹。','请重新选择一份 JSON 清单与对应文件夹。'))
    if failed==n and failed:
        return dict(first,failures=failures,error=f'全部 {n} 项输入未通过检查。'+first['error'])
    warn=[status['warning']] if status.get('warning') else []
    if failed: warn.append(f'{failed} 项输入预检有问题；执行时将逐项报告，其余继续。'+first['error'])
    if deferred: warn.append(f'{deferred} 项详细检查延至执行时完成')
    if estimate and status.get('freeKnown') and total>status['freeBytes']:
        warn.append('可用空间少于输入体积；实际产物和临时空间未知')
    return dict(status,enginesKnown=availability is not None,estimateKnown=estimate,inputBytes=total,
                warning='；'.join(warn),deferred=deferred,failedInputs=failed)
