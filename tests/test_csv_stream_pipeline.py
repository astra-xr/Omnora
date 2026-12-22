"""CSV decode/write boundaries, single-pass projected rows and rollback."""

import csv
import json
from pathlib import Path

import pytest

from formabox import csv_append_rows as tables, csv_unpivot
from formabox.core import execute


class ReadOnlyContext:
    def check(self):
        pass


def test_one_pass_rows_reorder_and_fill_without_sizing_or_replaying(tmp_path):
    class Rows:
        def __init__(self):
            self.passes = 0

        def __len__(self):
            raise AssertionError('forward-only rows cannot be sized')

        def __iter__(self):
            self.passes += 1
            assert self.passes == 1
            yield ['=1', tables.GeneratedDecimal('-2')]
            yield ['＠3', '四\r\n五']

    rows = Rows()
    out = tmp_path / '新表.csv'
    counts = tables.write_csv(ReadOnlyContext(), out, ('B', 'C', 'A'), [(('A', 'B'), rows)])
    assert counts == dict(protected_header_cells=0, protected_data_cells=2, missing_cells_filled=2)
    assert out.read_bytes() == ('\ufeff"B","C","A"\r\n"-2","","\'=1"\r\n'
                                '"四\r\n五","","\'＠3"\r\n').encode('utf-8')


@pytest.mark.parametrize('codec', ['utf-8-sig', 'gb18030'])
@pytest.mark.parametrize('start', [8187, 8191, 8192, 16381])
def test_decoder_crosses_io_chunk_with_multibyte_char_and_quoted_newline(tmp_path, codec, start):
    path = tmp_path / '源.csv'
    value = 'x' * start + '影😀,"引号"\r\n下一行\r原样'
    with path.open('w', encoding=codec, newline='') as f:
        csv.writer(f).writerows([['id', '内容'], ['001', value]])
    size = path.stat().st_size
    headers, rows, charged, _ = tables.read_csv(ReadOnlyContext(), path, 1, codec, ',',
                                                 remaining_bytes=size, remaining_rows=1, remaining_cells=2)
    assert headers == ('id', '内容') and rows == [['001', value]] and charged == size


def test_invalid_bytes_after_decoder_buffer_never_commit(tmp_path):
    source = tmp_path / '坏.csv'
    raw = b'v\n' + b'good\n' * 4000 + b'\xff'
    source.write_bytes(raw)
    out = tmp_path / 'out'
    with pytest.raises(ValueError, match='所选编码'):
        execute(dict(tool='data.csv_unpivot', inputs=[str(source)], output=str(out),
                     params=dict(value_columns='["v"]')), lambda *a, **k: None)
    assert not list(out.glob('*')) and source.read_bytes() == raw


def test_streamed_skip_empty_output_row_limit_still_rolls_back(tmp_path, monkeypatch):
    source = tmp_path / '样本.csv'
    raw = b'a,b\n1,2\n,3\n'
    source.write_bytes(raw)
    monkeypatch.setattr(csv_unpivot, 'MAX_ROWS', 2)
    target = tmp_path / 'out'
    with pytest.raises(ValueError, match='输出超过'):
        execute(dict(tool='data.csv_unpivot', inputs=[str(source)], output=str(target),
                     params=dict(skip_empty='true', value_columns=json.dumps(['a', 'b']))),
                lambda *a, **k: None)
    assert not list(target.glob('*')) and source.read_bytes() == raw
