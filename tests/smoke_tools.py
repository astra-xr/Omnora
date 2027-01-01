"""Run every registered tool against local files through the desktop CLI protocol."""

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import struct
import sys
import tempfile
import wave
import zipfile

from PIL import Image, ImageDraw, ImageFont, PngImagePlugin
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Text
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from openpyxl import load_workbook

from formabox.__main__ import engine_availability
from formabox.core import TOOLS, exe, register_tools


def pgs_fixture():
    width, height = 240, 66
    image = Image.new('L', (width, height))
    ImageDraw.Draw(image).text((5, 5), 'HELLO', font=ImageFont.load_default(36), fill=1)
    pixels = image.tobytes()
    raw = b''.join(
        b''.join(b'\x01' if pixel else b'\x00\x01' for pixel in pixels[row:row + width]) + b'\x00\x00'
        for row in range(0, len(pixels), width)
    )

    def segment(time, kind, value=b''):
        return struct.pack('>2sIIBH', b'PG', time * 90, time * 90, kind, len(value)) + value

    def composition(objects):
        return struct.pack('>HHBHBBBB', 320, 180, 16, 0, 128 if objects else 0, 0, 0, objects)

    placement = struct.pack('>HBBHH', 1, 0, 0, 20, 100)
    image_data = struct.pack('>HBB', 1, 0, 192) + (len(raw) + 4).to_bytes(3, 'big')
    image_data += struct.pack('>HH', width, height) + raw
    return (segment(1000, 22, composition(1) + placement)
            + segment(1000, 20, bytes([0, 0, 0, 16, 128, 128, 0, 1, 235, 128, 128, 255]))
            + segment(1000, 21, image_data) + segment(1000, 128)
            + segment(3000, 22, composition(0)) + segment(3000, 128))


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def image_info(path):
    with Image.open(path) as image:
        image.load()
        return image.format, image.size


def image_modified(path):
    with Image.open(path) as image:
        return image.size == (320, 240) and image.convert('RGB').getextrema() != ((255, 255), (0, 0), (0, 0))


def pdf_pages(path):
    return len(PdfReader(path).pages)


def word_body_contains(path, *parts):
    with zipfile.ZipFile(path) as archive:
        body = archive.read('word/document.xml')
    return all(part in body for part in parts)


def text_pdf(path, value):
    writer = PdfWriter()
    page = writer.add_blank_page(320, 200)
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'),
                             NameObject('/Subtype'): NameObject('/Type1'),
                             NameObject('/BaseFont'): NameObject('/Helvetica')})
    page[NameObject('/Resources')] = DictionaryObject({
        NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)})
    })
    contents = DecodedStreamObject()
    contents.set_data(f'BT /F1 20 Tf 30 120 Td ({value}) Tj ET'.encode('ascii'))
    page[NameObject('/Contents')] = writer._add_object(contents)
    writer.write(path)


def epub_fixture(path):
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('mimetype', 'application/epub+zip')
        archive.writestr('META-INF/container.xml',
            '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
            '<rootfile full-path="OEBPS/book.opf"/></rootfiles></container>')
        archive.writestr('OEBPS/book.opf',
            '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">'
            '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="id">urn:fixture:omnora</dc:identifier>'
            '<dc:title>示例电子书</dc:title><dc:language>zh-CN</dc:language></metadata><manifest>'
            '<item id="c1" href="chapter.xhtml" media-type="application/xhtml+xml"/></manifest>'
            '<spine><itemref idref="c1"/></spine></package>')
        archive.writestr('OEBPS/chapter.xhtml',
            '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>第 1 章</title></head>'
            '<body><p>电子书正文</p><script>隐藏脚本</script></body></html>')

def workbook_rows(path):
    book = load_workbook(path, read_only=True)
    try:
        return list(book.active.values)
    finally:
        book.close()


def media_test(path, stream):
    subprocess.run([exe('ffmpeg'), '-v', 'error', '-xerror', '-i', str(path),
                    '-map', stream, '-f', 'null', '-'], check=True, capture_output=True)
    return path.stat().st_size > 0


def wav_duration(path):
    with wave.open(str(path), 'rb') as audio:
        return audio.getnframes() / audio.getframerate()


def write_audio_fixture(path, rate, frames, sample):
    with wave.open(str(path), 'wb') as audio:
        audio.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        audio.writeframes(sample.to_bytes(2, 'little', signed=True) * frames)


def verify_concat(path):
    with wave.open(str(path), 'rb') as audio:
        if (audio.getframerate(), audio.getnchannels(), audio.getnframes()) != (48000, 2, 84000):
            return False
        audio.setpos(24000)
        first = int.from_bytes(audio.readframes(1)[:2], 'little', signed=True)
        audio.setpos(72000)
        second = int.from_bytes(audio.readframes(1)[:2], 'little', signed=True)
        return first > 0 > second


