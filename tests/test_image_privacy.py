from io import BytesIO
import json
import os
from pathlib import Path
import struct

import pytest
from PIL import Image, ImageCms, PngImagePlugin, TiffImagePlugin, features

from formabox.core import Cancelled, execute
from formabox.image_privacy import MAX_FILES, REPORT, privacy_preview, raster_signature
from formabox.image_privacy_avif import AvifContainer, box_bytes
from formabox.image_privacy_formats import jpeg_blocks, png_blocks, webp_blocks, gif_blocks


def run(paths, output, **params):
    result = execute(dict(tool='image.privacy_clean', inputs=list(map(str, paths)), output=str(output), params=params),
                     lambda *_args, **_kwargs: None)
    received = [Path(path) for path in result['files']]
    report = next(path for path in received if path.name == REPORT)
    return [path for path in received if path != report], json.loads(report.read_bytes())


def fingerprint(path):
    with Image.open(path) as image:
        return raster_signature(image, lambda: None)


def encoded_chunks(path, parser):
    return [block.data for block in parser(path.read_bytes()) if not block.role]


def jpeg_fixture(path, *, maker=False):
    exif = Image.Exif()
    exif[274] = 6
    exif[271] = 'PrivateModel-X'
    exif[315] = 'PrivateAuthor-Y'
    exif[306] = '2026:12:01 02:03:04'
    coordinate = TiffImagePlugin.IFDRational
    exif[34853] = {1: 'N', 2: (coordinate(32), coordinate(5), coordinate(6)), 3: 'E',
                   4: (coordinate(111), coordinate(8), coordinate(9)), 6: coordinate(88)}
    if maker:
        exif[34665] = {37500: b'PrivateMaker-Z', 42033: 'PrivateSerial-Z'}
    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB')).tobytes()
    with Image.new('RGB', (28, 15), (148, 29, 120)) as frame:
        frame.save(path, quality=94, progressive=True, exif=exif, icc_profile=icc, comment=b'private caption')


def test_thorough_jpeg_keeps_orientation_color_and_compressed_scans(tmp_path):
    path = tmp_path / '原片.JPG'
    jpeg_fixture(path, maker=True)
    original = path.read_bytes()
    preview = privacy_preview({'action': 'inspect', 'path': str(path)})
    assert {'location', 'device', 'time', 'identity', 'maker'} <= set(preview['sensitive'])
    assert preview['thumbnail'].startswith('data:image/png;base64,')
    assert any('GPSLatitude' in field['name'] for field in preview['fields'])
    copies, data = run([path], tmp_path / 'out')
    assert data['counts'] == {'success': 1}
    assert copies[0].suffix == path.suffix and path.read_bytes() == original
    assert fingerprint(copies[0]) == fingerprint(path)
    assert encoded_chunks(copies[0], jpeg_blocks) == encoded_chunks(path, jpeg_blocks)
    row = data['images'][0]
    assert row['after_count'] == 0 and row['pixels_match'] and row['decoded']
    assert {'location', 'device', 'time', 'identity', 'maker'} <= row['removed'].keys()
    redacted = json.dumps(data)
    assert all(value not in redacted for value in ('PrivateModel-X', 'PrivateSerial-Z', 'PrivateAuthor-Y'))
    assert b'PrivateSerial-Z' not in copies[0].read_bytes()


