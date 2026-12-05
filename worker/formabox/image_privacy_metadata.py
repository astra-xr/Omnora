"""Inspect and selectively remove bounded metadata records, without decoding raster data."""

from collections import Counter
from dataclasses import dataclass, asdict, replace
import re
import struct
import warnings
import xml.etree.ElementTree as XML
import zlib

from PIL import Image, ExifTags

from .image_privacy_formats import gif_subblocks


GROUPS = {
    'location': '定位', 'time': '拍摄与编辑时间', 'device': '设备标识', 'camera': '镜头与拍摄参数',
    'identity': '作者、版权与联系方式', 'software': '编辑软件与记录', 'description': '说明与注释',
    'maker': '厂商私有信息', 'preview': '内嵌缩略图与预览', 'text': '其他文本', 'unknown': '未知字段',
    'exif': '全部 EXIF', 'xmp': '全部 XMP', 'iptc': '全部 IPTC', 'render': '显示所需信息',
}
SENSITIVE = frozenset(('location', 'time', 'device', 'identity', 'software', 'maker', 'preview'))
CHOICES = tuple(key for key in GROUPS if key != 'render')
TEXT_LIMIT = 256 * 1024
EXIF_LIMIT = 256 * 1024
JPEG_XMP = b'http://ns.adobe.com/xap/1.0/\0'
EXIF_HEADER = b'Exif\0\0'
PHOTOSHOP = b'Photoshop 3.0\0'
IFD_TAGS = (34665, 34853, 40965)
# Common image-bearing TIFF tags are not ordinary metadata and must survive dispensing with private tags.
TIFF_LAYOUT = frozenset((254, 255, 256, 257, 258, 259, 262, 263, 266, 273, 277, 278, 279, 284, 292, 293,
                         317, 320, 322, 323, 324, 325, 338, 339, 340, 341, 347, 512, 513, 514, 529, 530,
                         531, 532, 33421, 33422))
EXIF_RENDER = frozenset((274, 301, 318, 319, 34675, 40961))
IPTC_NAMES = {
    (2, 5): 'ObjectName', (2, 25): 'Keywords', (2, 55): 'DateCreated', (2, 60): 'TimeCreated',
    (2, 62): 'DigitalCreationDate', (2, 63): 'DigitalCreationTime', (2, 65): 'OriginatingProgram',
    (2, 70): 'ProgramVersion', (2, 80): 'Byline', (2, 85): 'BylineTitle', (2, 90): 'City',
    (2, 92): 'SubLocation', (2, 95): 'ProvinceState', (2, 100): 'CountryCode', (2, 101): 'CountryName',
    (2, 103): 'OriginalTransmissionReference', (2, 105): 'Headline', (2, 110): 'Credit', (2, 115): 'Source',
    (2, 116): 'CopyrightNotice', (2, 118): 'Contact', (2, 120): 'Caption', (2, 122): 'Writer',
}
CAMERA = frozenset((
    'exposuretime', 'fnumber', 'exposureprogram', 'isospeedratings', 'photographicsensitivity',
    'shutterspeedvalue', 'aperturevalue', 'brightnessvalue', 'exposurebiasvalue', 'maxaperturevalue',
    'subjectdistance', 'meteringmode', 'lightsource', 'flash', 'focallength', 'focallengthin35mmfilm',
    'spectralsensitivity', 'exposuremode', 'whitebalance', 'digitalzoomratio', 'colorspace',
    'orientation', 'resolutionunit', 'xresolution', 'yresolution', 'lensspecification',
))
XMP_WRAPPERS = frozenset(('xmpmeta', 'rdf', 'description', 'bag', 'alt', 'seq'))


@dataclass(frozen=True)
class Field:
    group: str
    name: str
    value: str
    source: str

    def public(self):
        return dict(asdict(self), category=GROUPS[self.group],
                    risk='高' if self.group in SENSITIVE else '待核查' if self.group == 'unknown' else '低')


