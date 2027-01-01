import json
from pathlib import Path
import subprocess
import sys
import wave

from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Rectangle, Text
import pytest

from formabox.core import execute, find_executable
from formabox.pdfreader import read_pdf


def run(tmp, tool, files, **params):
    result = execute({'tool': tool, 'inputs': [str(file) for file in files],
                      'output': str(tmp / 'out'), 'params': params}, lambda *args, **kwargs: None)
    return Path(result['files'][0])


def test_animation_preserves_frame_order_and_durations(tmp_path):
    source = tmp_path / '动图.gif'
    frames = [Image.new('RGB', (32, 32), color) for color in ('red', 'blue', 'green')]
    frames[0].save(source, save_all=True, append_images=frames[1:], duration=[60, 130, 220], loop=2)
    original = source.read_bytes()
    output = run(tmp_path, 'image.animation', [source])
    with Image.open(output) as result:
        assert result.n_frames == 3 and result.info['loop'] == 2
        for index, (expected, dominant) in enumerate([(60, 0), (130, 2), (220, 1)]):
            result.seek(index)
            result.load()
            assert result.info['duration'] == expected
            assert result.getpixel((8, 8))[dominant] > 100
    assert source.read_bytes() == original
    with pytest.raises(ValueError, match='静态图片及多页 TIFF'):
        run(tmp_path, 'image.tiff_pages', [source])


def test_tiff_pages_preserve_mixed_dimensions_and_transparency(tmp_path):
    first = tmp_path / '多页.tif'
    second = tmp_path / '透明.png'
    Image.new('RGB', (10, 8), 'red').save(first, save_all=True,
        append_images=[Image.new('RGB', (7, 14), 'green')])
    Image.new('RGBA', (11, 12), (5, 10, 15, 60)).save(second)
    output = run(tmp_path, 'image.tiff_pages', [first, second])
    with Image.open(output) as pages:
        assert pages.n_frames == 3
        for index, size in enumerate([(10, 8), (7, 14), (11, 12)]):
            pages.seek(index)
            assert pages.size == size
        assert pages.getpixel((1, 1)) == (5, 10, 15, 60)


def test_chroma_key_and_median_keep_other_alpha(tmp_path):
    source = tmp_path / '背景.png'
    image = Image.new('RGBA', (11, 11), (255, 255, 255, 255))
    image.paste((100, 100, 100, 190), (2, 2, 9, 9))
    image.putpixel((5, 5), (5, 10, 20, 100))
    image.save(source)
    with Image.open(run(tmp_path, 'image.chroma_key', [source])) as im:
        assert im.getpixel((0, 0))[3] == 0 and im.getpixel((5, 5))[3] == 100
    with Image.open(run(tmp_path, 'image.denoise', [source])) as im:
        assert im.getpixel((5, 5)) == (100, 100, 100, 100)


def test_original_pdf_annotation_edit_and_remove_writes_a_copy(tmp_path):
    source = tmp_path / 'annotation.pdf'
    writer = PdfWriter()
    writer.add_blank_page(400, 400)
    writer.add_annotation(0, Text(rect=(10, 10, 40, 40), text='Original note'))
    writer.add_annotation(0, Rectangle((70, 70, 100, 100)))
    writer.add_outline_item(title='Keep', page_number=0)
    writer.write(source)
    original = source.read_bytes()
    dest = tmp_path / 'preview'
    dest.mkdir()
    metadata = read_pdf({'path': str(source), 'action': 'open'})
    base = {'path': str(source), 'signature': metadata['signature'], 'output': str(dest)}
    read = read_pdf(dict(base, action='pages', pages=[0]))['pages'][0]['annotations']
    assert [item['index'] for item in read] == [0, 1]
    assert read[0]['editable'] and not read[1]['editable']
    edits = [{'page': 0, 'index': 0, 'operation': 'text', 'text': '中文修改'},
             {'page': 0, 'index': 1, 'operation': 'remove'}]
    result = read_pdf(dict(base, action='export', annotations=[], bookmarks=[], existing_edits=edits))
    exported = PdfReader(dest / result['export'])
    assert exported.outline[0].title == 'Keep'
    assert [ref.get_object()['/Contents'] for ref in exported.pages[0]['/Annots']] == ['中文修改']
    assert source.read_bytes() == original
    with pytest.raises(ValueError, match='不支持此项修改'):
        read_pdf(dict(base, action='export', annotations=[], bookmarks=[],
                      existing_edits=[dict(edits[0], index=1)]))


def test_cli_apply_and_protected_params(tmp_path):
    source = tmp_path / 'sample.txt'
    source.write_text('Hello', encoding='utf8')
    command = [sys.executable, '-B', '-X', 'utf8', '-m', 'formabox']
    result = subprocess.run([*command, 'apply', 'file.hash', '-i', str(source), '-o', str(tmp_path / 'out'),
                             '--param', 'algorithm=sha256'], capture_output=True, encoding='utf8', check=True)
    assert json.loads(result.stdout.splitlines()[-1])['event'] == 'result'
    result = subprocess.run([*command, 'apply', 'pdf.encrypt', '-i', str(source), '-o', str(tmp_path / 'out'),
                             '--param', 'password=example-not-a-secret'], capture_output=True, encoding='utf8')
    error = json.loads(result.stdout)
    assert result.returncode == 1 and error['error_code'] == 'invalid_request'
    assert 'example-not-a-secret' not in result.stdout + result.stderr


@pytest.mark.skipif(not find_executable('ffmpeg'), reason='FFmpeg unavailable')
def test_audio_convert_rate_channels_and_invalid_mix_offsets(tmp_path):
    source = tmp_path / 'original.wav'
    with wave.open(str(source), 'wb') as original:
        original.setparams((2, 2, 32000, 0, 'NONE', 'not compressed'))
        original.writeframes(b'\x11\x22\x33\x44' * 3200)
    output = run(tmp_path, 'audio.convert', [source], format='wav', sample_rate='16000', channels='1')
    with wave.open(str(output), 'rb') as result:
        assert (result.getframerate(), result.getnchannels(), result.getnframes()) == (16000, 1, 1600)
    with pytest.raises(ValueError, match='数量'):
        run(tmp_path, 'audio.mix', [source, source], delays='1,2,3')