def test_exif_embedded_thumbnail_is_detected_and_removed(tmp_path):
    path = tmp_path / '内嵌缩略图.jpg'
    thumbnail = BytesIO()
    Image.new('RGB', (4, 3), 'green').save(thumbnail, 'JPEG', comment=b'private-thumbnail')
    preview_bytes = thumbnail.getvalue()
    ifd0 = struct.pack('<HHHII', 1, 274, 3, 1, 6) + struct.pack('<I', 26)
    ifd1 = struct.pack('<HHHIIHHIII', 2, 513, 4, 1, 56, 514, 4, 1, len(preview_bytes), 0)
    exif = b'Exif\0\0II*\0\x08\0\0\0' + ifd0 + ifd1 + preview_bytes
    Image.new('RGB', (13, 9), 'red').save(path, exif=exif)
    inspection = privacy_preview({'action': 'inspect', 'path': str(path)})
    assert any(field['group'] == 'preview' and 'IFD1' in field['name'] for field in inspection['fields'])
    copies, report = run([path], tmp_path / 'out', mode='custom', categories='preview')
    assert report['counts'] == {'success': 1} and report['images'][0]['removed'] == {'preview': 1}
    assert b'private-thumbnail' not in copies[0].read_bytes()
    assert fingerprint(path) == fingerprint(copies[0])


@pytest.mark.parametrize('maker', [False, True])
def test_location_only_preserves_unselected_exif(tmp_path, maker):
    path = tmp_path / '定位.jpg'
    jpeg_fixture(path, maker=maker)
    copies, data = run([path], tmp_path / 'out', mode='location')
    assert data['counts'] == {'success': 1}
    assert data['images'][0]['sensitive_remaining']
    with Image.open(copies[0]) as image:
        exif = image.getexif()
        assert 34853 not in exif and exif[271] == 'PrivateModel-X' and exif[315] == 'PrivateAuthor-Y'
        if maker:
            assert exif.get_ifd(34665)[37500] == b'PrivateMaker-Z'


def test_private_mode_preserves_description_and_removes_identifiers(tmp_path):
    path = tmp_path / '隐私.jpg'
    jpeg_fixture(path, maker=True)
    copies, data = run([path], tmp_path / 'out', mode='privacy')
    assert data['counts'] == {'success': 1}
    assert data['images'][0]['residual'] == {'description': 1}
    with Image.open(copies[0]) as image:
        assert image.info['comment'] == b'private caption'
        assert image.getexif()[274] == 6


def test_png_custom_removes_location_from_text_and_xmp_preserving_author(tmp_path):
    source = tmp_path / '透明.png'
    info = PngImagePlugin.PngInfo()
    info.add_text('GPSLatitude', 'private-location', zip=True)
    info.add_itxt('XML:com.adobe.xmp', '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF '
                  'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description '
                  'xmlns:exif="http://ns.adobe.com/exif/1.0/" exif:GPSLatitude="32,54N" '
                  'xmlns:dc="http://purl.org/dc/elements/1.1/" dc:creator="Remain me"/></rdf:RDF></x:xmpmeta>', zip=True)
    info.add_text('Comment', 'public-caption')
    Image.new('RGBA', (13, 17), (20, 230, 100, 64)).save(source, pnginfo=info)
    results, data = run([source], tmp_path / 'out', mode='custom', categories='location')
    assert data['counts'] == {'success': 1}
    assert fingerprint(source) == fingerprint(results[0])
    assert encoded_chunks(source, png_blocks) == encoded_chunks(results[0], png_blocks)
    with Image.open(results[0]) as image:
        image.load()
        assert 'GPSLatitude' not in image.text and image.text['Comment'] == 'public-caption'
        xmp = image.text['XML:com.adobe.xmp']
        assert 'Remain me' in xmp and 'GPSLatitude' not in xmp


