import json
from pathlib import Path

import pytest
from pypdf import PdfWriter
from pypdf.annotations import Text

from formabox import annotation_csv_reports  # register directly before integration
from formabox.core import execute


def run(tool, path, tmp, params=None):
    return [Path(value) for value in execute(
        dict(tool=tool, inputs=[str(path)], output=str(tmp / 'export'), params=params or {}),
        lambda *args, **kwargs: None)['files']]


def test_annotation_report_preserves_pages_and_renders_injection_as_literal(tmp_path):
    source = tmp_path / '私人文档.pdf'
    writer = PdfWriter()
    for _ in range(3):
        writer.add_blank_page(width=100, height=100)
    writer.add_annotation(1, Text(rect=(10, 10, 30, 30), text='便签\n# fake\n\n<script>\n[x](http://evil)\u202e'))
    writer.add_annotation(2, Text(rect=(10, 10, 30, 30), text='第三页'))
    writer.write(source)
    original = source.read_bytes()
    [output] = run('pdf.annotations_markdown', source, tmp_path)
    rendered = output.read_text(encoding='utf8')
    assert '## 第 1 页' not in rendered
    assert '## 第 2 页' in rendered and '## 第 3 页' in rendered
    assert rendered.count('### 便签') == 2
    assert '    便签\n    # fake\n    \n    <script>\n    [x](http://evil)' in rendered
    assert '\u202e' not in rendered and source.name not in rendered
    assert source.read_bytes() == original


def test_csv_quality_uses_logical_records_counts_shapes_and_omits_cells(tmp_path):
    source = tmp_path / 'input.csv'
    source.write_text('私有表头,日期,编号\n"绝密\n多行",2026-12-10,00015\n机密,10/12/2026\n其他,2026-12-11,-001,04\n',
                      encoding='utf-8')
    original = source.read_bytes()
    [output] = run('data.csv_quality', source, tmp_path)
    text = output.read_text(encoding='utf-8')
    result = json.loads(text)
    assert result['expected_columns'] == 3 and result['data_rows'] == 3
    assert result['ragged_samples'] == [{'record': 3, 'columns': 2}, {'record': 4, 'columns': 4}]
    assert result['leading_zero_cells'] == 3
    assert result['leading_zero_samples'] == [{'record': 2, 'column': 3}, {'record': 4, 'column': 3},
                                               {'record': 4, 'column': 4}]
    assert result['mixed_date_column_count'] == 1
    assert result['mixed_date_column_samples'][0]['column'] == 2
    for private in ('私有表头', '绝密', '机密', '2026-12-10', '00015'):
        assert private not in text
    assert source.read_bytes() == original


def test_csv_quality_invalid_quoting_aborts_without_leaking_values(tmp_path):
    source = tmp_path / 'input.tsv'
    source.write_text('x\ty\n"VALUE SECRET', encoding='utf-8')
    with pytest.raises(ValueError, match='物理行') as raised:
        run('data.csv_quality', source, tmp_path, dict(delimiter='制表符', header=False))
    assert 'VALUE SECRET' not in str(raised.value)
