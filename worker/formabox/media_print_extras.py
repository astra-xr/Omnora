"""Offline subtitle matching, podcast markers, and dimensioned print proofs."""
from bisect import bisect_left
import io
import re

from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject, RectangleObject

from .core import number, integer, param, tool
from .mediaworkbench import media_info
from .pdfworkbench import rgb_image
from .subtitles import Cue, Subtitles, convert_text, format_time, parse_time, read_subtitles, write_subtitles


@tool('subtitle.align_dual','字幕','双语字幕时间对齐',[
    param('minimum_ms','最小重叠毫秒','1','number'),
],minimum=2,maximum=2,description='按输入顺序，依时间重叠一对一配对 SRT / VTT 字幕。双语字幕分两行，未配对条目单独列出。')
def dual_subtitles(ctx, inputs, params):
    minimum = integer(params,'minimum_ms',1,10_000)
    source = []
    for path in inputs:
        source.append(sorted((c for c in read_subtitles(ctx,path).blocks if isinstance(c,Cue)),
                             key=lambda cue:(cue.start,cue.end)))
    first, second = source
    starts = [c.start for c in second]
    latest = 0
    used, paired, missed = set(), [], []
    comparisons = 0
    def text(c):
        return ' '.join(convert_text(c.text,'txt').split())
    second_text = [text(c) for c in second]
    for a in first:
        ctx.check()
        while latest<len(second) and second[latest].end<a.start+minimum:
            latest+=1
        best = None
        a_text = text(a)
        bound = bisect_left(starts,a.end-minimum+1)
        comparisons += max(0,bound-latest)
        if comparisons>3_000_000: raise ValueError('字幕时间重叠过密，请先拆分为较短的区段')
        for i in range(latest,bound):
            if i in used:
                continue
            b = second[i]
            overlap = min(a.end,b.end)-max(a.start,b.start)
            if overlap >= minimum and a_text and second_text[i]:
                rank = (overlap,-abs(a.start-b.start),-i)
                if best is None or rank>best[0]:
                    best = rank,i,b
        if best is None:
            missed.append((1,a))
        else:
            _,i,b = best
            used.add(i)
            paired.append(Cue(max(a.start,b.start),min(a.end,b.end),a_text+'\n'+second_text[i]))
    missed.extend((2,b) for i,b in enumerate(second) if i not in used)
    out = []
    if paired:
        dest=ctx.path('对齐双语.srt')
        write_subtitles(ctx,Subtitles('srt',(),tuple(sorted(paired,key=lambda c:c.start))),dest,'srt')
        out.append(dest)
    report=ctx.path('未对齐字幕.txt')
    with report.open('x',encoding='utf-8') as f:
        f.write(f'对齐：{len(paired)} 对；未对齐：{len(missed)} 条\n')
        for track,c in sorted(missed,key=lambda x:(x[1].start,x[0])):
            ctx.check()
            f.write(f'{track} · {format_time(c.start,"srt")} → {format_time(c.end,"srt")} · {text(c)}\n')
    return [*out,report]


def marker_time(value):
    if re.fullmatch(r'\d{1,5}(?:\.\d{1,3})?',value):
        return round(float(value)*1000)
    if re.fullmatch(r'\d{1,3}:[0-5]\d(?:\.\d{1,3})?',value):
        minute,sec=value.split(':')
        return int(minute)*60_000+round(float(sec)*1000)
    if re.fullmatch(r'\d{2}:[0-5]\d:[0-5]\d(?:\.\d{1,3})?',value):
        return parse_time(value,'vtt') if '.' in value and len(value.split('.')[-1])==3 else marker_time(value.split(':',1)[1])+int(value[:2])*3600_000
    raise ValueError('标记时间应为秒数、分:秒或时:分:秒')


