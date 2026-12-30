import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path
from . import __version__
from .core import TOOLS, execute, BatchPaused, Cancelled, checked_path, find_executable, register_tools
from .protocol import PROTOCOL_VERSION, InvalidRequest, diagnostic_type, emit, error_code, read_request, validate_request
from .workflow import ApprovalRequired
from .task_feedback import safe_failure
from .independent_batch import AllFilesFailed

def engine_availability():
    from .textops import office_engine

    return {
        'Pillow': True,
        'pypdf': True,
        'pypdfium2': importlib.util.find_spec('pypdfium2') is not None,
        'ffmpeg': find_executable('ffmpeg') is not None,
        'tesseract': find_executable('tesseract') is not None,
        'LibreOffice': office_engine() is not None,
        'whisper-cli': find_executable('whisper-cli') is not None,
        'openpyxl': importlib.util.find_spec('openpyxl') is not None,
        'py7zr': importlib.util.find_spec('py7zr') is not None,
        'PyYAML': importlib.util.find_spec('yaml') is not None,
        'regex': importlib.util.find_spec('regex') is not None,
        'charset-normalizer': importlib.util.find_spec('charset_normalizer') is not None,
        'OpenCV': importlib.util.find_spec('cv2') is not None,
        'pillow-heif': importlib.util.find_spec('pillow_heif') is not None,
        'onnx': importlib.util.find_spec('onnx') is not None,
        'onnxruntime': importlib.util.find_spec('onnxruntime') is not None,
        'numpy': importlib.util.find_spec('numpy') is not None,
    }

def error_message(error, request):
    return safe_failure(error, request)['reason']


def command_request(args):
    request = {'inputs': args.input, 'output': args.output}
    if args.cancel:
        request['cancel'] = args.cancel
    if args.command == 'apply-workflow':
        with Path(args.file).open('rb') as source:
            request['workflow'] = read_request(source)
        if args.task_id:
            request['output_commit_id'] = args.task_id
        if args.approve:
            node, separator, token = args.approve.partition('=')
            if not separator:
                raise InvalidRequest('请用 节点编号=确认凭据 指定批准的节点')
            request['workflow_approval'] = dict(node=node, token=token)
        return request

    register_tools()
    if args.tool not in TOOLS:
        raise InvalidRequest('未知工具编号，可使用 list 查询')
    fields = {field['key']: field for field in TOOLS[args.tool][0]['params']}
    params = read_request(sys.stdin.buffer) if args.params_stdin else {}
    if not isinstance(params, dict):
        raise InvalidRequest('参数需要是 JSON 对象')
    for item in args.param:
        key, separator, value = item.partition('=')
        if not separator or key not in fields or key in params:
            raise InvalidRequest('请用 参数名=值 指定已知且不重复的参数')
        if key == 'password' or fields[key]['kind'] == 'password':
            raise InvalidRequest('密码参数需要使用 --params-stdin 从标准输入读取')
        if key == 'terms' and value:
            raise InvalidRequest('自定义遮盖词需要使用 --params-stdin 从标准输入读取')
        params[key] = value
    return dict(request, tool=args.tool, params=params)


