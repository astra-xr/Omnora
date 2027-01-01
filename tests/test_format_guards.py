"""Small synthetic fixtures only. The worker is not an OS sandbox."""
import io
import stat
import tarfile
from zipfile import ZipFile, ZipInfo

from PIL import Image
import pytest

from formabox.core import execute
from formabox.imageops import check_image_frame, load
from formabox.studio_files import archive_rows, safe_members, verify_member


def run(root, name, source):
    return execute(dict(tool=name, inputs=[str(source)], output=str(root / 'out'),
                        params={}), lambda *args, **kwargs: None)


@pytest.mark.parametrize('tool', ['file.archive', 'file.unzip'])
@pytest.mark.parametrize('case', ['nfc', 'parent', 'bidi', 'deep', 'mode', 'payload', 'reparse'])
def test_archive_rejects_ambiguous_entries(tmp_path, tool, case):
    path = tmp_path / 'sample.zip'
    with ZipFile(path, 'w') as archive:
        if case == 'nfc':
            archive.writestr('é/a.txt', 'a')
            archive.writestr('e\u0301/b.txt', 'b')
        elif case == 'parent':
            archive.writestr('dir/a.txt', 'a')
            archive.writestr('dir', 'b')
        elif case == 'bidi':
            archive.writestr('a\u202etxt', 'a')
        elif case == 'deep':
            archive.writestr('d/' * 129 + 'file', 'a')
        elif case == 'mode':
            item = ZipInfo('regular')
            item.external_attr = stat.S_IFDIR << 16
            archive.writestr(item, b'')
        elif case == 'payload':
            archive.writestr('directory/', b'hidden')
        else:
            item = ZipInfo('link')
            item.external_attr = stat.FILE_ATTRIBUTE_REPARSE_POINT
            archive.writestr(item, b'')
    original = path.read_bytes()
    with pytest.raises(ValueError):
        run(tmp_path, tool, path)
    assert path.read_bytes() == original
    assert not list((tmp_path / 'out').glob('.formabox-*'))


def test_checked_archive_directory_spelling():
    rows = [('中文/a', 1, False, None), ('中文/', 0, True, None)]
    assert [r[0] for r in safe_members(rows)] == ['中文/a', '中文']


def test_member_replaced_with_equal_size(tmp_path):
    path = tmp_path / 'data'
    path.write_bytes(b'old')
    identity = path.stat()
    path.rename(tmp_path / 'old')
    path.write_bytes(b'new')
    with path.open('rb') as stream, pytest.raises(ValueError, match='替换'):
        verify_member(path, identity, stream)
    assert path.read_bytes() == b'new'


def test_tgz_scan_budget(tmp_path):
    path = tmp_path / 'scan.tar.gz'
    with tarfile.open(path, 'w:gz') as archive:
        for name in ('first', 'next'):
            entry = tarfile.TarInfo(name)
            entry.size = 64
            archive.addfile(entry, io.BytesIO(b'0' * 64))
    with pytest.raises(ValueError, match='大小限制'):
        archive_rows(path, 100)
    assert len(archive_rows(path, 128)) == 2


def test_image_metadata_and_edge_budget():
    with Image.new('L', (1, 131073)) as img:
        with pytest.raises(ValueError, match='尺寸'):
            check_image_frame(img)
    with Image.new('L', (1, 1)) as img:
        img.info['icc_profile'] = b'x' * (16 * 1024**2 + 1)
        with pytest.raises(ValueError, match='元数据'):
            check_image_frame(img)


def test_static_and_animation_stop_at_limits(tmp_path):
    path = tmp_path / 'long.gif'
    images = [Image.new('RGB', (2, 2), color) for color in ('red', 'blue')]
    images[0].save(path, save_all=True, append_images=[images[i % 2] for i in range(1, 241)])
    with pytest.raises(ValueError, match='多帧'):
        load(path)
    with pytest.raises(ValueError, match='240'):
        run(tmp_path, 'image.animation', path)


def test_tiff_page_budget(tmp_path):
    path = tmp_path / 'long.tiff'
    with Image.new('L', (1, 1)) as image:
        image.save(path, save_all=True, append_images=[image] * 160)
    with pytest.raises(ValueError, match='160'):
        run(tmp_path, 'image.tiff_pages', path)
