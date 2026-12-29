from pathlib import Path
import tempfile
import os
import shutil
import wave
from zipfile import ZipFile

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader

from .core import Context, bundled_engine, find_executable
from .imageops import run_tesseract
from .textops import office_export, office_engine


def test_ffmpeg(ctx, engine):
    result = ctx.path('sample.wav')
    ctx.run([engine, '-nostdin', '-loglevel', 'error', '-f', 'lavfi', '-i',
             'sine=frequency=440:sample_rate=16000:duration=0.2', '-c:a', 'pcm_s16le', result], timeout=15)
    with wave.open(str(result), 'rb') as audio:
        if audio.getnframes() != 3200 or not any(audio.readframes(3200)):
            raise RuntimeError('FFmpeg 未输出有效音频')
    return '音频生成测试通过'


def test_tesseract(ctx, engine):
    langs = set(run_tesseract(ctx, engine, '--list-langs', timeout=10).splitlines())
    if 'eng' not in langs:
        raise RuntimeError('缺少英文字库 eng，请在安装目录补齐语言包')
    sample = ctx.path('sample.png')
    with Image.new('RGB', (380, 85), 'white') as image:
        ImageDraw.Draw(image).text((20, 12), 'FORMA BOX', font=ImageFont.load_default(size=42), fill='black')
        image.save(sample)
    language = 'chi_sim+eng' if 'chi_sim' in langs else 'eng'
    with sample.open('rb') as source:
        text = run_tesseract(ctx, engine, 'stdin', 'stdout', '-l', language, '--psm', '7',
                             stdin_file=source, timeout=12)
    if 'FORMA' not in text.upper():
        raise RuntimeError('Tesseract 未识别出测试文字')
    if 'chi_sim' not in langs:
        return '英文识别通过，简体中文字库 chi_sim 缺失'
    return '中英文字库可用，文字识别测试通过'


def test_office(ctx, engine):
    path = ctx.path('sample.docx')
    with ZipFile(path, 'w') as archive:
        archive.writestr('[Content_Types].xml',
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            '</Types>')
        archive.writestr('_rels/.rels',
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '</Relationships>')
        archive.writestr('word/document.xml',
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:body><w:p><w:r><w:t>FormaBox Engine Test</w:t></w:r></w:p></w:body></w:document>')
    # Creating a clean LibreOffice profile on Windows can take over 25 seconds.
    timeout = 60 if os.name == 'nt' else 25
    pdf, = office_export(ctx, [path], "pdf", timeout=timeout, executable=engine)
    document = PdfReader(pdf)
    if len(document.pages) != 1 or 'FormaBox Engine Test' not in (document.pages[0].extract_text() or ''):
        raise RuntimeError('转换结果缺少测试文档正文')
    return 'Word 转 PDF 测试通过'


def test_whisper(ctx, engine):
    help_text = ctx.run([engine, '--help'], timeout=5)
    if '--model' not in help_text or '--file' not in help_text:
        raise RuntimeError('未检测到 whisper-cli 的模型和音频输入选项')
    return 'whisper.cpp 已启动，语音模型在转写时检查'


def check_engines():
    engines = (
        ('LibreOffice', office_engine(), test_office),
        ('ffmpeg', find_executable('ffmpeg'), test_ffmpeg),
        ('tesseract', find_executable('tesseract'), test_tesseract),
        ('whisper-cli', find_executable('whisper-cli'), test_whisper),
    )
    results = {}
    for name, path, check in engines:
        ok = False
        message = '未找到可用程序'
        if path:
            try:
                with tempfile.TemporaryDirectory(prefix='formabox-engine-') as temp:
                    message = check(Context(Path(temp), progress=lambda *args, **fields: None), path)
                    ok = True
            except Exception as error:
                message = str(error).strip()[-650:] or '试跑失败'
        results[name] = dict(ok=ok, path=path or '', message=message)
    return results


def bundled_whisper(ctx, engine):
    from .studio_speech import model_path
    executable = test_whisper(ctx, engine)
    try:
        model = model_path(ctx, False)
    except (ValueError, OSError) as error:
        return 'available', executable + '；本地模型不可用，未试跑推理，也未下载（' + str(error)[:240] + '）'
    sample = ctx.path('probe.wav')
    with wave.open(str(sample), 'wb') as sound:
        sound.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        sound.writeframes(b'\0' * 32000)
    local = ctx.path('model.bin')
    try:
        os.link(model, local)
    except OSError:
        shutil.copyfile(model, local)
    ctx.run([engine, '-m', 'model.bin', '-f', 'probe.wav', '-l', 'en', '-t', '2',
             '-ng', '-nt', '-otxt', '-of', 'probe'], cwd=ctx.root, timeout=30)
    if not (ctx.root/'probe.txt').is_file():
        raise RuntimeError('Whisper 未写出静音样本的结果文件')
    return 'exercised', '已校验本地模型并完成 1 秒静音样本推理；未验证语音识别准确率'


def check_bundled_engines():
    probes = (
        ('LibreOffice', 'soffice', test_office),
        ('ffmpeg', 'ffmpeg', test_ffmpeg),
        ('tesseract', 'tesseract', test_tesseract),
        ('whisper-cli', 'whisper-cli', bundled_whisper),
    )
    results = {}
    for name, key, probe in probes:
        path = bundled_engine(key)
        status, detail, version = 'missing', '未找到随本安装提供的引擎；未调用系统或自定义版本', ''
        if path:
            with tempfile.TemporaryDirectory(prefix='omnora-bundled-check-') as temp:
                ctx = Context(Path(temp),progress=lambda *args,**fields:None)
                try:
                    if key == 'tesseract':
                        details = run_tesseract(ctx,path,'--version',timeout=6)
                    else:
                        details = ctx.run([path, '-version' if key=='ffmpeg' else
                                           '--help' if key=='whisper-cli' else '--version'], timeout=6)
                    version = next((line.strip() for line in details.splitlines() if line.strip()), '')[:160]
                    if key == 'whisper-cli' and not version.lower().startswith(('whisper version','whisper.cpp version')):
                        version = ''  # help banner is not a version
                except Exception:
                    pass  # Version flag support and a successful probe are distinct.
                try:
                    report = probe(ctx,path)
                    status,detail = report if isinstance(report,tuple) else ('exercised',report)
                except Exception as error:
                    status, detail = 'failed', str(error).strip()[-650:] or '样本试跑失败'
        results[name] = dict(ok=status == 'exercised', path=path or '', message=detail,
                             status=status, version=version, bundled=True)
    return results
