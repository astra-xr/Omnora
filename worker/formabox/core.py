from __future__ import annotations
import hashlib, json, os, re, shutil, stat, subprocess, tempfile, time, uuid
from contextlib import nullcontext
from pathlib import Path
from dataclasses import dataclass, field
from .protocol import EngineFailed, InvalidRequest, MissingDependency, emit, validate_request

TOOLS = {}
class Cancelled(Exception): pass
class BatchPaused(Cancelled): pass

def param(key, label, default='', kind='text', choices=None):
    return dict(key=key,label=label,default=default,kind=kind,choices=choices or [])

def tool(id, category, label, params=(), minimum=1, maximum=0, description='', engines=()):
    def wrap(fn):
        TOOLS[id] = (dict(id=id,category=category,label=label,params=list(params),minimum=minimum,maximum=maximum,description=description,engines=list(engines)),fn)
        return fn
    return wrap

def integer(p,k,lo,hi):
    try: v=int(p[k])
    except (ValueError,TypeError,KeyError,OverflowError): raise ValueError(f'{k}: 需要整数') from None
    if isinstance(p[k], bool) or (isinstance(p[k], float) and p[k] != v):
        raise ValueError(f'{k}: 需要整数')
    if not lo<=v<=hi: raise ValueError(f'{k}: 范围 {lo}–{hi}')
    return v

def number(p,k,lo,hi):
    try: v=float(p[k])
    except (ValueError,TypeError,KeyError): raise ValueError(f'{k}: 需要数字') from None
    if not lo<=v<=hi: raise ValueError(f'{k}: 范围 {lo}–{hi}')
    return v

def choice(p,k,allowed):
    v=str(p[k]).lower()
    if v not in allowed: raise ValueError(f'{k}: 不支持 {v}')
    return v

def truth(v): return str(v).lower() in ('1','true','yes','on')

def remove_unused_pdf_objects(writer):
    # Never merge distinct annotations. Older source checkouts use pypdf 5.
    from inspect import signature
    compress = writer.compress_identical_objects
    if 'remove_duplicates' in signature(compress).parameters:
        compress(remove_duplicates=False, remove_unreferenced=True)
    else:
        compress(remove_identicals=False, remove_orphans=True)

def safe_name(s):
    if not isinstance(s, str) or not s or any(c in s for c in '/\\:*?"<>|') or any(ord(c)<32 for c in s) or s.endswith(('.', ' ')):
        raise ValueError(f'不安全的文件名: {s!r}')
    device = s.partition('.')[0].rstrip(' ')
    if re.fullmatch(r'(?i)(con|prn|aux|nul|conin\$|conout\$|com[1-9¹²³]|lpt[1-9¹²³])', device):
        raise ValueError(f'不安全的文件名: {s!r}')
    return s

def stat_is_link(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )

def path_is_link(path):
    return stat_is_link(path.lstat())

def extended_path(path):
    if os.name!='nt':
        return path
    name=str(path)
    if name.startswith('\\\\?\\'):
        return path
    if name.startswith('\\\\'):
        return Path('\\\\?\\UNC\\'+name[2:])
    return Path('\\\\?\\'+name)

def display_path(path):
    if os.name!='nt':
        return path
    name=str(path)
    if name.upper().startswith('\\\\?\\UNC\\'):
        return Path('\\\\'+name[8:])
    if name.startswith('\\\\?\\') and len(name)>5 and name[5]==':':
        return Path(name[4:])
    return path

def output_path(path):
    plain=display_path(path)
    return str(plain if len(str(plain))<248 else path)

