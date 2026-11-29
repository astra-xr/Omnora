"""Regression checks for the new workbench paths and their actual exports."""

import json
from pathlib import Path
import subprocess
import wave

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader
import pytest

from formabox.core import execute, find_executable
from formabox.studio_preview import preview_tool
from formabox.textops import office_engine


def exported(tmp, tool, inputs, **params):
    response = execute(dict(tool=tool, inputs=list(map(str, inputs)), params=params, output=str(tmp/'结果')),
                       lambda *args, **fields: None)
    return [Path(path) for path in response['files']]


def test_scanned_pdf_produces_editable_word_opened_by_office(tmp_path):
    if not find_executable('tesseract') or not office_engine():
        pytest.skip('requires Tesseract and LibreOffice')
    source = tmp_path / '扫描件.pdf'
    texture = Image.new('RGB', (520, 180), 'white')
    ImageDraw.Draw(texture).text((45, 48), 'Omnora layout', font=ImageFont.load_default(50), fill='black')
    texture.save(source, 'PDF')
    initial = source.read_bytes()
    word, = exported(tmp_path, 'pdf.docx', [source], ocr=True, language='eng')
    page, = exported(tmp_path, 'doc.pdf', [word])
    assert 'Omnora layout' in PdfReader(page).pages[0].extract_text()
    assert source.read_bytes() == initial


def test_markdown_preview_has_no_active_remote_content_and_draft_exports(tmp_path):
    origin = tmp_path/'原件.md'
    origin.write_text('# 原文件', encoding='utf-8')
    staging = tmp_path/'预览'
    staging.mkdir()
    text = '# 改稿\n\n**重点**\n\n<script>危险标签</script>\n\n![图片](https://example.invalid/example.png)'
    response = preview_tool(dict(tool='doc.markdown', inputs=[str(origin)], params={'draft': text},
                                 output=str(staging)))
    assert response['markdown'] == text
    assert '<h1>改稿</h1>' in response['html'] and '<strong>重点</strong>' in response['html']
    assert '<script>' not in response['html'] and '<img' not in response['html']
    result, = exported(tmp_path, 'doc.markdown', [origin], draft=text, format='md')
    assert result.read_text(encoding='utf-8') == text
    assert origin.read_text(encoding='utf-8') == '# 原文件'


def test_waveform_uses_selected_track_and_audio_export_matches_selection(tmp_path):
    ffmpeg = find_executable('ffmpeg')
    if not ffmpeg:
        pytest.skip('requires FFmpeg')
    audio = tmp_path/'两条音轨.mkv'
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'anullsrc',
                    '-f', 'lavfi', '-i', 'sine=frequency=660', '-t', '1',
                    '-map', '0:a', '-map', '1:a', '-c:a', 'pcm_s16le', str(audio)],
                   check=True, capture_output=True)
    scratch = tmp_path/'预览'
    scratch.mkdir()
    params = dict(tool='audio.timeline', inputs=[str(audio)], output=str(scratch))
    first = preview_tool(dict(params, params={'track': 0}))
    second = preview_tool(dict(params, params={'track': 1}))
    assert len(second['audioTracks']) == 2 and max(first['peaks']) == 0 and max(second['peaks']) > .05
    result, = exported(tmp_path, 'audio.timeline', [audio], track=1, start='.1', end='.65')
    with wave.open(str(result), 'rb') as samples:
        assert abs(samples.getnframes()/samples.getframerate() - .55) < .012


def test_subtitle_editor_validates_times_and_keeps_plain_text_local(tmp_path):
    source = tmp_path/'源字幕.srt'
    source.write_text('1\n00:00:00,000 --> 00:00:00,900\n旧词\n', encoding='utf-8')
    staging = tmp_path/'预览'
    staging.mkdir()
    result = preview_tool(dict(tool='subtitle.edit', inputs=[str(source)], output=str(staging)))
    assert result['cues'] == [dict(start=0, end=900, text='旧词')]
    updated = [dict(start=100, end=740, text='新词 <tag>')]
    edited, = exported(tmp_path, 'subtitle.edit', [source], cues=json.dumps(updated), format='vtt')
    assert '00:00:00.100 --> 00:00:00.740\n新词 &lt;tag&gt;' in edited.read_text(encoding='utf-8')
    assert '旧词' in source.read_text(encoding='utf-8')
    updated[0]['end'] = 100
    with pytest.raises(ValueError, match='结束点'):
        exported(tmp_path, 'subtitle.edit', [source], cues=json.dumps(updated))
