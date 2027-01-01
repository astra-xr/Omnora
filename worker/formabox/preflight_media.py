"""Bounded, read-only input-header checks; no conversion and no output files."""
from .core import Context, EngineFailed, MissingDependency
from .pdfops import page_intervals


class Rejected(ValueError):
    def __init__(self, field, reason, suggestion, code='invalid_argument'):
        super().__init__(reason)
        self.field, self.suggestion, self.code = field, suggestion, code


PDF_FIELDS = {'pdf.split':'pages','pdf.select':'pages','pdf.split_groups':'groups',
              'pdf.number':'pages','pdf.render':'pages','pdf.crop':'pages','pdf.watermark':'pages',
              'pdf.table_xlsx':'page'}
# Only tools whose actual input contract is unambiguously a PDF. Mixed-input tools,
# reports with retry JSON, image-only tools and editors keep their own validation.
PDF_INPUTS = set(PDF_FIELDS) | set('pdf.merge pdf.compress pdf.compress_target pdf.encrypt pdf.decrypt pdf.text pdf.reverse_pages pdf.duplex_interleave pdf.split_parity pdf.booklet pdf.split_spread pdf.insert_separators'.split())
IMAGE_INPUTS = set('image.convert image.compress image.resize image.transform image.crop image.grid image.stitch'.split())