def display_value(value):
    if isinstance(value, bytes):
        if len(value) > 1024 or b'\0' in value.rstrip(b'\0') or any(c < 32 and c not in (9, 10, 13) for c in value.rstrip(b'\0')):
            return f'二进制数据（{len(value)} 字节）'
        value = value.decode('utf-8', errors='replace')
    return str(value)[:420].strip('\0')


def group_for(name, fallback='unknown'):
    key = re.sub('[^a-z0-9]', '', name.casefold())
    if key.startswith('gps') or key in {'latitude', 'longitude', 'altitude', 'location', 'locationcreated',
        'locationshown', 'sublocation', 'city', 'province', 'provincestate', 'state', 'country', 'countrycode',
        'countryname', 'worldregion', 'address', 'geotag', 'coordinates', 'locationname', 'geolocation',
        'gpsposition'}:
        return 'location'
    if any(word in key for word in ('datetime', 'createdate', 'modifydate', 'metadataupdated', 'datecreated',
                                    'timecreated', 'creationtime', 'modificationtime', 'timestamp', 'metadatadate',
                                    'creationdate', 'digitalcreation', 'offsettime', 'subsectime')):
        return 'time'
    if key in {'make', 'model', 'lensmake', 'lensmodel', 'cameraownername', 'imageuniqueid', 'documentid',
               'originaldocumentid', 'instanceid', 'ownername', 'uniqueid'} or 'serialnumber' in key:
        return 'device'
    if key in {'artist', 'author', 'creator', 'rights', 'copyright', 'byline', 'credit', 'owner',
               'writer', 'bylinetitle', 'rightsusage', 'source'} or any(
                   word in key for word in ('copyright', 'contact', 'email', 'telephone', 'photographer', 'creatoraddress')):
        return 'identity'
    if key in {'software', 'creatortool', 'history', 'historyaction', 'processingsoftware', 'producer',
               'originatingprogram', 'programversion', 'metadataeditingsoftware', 'imageeditingsoftware'}:
        return 'software'
    if key in {'description', 'imagedescription', 'comment', 'usercomment', 'title', 'caption', 'headline',
               'objectname', 'keywords', 'subject', 'xptitle', 'xpcomment', 'xpkeywords', 'xpsubject'}:
        return 'description'
    if key == 'xpauthor':
        return 'identity'
    if key == 'makernote':
        return 'maker'
    if key in {'thumbnail', 'previewimage', 'thumbnails'}:
        return 'preview'
    if key in CAMERA:
        return 'camera'
    return fallback


def picked(field, choices):
    return field.group != 'render' and (field.group in choices or field.source in choices)


def exif_groups(data, *, tiff=False):
    if len(data) > EXIF_LIMIT and not tiff:
        raise ValueError('EXIF 超出读取上限')
    exif = Image.Exif()
    with warnings.catch_warnings(record=True) as reported:
        warnings.simplefilter('always')
        exif.load(data)
        if not exif:
            raise ValueError('EXIF 目录为空或无法读取')
        base = dict(exif)
        nested = dict(exif.get_ifd(34665)) if 34665 in base else {}
        gps = dict(exif.get_ifd(34853)) if 34853 in base else {}
        interop = dict(exif.get_ifd(40965)) if 40965 in nested else {}
        preview = bool(exif.get_ifd(-1)) if not tiff else False
        if reported or any(tag in fields and not got for tag, fields, got in
                           ((34665, base, nested), (34853, base, gps), (40965, nested, interop))):
            raise ValueError('EXIF 子目录无法完整读取')
    return base, nested, gps, interop, preview


