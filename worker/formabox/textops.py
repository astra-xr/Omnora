from .core import *
import csv, codecs
from contextlib import contextmanager
import logging
from .file_snapshot import file_stamp
from . import office_batch, office_sandbox
from .officefiles import copy_office_input, inspect_office_input, verify_office_format

@tool('text.encoding','文档','文本编码转换',[param('source','原编码','utf-8','choice',['utf-8','utf-8-sig','gbk','gb18030','utf-16']),param('target','目标编码','utf-8','choice',['utf-8','utf-8-sig','gbk','gb18030','utf-16'])])
def encoding(ctx,inputs,p):
    allowed=['utf-8','utf-8-sig','gbk','gb18030','utf-16']; src=choice(p,'source',allowed); dst=choice(p,'target',allowed); out=[]
    for i,f in enumerate(inputs):
        ctx.check(); dest=ctx.path(f'{i+1:04d}-{f.name}')
        decoder=codecs.getincrementaldecoder(src)()
        encoder=codecs.getincrementalencoder(dst)()
        with f.open('rb') as source, dest.open('xb') as target:
            while block:=source.read(1024**2):
                ctx.check()
                target.write(encoder.encode(decoder.decode(block)))
            target.write(encoder.encode(decoder.decode(b'',final=True),final=True))
        out.append(dest)
    return out

@tool('text.clean','文档','文本去重与空行清理',[param('dedup','删除重复行','true','bool'),param('blank','删除空白行','true','bool')])
def clean(ctx,inputs,p):
    out=[]
    for i,f in enumerate(inputs):
        seen=set(); dest=ctx.path(f'{i+1:04d}-{f.stem}.txt')
        with f.open(encoding='utf-8-sig') as a,dest.open('w',encoding='utf-8') as b:
            for line in a:
                ctx.check(); line=line.rstrip('\r\n')
                if truth(p['blank']) and not line.strip(): continue
                if truth(p['dedup']):
                    if line in seen: continue
                    seen.add(line)
                b.write(line+'\n')
        out.append(dest)
    return out

@tool('text.replace','文档','文本批量替换（字面匹配）',[param('find','查找',''),param('replace','替换为','')])
def replace(ctx,inputs,p):
    if not p['find']: raise ValueError('查找内容不能为空')
    out=[]
    for i,f in enumerate(inputs):
        ctx.check(); dest=ctx.path(f'{i+1:04d}-{f.name}'); dest.write_text(f.read_text(encoding='utf-8-sig').replace(str(p['find']),str(p['replace'])),encoding='utf-8'); out.append(dest)
    return out

@tool('text.diff','文档','文本差异对比',minimum=2,maximum=2)
def diff(ctx,inputs,p):
    import difflib
    a,b=inputs; dest=ctx.path('diff.txt')
    changes=difflib.unified_diff(a.read_text(encoding='utf-8-sig').splitlines(keepends=True),b.read_text(encoding='utf-8-sig').splitlines(keepends=True),fromfile=a.name,tofile=b.name)
    with dest.open('w',encoding='utf-8') as out:
        for line in changes:
            ctx.check()
            out.write(line if line.endswith('\n') else line+'\n\\ No newline at end of file\n')
    return [dest]

@tool('text.stats','文档','文本统计')
def stats(ctx,inputs,p):
    data=[]
    for f in inputs:
        ctx.check(); t=f.read_text(encoding='utf-8-sig'); data.append(dict(file=str(f),characters=len(t),non_whitespace=sum(not c.isspace() for c in t),whitespace_separated_tokens=len(t.split()),lines=len(t.splitlines())))
    return report(ctx,'statistics.json',data)

@tool('data.json','文档','JSON 格式化 / 压缩',[param('compact','压缩','false','bool')])
def jsonfmt(ctx,inputs,p):
    out=[]
    for i,f in enumerate(inputs):
        ctx.check(); obj=json.loads(f.read_text(encoding='utf-8-sig'),parse_constant=lambda s: (_ for _ in ()).throw(ValueError('非标准 JSON: '+s))); dest=ctx.path(f'{i+1:04d}-{f.stem}.json'); dest.write_text(json.dumps(obj,ensure_ascii=False,allow_nan=False,separators=(',',':') if truth(p['compact']) else None,indent=None if truth(p['compact']) else 2),encoding='utf-8'); out.append(dest)
    return out

