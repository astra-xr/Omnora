import argparse
import importlib.util
import json
import sys
from pathlib import Path
from .core import TOOLS, execute, Cancelled, find_executable
from .protocol import PROTOCOL_VERSION, InvalidRequest, diagnostic_type, emit, error_code, read_request, validate_request
from . import imageops,pdfops,mediaops,fileops,textops,privacyops
from . import studio_files, studio_images, studio_media, studio_pdf, studio_speech
from . import pdfconversion, mediaworkbench, docworkbench
from . import datatools, fileworkbench, privacystudio
from . import advanced_documents, advanced_images, advanced_media, local_index
from . import file_compare, image_models, organize, visual_documents

def engine_availability():
    return {
        'Pillow': True,
        'pypdf': True,
        'pypdfium2': importlib.util.find_spec('pypdfium2') is not None,
        'ffmpeg': find_executable('ffmpeg') is not None,
        'tesseract': find_executable('tesseract') is not None,
        'LibreOffice': textops.office_engine() is not None,
        'whisper-cli': find_executable('whisper-cli') is not None,
        'openpyxl': importlib.util.find_spec('openpyxl') is not None,
        'py7zr': importlib.util.find_spec('py7zr') is not None,
        'PyYAML': importlib.util.find_spec('yaml') is not None,
        'regex': importlib.util.find_spec('regex') is not None,
        'charset-normalizer': importlib.util.find_spec('charset_normalizer') is not None,
        'OpenCV': importlib.util.find_spec('cv2') is not None,
        'pillow-heif': importlib.util.find_spec('pillow_heif') is not None,
    }

def error_message(error, request):
    if error_code(error) == 'insufficient_space':
        return '磁盘空间不足或已达到配额，释放空间后可重试'
    message=str(error)
    if not isinstance(request,dict):
        return message
    steps=request.get('steps')
    items=steps if isinstance(steps,list) else [request]
    secrets=set()
    for item in items:
        if not isinstance(item,dict):
            continue
        params=item.get('params')
        if isinstance(params,dict) and params.get('password'):
            secrets.add(str(params['password']))
    for secret in sorted(secrets,key=len,reverse=True):
        message=message.replace(secret,'[已隐藏]')
    return message


def command_request(args):
    request = {'inputs': args.input, 'output': args.output}
    if args.cancel:
        request['cancel'] = args.cancel
    if args.command == 'apply-workflow':
        with Path(args.file).open('rb') as source:
            request['workflow'] = read_request(source)
        return request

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
        params[key] = value
    return dict(request, tool=args.tool, params=params)


def main():
    sys.stdout.reconfigure(encoding='utf-8',errors='replace')
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest='command',required=True)
    catalogue=sub.add_parser('list',help='列出可配置的工具')
    catalogue.add_argument('--check-engines',action='store_true',help='附上当前环境缺少的引擎')
    sub.add_parser('doctor',help='检查本地依赖')
    sub.add_parser('check-engines', help='使用样本运行外部引擎')
    sub.add_parser('preview-pdf', help='从 stdin 读取页面工作台预览请求')
    sub.add_parser('preview-pdf-compression', help='从 stdin 读取 PDF 压缩预览请求')
    sub.add_parser('preview-rename', help='从 stdin 读取批量改名预览请求')
    sub.add_parser('preview-tool', help='从 stdin 读取选区或媒体预览请求')
    sub.add_parser('preview-image-workbench', help='编辑图片并生成可直接导出的预览')
    sub.add_parser('preview-pdf-reader', help='读取 PDF、搜索或生成带批注的副本')
    sub.add_parser('preview-workflow', help='检查文件和工作流连线，不生成产物')
    run=sub.add_parser('run',help='执行单个工具或工作流')
    run.add_argument('--request',required=True,help='JSON 请求路径，或 - 从 stdin 读取')
    describe = sub.add_parser('describe', help='查看一个工具的参数与输入要求')
    describe.add_argument('tool', choices=sorted(TOOLS))
    apply = sub.add_parser('apply', help='直接指定工具、输入和参数')
    apply.add_argument('tool')
    apply.add_argument('--param', action='append', default=[], metavar='KEY=VALUE')
    apply.add_argument('--params-stdin', action='store_true', help='从标准输入读取 JSON 参数对象')
    workflow = sub.add_parser('apply-workflow', help='用保存的图工作流处理文件')
    workflow.add_argument('file')
    for command in (apply, workflow):
        command.add_argument('-i', '--input', action='append', default=[], help='输入路径，可重复指定')
        command.add_argument('-o', '--output', required=True, help='输出目录')
        command.add_argument('--cancel', help='创建此标记文件可请求取消')
    args=parser.parse_args()
    if args.command=='doctor':
        print(json.dumps(engine_availability(),ensure_ascii=False))
        return 0
    if args.command in ('check-engines', 'preview-pdf', 'preview-pdf-compression', 'preview-rename', 'preview-tool',
                        'preview-image-workbench', 'preview-pdf-reader', 'preview-workflow'):
        request = None
        try:
            if args.command != 'check-engines':
                request = read_request(sys.stdin.buffer)
                validate_request(request)
            if args.command == 'preview-pdf':
                from .pdfworkbench import preview_pages
                result = preview_pages(request)
            elif args.command == 'preview-pdf-compression':
                from .pdfworkbench import preview_compression
                result = preview_compression(request)
            elif args.command == 'preview-rename':
                result = fileops.preview_rename(request)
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
                result = preview_workflow(request, engine_availability())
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
        specs=[spec for spec,_ in TOOLS.values()]
        if args.check_engines:
            from .flow_preview import accepted_formats, output_format
            availability=engine_availability()
            specs=[dict(spec, missing_engines=[engine for engine in spec['engines'] if not availability.get(engine)],
                        flow_accepts=sorted(accepted_formats(spec['id']) or ()),
                        flow_produces=output_format(spec['id'], {})) for spec in specs]
        print(json.dumps(specs,ensure_ascii=False))
        return 0
    if args.command == 'describe':
        print(json.dumps(TOOLS[args.tool][0], ensure_ascii=False, indent=2))
        return 0
    req=None
    try:
        if args.command != 'run':
            req = command_request(args)
        elif args.request == '-':
            req = read_request(sys.stdin.buffer)
        else:
            with Path(args.request).open('rb') as source:
                req = read_request(source)
        emit('result',**execute(req))
        return 0
    except Cancelled as error:
        emit('cancelled',message=str(error),error_code='cancelled')
        return 2
    except Exception as error:
        emit('error',message=error_message(error,req),type=diagnostic_type(error),error_code=error_code(error))
        return 1
if __name__=='__main__': sys.exit(main())