def exif_fields(groups, *, tiff=False):
    base, nested, gps, interop, preview = groups
    output = []
    for namespace, values in (('IFD0', base), ('ExifIFD', nested), ('Interop', interop), ('GPS', gps)):
        for tag, value in values.items():
            if tag in IFD_TAGS or (tiff and namespace == 'IFD0' and tag in TIFF_LAYOUT):
                continue
            if namespace == 'GPS':
                label, group = ExifTags.GPSTAGS.get(tag, f'未知 GPS 字段 {tag}'), 'location'
            else:
                label = ExifTags.TAGS.get(tag, f'未知 EXIF 0x{tag:04X}')
                group = 'render' if tag in EXIF_RENDER else group_for(label)
                if namespace == 'Interop' and tag == 1:
                    group, label = 'render', 'InteroperabilityIndex'
            output.append(Field(group, f'{namespace} / {label}', display_value(value), 'exif'))
    if preview:
        output.append(Field('preview', 'EXIF 缩略图 IFD1', '内嵌图像目录', 'exif'))
    return output


def erase_exif_gps(data):
    """Erase the recognized GPS IFD in place while keeping opaque maker/thumbnail offsets."""
    prefix = EXIF_HEADER if data.startswith(EXIF_HEADER) else b''
    body = data[len(prefix):]
    order = {b'II': '<', b'MM': '>'}.get(body[:2])
    if not order or len(body) < 8:
        raise ValueError('EXIF TIFF 头部无效')
    magic, first = struct.unpack_from(order + 'HI', body, 2)
    if magic != 42:
        raise ValueError('不支持的 EXIF 目录布局')
    widths = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4}
    retained, erased, seen = [(0, 8)], [], set()
    pending, gps_slot = [(first, False)], None

    def checked_span(offset, length, ranges):
        if offset < 8 or length < 1 or offset + length > len(body):
            raise ValueError('EXIF 数据范围无效')
        ranges.append((offset, offset + length))

    while pending:
        offset, is_gps = pending.pop()
        if offset in seen or len(seen) >= 10 or not 8 <= offset <= len(body) - 6:
            raise ValueError('EXIF 目录偏移无效')
        seen.add(offset)
        count, = struct.unpack_from(order + 'H', body, offset)
        if count > 256:
            raise ValueError('EXIF 目录过大')
        region = erased if is_gps else retained
        size = 2 + 12 * count + 4
        checked_span(offset, size, region)
        scalars = {}
        for slot in range(offset + 2, offset + size - 4, 12):
            tag, kind, items, pointer = struct.unpack_from(order + 'HHII', body, slot)
            if kind not in widths or not items or tag == 330:
                raise ValueError('EXIF 包含无法验证的内部偏移')
            length = widths[kind] * items
            if length > 4:
                checked_span(pointer, length, region)
            if items == 1 and kind in (3, 4, 13):
                scalars[tag] = struct.unpack_from(order + ('H' if kind == 3 else 'I'), body, slot + 8)[0]
            if not is_gps and tag in IFD_TAGS:
                if kind not in (4, 13) or items != 1:
                    raise ValueError('EXIF 子目录指针无效')
                pending.append((pointer, tag == 34853 and offset == first))
                if tag == 34853 and offset == first:
                    if gps_slot is not None:
                        raise ValueError('GPS 目录引用重复')
                    gps_slot = slot
            if tag in (273, 279, 513, 514) and items != 1:
                raise ValueError('EXIF 预览使用未支持的偏移表')
        for offset_tag, length_tag in ((273, 279), (513, 514)):
            if not is_gps and (offset_tag in scalars or length_tag in scalars):
                if offset_tag not in scalars or length_tag not in scalars:
                    raise ValueError('EXIF 缩略图信息不完整')
                checked_span(scalars[offset_tag], scalars[length_tag], retained)
        following, = struct.unpack_from(order + 'I', body, offset + size - 4)
        if following:
            if is_gps:
                raise ValueError('GPS 目录包含未识别的后续目录')
            pending.append((following, False))

    if gps_slot is None or any(start < other_end and other_start < end
                               for start, end in erased for other_start, other_end in retained):
        return data
    revised = bytearray(body)
    count, = struct.unpack_from(order + 'H', body, first)
    end = first + 2 + count * 12 + 4
    struct.pack_into(order + 'H', revised, first, count - 1)
    revised[gps_slot:end - 12] = body[gps_slot + 12:end]
    revised[end - 12:end] = bytes(12)
    for start, finish in erased:
        revised[start:finish] = bytes(finish - start)
    return prefix + bytes(revised)