@tool('data.csv_json','文档','CSV 转 JSON')
def csvjson(ctx,inputs,p):
    out=[]
    for i,f in enumerate(inputs):
        ctx.check(); dest=ctx.path(f'{i+1:04d}-{f.stem}.json')
        with f.open(encoding='utf-8-sig',newline='') as a:
            r=csv.DictReader(a); rows=[]
            if not r.fieldnames or not all(name.strip() for name in r.fieldnames) or len(set(r.fieldnames))!=len(r.fieldnames): raise ValueError('CSV 表头为空或重复')
            for row in r:
                ctx.check()
                if None in row or None in row.values(): raise ValueError('CSV 行字段数量不一致')
                rows.append(row)
        dest.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8'); out.append(dest)
    return out

@tool('data.json_csv','文档','JSON 转 CSV',[param('spreadsheet_safe','电子表格公式保护','true','bool')],
      description='输入为对象数组。空值写为空字段，数组和对象作为 JSON 文本写入单元格。')
def jsoncsv(ctx,inputs,p):
    protect=truth(p['spreadsheet_safe'])
    def cell(value):
        if value is None:
            return ''
        if isinstance(value,str):
            if protect and (value.startswith(('\r','\n','\t')) or value.lstrip().startswith(('=','+','-','@','＝','＋','－','＠'))):
                return "'"+value
            return value
        return json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(',',':'))

    outputs=[]
    for index,file in enumerate(inputs):
        ctx.tick(index,len(inputs),file.name)
        rows=json.loads(file.read_text(encoding='utf-8-sig'))
        if not isinstance(rows,list) or not all(isinstance(row,dict) for row in rows):
            raise ValueError('JSON 顶层需要是对象数组')
        keys=list(dict.fromkeys(key for row in rows for key in row))
        headers=[cell(key) for key in keys]
        if not headers or not all(key.strip() for key in headers) or len(set(headers))!=len(keys):
            raise ValueError('字段名称不能为空或冲突')
        output=ctx.path(f'{index+1:04d}-{file.stem}.csv')
        with output.open('x',encoding='utf-8-sig',newline='') as stream:
            writer=csv.writer(stream)
            writer.writerow(headers)
            for row in rows:
                ctx.check()
                writer.writerow(cell(row.get(key)) for key in keys)
        outputs.append(output)
    return outputs

def office_engine():
    configured=os.environ.get('FORMABOX_SOFFICE')
    if configured:
        candidate=Path(configured)
        if candidate.is_absolute() and candidate.is_file() and (os.name!='nt' or candidate.suffix.lower() in ('.exe','.com')):
            return str(candidate)
        return None
    if bundled := bundled_engine('soffice'):
        return bundled
    if os.name=='nt':
        for name in ('ProgramFiles','ProgramFiles(x86)'):
            base=os.environ.get(name)
            if base:
                for binary in ('soffice.com','soffice.exe'):
                    candidate=Path(base)/'LibreOffice'/'program'/binary
                    if candidate.is_file(): return str(candidate)
    return find_executable('soffice') or find_executable('libreoffice')

_OFFICE_CLEANUP_ERROR = 'LibreOffice 临时副本未能清理，请在结束相关进程后检查系统临时目录'


def _clean_office_workspace(temporary):
    # LibreOffice may release locks shortly after its launcher exits.
    for delay in (0, .1, .3, .6):
        if delay:
            time.sleep(delay)
        try:
            temporary.cleanup()
            return
        except OSError as error:
            if delay == .6 or getattr(error, 'winerror', None) not in (5, 32, 145):
                raise


@contextmanager
def office_workspace():
    temporary = tempfile.TemporaryDirectory(prefix='omnora-office-')
    try:
        yield Path(temporary.name)
    except BaseException as failure:
        try:
            _clean_office_workspace(temporary)
        except OSError:
            # Preserve cancellation and the original conversion failure. Do
            # not print potentially private filenames from the cleanup error.
            if isinstance(failure, Cancelled):
                raise Cancelled(f'{failure}；{_OFFICE_CLEANUP_ERROR}') from None
            failure.add_note(_OFFICE_CLEANUP_ERROR)
            logging.getLogger(__name__).warning(_OFFICE_CLEANUP_ERROR)
        raise
    else:
        try:
            _clean_office_workspace(temporary)
        except OSError:
            # No success output is published if the temporary copy still exists.
            raise EngineFailed(_OFFICE_CLEANUP_ERROR) from None

