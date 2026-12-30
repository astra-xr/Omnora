"""Convert a selected embedded PGS stream into editable SRT using local OCR."""
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageOps

from .core import integer, param, tool
from .imageops import ocr_engine, run_tesseract
from .mediaops import ffmpeg_input
from .media_sandbox import run_ffmpeg
from .subtitles import Cue, Subtitles, write_subtitles


def u16(data, at):
    return int.from_bytes(data[at:at+2], 'big')


def decode_pixels(data, width, height):
    result = bytearray(width * height)
    offset = x = y = 0
    while offset < len(data):
        color = data[offset]
        offset += 1
        count = 1
        if color == 0:
            if offset >= len(data): raise ValueError('PGS RLE 数据截断')
            flag = data[offset]
            offset += 1
            if flag == 0:
                if x != width: raise ValueError('PGS 图像行宽无效')
                y += 1
                x = 0
                continue
            count = flag & 63
            if flag & 64:
                if offset >= len(data): raise ValueError('PGS RLE 数据截断')
                count = (count << 8) + data[offset]
                offset += 1
            if flag & 128:
                if offset >= len(data): raise ValueError('PGS RLE 数据截断')
                color = data[offset]
                offset += 1
        if not count or y >= height or count > width-x:
            raise ValueError('PGS 图像数据超出边界')
        at = y*width+x
        result[at:at+count] = bytes([color])*count
        x += count
    if not (y == height and x == 0 or y == height-1 and x == width):
        raise ValueError('PGS 图像缺少行')
    return bytes(result)


def displays(stream, check):
    palettes, objects = {}, {}
    composition = None
    segments = 0
    last_pts = None
    epoch = 0
    while header := stream.read(13):
        check()
        segments += 1
        if segments > 150000 or len(header) != 13 or header[:2] != b'PG':
            raise ValueError('PGS 分段格式错误或数量过多')
        pts = int.from_bytes(header[2:6], 'big')
        if last_pts is not None and last_pts - pts > 2**31:
            epoch += 2**32
        last_pts = pts
        typ, size = header[10], u16(header, 11)
        data = stream.read(size)
        if len(data) != size: raise ValueError('PGS 分段数据截断')
        if typ == 0x16:
            if len(data) < 11: raise ValueError('PGS 组合无效')
            w, h = u16(data, 0), u16(data, 2)
            if not 0 < w*h <= 4096*2160 or data[10] > 16: raise ValueError('PGS 画面超出限制')
            if data[7] & 128:
                palettes.clear()
                objects.clear()
            refs = []
            offset = 11
            for _ in range(data[10]):
                if offset+8 > len(data): raise ValueError('PGS 对象定位截断')
                identity, flags = u16(data, offset), data[offset+3]
                x, y = u16(data, offset+4), u16(data, offset+6)
                offset += 8
                crop = None
                if flags & 128:
                    if offset+8 > len(data): raise ValueError('PGS 裁剪数据截断')
                    crop = tuple(u16(data, offset+i) for i in (0,2,4,6))
                    offset += 8
                refs.append((identity,x,y,crop))
            composition = (round((epoch+pts)/90), w, h, data[9], refs)
        elif typ == 0x14:
            if len(data) < 2 or (len(data)-2)%5: raise ValueError('PGS 调色板无效')
            palette = palettes.setdefault(data[0], [0]*256)
            for i in range(2,len(data),5):
                palette[data[i]] = data[i+4]
        elif typ == 0x15:
            if len(data) < 4: raise ValueError('PGS 图像段无效')
            identity, flags = u16(data,0), data[3]
            if flags & 128:
                if len(data) < 11: raise ValueError('PGS 图像头截断')
                n = int.from_bytes(data[4:7],'big')-4
                w,h = u16(data,7),u16(data,9)
                if not 0 < w*h <= 4096*2160 or not 0 < n <= 16_000_000 or identity not in objects and len(objects)>=16:
                    raise ValueError('PGS 图像数据超限')
                objects[identity] = (w,h,n,bytearray(data[11:]))
            elif identity in objects:
                objects[identity][3].extend(data[4:])
            else: raise ValueError('PGS 图像首段缺失')
            _,_,n,buffer = objects[identity]
            if len(buffer)>n or sum(len(o[3]) for o in objects.values())>32_000_000 or flags & 64 and len(buffer)!=n:
                raise ValueError('PGS 图像段长度无效')
        elif typ == 0x80 and composition is not None:
            timestamp,w,h,pid,refs = composition
            composition = None
            if not refs:
                yield timestamp,None
                continue
            canvas = Image.new('L',(w,h))
            if pid not in palettes: raise ValueError('PGS 缺少调色板')
            for identity,x,y,crop in refs:
                if identity not in objects: raise ValueError('PGS 缺少图像对象')
                ow,oh,n,buffer = objects[identity]
                if len(buffer)!=n: raise ValueError('PGS 图像未接收完整')
                image = Image.frombytes('L',(ow,oh),decode_pixels(buffer,ow,oh)).point(palettes[pid])
                if crop:
                    a,b,c,d = crop
                    if not c or not d or a+c>ow or b+d>oh: raise ValueError('PGS 裁剪范围无效')
                    image = image.crop((a,b,a+c,b+d))
                canvas.paste(255,(x,y,x+image.width,y+image.height),image)
            bbox = canvas.getbbox()
            yield timestamp,ImageOps.expand(ImageOps.invert(canvas.crop(bbox)),border=12,fill=255) if bbox else None