def check_new_tools(check, samples, image, pdf, captions, plain, other, raw_json):
    def csv_rows(path):
        with path.open(encoding='utf-8-sig', newline='') as stream:
            return list(csv.reader(stream))

    def same_pixels(path, original):
        with Image.open(path) as actual, Image.open(original) as expected:
            return actual.size == expected.size and actual.convert('RGBA').tobytes() == expected.convert('RGBA').tobytes()

    check('image.contact_sheet', [image],
          lambda p: image_info(p[0])[0] == 'PNG' and len(read_json(p[-1])['pages'][0]['items']) == 1)
    check('image.resolution_audit', [image], lambda p: read_json(p[0])['totals']['pass'] == 1)
    check('image.palette', [image], lambda p: '#FF0000' in p[-1].read_text(encoding='utf-8'))
    bordered = samples / '留边图片.png'
    picture = Image.new('RGBA', (25, 21), (0, 0, 0, 0))
    picture.paste('red', (3, 4, 22, 17))
    picture.save(bordered)
    check('image.trim_border', [bordered], lambda p: image_info(p[0])[1] == (19, 13))
    check('image.pad_canvas', [bordered], lambda p: image_info(p[0])[1] == (31, 28),
          {'width': 31, 'height': 28})
    split = check('image.tile_split', [bordered], lambda p: len(p) == 7,
                  {'rows': 2, 'columns': 3, 'include_index': True})
    tiles = [path for path in reversed(split) if path.suffix == '.png']
    check('image.tile_join', tiles or [None], lambda p: same_pixels(p[0], bordered))

    check('pdf.split_parity', [pdf], lambda p: [pdf_pages(path) for path in p] == [1, 1])
    check('pdf.page_labels_index', [pdf], lambda p: read_json(p[0])['page_count'] == 2)
    check('pdf.reverse_pages', [pdf],
          lambda p: [int(page.mediabox.width) for page in PdfReader(p[0]).pages] == [400, 200])
    check('pdf.insert_separators', [pdf],
          lambda p: [int(page.mediabox.width) for page in PdfReader(p[0]).pages] == [200, 200, 400],
          {'mode': 'selected', 'after_pages': '1'})
    booklet_source = samples / '小册子五页.pdf'
    booklet_writer = PdfWriter()
    for index in range(5):
        booklet_writer.add_blank_page(180 + 10 * index, 300)
    booklet_writer.write(booklet_source)
    check('pdf.booklet', [booklet_source],
          lambda p: pdf_pages(p[0]) == 4
          and all(840 < float(page.mediabox.width) < 844 and
                  594 < float(page.mediabox.height) < 597 and page.rotation == 0
                  for page in PdfReader(p[0]).pages),
          {'paper': 'a4', 'binding': 'left'})
    spread_source = samples / '双页与单页混合.pdf'
    spread_writer = PdfWriter()
    spread_writer.add_blank_page(500, 300)
    spread_writer.add_blank_page(160, 300)
    spread_writer.write(spread_source)
    check('pdf.split_spread', [spread_source],
          lambda p: len(p) == 1 and
          [(round(float(page.mediabox.width)), round(float(page.mediabox.height)))
           for page in PdfReader(p[0]).pages] == [(300, 300), (200, 300), (160, 300)],
          {'cut_percent': 40, 'order': 'right_first', 'non_landscape': 'keep'})
    second_pdf = samples / '反面.pdf'
    writer = PdfWriter()
    writer.add_blank_page(250, 320)
    writer.add_blank_page(350, 320)
    writer.write(second_pdf)
    check('pdf.duplex_interleave', [pdf, second_pdf],
          lambda p: [int(page.mediabox.width) for page in PdfReader(p[0]).pages] == [200, 250, 400, 350])
    duplicates_pdf = samples / '重复页.pdf'
    writer = PdfWriter()
    for _ in range(2):
        writer.add_blank_page(200, 300)
    writer.write(duplicates_pdf)
    check('pdf.duplicate_page_report', [duplicates_pdf],
          lambda p: read_json(p[0])['groups'] == [{'pages': [1, 2], 'white_thumbnail': True}])

    check('subtitle.split_at', [captions], lambda p: len(p) == 2 and '00:00:00,000' in p[1].read_text(encoding='utf-8'),
          {'cuts': '2'})
    check('subtitle.clip_range', [captions],
          lambda p: '00:00:00,000 --> 00:00:00,750' in p[0].read_text(encoding='utf-8'),
          {'start': '1.25', 'end': '2', 'rebase_to_zero': True})
    repeated = samples / '重复字幕.srt'
    repeated.write_bytes(b'1\n00:00:00,000 --> 00:00:01,000\nhello\n\n2\n00:00:01,000 --> 00:00:02,000\nhello\n')
    check('subtitle.merge_duplicates', [repeated],
          lambda p: p[0].read_text(encoding='utf-8').count('hello') == 1
          and '00:00:00,000 --> 00:00:02,000' in p[0].read_text(encoding='utf-8'))
    check('subtitle.join_segments', [captions, repeated],
          lambda p: '00:00:12,500 --> 00:00:13,500' in p[0].read_text(encoding='utf-8'), {'offsets': '0,12.5'})

    first_csv, second_csv = samples / '旧.csv', samples / '新.csv'
    first_csv.write_bytes(b'id,value\n1,old\n')
    second_csv.write_bytes(b'id,value\n1,new\n2,extra\n')
    check('data.csv_append_rows', [first_csv, second_csv],
          lambda p: csv_rows(p[0]) == [['id', 'value'], ['1', 'old'], ['1', 'new'], ['2', 'extra']])
    check('data.csv_split_rows', [second_csv],
          lambda p: [csv_rows(path)[1] for path in p] == [['1', 'new'], ['2', 'extra']], {'rows_per_part': 1})
    check('data.csv_column_profile', [second_csv], lambda p: read_json(p[0])['data_rows'] == 2)
    check('data.csv_compare', [first_csv, second_csv],
          lambda p: read_json(p[0])['summary']['changed'] == 1 and read_json(p[0])['summary']['added'] == 1,
          {'key_column': 'id'})
    check('data.csv_join', [first_csv, second_csv],
          lambda p: csv_rows(p[0]) == [['id', 'value', 'value_右表'], ['1', 'old', 'new']]
          and read_json(p[1])['matched_left_rows'] == 1 and read_json(p[1])['unused_right_rows'] == 1,
          {'left_keys': '["id"]'})
    unpivot = samples / '宽表.tsv'
    unpivot.write_text('编号\t一月\t二月\n001\t12\t\n002\t0\t34\n', encoding='utf-8')
    check('data.csv_unpivot', [unpivot],
          lambda p: len(p) == 1 and csv_rows(p[0]) ==
          [['编号', '月份', '数量'], ['001', '一月', '12'], ['002', '二月', '34'], ['002', '一月', '0']],
          {'id_columns': '["编号"]', 'value_columns': '["二月","一月"]',
           'field_column': '月份', 'value_column': '数量', 'skip_empty': 'true'})
    grouped = samples / '分组流水.tsv'
    grouped.write_text('编号\t批次\t金额\n001\t甲\t-0.1\n1\t甲\t1.5\n001\t甲\t-0.2\n003\t乙\t\n',
                       encoding='utf-8')
    check('data.csv_group', [grouped],
          lambda p: len(p) == 1 and csv_rows(p[0]) ==
          [['编号', '批次', '记录数', '求和值', '空值数'], ['001', '甲', '2', '-0.3', '0'],
           ['1', '甲', '1', '1.5', '0'], ['003', '乙', '1', '', '1']],
          {'key_columns': '["编号","批次"]', 'sum_column': '金额'})
    duplicate_csv = samples / '重复.csv'
    duplicate_csv.write_bytes(b'id,value\n1,old\n1,new\n')
    check('data.csv_duplicate_keys', [duplicate_csv],
          lambda p: read_json(p[0])['duplicate_group_count'] == 1, {'key_columns': '["id"]'})
    changed_json = samples / '新快照.json'
    changed_json.write_text('{"a": 2, "b": "中文"}', encoding='utf-8')
    check('data.json_compare', [raw_json, changed_json], lambda p: read_json(p[0])['summary']['changed'] == 1)
    check('data.json_extract_pointer', [raw_json], lambda p: read_json(p[0]) == '中文', {'pointer': '/b'})

    check('text.join_with_index', [plain, other], lambda p: read_json(p[1])['total_lines'] == 5)
    check('text.number_lines', [plain], lambda p: '1\t中文' in p[0].read_text(encoding='utf-8-sig'))
    check('text.extract_lines', [plain], lambda p: p[0].read_text(encoding='utf-8-sig') == 'abc\n',
          {'ranges': '4'})
    check('text.find_context', [plain], lambda p: read_json(p[0])['matching_lines'] == 2, {'query': '中文'})
    mixed = samples / '复习.md'
    source_bytes = b'\xef\xbb\xbf' + '# 复习\r\n一\r二\n\n'.encode('utf-8')
    mixed.write_bytes(source_bytes)
    check('text.normalize_newlines', [mixed],
          lambda p: len(p) == 1 and p[0].suffix == '.md'
          and p[0].read_bytes() == b'\xef\xbb\xbf' + '# 复习\r\n一\r\n二\r\n'.encode('utf-8')
          and mixed.read_bytes() == source_bytes, {'ending': 'CRLF', 'final_break': '去掉最后一个'})

    notes = samples / '讲义.markdown'
    chapters = [b'\xef\xbb\xbf' + '# 讲义\r'.encode(), '## 一\r\n~~~\n## 示例\n~~~\r'.encode(), '## 二'.encode()]
    notes.write_bytes(b''.join(chapters))
    sections = check('doc.split_markdown', [notes],
                     lambda p: len(p) == 4 and [item.read_bytes() for item in p[:3]] == chapters
                     and read_json(p[3])['sections'][1] == dict(part=2, level=2, start_line=2, end_line=5)
                     and notes.read_bytes() == b''.join(chapters), {'include_index': 'true'})
    check('doc.join_markdown', sections[:3] or [None],
          lambda p: len(p) == 1 and p[0].name == 'joined.md' and p[0].read_bytes() == notes.read_bytes()
          and [item.read_bytes() for item in sections[:3]] == chapters, {'reassemble': True})