@tool('audio.podcast_chapters','音频','播客章节标记导出',[
    param('markers','每行「时间 章节名」；从 0 开始，或用分号隔开',''),
],maximum=1,engines=['ffmpeg'],description='从音轨波形标记选定起点，导出章节文本及 FFmetadata；只读取媒体时长，不改写或重新编码音频。')
def podcast_chapters(ctx,inputs,params):
    raw=params['markers']
    if not raw.strip() or len(raw)>24_000: raise ValueError('请输入最多 24,000 字符的章节标记')
    if not all(x not in raw for x in ('\x00','\x0b','\x0c')): raise ValueError('标记含无效控制字符')
    duration,tracks=media_info(ctx,inputs[0])
    if not tracks['Audio']: raise ValueError('输入没有音轨')
    end=round(duration*1000)
    markers=[]
    for line in re.split(r'[;\n\r]+',raw):
        if not line.strip(): continue
        ctx.check()
        match=re.fullmatch(r'(\S+)\s+(.+)',line.strip())
        if not match: raise ValueError('每条标记需有时间和非空标题')
        time,title=marker_time(match[1]),match[2].strip()
        if not title or len(title)>160 or any(ord(c)<32 for c in title): raise ValueError('章节名不合法')
        if not 0<=time<end or (markers and time<=markers[-1][0]) or len(markers)>=200:
            raise ValueError('章节需按顺序排列，不能重复或超出音轨时长，最多 200 项')
        markers.append((time,title))
    if not markers or markers[0][0]!=0: raise ValueError('首个章节须从 0 开始')
    txt=ctx.path('播客章节.txt')
    metadata=ctx.path('播客章节.ffmetadata')
    with txt.open('x',encoding='utf-8') as text, metadata.open('x',encoding='utf-8') as data:
        data.write(';FFMETADATA1\n')
        for index,(time,title) in enumerate(markers):
            escaped=re.sub(r'([\\=#;])',r'\\\1',title)
            stop=markers[index+1][0] if index+1<len(markers) else end
            text.write(f'{format_time(time,"vtt")} {title}\n')
            data.write(f'[CHAPTER]\nTIMEBASE=1/1000\nSTART={time}\nEND={stop}\ntitle={escaped}\n')
    return [txt,metadata]


PT_PER_MM=72/25.4


def proof_marks(left,bottom,right,top):
    # Vector marks; the 10-mm line and 1-mm ticks remain precise at any DPI.
    lines=[]
    def line(x,y,a,b):
        lines.append(f'{x:.5f} {y:.5f} m {a:.5f} {b:.5f} l S')
    gap=2*PT_PER_MM
    length=4*PT_PER_MM
    for x,d in ((left,-1),(right,1)):
        for y,t in ((bottom,-1),(top,1)):
            line(x+d*gap,y,x+d*(gap+length),y)
            line(x,y+t*gap,x,y+t*(gap+length))
    ruler=bottom-5*PT_PER_MM
    line(left,ruler,left+10*PT_PER_MM,ruler)
    for i in range(11):
        x=left+i*PT_PER_MM
        line(x,ruler,x,ruler+PT_PER_MM*(2 if i in (0,5,10) else 1))
    return ('q 0 G 0.35 w\n'+'\n'.join(lines)+'\nQ\n').encode('ascii')


@tool('image.print_proof','图片','实际尺寸打印打样 PDF',[
    param('width_mm','成品宽度 mm','100','number'),param('height_mm','成品高度 mm','150','number'),
    param('dpi','图片栅格 DPI','200','number'),
],maximum=12,engines=['Pillow','pypdf'],description='按指定成品毫米尺寸等比排版；每张图片一页，向外附裁切线与精确 10 mm 核尺。打印时选 100% 或实际大小。')
def print_proof(ctx,inputs,params):
    w=number(params,'width_mm',15,500)
    h=number(params,'height_mm',15,500)
    dpi=integer(params,'dpi',96,300)
    px,py=round(w*dpi/25.4),round(h*dpi/25.4)
    if px*py>30_000_000 or px*py*len(inputs)>60_000_000: raise ValueError('打样像素过多，请减少页数、尺寸或 DPI')
    margin=10*PT_PER_MM
    wp,hp=w*PT_PER_MM,h*PT_PER_MM
    writer=PdfWriter()
    for i,path in enumerate(inputs):
        ctx.tick(i,len(inputs),'生成打印打样')
        with rgb_image(path,(px,py)) as art, Image.new('RGB',(px,py),'white') as sheet, io.BytesIO() as encoded:
            sheet.paste(art,((px-art.width)//2,(py-art.height)//2))
            sheet.save(encoded,'PDF',resolution=dpi,quality=94)
            art_page=PdfReader(encoded).pages[0]
            width,height=float(art_page.mediabox.width),float(art_page.mediabox.height)
            page=writer.add_blank_page(wp+2*margin,hp+2*margin)
            page.merge_transformed_page(art_page,(wp/width,0,0,hp/height,margin,margin))
            page.trimbox=RectangleObject([margin,margin,margin+wp,margin+hp])
            marks=DecodedStreamObject()
            marks.set_data(proof_marks(margin,margin,margin+wp,margin+hp))
            contents=page.get_contents()
            contents.set_data(contents.get_data()+b'\n'+marks.get_data())
            page.replace_contents(contents)
    out=ctx.path('实际尺寸打印打样.pdf')
    with out.open('xb') as file:
        writer.write(file)
    return [out]