@pytest.mark.parametrize('ext,parser', [('gif', gif_blocks), ('webp', webp_blocks), ('png', png_blocks)])
def test_animated_formats_remain_frame_exact(tmp_path, ext, parser):
    if ext == 'webp' and not features.check('webp'):
        pytest.skip('requires WebP')
    source = tmp_path / f'动图.{ext}'
    tint = Image.new('RGBA', (16, 18), (51, 60, 111, 255))
    after = Image.new('RGBA', (16, 18), (0, 2, 5, 0))
    after.paste((180, 30, 40, 234), (2, 2, 13, 16))
    kwargs = {}
    if ext == 'gif':
        kwargs = {'comment': b'private-comment', 'disposal': 2}
    elif ext == 'webp':
        kwargs = {'lossless': True, 'xmp': b'<meta><GPSLatitude>private-location</GPSLatitude></meta>'}
    else:
        info = PngImagePlugin.PngInfo()
        info.add_text('Author', 'private-author')
        kwargs = {'pnginfo': info, 'disposal': [0, 1], 'blend': [0, 1]}
    tint.save(source, save_all=True, append_images=[after], duration=[110, 230], loop=3, **kwargs)
    originals = encoded_chunks(source, parser)
    results, data = run([source], tmp_path / 'out')
    assert data['counts'] == {'success': 1}
    assert data['images'][0]['frames'] == 2
    assert fingerprint(source) == fingerprint(results[0])
    revised = encoded_chunks(results[0], parser)
    if ext == 'webp':
        originals, revised = originals[1:], revised[1:]  # VP8X's metadata flags change.
    assert originals == revised and b'private-' not in results[0].read_bytes()


def test_batch_masks_filenames_continues_on_bad_input_and_removes_bmp_tail(tmp_path):
    folder = tmp_path / '用户图片'
    folder.mkdir()
    nested = folder / '下级'
    nested.mkdir()
    source = nested / '个人姓名.bmp'
    Image.new('RGB', (17, 9), 'yellow').save(source)
    with source.open('ab') as stream:
        stream.write(b'private trailing content')
    broken = folder / '损坏.png'
    broken.write_bytes(b'fake png')
    copies, data = run([folder], tmp_path / 'out', anonymous=True, reset_times=True)
    assert data['counts'] == {'success': 1, 'failed': 1}
    assert copies[0].stem.startswith('图片-') and '个人姓名' not in json.dumps(data, ensure_ascii=False)
    assert b'private trailing content' not in copies[0].read_bytes()
    assert os.stat(copies[0]).st_mtime == 946684800
    assert fingerprint(source) == fingerprint(copies[0])


def test_tiff_rewrite_is_opt_in_and_keeps_all_pages(tmp_path):
    path = tmp_path / '两页.tiff'
    first = Image.new('RGB', (18, 22), 'red')
    second = Image.new('RGB', (23, 19), 'blue')
    first.save(path, save_all=True, append_images=[second], description='private-description', compression='tiff_deflate')
    _, refused = run([path], tmp_path / 'out')
    assert refused['counts'] == {'failed': 1}
    copies, data = run([path], tmp_path / 'out', allow_tiff_rewrite=True)
    assert data['counts'] == {'success': 1}
    assert data['images'][0]['method'] == 'lossless_rewrite' and data['images'][0]['frames'] == 2
    assert fingerprint(path) == fingerprint(copies[0])


def test_avif_clears_linked_metadata_without_reencoding_color_or_alpha(tmp_path):
    if not features.check('avif'):
        pytest.skip('requires AVIF')
    reference = tmp_path / '相机.jpg'
    jpeg_fixture(reference, maker=True)
    path = tmp_path / '相机 & 透明.avif'
    xmp = (b'<x:xmpmeta xmlns:x="adobe:ns:meta/" xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
           b'xmlns:exif="http://ns.adobe.com/exif/1.0/"><rdf:RDF><rdf:Description exif:GPSLatitude="private-xmp"/>'
           b'</rdf:RDF></x:xmpmeta>')
    with Image.open(reference) as jpeg, Image.new('RGBA', (28, 15), (148, 29, 120, 128)) as frame:
        frame.putpixel((4, 3), (250, 10, 17, 0))
        frame.save(path, exif=jpeg.info['exif'], icc_profile=jpeg.info['icc_profile'], xmp=xmp)
    original = path.read_bytes() + box_bytes(b'free', b'private-padding')
    path.write_bytes(original)
    view = privacy_preview({'action': 'inspect', 'path': str(path)})
    assert view['format'] == 'AVIF' and {'location', 'device', 'identity', 'time', 'maker'} <= set(view['sensitive'])
    assert any(field['source'] == 'xmp' for field in view['fields'])
    assert any(field['group'] == 'unknown' for field in view['fields'])
    copies, report = run([path], tmp_path / 'out')
    assert report['counts'] == {'success': 1}
    row = report['images'][0]
    assert row['after_count'] == 0 and row['pixels_match'] and row['decoded']
    cleaned = copies[0].read_bytes()
    assert path.read_bytes() == original and fingerprint(path) == fingerprint(copies[0])
    for private_value in (b'private-xmp', b'PrivateAuthor-Y', b'PrivateSerial-Z', b'private-padding'):
        assert private_value in original and private_value not in cleaned
    for data in (original, cleaned):
        container = AvifContainer(data)
        items = {identity: data[extent.start:extent.end] for identity, extent in container.extents.items()
                 if container.items[identity].kind == b'av01'}
        if data == original:
            image_items = items
        else:
            assert len(items) == 2 and items == image_items