def check_delivery_tools(check, samples, handoff):
    """Round-trip real CLI outputs, including equal-size edits and anonymous reports."""
    def valid_zip(paths):
        path, = paths
        report = read_json(path)
        return (report['source'] == 'zip_handoff' and report['verdict'] == 'match'
                and report['counts']['matched'] == sum(report['counts'].values()) == 1
                and report['details'] == [] and report['skipped_special'] == 0)

    zip_report = check('file.verify_zip_handoff', handoff or [None], valid_zip)

    tree = samples / '校验目录'
    nested = tree / '子目录'
    nested.mkdir(parents=True)
    payload = nested / '原文.txt'
    payload.write_bytes(b'verify me')
    check('folder.tree_inventory', [tree], lambda p: '原文.txt' in p[0].read_text(encoding='utf-8-sig'))
    check('folder.extension_summary', [tree],
          lambda p: read_json(p[0])['groups'] == [{'extension': '.txt', 'files': 1, 'logical_bytes': 9}])

    def manifest():
        expected = {p.relative_to(tree).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in tree.rglob('*') if p.is_file()}
        return check('folder.file_hash_manifest', [tree],
                     lambda paths: len(paths) == 1 and
                     {r['path']: r['sha256'] for r in read_json(paths[0])['files']} == expected)

    def valid_folder(paths):
        path, = paths
        report = read_json(path)
        return (report['source'] == 'folder_manifest' and report['verdict'] == 'differences'
                and report['counts']['hash_mismatch'] == sum(report['counts'].values()) == 1
                and report['details'] == [dict(path='子目录/原文.txt', status='hash_mismatch')]
                and report['omitted_details'] == 0 and payload.read_bytes() == b'change me')

    old = manifest()
    payload.write_bytes(b'change me')
    folder_report = check('folder.verify_hash_manifest', [tree, *(old or [None])], valid_folder)

    def valid_comparison(paths):
        path, = paths
        report = read_json(path)
        return (report['verdict'] == 'differences' and report['input_file_counts'] == [1, 2]
                and report['counts'] == dict(unchanged=0, changed=1, possible_moves=0, added=1, removed=0)
                and report['details'] == [] and report['omitted_details'] == 2
                and not report['relative_paths_included'] and payload.name not in json.dumps(report, ensure_ascii=False))

    (tree / '新增.txt').write_bytes(b'new')
    new = manifest() if old else []  # Never overwrite a failed first manifest with a second pass.
    check('folder.compare_hash_manifests', old + new if old and new else [None], valid_comparison)

    def valid_summary(paths):
        path, = paths
        report = read_json(path)
        return (report['verdict'] == 'differences' and report['summary'] == '有差异'
                and [(row['source'], row['verdict']) for row in report['reports']]
                == [('zip_handoff', 'match'), ('folder_manifest', 'differences')]
                and report['counts']['matched'] == report['counts']['hash_mismatch'] == 1
                and sum(report['counts'].values()) == 2 and report['details'] == []
                and not report['relative_paths_included'] and payload.name not in json.dumps(report, ensure_ascii=False))

    reports = zip_report + folder_report if zip_report and folder_report else [None]
    summary = check('file.collect_delivery_reports', reports, valid_summary, {'format': 'json'})

    def valid_order(paths):
        data = read_json(paths[0])
        return (data['requested'] == [dict(path='子目录/原文.txt', reason='hash_mismatch', bytes=9,
                                          sha256=hashlib.sha256(b'verify me').hexdigest())]
                and data['original']['counts']['extra'] == 1
                and '新增.txt' not in paths[0].read_text(encoding='utf-8'))

    # Avoid masking an earlier failure on this tool with a later success.
    if folder_report:
        order = check('folder.verify_hash_manifest', [old[0], tree], valid_order,
                      {'mode': '生成补交单（含相对路径和摘要）'})
        if order:
            sender = samples / '补交来源'
            (sender / '子目录').mkdir(parents=True)
            (sender / '子目录' / '原文.txt').write_bytes(b'verify me')
            (sender / '未请求.txt').write_bytes(b'private')
            copies = check('folder.verify_hash_manifest', [sender, *order],
                           lambda paths: len(paths) == 1 and paths[0].name == '补交副本'
                           and (paths[0] / '子目录' / '原文.txt').read_bytes() == b'verify me'
                           and not (paths[0] / '未请求.txt').exists(),
                           {'mode': '按补交单另存副本（不覆盖）'})
            if copies:
                recheck = check('folder.verify_hash_manifest', [*copies, *order],
                                lambda paths: read_json(paths[0])['verdict'] == 'subset_match'
                                and payload.read_bytes() == b'change me',
                                {'mode': '复核独立补交目录'})
                if summary and recheck:
                    def valid_receipt(paths):
                        data = read_json(paths[0])
                        return (data['kind'] == 'omnora.folder_supplement_receipt'
                                and data['verdict'] == 'subset_match' and not data['whole_delivery_verified']
                                and data['requested_count'] == data['counts']['matched'] == 1
                                and data['original_exceptions']['extra'] == 1
                                and payload.name not in paths[0].read_text(encoding='utf-8'))
                    check('file.collect_delivery_reports', recheck, valid_receipt,
                          {'detail': '匿名补交回执（单份复核）', 'format': 'json'})