def filter_exif(data, groups, choices, full):
    base, nested, gps, interop, preview = groups
    def keep(namespace, tag, value):
        label = ExifTags.TAGS.get(tag, '')
        if tag in EXIF_RENDER or (namespace == 'Interop' and tag == 1):
            return True
        group = 'location' if namespace == 'GPS' else group_for(label)
        return not (full or 'exif' in choices or group in choices)

    fields = exif_fields(groups)
    if not full and not any(picked(field, choices) for field in fields):
        return data
    if (preview and not (full or 'exif' in choices or 'preview' in choices) or
            37500 in nested and keep('ExifIFD', 37500, nested[37500])):
        if gps and 'location' in choices:
            try:
                revised = erase_exif_gps(data)
                retained = Counter(field for field in fields if field.group != 'location')
                if Counter(exif_fields(exif_groups(revised))) == retained:
                    return revised
            except (ValueError, struct.error):
                pass
        return data  # Offsets in unselected private maker data or thumbnails are opaque.
    converted = Image.Exif()
    new_base, new_nested, new_gps, new_interop = (
        {tag: value for tag, value in group.items() if tag not in IFD_TAGS and keep(namespace, tag, value)}
        for namespace, group in (('IFD0', base), ('ExifIFD', nested), ('GPS', gps), ('Interop', interop))
    )
    if new_interop:
        new_nested[40965] = new_interop
    if new_nested:
        new_base[34665] = new_nested
    if new_gps:
        new_base[34853] = new_gps
    if not new_base:
        return None
    converted.update(new_base)
    encoded = converted.tobytes()
    retained = Counter(field for field in fields if not picked(field, choices))
    if Counter(exif_fields(exif_groups(encoded))) != retained:
        return data
    return encoded if data.startswith(EXIF_HEADER) else encoded[len(EXIF_HEADER):]


def inflate(data):
    stream = zlib.decompressobj()
    decoded = stream.decompress(data, TEXT_LIMIT + 1)
    if len(decoded) > TEXT_LIMIT or not stream.eof or stream.unused_data:
        raise ValueError('压缩元数据超过上限或不完整')
    return decoded


def png_text(block):
    if len(block.data) > TEXT_LIMIT:
        raise ValueError('文本块超出安全上限')
    keyword, raw = block.data.split(b'\0', 1)
    if not 1 <= len(keyword) <= 79:
        raise ValueError('PNG 文本名称无效')
    if block.code == b'tEXt':
        return keyword, raw, 'latin-1'
    if block.code == b'zTXt':
        if raw[:1] != b'\0':
            raise ValueError('PNG 文本压缩方式无效')
        return keyword, inflate(raw[1:]), 'latin-1'
    if len(raw) < 4 or raw[0] not in (0, 1) or raw[1]:
        raise ValueError('PNG 国际文本标头无效')
    _, _, text = raw[2:].split(b'\0', 2)
    return keyword, inflate(text) if raw[0] else text, 'utf-8'


def local_name(tag):
    return tag.rsplit('}', 1)[-1]