def inspect_document(tool, path, params, context=None):
    if tool in PDF_INPUTS:
        from pypdf import PdfReader
        from pypdf.errors import PyPdfError
        from .pdf_sandbox import EncryptedPDF, InvalidPDF, isolated_count
        count = None
        if tool != 'pdf.decrypt':
            try:
                count = isolated_count(context or Context(path.parent), path)
            except EncryptedPDF as exc:
                raise Rejected('inputs', str(exc), '请提供未加密副本。', 'pdf_encrypted') from exc
            except InvalidPDF as exc:
                raise Rejected('inputs', str(exc), '请重新导出 PDF。', 'invalid_pdf') from exc
        try:
            if count is None:
                with path.open('rb') as stream:
                    doc = PdfReader(stream)
                    if doc.is_encrypted:
                        password = str(params['password']) if tool == 'pdf.decrypt' else ''
                        if not doc.decrypt(password):
                            raise Rejected('password' if tool == 'pdf.decrypt' else 'inputs',
                                'PDF 已加密：密码不正确或当前工具不能直接读取。',
                                '请使用已知的正确密码打开文档，或先提供可正常打开的未加密副本。','pdf_encrypted')
                    count = len(doc.pages)
        except Rejected: raise
        except PermissionError: raise
        except (PyPdfError, OSError, ValueError, KeyError, IndexError, RecursionError) as exc:
            raise Rejected('inputs','无法读取 PDF 页表，文件可能损坏或内容不是 PDF。',
                           '先用阅读器打开原件，确认完整后重新导入，或重新导出 PDF。','invalid_pdf') from exc
        key = PDF_FIELDS.get(tool)
        if not count:
            raise Rejected('inputs','这份 PDF 没有可处理的页面。','请选择至少有 1 页的 PDF。')
        if tool == 'pdf.insert_separators':
            from .pdf_insert_separators import separator_positions
            try: separator_positions(params,count)
            except ValueError as exc:
                field='every_pages' if params.get('mode')=='interval' else 'after_pages'
                raise Rejected(field,str(exc),f'请按原 PDF 的 {count} 页调整分隔位置。') from exc
        if key:
            groups = str(params.get(key,'')).split('|') if key == 'groups' else [params.get(key,'')]
            if key == 'groups' and any(not group.strip() for group in groups):
                raise Rejected(key, '页码组不能为空。','用 | 分组，例如 1-2|3；每组至少指定一页。')
            try:
                for group in groups:
                    if tool == 'pdf.render':
                        from .pdf_raster import export_count
                        export_count(group, count)
                        continue
                    # Iterating pairs never allocates every selected page.
                    for _ in page_intervals(group,count): pass
            except ValueError as exc:
                raise Rejected(key, str(exc), f'请修改页码参数，有效页码为 {"1" if count==1 else f"1–{count}"}，然后重新执行。','page_out_of_range' if '超出范围' in str(exc) else 'invalid_argument') from exc
    elif tool in IMAGE_INPUTS:
        from PIL import Image
        from .imageops import open_image
        try:
            with open_image(path) as image:
                w,h=image.size
                if getattr(image,'n_frames',1)>1:
                    raise Rejected('inputs','图片含有多帧，此工具仅处理单帧图像。','请先拆分帧或改用动画工具。')
                if w*h>80_000_000:
                    raise Rejected('inputs','图片像素超过 8000 万。','请选用较小的原图。')
                if tool=='image.crop':
                    if image.getexif().get(274) in (5,6,7,8): w,h=h,w
                    if int(params['left'])+int(params['width'])>w or int(params['top'])+int(params['height'])>h:
                        raise Rejected('width', f'裁剪区域超出图片（宽 {w}、高 {h} 像素）。','请缩小裁剪宽高或调整左、上起点。')
        except Rejected: raise
        except PermissionError: raise
        except RuntimeError as exc:
            if str(exc)=='HEIC 输入需要 pillow-heif':
                raise Rejected('inputs','缺少 HEIC 解码组件 pillow-heif。','请安装对应组件，或提供 PNG / JPEG 副本。','missing_dependency') from exc
            raise
        except (Image.DecompressionBombError, OSError, ValueError, SyntaxError) as exc:
            raise Rejected('inputs','无法读取图片头，文件可能损坏、过大或不是支持的图像。',
                           '请先确认原图能打开，必要时重新导出 PNG 或 JPEG。','invalid_image') from exc
    elif tool in ('audio.trim','video.trim','video.gif','video.snapshot','audio.timeline','audio.transcribe','subtitle.extract'):
        # Duration is optional for a generic FFmpeg trim. Unlike the timeline editor
        # it supports >8h and containers without declared duration. Don't reject those.
        from .studio_media import probe
        from .mediaworkbench import media_info,audio_range
        if context is None: context=Context(path.parent)
        if tool in ('audio.timeline','audio.transcribe','subtitle.extract'):
            from .mediaworkbench import TEXT_CODECS
            from .core import integer
            try: duration,tracks=media_info(context,path)
            except ValueError as exc:
                raise Rejected('inputs', '无法取得此工具支持的媒体时长或轨道。',
                               '请先确认文件可播放；此工具支持时长 0.03 秒至 8 小时。') from exc
            subtitles=tool=='subtitle.extract'
            available=tracks['Subtitle' if subtitles else 'Audio']
            label='字幕轨' if subtitles else '音轨'
            if not available:
                raise Rejected('inputs','文件没有'+label+'。','请选择包含对应轨道的媒体文件。')
            try: index=integer(params,'track',0,len(available)-1)
            except ValueError as exc:
                raise Rejected('track',f'所选{label}不存在或编号无效。',f'请从 0–{len(available)-1} 中选择整数编号。') from exc
            if subtitles and available[index]['codec'] not in TEXT_CODECS:
                raise Rejected('track','所选字幕不是支持的文字字幕轨。','请选择文字字幕轨；图像字幕请改用 OCR。')
            if tool=='audio.transcribe' and duration>7200:
                raise Rejected('inputs','单个转写媒体超过 2 小时。','请先拆分音频后分别转写。')
            if tool=='audio.timeline':
                try: audio_range(params,duration)
                except ValueError as exc:
                    raise Rejected('start','音频起止范围无效。',
                                   f'请选择 0–{duration:g} 秒内的起止时间，且保留至少 0.02 秒。') from exc
            return
        try:
            duration,_=probe(context,path,'a' if tool.startswith('audio.') else 'v')
        except EngineFailed as exc:
            if 'matches no streams' in str(exc):
                kind='音轨' if tool.startswith('audio.') else '视频轨'
                raise Rejected('inputs',f'输入没有所需的{kind}。','请选择包含对应轨道的媒体文件。') from exc
            return '时长或音视频轨道未能从文件头确认；由处理引擎复核'
        except (ValueError, TimeoutError):
            return '时长或音视频轨道未能从文件头确认；由处理引擎复核'
        key='time' if tool=='video.snapshot' else 'start'
        # ffmpeg's log rounds duration to centiseconds. Do not reject the ambiguous
        # last centisecond, or require the requested length to end before EOF.
        if float(params[key]) >= duration + .01:
            raise Rejected(key,f'起始时间超出媒体时长（约 {duration:g} 秒）。',
                           f'请将时间调整到 0 秒至约 {duration:g} 秒之间。')