@tool('subtitle.pgs_ocr','字幕','PGS 图像字幕识别为 SRT',[
    param('stream','字幕轨道序号，从 0 开始','0','number'),
    param('language','Tesseract 语言','eng','choice',['eng','chi_sim','chi_tra','jpn','kor','chi_sim+eng']),
],maximum=1,engines=['ffmpeg','tesseract','Pillow'],
description='选择视频内的 PGS 图像字幕轨道，用本地 Tesseract 识别并输出 SRT。请校对识别结果。')
def pgs_ocr(ctx,inputs,p):
    index = integer(p,'stream',0,127)
    lang = p['language']
    if lang not in {'eng','chi_sim','chi_tra','jpn','kor','chi_sim+eng'}: raise ValueError('请选择支持的 OCR 语言')
    cues = []
    engine = ocr_engine(ctx, lang)
    with TemporaryDirectory(prefix='omnora-pgs-') as scratch:
        source = Path(scratch)/'track.sup'
        png = Path(scratch)/'cue.png'
        cmd = ffmpeg_input(inputs[0])
        cmd.insert(1, '-copyts')
        run_ffmpeg(ctx, [*cmd,'-map',f'0:s:{index}','-c:s','copy','-fs','134217728','-f','sup',str(source)],
                   source=inputs[0], target=source, timeout=600)
        if not source.is_file() or source.stat().st_size >= 134_217_728: raise ValueError('字幕轨过大或不是可读取的 PGS')
        active = None
        with source.open('rb') as stream:
            for count,(pts,image) in enumerate(displays(stream,ctx.check)):
                if count>=10000: raise ValueError('PGS 字幕事件过多')
                if active and pts>active[0]:
                    cues.append(Cue(active[0],pts,active[1]))
                active = None
                if image:
                    image.save(png)
                    txt = Path(scratch)/'cue.txt'
                    with png.open('rb') as ocr_input, txt.open('wb') as ocr_output:
                        run_tesseract(ctx,engine,'stdin','stdout','-l',lang,'--psm','6',timeout=45,
                                      stdin_file=ocr_input,stdout_file=ocr_output)
                    output = txt.read_text(encoding='utf-8')
                    cleaned = '\n'.join(x.strip() for x in output.splitlines() if x.strip())
                    if cleaned: active = (pts,cleaned)
                if count % 10 == 0: ctx.tick(count,0,'识别图像字幕')
        if active: cues.append(Cue(active[0],active[0]+2000,active[1]))
    if not cues: raise ValueError('PGS 轨道未识别到文字')
    dest = ctx.path('PGS字幕.srt')
    write_subtitles(ctx,Subtitles('srt',(),tuple(cues)),dest,'srt')
    return [dest]