@tool('doc.pdf','文档','Office 转 PDF',engines=['LibreOffice'])
def office(ctx,inputs,p,timeout=300):
    office_batch.check_office_inputs(ctx, inputs, 'pdf')
    return office_export(ctx, inputs, 'pdf', timeout)


def office_export(ctx, inputs, target_format, timeout=300, *, executable=None):
    engine = executable or office_engine()
    if not engine:
        raise MissingDependency('未找到 LibreOffice')
    broker = office_sandbox.broker_for(engine)
    out = []
    total = len(inputs)
    for i, f in enumerate(inputs):
        label = office_batch.position(i, total)
        phase = office_batch.PREPARE
        ctx.check()
        try:
            with office_workspace() as root:
                target = root / 'out'
                target.mkdir()
                profile = _office_profile(target if broker else root)
                phase = office_batch.READ
                ctx.tick(i, total, f'{label} · {phase}')
                source = root / ('document' + f.suffix.lower())
                copy_office_input(ctx, f, source)
                phase = office_batch.INSPECT
                if broker:
                    if source.suffix in ('.docx', '.odt', '.xlsx', '.ods', '.pptx', '.odp'):
                        office_sandbox.run_parser(ctx, broker, source, 'inspect')
                    phase = office_batch.PREPARE
                    office_sandbox.stage_office(ctx, root, broker.parent)
                else:
                    inspect_office_input(ctx, source)
                phase = office_batch.CONVERT
                ctx.tick(i, total, f'{label} · {phase}')
                if broker:
                    ctx.run([broker, '--office', '-I', '-B', '-X', 'utf8', '-m', 'formabox.office_kit',
                             source.suffix, target_format], cwd=root, timeout=timeout)
                else:
                    ctx.run([engine, '-env:UserInstallation=' + profile.as_uri(), '--headless', '--norestore',
                             '--convert-to', target_format, '--outdir', target, source], timeout=timeout)
                phase = office_batch.VERIFY
                ctx.tick(i, total, f'{label} · {phase}')
                result = target / (source.stem + '.' + target_format)
                dest = ctx.path(f'{i+1:04d}-{f.stem}.{target_format}')
                copy_office_result(ctx, result, dest, target_format, broker=broker)
                phase = office_batch.CLEANUP
            out.append(dest)
        except (OSError, RuntimeError, ValueError) as error:
            raise office_batch.office_failure(label, phase, error) from None
    return out


def _office_profile(root):
    profile = root / 'profile'
    user = profile / 'user'
    user.mkdir(parents=True)
    (user / 'registrymodifications.xcu').write_text('''<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry">
 <item oor:path="/org.openoffice.Office.Common/Security/Scripting">
  <prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop>
  <prop oor:name="DisableMacrosExecution" oor:op="fuse"><value>true</value></prop>
  <prop oor:name="BlockUntrustedRefererLinks" oor:op="fuse"><value>true</value></prop>
 </item>
</oor:items>''', encoding='utf-8')
    return profile


def copy_office_result(ctx, result, dest, target_format, *, broker=None):
    """Admit a staged engine result; this is not process isolation."""
    workspace = result.parent.parent

    def check_result():
        for directory in (workspace, result.parent):
            if path_is_link(directory) or not directory.is_dir():
                raise EngineFailed('LibreOffice 暂存目录不可用')
        if path_is_link(result):
            raise EngineFailed('LibreOffice 输出不是普通文件')
        info = result.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not info.st_size:
            raise EngineFailed('LibreOffice 输出不是有效的普通文件')
        return info

    ctx.check()
    try:
        expected = file_stamp(check_result())
        with result.open('rb') as original:
            opened = os.fstat(original.fileno())
            if file_stamp(opened) != expected or not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1:
                raise EngineFailed('LibreOffice 输出在读取前发生变化')
            if broker:
                office_sandbox.run_parser(ctx, broker, result, 'verify', expected=opened)
            else:
                verify_office_format(original, opened.st_size, target_format, check=ctx.check)
            original.seek(0)
            with dest.open('xb') as copied:
                copy_content(ctx, original, copied)
            ctx.check()
            if file_stamp(os.fstat(original.fileno())) != expected or file_stamp(check_result()) != expected:
                raise EngineFailed('LibreOffice 输出在复制期间发生变化')
    except FileNotFoundError:
        raise EngineFailed(f'LibreOffice 未生成 {target_format.upper()}') from None
    os.utime(dest, ns=(opened.st_atime_ns, opened.st_mtime_ns))