def test_avif_location_preserves_author_and_animated_files_are_inspection_only(tmp_path):
    if not features.check('avif'):
        pytest.skip('requires AVIF')
    reference = tmp_path / '相机.jpg'
    jpeg_fixture(reference)
    path = tmp_path / '定位.avif'
    animated = tmp_path / '动画.avif'
    with Image.open(reference) as jpeg, Image.new('RGB', (12, 10), 'green') as frame:
        frame.save(path, exif=jpeg.info['exif'])
        with Image.new('RGB', frame.size, 'red') as next_frame:
            frame.save(animated, save_all=True, append_images=[next_frame], duration=[120, 240])
    copies, report = run([path], tmp_path / 'location', mode='location')
    assert report['counts'] == {'success': 1}
    assert b'PrivateAuthor-Y' in copies[0].read_bytes() and fingerprint(path) == fingerprint(copies[0])
    view = privacy_preview({'action': 'inspect', 'path': str(copies[0])})
    assert 'location' not in view['sensitive'] and 'identity' in view['sensitive']
    view = privacy_preview({'action': 'inspect', 'path': str(animated)})
    assert view['frames'] == 2 and any(row['group'] == 'unknown' for row in view['fields'])
    copies, report = run([animated], tmp_path / 'animation')
    assert not copies and report['counts'] == {'failed': 1}


def test_avif_with_unsupported_uuid_box_refuses_cleanup(tmp_path):
    if not features.check('avif'):
        pytest.skip('requires AVIF')
    path = tmp_path / '不透明扩展块.avif'
    Image.new('RGB', (8, 10), 'navy').save(path)
    original = path.read_bytes() + box_bytes(b'uuid', bytes(16) + b'private')
    path.write_bytes(original)
    view = privacy_preview({'action': 'inspect', 'path': str(path)})
    assert any(row['group'] == 'unknown' for row in view['fields'])
    copies, report = run([path], tmp_path / 'out')
    assert not copies and report['counts'] == {'failed': 1}
    assert path.read_bytes() == original


def test_cancelled_batch_removes_staging_and_preserves_sources(tmp_path):
    sources = [tmp_path / name for name in ('取消一.png', '取消二.png')]
    for source in sources:
        Image.new('RGB', (12, 9), 'red').save(source)
    output = tmp_path / 'out'
    marker = tmp_path / 'cancel'
    stored = [source.read_bytes() for source in sources]

    def cancel_after_one(event, **values):
        if event == 'progress' and values['current'] == 1:
            assert list(output.rglob('*.png'))
            marker.touch()

    with pytest.raises(Cancelled):
        execute(dict(tool='image.privacy_clean', inputs=list(map(str, sources)), output=str(output),
                     cancel=str(marker)), cancel_after_one)
    assert list(output.iterdir()) == [] and [source.read_bytes() for source in sources] == stored
    marker.unlink()
    copies, data = run(sources, output)
    assert len(copies) == 2 and data['counts'] == {'success': 2}


