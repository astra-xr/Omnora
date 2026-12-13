"""Split bounded CSV snapshots without cutting any quoted multiline record."""
from math import ceil

from .core import choice, extended_path, integer, param, tool
from .csv_append_rows import (DELIMITERS, ENCODINGS, MAX_CELLS, MAX_ROWS, check_sources,
                              read_csv, write_csv)

MAX_PARTS = 200


@tool('data.csv_split_rows', '文档', 'CSV 按记录拆分', [
    param('rows_per_part', '每份数据记录数（不含表头）', '1000', 'number'),
    param('encoding', '输入编码', 'UTF-8', 'choice', ['UTF-8', 'GB18030']),
    param('delimiter', '输入分隔符', '逗号', 'choice', list(DELIMITERS)),
], maximum=1,
      description='按记录拆分 CSV/TSV，所有分片重复表头，保留引号内换行。输出逗号分隔的 UTF-8 BOM CSV，疑似公式文本会加单引号保护。')
def split_csv_rows(ctx, inputs, params):
    [source] = inputs
    size = integer(params, 'rows_per_part', 1, MAX_ROWS)
    delimiter = DELIMITERS[choice(params, 'delimiter', tuple(DELIMITERS))]
    encoding = ENCODINGS[choice(params, 'encoding', tuple(ENCODINGS))]
    header, rows, _, stamp = read_csv(ctx, source, 1, encoding, delimiter,
                                     remaining_bytes=8 * 1024**2,
                                     remaining_rows=MAX_ROWS, remaining_cells=MAX_CELLS)
    limit = max(1, ceil(len(rows) / size))
    if limit > MAX_PARTS:
        raise ValueError('拆分最多 200 份，请增加每份数据记录数')
    outputs, total_bytes = [], 0
    for ordinal, start in enumerate(range(0, len(rows) or 1, size), 1):
        ctx.tick(ordinal - 1, limit, f'正在写入第 {ordinal} 份 CSV')
        part = rows[start:start + size]
        path = ctx.path(f'part-{ordinal:03d}.csv')
        metrics = write_csv(ctx, path, header, [(header, part)])
        total_bytes += extended_path(path).stat().st_size
        if total_bytes > 64 * 1024**2:
            raise ValueError('含重复表头的拆分结果合计超过 64 MiB')
        ctx.result_details[path] = {'csv_split_rows': {'part': ordinal, 'records': len(part), **metrics}}
        outputs.append(path)
    check_sources(inputs, [stamp])
    return outputs
