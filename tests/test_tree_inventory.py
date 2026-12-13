from pathlib import Path
import subprocess
import sys
import json

import pytest

from formabox import tree_inventory as inventory
from formabox.core import Cancelled, execute


def invoke(tmp_path, source, **params):
    result = execute(dict(tool='folder.tree_inventory', inputs=[str(source)], output=str(tmp_path/'导出'),
                          params=params), lambda *_a, **_kw: None)
    path, = map(Path, result['files'])
    return path.read_text(encoding='utf-8')


def test_directory_inventory_real_cli_relative_paths(tmp_path):
    source = tmp_path/'私有根目录'
    (source/'甲'/'深层').mkdir(parents=True)
    (source/'甲'/'深层'/'深处.txt').write_text('不能读进清单的文件内容', encoding='utf-8')
    (source/'甲'/'b.txt').touch()
    (source/'乙').mkdir()
    (source/'report.md').touch()
    cli = subprocess.run([sys.executable, '-m', 'formabox', 'apply', 'folder.tree_inventory',
                          '-i', str(source), '-o', str(tmp_path/'导出'), '--param', 'depth=2'],
                         capture_output=True, check=True, encoding='utf-8')
    result = json.loads(cli.stdout.splitlines()[-1])
    listing = Path(result['files'][0]).read_text(encoding='utf-8')
    assert listing.splitlines()[4:] == ['./乙/', './甲/', './甲/深层/', './甲/b.txt', './report.md']
    assert '未展开的边界目录：1' in listing
    assert not any(item in listing for item in ['私有根目录', str(tmp_path), '深处.txt', '不能读进清单'])
    assert (source/'甲'/'深层'/'深处.txt').read_text(encoding='utf-8') == '不能读进清单的文件内容'


@pytest.mark.skipif(sys.platform == 'win32', reason='Unix control characters in filename')
def test_report_markdown_quotes_controlled_filename(tmp_path):
    source = tmp_path/'root'
    source.mkdir()
    (source/'x\n``` \u202efile.md').touch()
    listing = invoke(tmp_path, source, format='md')
    assert listing.splitlines()[-1] == r'    ./x\u000a``` \u202efile.md'


def test_skips_links_without_showing_names_or_targets(tmp_path):
    source = tmp_path/'root'
    source.mkdir()
    outside = tmp_path/'别处'
    outside.mkdir()
    (outside/'保密.txt').touch()
    try:
        (source/'伪文件夹').symlink_to(outside, target_is_directory=True)
        (source/'循环').symlink_to(source, target_is_directory=True)
    except OSError:
        pytest.skip('symbolic link creation not permitted')
    listing = invoke(tmp_path, source)
    assert '跳过特殊条目：2' in listing
    assert not any(token in listing for token in ['伪文件夹', '循环', '别处', '保密'])
    with pytest.raises(ValueError, match='链接|重解析点'):
        invoke(tmp_path, source/'伪文件夹')


def test_empty_depth_overflow_and_no_partial_output(tmp_path, monkeypatch):
    source = tmp_path/'root'
    source.mkdir()
    assert '相对条目：0' in invoke(tmp_path, source)
    files_before = list((tmp_path/'导出').iterdir())
    (source/'a').touch()
    (source/'b').touch()
    monkeypatch.setattr(inventory, 'MAX_ENTRIES', 1)
    with pytest.raises(ValueError, match='超过 1 个条目'):
        invoke(tmp_path, source)
    with pytest.raises(ValueError, match='范围'):
        invoke(tmp_path, source, depth=33)
    marker = tmp_path/'cancel'
    marker.touch()
    with pytest.raises(Cancelled):
        execute(dict(tool='folder.tree_inventory', inputs=[str(source)],
                     output=str(tmp_path/'导出'), cancel=str(marker)), lambda *_a, **_kw: None)
    assert list((tmp_path/'导出').iterdir()) == files_before