def test_batch_limit_and_unicode_filename_round_trip(tmp_path):
    source = tmp_path / '归档 [学习] & 样本'
    source.mkdir()
    payload = BytesIO()
    Image.new('RGBA', (8, 9), (131, 255, 7, 92)).save(payload, 'PNG')
    for index in range(MAX_FILES):
        (source / f'文件 #{index:03}.png').write_bytes(payload.getvalue())
    copies, data = run([source], tmp_path / 'out')
    assert len(copies) == MAX_FILES and data['counts'] == {'success': MAX_FILES}
    assert all(path.read_bytes() == payload.getvalue() for path in copies)
    (source / '超限.png').write_bytes(payload.getvalue())
    refused = tmp_path / 'refused'
    with pytest.raises(ValueError, match='256'):
        run([source], refused)
    assert not list(refused.iterdir())


def test_workflow_routes_images_and_keeps_validation_report(tmp_path):
    path = tmp_path / '原片.png'
    Image.new('RGB', (12, 9), 'yellow').save(path)
    workflow = {'version': 1, 'nodes': [
        {'id': 'clean', 'kind': 'tool', 'tool': 'image.privacy_clean', 'from': ['input']},
        {'id': 'hash', 'kind': 'tool', 'tool': 'file.hash', 'from': ['clean']},
    ]}
    response = execute(dict(workflow=workflow, inputs=[str(path)], output=str(tmp_path / 'out')),
                       lambda *_args, **_kwargs: None)
    names = [Path(value).name for value in response['files']]
    assert REPORT in names
    result = next(Path(value) for value in response['files'] if Path(value).name == 'hashes.json')
    assert len(json.loads(result.read_bytes())) == 1


@pytest.mark.parametrize('strategy,counts', [('rename', {'success': 2}), ('skip', {'success': 1, 'skipped': 1}),
                                              ('fail', {'success': 1, 'failed': 1})])
def test_output_naming_preserves_both_sources(tmp_path, strategy, counts):
    first, second = [tmp_path / name / '同名.png' for name in ('first', 'second')]
    for color, path in zip(('red', 'blue'), (first, second)):
        path.parent.mkdir()
        Image.new('RGB', (6, 7), color).save(path)
    before = [path.read_bytes() for path in (first, second)]
    copies, data = run([first, second], tmp_path / 'out', naming='{stem}', conflict=strategy)
    assert data['counts'] == counts and len({item.name for item in copies}) == len(copies)
    assert [path.read_bytes() for path in (first, second)] == before


def test_non_pixel_bmp_gap_and_reserved_bytes_are_scrubbed(tmp_path):
    source = tmp_path / '非像素数据.bmp'
    Image.new('RGB', (17, 9), 'yellow').save(source)
    data = bytearray(source.read_bytes())
    begin, = struct.unpack_from('<I', data, 10)
    gap = b'private-gap'
    data[begin:begin] = gap
    data[6:10] = b'ABCD'
    struct.pack_into('<I', data, 2, len(data))
    struct.pack_into('<I', data, 10, begin + len(gap))
    source.write_bytes(data)
    copies, report = run([source], tmp_path / 'out')
    assert report['counts'] == {'success': 1}
    assert gap not in copies[0].read_bytes() and b'ABCD' not in copies[0].read_bytes()
    assert fingerprint(source) == fingerprint(copies[0])