def search_origin(path, kind, **details):
    info = path.stat()
    return dict(path=str(display_path(path)), kind=kind, bytes=info.st_size,
                modified_ms=info.st_mtime_ns // 1_000_000, **details)

def record_search_origin(ctx, output, source, origin):
    try:
        current = search_origin(source, origin['kind'])
    except OSError:
        return
    if all(origin.get(key) == value for key, value in current.items()):
        ctx.result_details.setdefault(output, {})['search_origin'] = origin

def checked_path(value, *, allow_missing=False):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('需要有效的文件或目录路径')
    path = Path(value).expanduser()
    if path.drive and not path.is_absolute():
        raise ValueError(f'路径需要明确指定位置: {value}')
    path = path.absolute()
    if os.name=='nt':
        if path.drive.upper().startswith(('\\\\.\\','\\\\?\\GLOBALROOT')):
            raise ValueError('不支持 Windows 设备路径')
        if any(':' in part for part in path.parts[1:]):
            raise ValueError('不支持 Windows 备用数据流路径')
    absolute=Path(os.path.abspath(path))
    for candidate in dict.fromkeys((path,absolute)):
        for component in (*reversed(candidate.parents),candidate):
            try:
                linked=path_is_link(extended_path(component) if len(str(component))>=248 else component)
            except FileNotFoundError:
                if not allow_missing:
                    raise
                break
            if linked:
                raise ValueError(f'不支持链接或重解析点: {component}')
    return (extended_path(absolute) if len(str(absolute))>=248 else absolute).resolve()

BUNDLED_EXECUTABLES = {
    'ffmpeg': 'ffmpeg/ffmpeg.exe',
    'tesseract': 'tesseract/tesseract.exe',
    'soffice': 'libreoffice/program/soffice.com',
    'whisper-cli': 'whisper/whisper-cli.exe',
}


def bundled_engine(name):
    relative = BUNDLED_EXECUTABLES.get(name)
    if relative is None or os.name != 'nt':
        return None
    candidate = Path(__file__).resolve().parents[2] / 'engines' / relative
    return str(candidate) if candidate.is_file() else None


def find_executable(name):
    variable = {'ffmpeg': 'FORMABOX_FFMPEG', 'tesseract': 'FORMABOX_TESSERACT',
                'whisper-cli': 'FORMABOX_WHISPER'}.get(name)
    configured = os.environ.get(variable) if variable else None
    if configured:
        candidate = Path(configured)
        if candidate.is_absolute() and candidate.is_file() and (os.name != 'nt' or candidate.suffix.lower() == '.exe'):
            return str(candidate)
        return None
    if bundled := bundled_engine(name):
        return bundled
    if os.name!='nt':
        return shutil.which(name)
    for directory in os.get_exec_path():
        root=Path(directory)
        if root.is_absolute():
            for suffix in ('.exe','.com'):
                candidate=root/(name+suffix)
                if candidate.is_file(): return str(candidate)
    return None

def exe(name):
    path=find_executable(name)
    if not path: raise MissingDependency(f'缺少外部工具 {name}，请查看安装说明')
    return path

@dataclass
class Context:
    root: Path
    cancel: Path | None = None
    progress: object = emit
    result_details: dict = field(default_factory=dict)
    def check(self):
        if self.cancel and self.cancel.exists(): raise Cancelled('任务已取消')
    def tick(self, current, total, message=''):
        self.check(); self.progress('progress',current=current,total=total,message=message)
    def path(self,name):
        p=self.root/safe_name(name)
        if p.exists(): raise FileExistsError(f'输出名称冲突: {name}')
        return p
    def run(self,args,timeout=3600,cwd=None,*,stdin_file=None,stdout_file=None,poll=None):
        self.check()
        with tempfile.TemporaryFile() as out:
            kwargs=dict(stdin=stdin_file if stdin_file is not None else subprocess.DEVNULL,
                        stdout=stdout_file if stdout_file is not None else out,
                        stderr=out if stdout_file is not None else subprocess.STDOUT, shell=False, cwd=cwd)
            if os.name=='nt': kwargs['creationflags']=subprocess.CREATE_NO_WINDOW
            proc=subprocess.Popen([str(a) for a in args],**kwargs)
            started=time.monotonic()
            try:
                while True:
                    if os.fstat(out.fileno()).st_size>16*1024**2: raise RuntimeError('外部工具日志超出限制')
                    if stdout_file is not None and os.fstat(stdout_file.fileno()).st_size > 64*1024**2:
                        raise RuntimeError('外部工具输出超出 64 MiB')
                    if proc.poll() is not None:
                        break
                    if poll:
                        poll()
                    self.check()
                    if time.monotonic()-started>timeout: raise TimeoutError('外部工具运行超时')
                    time.sleep(.1)
            finally:
                if proc.poll() is None: proc.kill(); proc.wait()
            out.seek(0,2); end=out.tell(); out.seek(max(0,end-8192)); msg=out.read().decode('utf-8','replace')
            if proc.returncode: raise EngineFailed(f'外部工具失败 ({proc.returncode}): {msg}')
            return msg

def digest(path, algorithm='sha256', ctx=None):
    h=hashlib.new(algorithm)
    with path.open('rb') as f:
        for data in iter(lambda:f.read(1024*1024),b''):
            if ctx: ctx.check()
            h.update(data)
    return h.hexdigest()

def walk_tree(path,ctx=None):
    def raise_walk_error(error):
        raise error

    for root,directories,names in os.walk(extended_path(path),onerror=raise_walk_error):
        if ctx:
            ctx.check()
        folder=Path(root)
        empty=not directories and not names
        directories[:]=sorted(name for name in directories if not path_is_link(folder/name))
        yield folder,sorted(names),empty

def regular_files(paths,ctx=None):
    def children(path):
        if path.is_file():
            yield extended_path(path)
            return
        for folder,names,_ in walk_tree(path,ctx):
            yield from (folder/name for name in names)

    seen = set()
    for path in paths:
        for file in children(path):
            if ctx:
                ctx.check()
            if path_is_link(file) or not file.is_file():
                continue
            key = os.path.normcase(str(display_path(file)))
            if key not in seen:
                seen.add(key)
                yield file

def copy_content(ctx, source, destination):
    while block := source.read(1024**2):
        ctx.check()
        if destination.write(block) != len(block):
            raise OSError('未写入全部输出数据')

def copy_file(ctx, source, destination):
    from .file_snapshot import transfer_stable_file
    times = source.stat()
    with destination.open('xb') as copied:
        transfer_stable_file(ctx, source, '复制期间源文件发生变化', expected=times, sink=copied)
    if os.name=='nt':
        os.utime(destination,ns=(times.st_atime_ns,times.st_mtime_ns))
    else:
        shutil.copystat(source,destination)

def report(ctx,name,data):
    path=ctx.path(name); path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8'); return [path]

def invoke(id,inputs,params,ctx):
    if not isinstance(id, str) or id not in TOOLS: raise ValueError(f'未知工具: {id}')
    spec,fn=TOOLS[id]
    if len(inputs)<spec['minimum'] or (spec['maximum'] and len(inputs)>spec['maximum']): raise ValueError('输入文件数量不符合要求')
    for p in inputs:
        if path_is_link(p) or not (p.is_file() or p.is_dir()):
            raise ValueError(f'需要普通文件或目录: {p}')
    if not isinstance(params, dict):
        raise ValueError('工具参数必须为对象')
    defaults={p['key']:p['default'] for p in spec['params']}
    unknown=set(params)-set(defaults)
    if unknown: raise ValueError('未知参数: '+','.join(sorted(unknown)))
    defaults.update(params)
    ctx.check()
    if id in ('pdf.merge', 'pdf.split', 'pdf.split_groups', 'pdf.select', 'pdf.compress', 'pdf.text'):
        from .pdf_sandbox import packaged_broker
        broker = packaged_broker()
        if broker:
            from .pdf_transform import isolated_transform
            results = isolated_transform(ctx, broker, id, inputs, defaults)
        else:
            results = fn(ctx, inputs, defaults)
    else:
        results = fn(ctx, inputs, defaults)
    ctx.check()
    if not results:
        raise ValueError('没有可处理的文件')
    for p in results:
        if p == ctx.root or not p.is_relative_to(ctx.root) or not (p.is_file() or p.is_dir()):
            raise RuntimeError('无效输出')
        current = ctx.root
        for part in p.relative_to(ctx.root).parts:
            current /= part
            if part == '..' or path_is_link(current):
                raise RuntimeError('无效输出')
    return results

def register_tools():
    from . import imageops, pdfops, mediaops, fileops, textops, privacyops
    from . import studio_files, studio_images, studio_media, studio_pdf, studio_speech
    from . import pdfconversion, mediaworkbench, docworkbench
    from . import datatools, fileworkbench, privacystudio
    from . import advanced_documents, advanced_images, advanced_media, local_index
    from . import file_compare, image_models, organize, visual_documents
    from . import scan_library
    from . import image_privacy
    from . import sheet_redaction, office_redaction
    from . import annotation_csv_reports, batch_handoff, media_print_extras, pdf_study_editions, sync_copy
    from . import pdf_print_checks, subtitle_health
    from . import csv_compare, tree_inventory, image_contact_sheet, subtitle_split
    from . import text_join_with_index, pdf_duplex_interleave, csv_append_rows, image_trim_border
    from . import image_resolution_audit, csv_split_rows, pdf_split_parity, text_extract_lines, image_palette
    from . import text_number_lines, image_pad_canvas, csv_duplicate_keys, pdf_page_labels_index, subtitle_merge_duplicates
    from . import json_extract_pointer, pdf_reverse_pages, csv_column_profile, image_tile_split, subtitle_clip
    from . import pdf_insert_separators, image_tile_join, subtitle_join_segments
    from . import extension_summary, json_compare
    from . import text_find_context, folder_hash_manifest, pdf_duplicate_page_report
    from . import delivery_verify, delivery_review
    from . import csv_join, csv_unpivot, pdf_booklet, csv_group, pdf_split_spread
    from . import text_normalize_newlines, split_markdown, join_markdown
    from .independent_batch import INDEPENDENT_TOOLS
    for id in INDEPENDENT_TOOLS:
        TOOLS[id][0]['independentBatch'] = True

def execute(req,progress=emit):
    validate_request(req)
    register_tools()
    requested_tool = req.get('tool')
    spec = TOOLS.get(requested_tool) if isinstance(requested_tool, str) else None
    if not isinstance(req.get('inputs'), list) or (
        not req['inputs'] and ('steps' in req or not spec or spec[0]['minimum'])
    ):
        raise InvalidRequest('请选择输入文件或目录')
    if sum(key in req for key in ('tool', 'steps', 'workflow', 'native_plugin')) != 1:
        raise InvalidRequest('请指定单个工具或工作流')
    steps = req.get('steps')
    if 'steps' in req and (not isinstance(steps, list) or not 1 <= len(steps) <= 32 or
                           not all(isinstance(step, dict) for step in steps)):
        raise InvalidRequest('工作流需要 1–32 个有效步骤')
    cancel_value = req.get('cancel')
    if cancel_value is not None and not isinstance(cancel_value, str):
        raise InvalidRequest('取消标记需要有效的文件路径')
    cancel = Path(cancel_value).absolute() if cancel_value else None
    commit_id = req.get('output_commit_id')
    if commit_id is not None and (not isinstance(commit_id, str) or not re.fullmatch('[0-9a-f]{32}', commit_id)):
        raise InvalidRequest('输出事务编号无效')
    if commit_id and any(isinstance(item.get('params'), dict) and 'password' in item['params']
                         for item in (steps if steps is not None else [req])):
        raise InvalidRequest('含密码的任务不能写入提交回执')
    if 'workflow' in req:
        from .workflow import normalize_approval, normalize_idle_nodes, normalize_workflow, run_workflow
        graph = normalize_workflow(req['workflow'])
        approval = normalize_approval(req.get('workflow_approval'), graph, commit_id)
        idle_nodes = normalize_idle_nodes(req.get('reviewed_idle_nodes', []), graph)
    operations = graph[0] if 'workflow' in req else steps if steps is not None else [req]
    validate_path = checked_path
    tool_ids = tuple(node.get('tool') for node in operations)
    if 'doc.join_markdown' in tool_ids:
        from .join_markdown import local_path
        validate_path = local_path
    elif 'pdf.booklet' in tool_ids or 'pdf.split_spread' in tool_ids:
        # Apply even before generic staging, also when used in a workflow.
        from .csv_join import local_path
        label = 'PDF 双页展开拆分' if 'pdf.split_spread' in tool_ids else 'PDF 小册子'
        def validate_path(value, *, allow_missing=False):
            return local_path(value, allow_missing=allow_missing,
                message=f'{label}只接受本机文件和输出目录，不支持网址或网络共享')
    elif 'data.csv_group' in tool_ids:
        from .csv_group import local_path
        validate_path = local_path
    elif 'data.csv_unpivot' in tool_ids:
        from .csv_unpivot import local_path
        validate_path = local_path
    elif 'data.csv_join' in tool_ids:
        from .csv_join import local_path
        validate_path = local_path
    elif 'doc.split_markdown' in tool_ids:
        from .split_markdown import local_path
        validate_path = local_path
    elif 'text.normalize_newlines' in tool_ids:
        from .text_normalize_newlines import local_path
        validate_path = local_path
    elif 'image.privacy_clean' in tool_ids:
        from .image_privacy import local_path
        validate_path = local_path
    from . import independent_batch
    independent = independent_batch.validate_request_shape(req, spec)
    batch_params = independent_batch.validated_parameters(spec[0], req.get('params', {})) if independent else None
    inputs=[] if independent else [validate_path(x) for x in req['inputs']]
    output=extended_path(validate_path(req.get('output'),allow_missing=True))
    job=commit_id or uuid.uuid4().hex[:12]; final=output/f'Omnora-{job}'
    if any(p.is_dir() and display_path(output).is_relative_to(display_path(p)) for p in inputs): raise ValueError('输出目录不能位于输入文件夹内部')
    if requested_tool in ('folder.sync_plan', 'folder.sync_apply'):
        from .sync_copy import read_sync_plan, validate_sync_output
        if requested_tool == 'folder.sync_apply':
            if len(inputs) != 1 or not inputs[0].is_file():
                raise InvalidRequest('请选择一个已确认的同步计划文件')
            validate_sync_output(output, read_sync_plan(inputs[0]))
        else:
            if len(inputs) != 2 or not all(p.is_dir() for p in inputs):
                raise InvalidRequest('按顺序选择源目录和对照目录')
            validate_sync_output(output, {'roots': [str(display_path(p)) for p in inputs]})
    output.mkdir(parents=True,exist_ok=True)
    if 'workflow' in req:
        return run_workflow(graph, inputs, output, cancel, progress, commit_id or uuid.uuid4().hex, approval, idle_nodes)
    if req.get('tool') == 'folder.batch':
        from .studio_files import run_folder_batch

        return run_folder_batch(Context(output, cancel, progress), inputs, req.get('params', {}))
    if final.exists():
        raise FileExistsError(str(final))
    staging=Path(tempfile.mkdtemp(prefix='.formabox-',dir=output))
    owner = staging.lstat()
    cleanup_safe = True
    def owns_stage():
        try:
            current = staging.lstat()
        except FileNotFoundError:
            return False
        return not stat_is_link(current) and os.path.samestat(owner, current)
    try:
        auxiliary = {}
        batch = None
        publication = nullcontext()
        if steps is not None:
            def step_progress(event, current, total, message):
                if total > 0:
                    current = index + current / total
                    total = len(steps)
                progress(event, current=current, total=total, message=message)

            results = inputs
            for index, step in enumerate(steps):
                root = staging / f'{index + 1:02d}'
                root.mkdir()
                ctx = Context(root, cancel, step_progress)
                ctx.tick(0, 1, f'工作流 {index + 1}/{len(steps)}')
                results = invoke(step.get('tool'), results, step.get('params', {}), ctx)
                if step.get('tool') == 'image.privacy_clean' and index + 1 < len(steps):
                    auxiliary.update({path: ctx.result_details[path] for path in results
                                      if ctx.result_details.get(path, {}).get('image_privacy')})
                    results = [path for path in results if ctx.result_details.get(path, {}).get('image_privacy_status') == 'success']
        else:
            ctx=Context(staging,cancel,progress)
            if independent:
                results, batch = independent_batch.run(ctx, req['inputs'], batch_params, requested_tool, validate_path, invoke)
            elif 'native_plugin' in req:
                from .native_plugin import execute_task
                results, publication = execute_task(ctx, req['native_plugin'], inputs)
            else:
                results = invoke(req['tool'], inputs, req.get('params', {}), ctx)
        results = [*results, *auxiliary]
        if not owns_stage():
            raise RuntimeError('任务暂存目录已变化，已停止交付')
        identities = []
        from .file_snapshot import file_stamp
        for path in results:
            info = path.lstat()
            if stat_is_link(info) or not (stat.S_ISDIR(info.st_mode) or
                                         (stat.S_ISREG(info.st_mode) and info.st_nlink == 1)):
                raise RuntimeError('产物类型或链接数异常，已停止交付')
            identities.append(file_stamp(info))
        relative=[str(p.relative_to(staging)) for p in results]
        details = [ctx.result_details.get(path, auxiliary.get(path, {})) for path in results]
        if commit_id:
            from .file_snapshot import transfer_stable_file
            outputs = []
            # Bound work during synchronous desktop recovery. Older readers
            # ignore the extra fields and still check path, kind and size.
            digest_budget = 4 * 1024**2
            digest_count = 0
            for path, detail in zip(results, details):
                ctx.check()
                info = path.stat()
                folder = stat.S_ISDIR(info.st_mode)
                entry = dict(path=path.relative_to(staging).as_posix(), folder=folder,
                             bytes=-1 if folder else info.st_size, details=detail)
                if not folder:
                    entry['modified_ms'] = info.st_mtime_ns // 1_000_000
                    if digest_count < 64 and info.st_size <= digest_budget:
                        _, entry['sha256'] = transfer_stable_file(
                            ctx, path, '写入交付回执时输出已变化', expected=info, hash_bytes=True)
                        digest_budget -= info.st_size
                        digest_count += 1
                outputs.append(entry)
            with (staging/'.omnora-commit.json').open('x', encoding='utf-8') as journal:
                json.dump(dict(version=1, task_id=commit_id, outputs=outputs, **({'batch': batch} if batch else {})), journal, ensure_ascii=False)
                journal.flush()
                os.fsync(journal.fileno())
        with publication:
            if cancel and cancel.exists(): raise Cancelled('任务已取消')
            if not owns_stage():
                raise RuntimeError('任务暂存目录已变化，已停止交付')
            for path, identity in zip(results, identities, strict=True):
                ctx.check()
                if file_stamp(path.lstat()) != identity:
                    cleanup_safe = False
                    raise RuntimeError('任务产物已变化，已停止交付')
            if final.exists(): raise FileExistsError(str(final))
            staging.rename(final)
        result = dict(directory=output_path(final),files=[output_path(final/p) for p in relative])
        if batch:
            result['batch'] = batch
        if any(details):
            result['details'] = details
        return result
    except Cancelled as error:
        if independent and not hasattr(error, 'omnora_batch_rollback'):
            error.omnora_batch_rollback = independent_batch.rolled_back(len(req['inputs']), batch['failures'] if batch else [])
        raise
    finally:
        if cleanup_safe and owns_stage(): shutil.rmtree(staging,ignore_errors=True)