def xmp_fields(data, choices=None):
    if len(data) > TEXT_LIMIT or re.search(br'<!\s*(?:DOCTYPE|ENTITY)', data, re.IGNORECASE) or b'\0' in data:
        raise ValueError('XMP 含不支持的声明或超出安全上限')
    root = XML.fromstring(data)
    if sum(1 for _ in root.iter()) > 2048:
        raise ValueError('XMP 字段数量超出上限')
    fields = []
    changed = False
    stack = [(None, root)]
    while stack:
        parent, node = stack.pop()
        name = local_name(node.tag)
        wrapper = name.casefold() in XMP_WRAPPERS and (name.casefold() != 'description' or
                  node.tag.startswith('{http://www.w3.org/1999/02/22-rdf-syntax-ns#}'))
        if not wrapper:
            value = ' '.join(piece.strip() for piece in node.itertext() if piece.strip())
            entry = Field(group_for(name), name, display_value(value), 'xmp')
            if choices is not None and parent is not None and picked(entry, choices):
                parent.remove(node)
                changed = True
                continue
            if value or not len(node):
                fields.append(entry)
            if entry.group != 'unknown':
                continue
        for attr, value in list(node.attrib.items()):
            label = local_name(attr)
            if attr.startswith('{http://www.w3.org/1999/02/22-rdf-syntax-ns#}') and label in ('about', 'parseType') and not value:
                continue
            field = Field(group_for(label), label, display_value(value), 'xmp')
            if choices is not None and picked(field, choices):
                del node.attrib[attr]
                changed = True
            else:
                fields.append(field)
        stack.extend((node, child) for child in reversed(list(node)))
    return fields, XML.tostring(root, encoding='utf-8') if changed else data


def iptc_entries(data, choices=None):
    if len(data) > TEXT_LIMIT:
        raise ValueError('IPTC 超出读取上限')
    pos, fields, retained = 0, [], []
    while pos < len(data):
        start = pos
        if len(fields) >= 1024 or pos + 5 > len(data) or data[pos] != 0x1c:
            raise ValueError('IPTC 数据集格式无效')
        pair, length = tuple(data[pos + 1:pos + 3]), int.from_bytes(data[pos + 3:pos + 5], 'big')
        pos += 5
        if length & 0x8000:
            width = length & 0x7fff
            if not 1 <= width <= 4 or pos + width > len(data):
                raise ValueError('IPTC 数据长度无效')
            length = int.from_bytes(data[pos:pos + width], 'big')
            pos += width
        end = pos + length
        if end > len(data):
            raise ValueError('IPTC 数据集不完整')
        name = IPTC_NAMES.get(pair, '未知 IPTC %d:%d' % pair)
        field = Field(group_for(name), name, display_value(data[pos:end]), 'iptc')
        fields.append(field)
        if choices is None or not picked(field, choices):
            retained.append(data[start:end])
        pos = end
    return fields, b''.join(retained)


def photoshop(data, choices=None):
    offset = len(PHOTOSHOP)
    fields, resources = [], []
    while offset < len(data):
        start = offset
        if len(resources) >= 1024 or offset + 7 > len(data) or data[offset:offset + 4] != b'8BIM':
            raise ValueError('Photoshop 资源格式无效')
        identifier = int.from_bytes(data[offset + 4:offset + 6], 'big')
        name_size = 1 + data[offset + 6]
        offset += 6 + name_size + (name_size & 1)
        if offset + 4 > len(data):
            raise ValueError('Photoshop 资源长度缺失')
        length = int.from_bytes(data[offset:offset + 4], 'big')
        end = offset + 4 + length
        pos = end + (length & 1)
        if pos > len(data):
            raise ValueError('Photoshop 资源长度无效')
        contents = data[offset + 4:end]
        if identifier == 0x0404:
            entries, remaining = iptc_entries(contents, choices)
            fields.extend(entries)
            if remaining:
                resources.append(data[start:offset] + struct.pack('>I', len(remaining)) +
                                 remaining + (b'\0' if len(remaining) & 1 else b''))
        else:
            role = 'preview' if identifier in (0x0409, 0x040c) else 'render' if identifier == 0x040f else 'unknown'
            field = Field(role, f'Photoshop 资源 0x{identifier:04X}', f'{length} 字节', 'photoshop')
            fields.append(field)
            if choices is None or not picked(field, choices):
                resources.append(data[start:pos])
        offset = pos
    return fields, PHOTOSHOP + b''.join(resources) if resources else None