def run_suite(root):
    samples = root / '处理样本 测试'
    samples.mkdir()
    output = root / '转换结果'
    image = samples / '原图.png'
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text('Author', 'Fixture author')
    Image.new('RGB', (320, 240), 'red').save(image, pnginfo=metadata)
    ocr = samples / '有文字.样本.png'
    text_image = Image.new('RGB', (500, 140), 'white')
    ImageDraw.Draw(text_image).text((25, 24), 'HELLO 123', fill='black', font=ImageFont.load_default(56))
    text_image.save(ocr)
    scan_pdf = samples / '扫描文字.pdf'
    text_image.save(scan_pdf, 'PDF')

    pdf = samples / '短文档.pdf'
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=300)
    writer.add_blank_page(width=400, height=300)
    writer.add_metadata({'/Title': 'Fixture title'})
    writer.write(pdf)
    document = samples / '短文档.rtf'
    document.write_text(r'{\rtf1\ansi FormaBox Test}', encoding='ascii')
    captions = samples / '中文 字幕.srt'
    captions.write_text('1\n00:00:01,000 --> 00:00:03,000\n<b>演示字幕</b>\n', encoding='utf-8-sig')

    plain = samples / '示例.txt'
    plain.write_text('中文\n中文\n\nabc\n', encoding='utf-8')
    other = samples / '其他.txt'
    other.write_text('xyz', encoding='utf-8')
    duplicate = samples / '示例 副本.txt'
    duplicate.write_bytes(plain.read_bytes())
    data = samples / '分片.bin'
    data.write_bytes(bytes(range(256)) * 4097)
    raw_json = samples / '数据.json'
    raw_json.write_text('{"a": 1, "b": "中文"}', encoding='utf-8')
    raw_csv = samples / '数据.csv'
    raw_csv.write_text('a,b\n1,中文\n', encoding='utf-8')
    records = samples / '记录.json'
    records.write_text('[{"a":1,"b":"中文"},{"a":2,"b":"=1+2","c":[true]}]', encoding='utf-8')
    empty = samples / '空目录'
    empty.mkdir()
    left = samples / '左'
    right = samples / '右'
    for folder in (left, right):
        folder.mkdir()
        (folder / '对比.txt').write_text(folder.name, encoding='utf-8')

    register_tools()
    availability = engine_availability()
    video = samples / '测试视频.mp4'
    first_audio = samples / '01 甲.wav'
    second_audio = samples / '02 乙.flac'
    if availability['ffmpeg']:
        subprocess.run([exe('ffmpeg'), '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=160x120:r=15',
                        '-f', 'lavfi', '-i', 'sine=frequency=440', '-t', '1', '-c:v', 'libx264',
                        '-c:a', 'aac', str(video)], check=True, capture_output=True)
        write_audio_fixture(first_audio, 32000, 40000, 10000)
        second_wav = second_audio.with_suffix('.wav')
        write_audio_fixture(second_wav, 22050, 11025, -10000)
        subprocess.run([exe('ffmpeg'), '-v', 'error', '-i', str(second_wav), str(second_audio)],
                       check=True, capture_output=True)
    entries = {}
    silence_sample = samples / '停顿.wav'
    with wave.open(str(silence_sample), 'wb') as stream:
        stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x10\x1f'*8000 + b'\0\0'*16000 + b'\x10\x1f'*8000)

    def check(tool, inputs, verify, params=None):
        declared = TOOLS[tool][0]['engines']
        missing = [engine for engine in declared if not availability[engine]]
        try:
            if not all(inputs):
                raise AssertionError('前置工具未生成结果')
            if 'ffmpeg' in missing:
                entries[tool] = {'status': 'blocked', 'details': '缺少 FFmpeg，无法生成测试视频'}
                return []
            request = dict(tool=tool, inputs=list(map(str, inputs)), output=str(output), params=params or {})
            process = subprocess.run([sys.executable, '-B', '-m', 'formabox', 'run', '--request', '-'],
                                     input=json.dumps(request, ensure_ascii=False).encode('utf-8'),
                                     capture_output=True, timeout=45)
            events = [json.loads(line) for line in process.stdout.decode('utf-8').splitlines()]
            state = events[-1] if events else {}
            if missing:
                assert process.returncode == 1 and state.get('event') == 'error', state
                assert not list(output.glob('.formabox-*')), '失败后仍有暂存目录'
                entries[tool] = {'status': 'blocked', 'details': state['message']}
                return []
            assert process.returncode == 0 and state.get('event') == 'result', state or process.stderr
            paths = [Path(name) for name in state['files']]
            assert paths and all(path.exists() for path in paths), '输出不存在'
            assert verify(paths), '输出内容与预期不一致'
            entries[tool] = {'status': 'passed'}
            return paths
        except Exception as error:
            entries[tool] = {'status': 'failed', 'details': str(error)}
            return []

    def privacy_copy_verified(paths):
        if len(paths) != 2:
            return False
        clean = next(path for path in paths if path.suffix == '.png')
        report = read_json(next(path for path in paths if path.suffix == '.json'))
        result, = report['images']
        with Image.open(image) as original, Image.open(clean) as copy:
            return (original.info.get('Author') == 'Fixture author' and 'Author' not in copy.info
                    and original.size == copy.size and original.tobytes() == copy.tobytes()
                    and result['status'] == 'success' and result['after_count'] == 0
                    and result['decoded'] and result['pixels_match'])

    check('image.privacy_clean', [image], privacy_copy_verified)
    pw = {'password': 'FormaBox-smoke-2026'}
    check('image.convert', [image], lambda p: image_info(p[0]) == ('JPEG', (320, 240)))
    check('image.compress', [image], lambda p: p[0].stat().st_size <= 1024, {'target_kib': 1})
    check('image.resize', [image], lambda p: image_info(p[0])[1] == (100, 75), {'width': 100, 'height': 100})
    check('image.transform', [image], lambda p: image_info(p[0])[1] == (240, 320))
    check('image.crop', [image], lambda p: image_info(p[0])[1] == (90, 80), {'width': 90, 'height': 80})
    check('image.stitch', [image, image], lambda p: image_info(p[0])[1] == (320, 480))
    check('image.ocr', [ocr], lambda p: 'HELLO 123' in p[0].read_text(encoding='utf-8'), {'language': 'eng'})
    check('image.watermark', [image], lambda p: image_modified(p[0]))
    check('image.grid', [image, image], lambda p: image_info(p[0])[1] == (288, 288)
          and Image.open(p[0]).getpixel((48, 48)) == (255, 0, 0, 255)
          and Image.open(p[0]).getpixel((48, 192))[3] == 0, {'cell_size': 96, 'background': 'transparent'})
    motion = samples / '双色 GIF.gif'
    Image.new('RGB', (40, 50), 'red').save(motion, save_all=True, append_images=[Image.new('RGB', (40, 50), 'blue')],
                                          duration=[90, 130], loop=2)
    check('image.animation', [motion], lambda p: Image.open(p[0]).n_frames == 2 and Image.open(p[0]).info['loop'] == 2)
    check('image.tiff_pages', [image, image], lambda p: Image.open(p[0]).n_frames == 2)
    check('image.heic', [image], lambda p: p[0].suffix == '.heic' and b'ftyp' in p[0].read_bytes()[:16])
    check('image.denoise', [image], lambda p: image_info(p[0]) == ('PNG', (320, 240)))
    check('image.chroma_key', [image], lambda p: Image.open(p[0]).getpixel((0, 0))[3] == 0)
    subject = samples / '主体样本.png'
    scenery = Image.new('RGB', (140, 100), 'skyblue')
    ImageDraw.Draw(scenery).ellipse((45, 25, 95, 75), fill='navy')
    scenery.save(subject)
    check('image.subject_cutout', [subject], lambda p: Image.open(p[0]).getpixel((0, 0))[3] == 0
          and Image.open(p[0]).getpixel((70, 50))[3] == 255)
    from formabox.image_models import FSRCNN_NAME
    from formabox.studio_speech import model_directory
    if availability['OpenCV'] and not (model_directory() / FSRCNN_NAME).is_file():
        entries['image.super_resolution'] = {'status': 'blocked', 'details': '需要已校验的 FSRCNN 测试模型'}
    else:
        check('image.super_resolution', [subject], lambda p: image_info(p[0]) == ('PNG', (280, 200)))
    qr = image
    if availability['OpenCV']:
        import cv2
        qr = samples / '二维码.png'
        pixels = cv2.QRCodeEncoder_create().encode('Omnora local QR')
        Image.fromarray(pixels).resize((290, 290), Image.Resampling.NEAREST).save(qr)
    check('image.qr_scan', [qr], lambda p: read_json(p[0])[0]['codes'][0]['text'] == 'Omnora local QR')

    check('pdf.merge', [pdf, pdf], lambda p: pdf_pages(p[0]) == 4)
    check('pdf.split', [pdf], lambda p: len(p) == 2 and all(pdf_pages(f) == 1 for f in p))
    check('pdf.split_groups', [pdf], lambda p: len(p) == 2 and pdf_pages(p[0]) == 2 and pdf_pages(p[1]) == 1
          and PdfReader(p[0]).pages[0].mediabox.width == 400, {'groups': '2,1|2'})
    check('pdf.select', [pdf], lambda p: PdfReader(p[0]).pages[0].mediabox.width == 400
          and PdfReader(p[0]).pages[0].rotation == 90, {'pages': '2,1', 'rotate': '90'})
    check('pdf.compress', [pdf], lambda p: pdf_pages(p[0]) == 2)
    locked = check('pdf.encrypt', [pdf], lambda p: PdfReader(p[0]).is_encrypted, pw)
    check('pdf.decrypt', locked or [None], lambda p: not PdfReader(p[0]).is_encrypted and pdf_pages(p[0]) == 2, pw)
    check('pdf.text', [pdf], lambda p: 'Page 2' in p[0].read_text(encoding='utf-8'))
    numbered = check('pdf.number', [pdf], lambda p: [page.extract_text() for page in PdfReader(p[0]).pages] == ['3', '4'],
          {'start': 3})
    check('pdf.watermark', [pdf], lambda p: [len(page.images) for page in PdfReader(p[0]).pages] == [1, 0],
          {'text': 'DRAFT', 'pages': '1'})
    check('pdf.crop', [pdf], lambda p: 170 < PdfReader(p[0]).pages[0].cropbox.width < 173)
    check('pdf.render', [pdf], lambda p: len(p) == 2 and image_info(p[0]) == ('PNG', (400, 600)))
    check('pdf.from_images', [image, image], lambda p: pdf_pages(p[0]) == 2)
    check('pdf.compose', [pdf, image],
          lambda p: pdf_pages(p[0]) == 2 and PdfReader(p[0]).pages[0].rotation == 90,
          {'pages': json.dumps([dict(source=0, page=1, rotation=90), dict(source=1, page=0, rotation=0)])})
    check('pdf.compress_target', [pdf], lambda p: pdf_pages(p[0]) == 2 and p[0].stat().st_size <= 1024,
          {'target_kib': 1})
    check('pdf.ocr', [scan_pdf], lambda p: 'HELLO 123' in PdfReader(p[0]).pages[0].extract_text(),
          {'language': 'eng'})

    check('video.convert', [video], lambda p: media_test(p[0], '0:v:0'), {'format': 'webm'})
    check('video.remux', [video], lambda p: media_test(p[0], '0:v:0') and media_test(p[0], '0:a:0'))
    check('video.compress', [video], lambda p: media_test(p[0], '0:v:0'), {'height': 80, 'fps': 10})
    check('video.trim', [video], lambda p: media_test(p[0], '0:v:0'), {'start': .1, 'duration': .5})
    check('video.gif', [video], lambda p: image_info(p[0])[0] == 'GIF' and Image.open(p[0]).n_frames > 1,
          {'duration': .5, 'width': 80})
    check('video.snapshot', [video], lambda p: image_info(p[0]) == ('PNG', (160, 120)), {'time': .2})
    check('video.frames', [video], lambda p: len(p) == 3 and
          all(image_info(frame) == ('PNG', (80, 60)) for frame in p),
          {'interval': .25, 'limit': 3, 'max_side': 80})
    check('subtitle.convert', [captions], lambda p: p[0].suffix == '.vtt' and
          '00:00:01.000 --> 00:00:03.000\n<b>演示字幕</b>' in p[0].read_text(encoding='utf-8'))
    check('subtitle.shift', [captions], lambda p: p[0].suffix == '.srt' and
          '00:00:00,250 --> 00:00:02,250' in p[0].read_text(encoding='utf-8'), {'offset_ms': -750})
    check('subtitle.transcript', [captions], lambda p: p[0].read_text(encoding='utf-8') == '演示字幕\n')
    check('audio.convert', [video], lambda p: media_test(p[0], '0:a:0'), {'format': 'flac'})
    check('audio.mix', [first_audio, second_audio], lambda p: 1.49 < wav_duration(p[0]) < 1.51,
          {'delays': '0,1'})
    check('audio.tags', [second_audio, image], lambda p: media_test(p[0], '0:v:0') and media_test(p[0], '0:a:0'),
          {'title': 'Omnora tag'})
    stereo = samples / '居中立体声.wav'
    with wave.open(str(stereo), 'wb') as stream:
        stream.setparams((2, 2, 16000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x32\x03\x32\x03' * 8000)
    check('audio.center_cut', [stereo], lambda p: set(wave.open(str(p[0]), 'rb').readframes(8000)) == {0})
    check('audio.trim', [video], lambda p: .45 < wav_duration(p[0]) < .55, {'start': .1, 'duration': .5})
    check('audio.volume', [video], lambda p: wav_duration(p[0]) > .9, {'db': -10, 'normalize': True})
    check('audio.denoise', [video], lambda p: wav_duration(p[0]) > .9)
    check('audio.concat', [first_audio, second_audio], lambda p: len(p) == 1 and verify_concat(p[0]))
    check('audio.split', [first_audio, second_audio], lambda p: [wav_duration(f) for f in p] == [1, .25, .5],
          {'seconds': 1})

    check('file.hash', [plain], lambda p: read_json(p[0])[0]['match'],
          {'expected': hashlib.sha256(plain.read_bytes()).hexdigest()})
    check('file.duplicates', [plain, duplicate], lambda p: len(read_json(p[0])[0]['files']) == 2)
    check('file.rename', [plain], lambda p: p[0].name == 'file-0001.txt' and p[0].read_bytes() == plain.read_bytes())
    check('file.large', [plain, other], lambda p: len(read_json(p[0])) == 2, {'limit_mib': 0})
    check('file.empty_dirs', [samples], lambda p: read_json(p[0]) == [str(empty)])
    check('file.identify', [pdf], lambda p: read_json(p[0])[0]['signature'] == 'PDF')
    index_copy = check('file.index', [plain, pdf], lambda p: p[0].read_bytes().startswith(b'SQLite format 3'))
    check('file.index_search', index_copy[:1] or [None],
          lambda p: [row['name'] for row in read_json(p[0])['matches']] == [pdf.name], {'suffix': 'pdf'})
    organized = check('file.organize', [plain, pdf], lambda p: (p[0] / 'txt' / plain.name).read_bytes() == plain.read_bytes())
    check('file.organize_undo', organized[1:2] or [None], lambda p: read_json(p[0])['state'] == '已撤销'
          and (organized[1].parent / '已撤销' / 'txt' / plain.name).is_file(), {'confirm': True})
    check('file.compare_versions', [left, right], lambda p: read_json(p[0])['rows'][0]['status'] == '修改')
    parts = check('file.split', [data], lambda p: len(p) == 3 and len(read_json(p[0])['parts']) == 2, {'size_mib': 1})
    check('file.join', parts[:1] or [None], lambda p: p[0].read_bytes() == data.read_bytes())
    archive = check('file.zip', [plain], lambda p: zipfile.is_zipfile(p[0]))
    check('file.unzip', archive or [None], lambda p: next(p[0].iterdir()).read_bytes() == plain.read_bytes())
    check('file.compare', [left, right], lambda p: read_json(p[0])['changed'] == ['对比.txt'])
    check('file.classify', [plain, pdf], lambda p: [f.parent.name for f in p] == ['txt', 'pdf'])

    check('text.encoding', [plain], lambda p: p[0].read_bytes().decode('gb18030').startswith('中文'), {'target': 'gb18030'})
    check('text.clean', [plain], lambda p: p[0].read_text(encoding='utf-8') == '中文\nabc\n')
    check('text.replace', [plain], lambda p: '新的文本' in p[0].read_text(encoding='utf-8'), {'find': 'abc', 'replace': '新的文本'})
    check('text.diff', [plain, other], lambda p: '+xyz\n\\ No newline' in p[0].read_text(encoding='utf-8'))
    check('text.stats', [plain], lambda p: read_json(p[0])[0]['lines'] == 4)
    check('data.json', [raw_json], lambda p: p[0].read_text(encoding='utf-8') == '{"a":1,"b":"中文"}', {'compact': True})
    check('data.csv_json', [raw_csv], lambda p: read_json(p[0]) == [{'a': '1', 'b': '中文'}])
    check('data.json_csv', [records], lambda p: list(csv.reader(p[0].read_text(encoding='utf-8-sig').splitlines()))
          == [['a', 'b', 'c'], ['1', '中文', ''], ['2', "'=1+2", '[true]']])
    check('doc.pdf', [document], lambda p: pdf_pages(p[0]) == 1 and 'FormaBox' in PdfReader(p[0]).pages[0].extract_text())
    check('doc.office_convert', [document], lambda p: 'FormaBox' in
          zipfile.ZipFile(p[0]).read('word/document.xml').decode('utf-8'))
    check('doc.markdown', [], lambda p: '<h1>标题</h1>' in p[0].read_text(encoding='utf-8') and
          '<img' not in p[0].read_text(encoding='utf-8'), {'draft': '# 标题\n\n<img src="https://example.invalid/">'})
    check('doc.template', [], lambda p: '## 待办' in p[0].read_text(encoding='utf-8'), {'template': '会议纪要'})
    ebook = samples / '电子书.epub'
    epub_fixture(ebook)
    check('doc.epub', [ebook], lambda p: p[0].read_text(encoding='utf-8').startswith('## 第 1 章\n\n电子书正文')
          and '隐藏脚本' not in p[0].read_text(encoding='utf-8'))
    check('doc.epub_pdf', [ebook], lambda p: pdf_pages(p[0]) == 1)
    from openpyxl import Workbook
    workbook = Workbook()
    workbook.active.append(['Sheet value', 'Omnora document'])
    sheet_source = samples / '表格.xlsx'
    workbook.save(sheet_source)
    check('doc.sheet_to_word', [sheet_source], lambda p: word_body_contains(p[0], b'Omnora document', b'<w:tbl>'))
    from formabox.core import Context
    from formabox.pdfconversion import write_word
    privacy_sample = samples / '隐私文档.docx'
    write_word(Context(samples), privacy_sample, ['Private term 13800138000 keep'])
    check('privacy.docx_text', [privacy_sample], lambda p: word_body_contains(p[0], b'keep')
          and not word_body_contains(p[0], b'Private term') and not word_body_contains(p[0], b'13800138000'),
          {'terms': 'Private term'})
    xml = samples / '结构.xml'
    xml.write_text('<root id="A"><item>中文</item></root>', encoding='utf-8')
    check('data.convert', [xml], lambda p: read_json(p[0])['children'][0]['text'] == '中文')
    check('data.table', [records], lambda p: read_json(p[0]) == [{'编号': 1, '说明': '中文'}],
          {'column': 'a', 'comparison': '等于', 'query': '1', 'mapping': '{"a":"编号","b":"说明"}', 'format': 'json'})
    check('text.regex', [plain], lambda p: p[0].read_text(encoding='utf-8').endswith('替换\n'),
          {'pattern': '(?m)^abc$', 'replacement': '替换'})
    check('text.detect_encoding', [captions], lambda p: read_json(p[0])[0]['encoding'] == 'utf-8-sig')
    check('file.dedupe_collection', [plain, duplicate, other], lambda p: len(list(p[0].rglob('*.txt'))) == 2 and
          len(read_json(p[1])['duplicates']) == 1)
    related_image = samples / '相似副本.png'
    Image.new('RGB', (120, 160), 'red').save(related_image)
    check('file.similar_images', [image, related_image], lambda p: read_json(p[0])[0]['distance'] == 0)
    check('file.inspect_asset', [plain], lambda p: read_json(p[0])['bytes'] == plain.stat().st_size)

    encrypted = check('privacy.encrypt', [data], lambda p: p[0].read_bytes().startswith(b'FBXENC\x01'), pw)
    check('privacy.decrypt', encrypted or [None], lambda p: p[0].read_bytes() == data.read_bytes(), pw)
    check('privacy.image_clean', [image], lambda p: not Image.open(p[0]).info)
    check('privacy.image_info', [image], lambda p: 'Author' in read_json(p[0])[0]['metadata_keys'])
    check('privacy.image_redact', [image], lambda p: Image.open(p[0]).getpixel((2, 2)) == (0, 0, 0, 255)
          and Image.open(p[0]).getpixel((200, 200)) == (255, 0, 0, 255))
    check('privacy.doc_metadata', [pdf], lambda p: not PdfReader(p[0]).metadata and pdf_pages(p[0]) == 2)
    check('privacy.assist', [image], lambda p: Image.open(p[0]).getpixel((2, 2)) == (0, 0, 0)
          and Image.open(p[0]).getpixel((200, 200)) == (255, 0, 0),
          {'regions': '[{"page":1,"region":[0,0,0.2,0.2]}]'})

    check('image.id_photo', [image], lambda p: image_info(p[0]) == ('JPEG', (295, 413)) and pdf_pages(p[1]) == 1)
    check('image.region_ocr', [ocr], lambda p: 'HELLO 123' in p[0].read_text(encoding='utf-8'), {'language': 'eng'})
    check('pdf.clean_scan', [ocr], lambda p: pdf_pages(p[0]) == 1 and 'HELLO' in PdfReader(p[0]).pages[0].extract_text(),
          {'language': 'eng'})
    check('pdf.scan_library', [scan_pdf],
          lambda p: p[0].suffix == '.sqlite' and pdf_pages(p[2]) == 1 and
          'HELLO' in PdfReader(p[2]).pages[0].extract_text(), {'language': 'eng'})
    check('pdf.compare', [pdf, scan_pdf], lambda p: 'id="d1"' in p[0].read_text(encoding='utf-8'))
    before_pdf, after_pdf = samples/'文字A.pdf', samples/'文字B.pdf'
    text_pdf(before_pdf, 'Edition alpha')
    text_pdf(after_pdf, 'Edition beta')
    check('pdf.docx', [before_pdf], lambda p: b'Edition alpha' in zipfile.ZipFile(p[0]).read('word/document.xml'))
    check('pdf.visual_docx', [pdf], lambda p: 'word/media/page-2.jpg' in zipfile.ZipFile(p[0]).namelist())
    check('pdf.text_compare', [before_pdf, after_pdf],
          lambda p: 'Edition alpha' in p[0].read_text(encoding='utf-8') and 'Edition beta' in p[0].read_text(encoding='utf-8'))
    check('pdf.ocr_layout', [scan_pdf], lambda p: any(word['text'] == 'HELLO' and len(word['box']) == 4
          for word in read_json(p[0])['pages'][0]['words']), {'language': 'eng', 'layout': '6'})
    check('pdf.table_xlsx', numbered or [None], lambda p: workbook_rows(p[0]) == [('4',)],
          {'page': 2})
    check('pdf.redact', [pdf], lambda p: pdf_pages(p[0]) == 2 and not any(page.extract_text() for page in PdfReader(p[0]).pages),
          {'regions': '[{"page":1,"region":[0,0,0.5,0.5]}]'})
    check('video.target_size', [video], lambda p: media_test(p[0], '0:v:0') and p[0].stat().st_size <= 104858,
          {'target_mib': '.1'})
    check('video.timeline', [video, video], lambda p: media_test(p[0], '0:v:0') and media_test(p[0], '0:a:0'),
          {'size': '640x360', 'clips': '[{"source":1,"start":0.2,"end":0.7},{"source":0,"start":0,"end":0.3}]'})
    check('video.contact_sheet', [video], lambda p: image_info(p[0]) == ('PNG', (544, 368)),
          {'frames': 4, 'columns': 2})
    check('audio.silence', [silence_sample], lambda p: .8 < wav_duration(p[0]) < 1.2 and len(read_json(p[1])['spans']) == 1,
          {'mode': '删除选中'})
    check('audio.timeline', [silence_sample], lambda p: .48 < wav_duration(p[0]) < .52,
          {'start': '.1', 'end': '.6', 'gain': '-3'})
    check('subtitle.edit', [captions], lambda p: '已编辑字幕' in p[0].read_text(encoding='utf-8'),
          {'cues': '[{"start":20,"end":460,"text":"已编辑字幕"}]'})
    timed = samples / '1000-2300.png'
    timed.write_bytes(ocr.read_bytes())
    check('subtitle.image_ocr', [timed], lambda p: '00:00:01,000 --> 00:00:02,300' in p[0].read_text(encoding='utf-8')
          and 'HELLO' in p[0].read_text(encoding='utf-8'), {'language': 'eng'})
    muxed = check('subtitle.embed', [video, captions], lambda p: media_test(p[0], '0:v:0'), {'format': 'mp4'})
    check('subtitle.extract', muxed or [None], lambda p: '演示字幕' in p[0].read_text(encoding='utf-8'))
    check('file.archive', archive or [None], lambda p: next(p[0].iterdir()).read_bytes() == plain.read_bytes())
    batch_dir = samples/'批处理'
    nested = batch_dir/'子目录'
    nested.mkdir(parents=True)
    (nested/'甲.png').write_bytes(image.read_bytes())
    check('folder.batch', [batch_dir], lambda p: len(list((p[0]/'子目录').rglob('*.jpg'))) == 1
          and read_json(p[1])['completed'] == 1, {'suffixes': 'png'})
    voice = os.environ.get('FORMABOX_TEST_AUDIO')
    model = os.environ.get('FORMABOX_TEST_MODEL')
    if voice and model and availability['whisper-cli']:
        import shutil
        cache = root/'speech-model'
        cache.mkdir()
        shutil.copyfile(model, cache/'ggml-tiny.bin')
        previous = os.environ.get('FORMABOX_MODEL_DIR')
        os.environ['FORMABOX_MODEL_DIR'] = str(cache)
        try:
            check('audio.transcribe', [Path(voice)],
                  lambda p: 'country' in p[0].read_text(encoding='utf-8').lower() and '-->' in p[1].read_text(encoding='utf-8'),
                  {'language': 'en'})
        finally:
            if previous is None:
                os.environ.pop('FORMABOX_MODEL_DIR')
            else:
                os.environ['FORMABOX_MODEL_DIR'] = previous
    else:
        entries['audio.transcribe'] = {'status': 'blocked', 'details': '需要语音运行时及验收音频和模型'}

    check('file.copy_tree', [plain], lambda p: (p[0] / plain.name).read_bytes() == plain.read_bytes())

    def verify_handoff(paths):
        with zipfile.ZipFile(paths[0]) as packed:
            member = f'files/{plain.name}'
            data = packed.read(member)
            manifest = json.loads(packed.read('SHA256-MANIFEST.json'))
            return data == plain.read_bytes() and manifest['files'] == [
                {'path': member, 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}]

    handoff = check('file.zip_handoff', [plain], verify_handoff)
    check_delivery_tools(check, samples, handoff)
    added = left / '新增.txt'
    added.write_bytes(b'copy only')
    plan = check('folder.sync_plan', [left, right], lambda p: read_json(p[0])['copy'] == [added.name])
    check('folder.sync_apply', plan or [None], lambda p: (p[0] / added.name).read_bytes() == added.read_bytes()
          and not (right / added.name).exists() and not read_json(p[1])['original_target_modified'])

    csv_sample = samples / '导入检查.csv'
    csv_sample.write_text('name,code\nfixture,0007\n', encoding='utf-8')
    check('data.csv_quality', [csv_sample], lambda p: read_json(p[0])['leading_zero_cells'] == 1)
    check('privacy.xlsx_text', [sheet_source], lambda p: workbook_rows(next(file for file in p if file.suffix == '.xlsx'))
          == [('████', 'Omnora document')],
          {'worksheet': 'Sheet', 'columns': 'A', 'terms': 'Sheet value', 'preview': False})
    check('privacy.office_copy', [sheet_source], lambda p: p[0].read_text(encoding='utf-8').splitlines()
          == ['████', 'Omnora document'] and read_json(p[1])['changed_blocks'] == 1,
          {'terms': 'Sheet value', 'preview': False})

    study = samples / '复习样本.pdf'
    writer = PdfWriter()
    for width, height in [(595, 842), (612, 792), (612, 792)]:
        writer.add_blank_page(width, height)
    writer.add_annotation(0, Text(rect=(100, 100, 130, 130), text='Smoke note'))
    writer.add_outline_item(title='Intro', page_number=0)
    writer.add_outline_item(title='Answers', page_number=2)
    writer.write(study)
    check('pdf.annotations_markdown', [study], lambda p: 'Smoke note' in p[0].read_text(encoding='utf-8'))
    check('pdf.study_editions', [study], lambda p: [pdf_pages(file) for file in p] == [2, 1], {'answer_pages': '3'})
    check('pdf.study_outline_suggest', [study], lambda p: read_json(p[0])['confirmed_groups'] == '1-2|3')
    check('pdf.study_split_suggest', [study], lambda p: any(
        'paper_size_change' in row['reasons'] for row in read_json(p[0])['boundaries']))
    check('pdf.binding_check', [study], lambda p: [row['paper'] for row in read_json(p[0])['pages']]
          == ['A4', 'Letter', 'Letter'])
    check('pdf.scan_quality', [pdf], lambda p: all('blank_or_suspected_bright_exposure' in row['flags']
          for row in read_json(p[0])['pages']) and len(read_json(p[0])['pages']) == 2)
    check('image.print_proof', [image], lambda p: abs(float(PdfReader(p[0]).pages[0].trimbox.width) * 25.4 / 72 - 100) < .01)

    english = samples / 'english.vtt'
    english.write_text('WEBVTT\n\n00:00:01.500 --> 00:00:02.500\nSample line\n', encoding='utf-8')
    check('subtitle.align_dual', [english, captions], lambda p: 'Sample line\n演示字幕' in p[0].read_text(encoding='utf-8'))
    check('subtitle.audit_health', [captions], lambda p: read_json(p[0])['files'][0]['cues'] == 1)
    check('audio.podcast_chapters', [silence_sample], lambda p: 'START=1000\nEND=2000' in p[1].read_text(encoding='utf-8'),
          {'markers': '0 Intro; 1 Second'})
    entries['audio.vocal_onnx'] = {'status': 'blocked', 'details': '需要另行提供兼容的 ONNX 分轨模型和运行时'}

    pgs_movie = samples / 'PGS 样本.mkv'
    if availability['ffmpeg']:
        pgs_source = samples / 'track.sup'
        pgs_source.write_bytes(pgs_fixture())
        subprocess.run([exe('ffmpeg'), '-loglevel', 'error', '-f', 'lavfi', '-i', 'color=size=320x180:d=4',
                        '-copyts', '-i', str(pgs_source), '-map', '0:v', '-map', '1:s', '-c:v', 'ffv1',
                        '-c:s', 'copy', str(pgs_movie)], check=True, capture_output=True)
    check('subtitle.pgs_ocr', [pgs_movie], lambda p: 'HELLO' in p[0].read_text(encoding='utf-8')
          and '00:00:01,000 --> 00:00:03,000' in p[0].read_text(encoding='utf-8'))

    check_new_tools(check, samples, image, pdf, captions, plain, other, raw_json)
    assert set(entries) == TOOLS.keys(), f'未覆盖的工具: {TOOLS.keys() - entries.keys()}'
    assert plain.read_text(encoding='utf-8') == '中文\n中文\n\nabc\n' and image_info(image) == ('PNG', (320, 240))
    return entries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--scratch', type=Path, help='在指定目录下创建临时测试文件')
    args = parser.parse_args()
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    with tempfile.TemporaryDirectory(prefix='formabox-test-',dir=args.scratch) as temporary:
        entries = run_suite(Path(temporary).resolve())
    counts = {status: sum(entry['status'] == status for entry in entries.values())
              for status in ('passed', 'blocked', 'failed')}
    if args.report:
        args.report.write_text(json.dumps({'summary': counts, 'tools': entries}, indent=2, ensure_ascii=False), encoding='utf-8')
    for tool, entry in entries.items():
        print(f"{entry['status']:7} {tool} {entry.get('details', '')}")
    print(counts)
    return 1 if counts['failed'] else 2 if counts['blocked'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