def main():
    sys.stdout.reconfigure(encoding='utf-8',errors='replace')
    parser=argparse.ArgumentParser()
    parser.add_argument('--version', action='version', version=__version__)
    sub=parser.add_subparsers(dest='command',required=True)
    catalogue=sub.add_parser('list',help='列出可配置的工具')
    catalogue.add_argument('--check-engines',action='store_true',help='附上当前环境缺少的引擎')
    sub.add_parser('check-tool-inputs',help='只读检查文件与参数，不创建任务或产物')
    sub.add_parser('doctor',help='检查本地依赖')
    sub.add_parser('check-engines', help='使用样本运行外部引擎')
    sub.add_parser('check-bundled-engines', help='仅离线试跑随安装提供的引擎')
    sub.add_parser('document-viewer', help='在本机只读预览文档，不创建任务')
    sub.add_parser('document-collection-search', help='只读查找查看器中明确打开的本机文档，不创建任务')
    sub.add_parser('document-text-compare', help='只读逐行比较两份明确指定的本机源文档')
    sub.add_parser('preview-csv-header', help='只读预览明确指定的本机 CSV/TSV 表头')
    sub.add_parser('preview-pdf-spread', help='为切线辅助渲染一张明确选择的 PDF 页面')
    sub.add_parser('preview-pdf', help='从 stdin 读取页面工作台预览请求')
    sub.add_parser('preview-pdf-compression', help='从 stdin 读取 PDF 压缩预览请求')
    sub.add_parser('preview-rename', help='从 stdin 读取批量改名预览请求')
    sub.add_parser('preview-tool', help='从 stdin 读取选区或媒体预览请求')
    sub.add_parser('preview-image-workbench', help='编辑图片并生成可直接导出的预览')
    sub.add_parser('preview-pdf-reader', help='读取 PDF、搜索或生成带批注的副本')
    sub.add_parser('preview-workflow', help='检查文件和工作流连线，不生成产物')
    sub.add_parser('search-project', help='搜索项目文件正文，从 stdin 读取请求')
    sub.add_parser('search-library-files', help='按文件名、路径和扩展名检索资料库文件，从 stdin 读取请求')
    sub.add_parser('manage-native-plugins', help='从 stdin 读取桌面的签名插件管理请求')
    sub.add_parser('preview-image-privacy', help='在本机检查图片隐私元数据，从 stdin 读取请求')
    run=sub.add_parser('run',help='执行单个工具或工作流')
    run.add_argument('--request',required=True,help='JSON 请求路径，或 - 从 stdin 读取')
    describe = sub.add_parser('describe', help='查看一个工具的参数与输入要求')
    describe.add_argument('tool', metavar='TOOL')
    apply = sub.add_parser('apply', help='直接指定工具、输入和参数')
    apply.add_argument('tool')
    apply.add_argument('--param', action='append', default=[], metavar='KEY=VALUE')
    apply.add_argument('--params-stdin', action='store_true', help='从标准输入读取 JSON 参数对象')
    workflow = sub.add_parser('apply-workflow', help='用保存的图工作流处理文件')
    workflow.add_argument('file')
    workflow.add_argument('--task-id', help='指定 32 位小写十六进制编号，可用相同编号续跑')
    workflow.add_argument('--approve', metavar='NODE=TOKEN', help='批准已生成的指定节点产物')
    status = sub.add_parser('status', help='查询输出目录里的工作流状态')
    status.add_argument('-o', '--output', required=True)
    status.add_argument('--task-id', required=True)
    native = sub.add_parser('verify-native-plugin', help='离线校验 Windows 签名插件包')
    native.add_argument('package', help='本地 .omnora-native.zip 文件')
    native.add_argument('--trusted-key', required=True, help='另外取得的 PEM Ed25519 公钥')
    plugins = sub.add_parser('native-plugin', help='管理和运行本机签名插件')
    actions = plugins.add_subparsers(dest='native_action', required=True)
    build_catalog = actions.add_parser('catalog-build', help='核对本地插件并签名导出离线目录')
    build_catalog.add_argument('plan', help='本地目录编制清单 JSON')
    build_catalog.add_argument('-o', '--output', required=True, help='输出到一个新的目录')
    build_catalog.add_argument('--signing-key', required=True, help='本地维护者 Ed25519 PEM 私钥')
    build_catalog.add_argument('--expect-curator', required=True, help='已核对的维护者公钥 SHA-256')
    build_catalog.add_argument('--password-stdin', action='store_true', help='从标准输入读取一行加密私钥密码')
    actions.add_parser('list', help='列出本用户的原生插件')
    install = actions.add_parser('install', help='验证并安装原生插件，默认禁用')
    install.add_argument('package')
    install.add_argument('--trusted-key', required=True)
    install.add_argument('--confirm-signer', required=True, help='已核对的 64 位十六进制发行方公钥摘要')
    for action, description in (
        ('catalog-list', '离线查看由已确认维护者签名的社区目录'),
        ('catalog-check', '核对所选目录版本、本地插件包及发行方公钥'),
        ('catalog-install', '确认并安装与目录对应的本地包，默认禁用'),
    ):
        entry = actions.add_parser(action, help=description)
        entry.add_argument('catalog', help='本地目录 JSON')
        entry.add_argument('--signature', required=True, help='目录的 64 字节 Ed25519 签名文件')
        entry.add_argument('--catalog-key', required=True, help='单独取得的目录维护者 PEM 公钥')
        entry.add_argument('--catalog-signer', required=True, help='已核对的目录维护者公钥 SHA-256')
        if action != 'catalog-list':
            entry.add_argument('id')
            entry.add_argument('version')
            entry.add_argument('package')
            entry.add_argument('--catalog-sha256', required=True, help='审核时的目录摘要')
            entry.add_argument('--trusted-key', dest='key', required=True, help='单独取得的发行方 PEM 公钥')
        if action == 'catalog-install':
            entry.add_argument('--confirm-signer', dest='signer', required=True, help='已核对的发行方公钥 SHA-256')
    for action, description in (
        ('preview-update', '用已安装的发行方公钥检查更新包'),
        ('update', '以审核过的同发行方包更新插件'),
        ('rollback', '恢复已安装插件的上一版快照'),
    ):
        entry = actions.add_parser(action, help=description)
        entry.add_argument('id')
        if action != 'rollback':
            entry.add_argument('package', help='本地 .omnora-native.zip 文件')
        if action != 'preview-update':
            entry.add_argument('--expect-current', required=True, help='审核时的当前包 SHA-256')
            entry.add_argument('--confirm-package', required=True, help='已核对的目标包 SHA-256')
    for action in ('enable', 'disable', 'uninstall', 'run', 'revoke', 'authorize'):
        entry = actions.add_parser(action)
        entry.add_argument('id')
        if action == 'run':
            entry.add_argument('-i', '--input', required=True, help='单个输入文件')
            entry.add_argument('-o', '--output', required=True, help='新的产物文件路径')
        if action == 'authorize':
            entry.add_argument('--expect-grant', required=True, help='撤销后列表中显示的授权编号')
            entry.add_argument('--confirm-signer', required=True, help='已重新核对的发行方公钥指纹')
    cancel = sub.add_parser('cancel', help='向使用 --cancel 启动的任务发送取消请求')
    cancel.add_argument('marker', help='该任务的 --cancel 标记路径')
    template = sub.add_parser('workflow-template', help='输出内置模板的 JSON')
    template.add_argument('name', choices=('study', 'lecture', 'metadata', 'redaction'))
    for command in (apply, workflow):
        command.add_argument('-i', '--input', action='append', default=[], help='输入路径，可重复指定')
        command.add_argument('-o', '--output', required=True, help='输出目录')
        command.add_argument('--cancel', help='创建此标记文件可请求取消')
    args=parser.parse_args()
    if args.command == 'workflow-template':
        templates = json.loads(Path(__file__).with_name('flow_templates.json').read_text(encoding='utf-8'))
        print(json.dumps(templates[args.name], ensure_ascii=False, indent=2))
        return 0
    if args.command=='doctor':
        print(json.dumps(engine_availability(),ensure_ascii=False))
        return 0
    if args.command in ('check-tool-inputs', 'check-engines', 'check-bundled-engines', 'preview-pdf', 'preview-pdf-compression', 'preview-rename', 'preview-tool',
                        'preview-image-workbench', 'preview-pdf-reader', 'preview-workflow', 'search-project',
                        'search-library-files', 'manage-native-plugins', 'preview-image-privacy', 'document-viewer', 'document-collection-search',
                        'preview-csv-header', 'preview-pdf-spread', 'document-text-compare'):
        request = None
        try:
            if args.command not in ('check-engines', 'check-bundled-engines'):
                request = read_request(sys.stdin.buffer)
                validate_request(request)
            if args.command == 'check-tool-inputs':
                from .tool_preflight import inspect_request
                result = inspect_request(request,engine_availability())
            elif args.command == 'document-viewer':
                from .document_viewer import read_document
                result = read_document(request)
            elif args.command == 'document-collection-search':
                from .viewer_collection_search import search_collection
                result = search_collection(request)
            elif args.command == 'document-text-compare':
                from .viewer_text_compare import compare_text
                result = compare_text(request)
            elif args.command == 'preview-csv-header':
                from .csv_header_preview import preview_header
                result = preview_header(request)
            elif args.command == 'preview-pdf-spread':
                from .pdf_spread_preview import preview_spread
                result = preview_spread(request)
            elif args.command == 'preview-pdf':
                from .pdfworkbench import preview_pages
                result = preview_pages(request)
            elif args.command == 'preview-pdf-compression':
                from .pdfworkbench import preview_compression
                result = preview_compression(request)
            elif args.command == 'preview-rename':
                from .fileops import preview_rename
                result = preview_rename(request)
            elif args.command == 'preview-tool':
                from .studio_preview import preview_tool
                result = preview_tool(request)
            elif args.command == 'preview-image-workbench':
                from .imageworkbench import preview_image_workbench
                result = preview_image_workbench(request)
            elif args.command == 'preview-pdf-reader':
                from .pdfreader import read_pdf
                result = read_pdf(request)
            elif args.command == 'preview-workflow':
                from .flow_preview import preview_workflow
                register_tools()
                result = preview_workflow(request, engine_availability())
            elif args.command == 'search-project':
                from .local_index import search_project
                result = search_project(request, index_path=os.environ.get('FORMABOX_PROJECT_INDEX'),
                                        library_index_path=os.environ.get('FORMABOX_LIBRARY_INDEX') if 'libraryId' in request else None)
            elif args.command == 'search-library-files':
                from .local_index import search_library_files
                result = search_library_files(request)
            elif args.command == 'manage-native-plugins':
                from .native_plugin import manage
                result = manage(request)
            elif args.command == 'preview-image-privacy':
                from .image_privacy import privacy_preview
                result = privacy_preview(request)
            elif args.command == 'check-bundled-engines':
                from .engines import check_bundled_engines
                result = check_bundled_engines()
            else:
                from .engines import check_engines
                result = check_engines()
            print(json.dumps({'protocol_version': PROTOCOL_VERSION, 'result': result}, ensure_ascii=False))
            return 0
        except Exception as error:
            print(json.dumps({'protocol_version': PROTOCOL_VERSION, 'error': error_message(error, request),
                              'error_code': error_code(error)}, ensure_ascii=False))
            return 1
    if args.command=='list':
        register_tools()
        specs=[spec for spec,_ in TOOLS.values()]
        if args.check_engines:
            from .flow_preview import accepted_formats, output_format
            from .input_contract import contracts
            availability=engine_availability()
            specs=[dict(spec, missing_engines=[engine for engine in spec['engines'] if not availability.get(engine)],
                        input_contract=contracts().get(spec['id']),
                        flow_accepts=sorted(accepted_formats(spec['id']) or ()),
                        flow_produces=output_format(spec['id'], {})) for spec in specs]
        print(json.dumps(specs,ensure_ascii=False))
        return 0
    if args.command == 'describe':
        register_tools()
        if args.tool not in TOOLS:
            describe.error(f'未知工具编号 {args.tool!r}，可使用 list 查询')
        print(json.dumps(TOOLS[args.tool][0], ensure_ascii=False, indent=2))
        return 0
    req=None
    try:
        if args.command == 'native-plugin':
            from .native_plugin import cli
            emit('result', **cli(args))
            return 0
        if args.command == 'verify-native-plugin':
            from .native_extension import verify_package
            emit('result', **verify_package(args.package, args.trusted_key))
            return 0
        if args.command == 'status':
            from .workflow import workflow_status
            fields = workflow_status(checked_path(args.output, allow_missing=True), args.task_id)
            emit('result', **fields)
            return 3 if fields['state'] == 'unknown' else 0
        if args.command == 'cancel':
            marker = checked_path(args.marker, allow_missing=True)
            if marker.exists() and (not marker.is_file() or marker.stat().st_size != 0):
                raise InvalidRequest('取消标记位置已有其他文件')
            if not marker.exists():
                with marker.open('xb'):
                    pass
            emit('result', state='cancel_requested', marker=str(marker))
            return 0
        if args.command != 'run':
            req = command_request(args)
        elif args.request == '-':
            req = read_request(sys.stdin.buffer)
        else:
            with Path(args.request).open('rb') as source:
                req = read_request(source)
        emit('result',**execute(req))
        return 0
    except ApprovalRequired as error:
        emit('approval_required', message=str(error))
        return 4
    except AllFilesFailed as error:
        emit('error', message=str(error), type=type(error).__name__, error_code='batch_failed', batch=error.batch)
        return 1
    except BatchPaused as error:
        emit('cancelled', message=str(error), error_code='batch_paused')
        return 2
    except Cancelled as error:
        emit('cancelled',message=str(error),error_code='cancelled', **({'batch': error.omnora_batch_rollback} if hasattr(error, 'omnora_batch_rollback') else {}))
        return 2
    except Exception as error:
        info = safe_failure(error, req)
        emit('error',message=info['reason'],type=info['type'],error_code=info['code'])
        return 1
if __name__=='__main__': sys.exit(main())