def field_label(block):
    if len(block.code) == 1:
        return f'0x{block.code[0]:02X}'
    return block.code.decode('ascii', errors='replace')


def process_block(block, choices=None, *, full=False):
    """Return the physical block and the original metadata it contains."""
    role = block.role
    if not role:
        return block, []
    data = block.data
    source = role
    try:
        if role == 'exif':
            groups = exif_groups(data)
            fields = exif_fields(groups)
            revised = data if choices is None else filter_exif(data, groups, choices, full)
        elif role == 'photoshop':
            fields, revised = photoshop(data, choices)
        elif role == 'jfif':
            if len(data) < 14 or len(data) != 14 + data[12] * data[13] * 3:
                raise ValueError('JFIF 缩略图长度无效')
            fields = [Field('render', 'JFIF 颜色与采样标识', f'{data[5]}.{data[6]}', 'jfif')]
            if len(data) > 14:
                fields.append(Field('preview', 'JFIF 缩略图', f'{data[12]} × {data[13]}', 'jfif'))
            revised = data[:12] + b'\0\0' if choices is not None and 'preview' in choices else data
        elif role == 'text':
            keyword, text, encoding = png_text(block)
            label = keyword.decode('latin-1')
            if label.casefold() == 'xml:com.adobe.xmp':
                source = 'xmp'
                if choices is not None and 'xmp' in choices:
                    fields, _ = xmp_fields(text)
                    revised = None
                else:
                    fields, cleaned = xmp_fields(text, choices)
                    revised = data if cleaned == text else keyword + b'\0\0\0\0\0' + cleaned
                    if revised is not data:
                        return replace(block, code=b'iTXt', data=revised), fields
            else:
                fields = [Field(group_for(label), label, display_value(text.decode(encoding, errors='replace')), 'text')]
                revised = None if choices is not None and picked(fields[0], choices) else data
        elif role == 'xmp':
            prefix = JPEG_XMP if data.startswith(JPEG_XMP) else b''
            fields, cleaned = xmp_fields(data[len(prefix):], choices)
            revised = None if choices is not None and 'xmp' in choices else prefix + cleaned
        elif role == 'gif_xmp':
            source = 'xmp'
            fields = [Field('unknown', 'GIF XMP 应用扩展', f'{len(data)} 字节', source)]
            revised = None if choices is not None and 'xmp' in choices else data
        elif role == 'description':
            text = gif_subblocks(data, 2, collect=True)[1] if data.startswith(b'\x21\xfe') else data
            fields = [Field('description', '注释', display_value(text), 'comment')]
            revised = None if choices is not None and 'description' in choices else data
        elif role in ('bmp_reserved', 'bmp_gap'):
            label = 'BMP 保留字段' if role == 'bmp_reserved' else 'BMP 像素外填充数据'
            fields = [Field('unknown', label, '含非零值', 'bmp')] if any(data) else []
            revised = bytes(len(data)) if fields and choices is not None and 'unknown' in choices else data
        else:
            group = role if role in GROUPS else 'unknown'
            source = 'xmp' if role == 'xmp_opaque' else role
            fields = [Field(group, field_label(block), f'{len(data)} 字节', source)]
            revised = None if choices is not None and role not in ('protected', 'multi_image') and picked(fields[0], choices) else data
    except (ValueError, TypeError, KeyError, IndexError, OverflowError, OSError, SyntaxError, XML.ParseError,
            struct.error, zlib.error, RecursionError):
        fields = [Field('unknown', f'{field_label(block)} · {source} 无法完整解析', f'{len(data)} 字节', source)]
        removable = role not in ('render', 'jfif', 'protected', 'multi_image', 'bmp_reserved', 'bmp_gap')
        # An unreadable EXIF packet might still carry orientation; verification checks that before commit.
        revised = None if choices is not None and removable and (full or source in choices) else data
    return (replace(block, data=revised) if revised is not None else None), fields