@pytest.mark.skipif(os.name != 'nt', reason='Windows ReplaceFileW')
def test_explicit_atomic_replacement_backup_and_restore(tmp_path):
    source = tmp_path / '待确认.jpg'
    jpeg_fixture(source)
    before = source.read_bytes()
    preview = privacy_preview({'action': 'inspect', 'path': str(source)})
    request = dict(action='replace', path=str(source), snapshot=preview['snapshot'])
    with pytest.raises(ValueError, match='明确确认'):
        privacy_preview(request)
    with pytest.raises(ValueError, match='发生变化'):
        privacy_preview(dict(request, confirmed=True, snapshot='0' * 64))
    assert source.read_bytes() == before
    replaced = privacy_preview(dict(request, confirmed=True))
    backup = Path(replaced['backup'])
    cleaned = source.read_bytes()
    assert cleaned != before and backup.read_bytes() == before and replaced['status'] == 'success'
    restored = privacy_preview(dict(replaced, action='restore', confirmed=True))
    assert source.read_bytes() == before and Path(restored['backup']).read_bytes() == cleaned
    assert backup.read_bytes() == before and not list(tmp_path.glob('.omnora-image-*'))


def test_iptc_location_cleaning_preserves_nonlocation_fields(tmp_path):
    source = tmp_path / '新闻图片.jpg'
    jpeg_fixture(source)
    def dataset(number, text):
        return struct.pack('>BBBH', 0x1c, 2, number, len(text)) + text
    iptc = dataset(90, b'private city') + dataset(120, b'public caption')
    resource = b'Photoshop 3.0\0' + b'8BIM\x04\x04\0\0' + struct.pack('>I', len(iptc)) + iptc
    resource += b'\0' if len(iptc) & 1 else b''
    source.write_bytes(source.read_bytes()[:2] + b'\xff\xed' + struct.pack('>H', len(resource) + 2) +
                       resource + source.read_bytes()[2:])
    copies, report = run([source], tmp_path / 'out', mode='location')
    assert report['counts'] == {'success': 1}
    assert b'private city' not in copies[0].read_bytes() and b'public caption' in copies[0].read_bytes()
    assert fingerprint(copies[0]) == fingerprint(source)


def test_overlimit_compressed_text_displays_as_unknown_and_is_removed_in_thorough_mode(tmp_path):
    source = tmp_path / '附带压缩文本.png'
    info = PngImagePlugin.PngInfo()
    info.add_text('GPSLatitude', 'private-value' * 24000, zip=True)
    Image.new('RGB', (16, 15), 'white').save(source, pnginfo=info)
    _, location = run([source], tmp_path / 'out', mode='location')
    assert location['counts'] == {'partial': 1}
    assert location['images'][0]['metadata_uncertain']
    copies, thorough = run([source], tmp_path / 'out')
    assert thorough['counts'] == {'success': 1}
    with Image.open(copies[0]) as result:
        assert 'GPSLatitude' not in result.info


@pytest.mark.skipif(os.name != 'nt', reason='Windows share flags')
def test_locked_source_survives_failed_overwrite(tmp_path):
    import ctypes
    from ctypes import wintypes

    source = tmp_path / '锁定原件.jpg'
    jpeg_fixture(source)
    before = source.read_bytes()
    snapshot = privacy_preview({'action': 'inspect', 'path': str(source)})['snapshot']
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                   wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.CreateFileW(str(source), 0x80000000, 1, None, 3, 0, None)
    assert handle != ctypes.c_void_p(-1).value
    try:
        with pytest.raises(OSError):
            privacy_preview(dict(action='replace', path=str(source), snapshot=snapshot, confirmed=True))
    finally:
        kernel.CloseHandle(handle)
    assert source.read_bytes() == before and not list(tmp_path.glob('.omnora-image-*'))


@pytest.mark.skipif(os.name != 'nt', reason='Windows UNC paths')
def test_privacy_paths_reject_unc_before_access(tmp_path):
    source = tmp_path / '本地.png'
    Image.new('RGB', (12, 9), 'yellow').save(source)
    remote = r'\\must-not-access.invalid\photos\image.png'
    with pytest.raises(ValueError, match='只接受本地磁盘路径'):
        privacy_preview({'action': 'inspect', 'path': remote})
    with pytest.raises(ValueError, match='只接受本地磁盘路径'):
        run([source], remote)
