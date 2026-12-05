"""Bounded JPEG, PNG, WebP, GIF and BMP container operations for image privacy."""

from dataclasses import dataclass
import re
import struct
import zlib


MAX_BLOCKS = 12000
PNG_MAGIC = b'\x89PNG\r\n\x1a\n'
PNG_DATA = frozenset((b'IHDR', b'PLTE', b'IDAT', b'IEND', b'acTL', b'fcTL', b'fdAT'))
PNG_RENDER = frozenset((b'tRNS', b'bKGD', b'cHRM', b'gAMA', b'iCCP', b'sBIT', b'sRGB', b'cICP', b'mDCV', b'cLLI'))
JPEG_FF = re.compile(rb'\xff+[\x00-\xfe]?')
WEBP_DATA = frozenset((b'VP8 ', b'VP8L', b'ALPH', b'ANIM', b'ANMF', b'VP8X'))


@dataclass(frozen=True)
class Block:
    code: bytes
    data: bytes
    role: str = ''


def block_limit(blocks):
    if len(blocks) >= MAX_BLOCKS:
        raise ValueError('图片块数量超出安全上限')


def jpeg_metadata(marker, payload):
    if marker == 0xe0 and payload.startswith(b'JFIF\0'):
        return 'jfif'
    if marker == 0xe0 and payload.startswith(b'JFXX\0'):
        return 'preview'
    if marker == 0xe1 and payload.startswith(b'Exif\0\0'):
        return 'exif'
    if marker == 0xe1 and payload.startswith(b'http://ns.adobe.com/xap/1.0/\0'):
        return 'xmp'
    if marker == 0xe1 and payload.startswith(b'http://ns.adobe.com/xmp/extension/\0'):
        return 'xmp_opaque'
    if marker == 0xe2 and payload.startswith(b'ICC_PROFILE\0'):
        return 'render'
    if marker == 0xe2 and payload.startswith(b'MPF\0'):
        return 'multi_image'
    if marker == 0xed and payload.startswith(b'Photoshop 3.0\0'):
        return 'photoshop'
    if marker == 0xee and payload.startswith(b'Adobe'):
        return 'render'
    if marker == 0xfe:
        return 'description'
    return 'unknown'


def jpeg_blocks(blob):
    if not blob.startswith(b'\xff\xd8'):
        raise ValueError('JPEG 文件头无效')
    blocks = [Block(b'', blob[:2])]
    offset = 2
    scan = False
    while offset < len(blob):
        block_limit(blocks)
        match = JPEG_FF.search(blob, offset)
        while scan and match and (match.group()[-1] in (0, 0xff) or 0xd0 <= match.group()[-1] <= 0xd7):
            match = JPEG_FF.search(blob, match.end())
        if not match or (not scan and match.start() != offset) or match.group()[-1] in (0, 0xff):
            raise ValueError('JPEG 标记或扫描数据不完整')
        start, end = match.span()
        if start > offset:
            blocks.append(Block(b'', blob[offset:start]))
        marker = blob[end - 1]
        scan = False
        if marker == 0xd9:
            blocks.append(Block(b'', blob[start:end]))
            if end < len(blob):
                blocks.append(Block(b'tail', blob[end:], 'unknown'))
            return blocks
        if marker == 0x01:
            blocks.append(Block(b'', blob[start:end]))
            offset = end
            continue
        if marker == 0xd8 or 0xd0 <= marker <= 0xd7 or end + 2 > len(blob):
            raise ValueError('JPEG 包含异常标记')
        length = int.from_bytes(blob[end:end + 2], 'big')
        if length < 2 or end + length > len(blob):
            raise ValueError('JPEG 段长度无效')
        offset = end + length
        payload = blob[end + 2:offset]
        if 0xe0 <= marker <= 0xef or marker == 0xfe:
            blocks.append(Block(bytes((marker,)), payload, jpeg_metadata(marker, payload)))
        else:
            blocks.append(Block(b'', blob[start:offset]))
        scan = marker == 0xda
    raise ValueError('JPEG 缺少结束标记')


def encode_jpeg(blocks):
    return b''.join(block.data if block.code in (b'', b'tail') else
                    b'\xff' + block.code + struct.pack('>H', len(block.data) + 2) + block.data for block in blocks)


def png_blocks(blob):
    if not blob.startswith(PNG_MAGIC):
        raise ValueError('PNG 文件头无效')
    blocks, offset = [], len(PNG_MAGIC)
    while offset + 12 <= len(blob):
        block_limit(blocks)
        length, code = struct.unpack_from('>I4s', blob, offset)
        end = offset + length + 12
        if end > len(blob) or not code.isalpha() or (not blocks and code != b'IHDR'):
            raise ValueError('PNG 块类型或长度无效')
        data = blob[offset + 8:end - 4]
        if zlib.crc32(data, zlib.crc32(code)) != struct.unpack_from('>I', blob, end - 4)[0]:
            raise ValueError('PNG 数据块校验失败')
        role = ('text' if code in (b'tEXt', b'zTXt', b'iTXt') else 'exif' if code == b'eXIf' else
                'time' if code == b'tIME' else 'render' if code in PNG_RENDER else
                '' if code in PNG_DATA else 'unknown' if code[:1].islower() else 'protected')
        blocks.append(Block(code, data, role))
        offset = end
        if code == b'IEND':
            if data:
                raise ValueError('PNG 结束块无效')
            if end < len(blob):
                blocks.append(Block(b'tail', blob[end:], 'unknown'))
            return blocks
    raise ValueError('PNG 缺少结束块')


def encode_png(blocks):
    return PNG_MAGIC + b''.join(block.data if block.code == b'tail' else
                               struct.pack('>I', len(block.data)) + block.code + block.data +
                               struct.pack('>I', zlib.crc32(block.data, zlib.crc32(block.code)))
                               for block in blocks)


def riff_blocks(blob, start, end):
    blocks, offset = [], start
    while offset < end:
        block_limit(blocks)
        if offset + 8 > end:
            raise ValueError('WebP 块头不完整')
        code, length = struct.unpack_from('<4sI', blob, offset)
        finish = offset + 8 + length
        if finish + (length & 1) > end:
            raise ValueError('WebP 块长度无效')
        data = blob[offset + 8:finish]
        if length & 1 and blob[finish] != 0:
            raise ValueError('WebP 对齐字节无效')
        blocks.append((code, data))
        offset = finish + (length & 1)
    return blocks


def webp_blocks(blob):
    if blob[:4] != b'RIFF' or blob[8:12] != b'WEBP':
        raise ValueError('WebP 文件头无效')
    end = int.from_bytes(blob[4:8], 'little') + 8
    if end < 12 or end > len(blob):
        raise ValueError('WebP 文件长度无效')
    blocks = []
    for code, data in riff_blocks(blob, 12, end):
        role = ('exif' if code == b'EXIF' else 'xmp' if code == b'XMP ' else
                'render' if code == b'ICCP' else '' if code in WEBP_DATA else 'unknown')
        if code == b'VP8X' and len(data) != 10:
            raise ValueError('WebP 扩展头无效')
        if code == b'ANMF':
            if len(data) < 16:
                raise ValueError('WebP 动画帧头不完整')
            if any(part not in (b'VP8 ', b'VP8L', b'ALPH') for part, _ in riff_blocks(data, 16, len(data))):
                role = 'protected'
        blocks.append(Block(code, data, role))
    if end < len(blob):
        blocks.append(Block(b'tail', blob[end:], 'unknown'))
    return blocks


def encode_webp(blocks):
    meta_flags = (0x08 if any(block.code == b'EXIF' for block in blocks) else 0)
    meta_flags |= (0x04 if any(block.code == b'XMP ' for block in blocks) else 0)
    body, tail = [b'WEBP'], b''
    for block in blocks:
        code, data = block.code, block.data
        if code == b'tail':
            tail = data
            continue
        if code == b'VP8X':
            data = bytes(((data[0] & ~0x0c) | meta_flags,)) + data[1:]
        body.extend((code, struct.pack('<I', len(data)), data, b'\0' if len(data) & 1 else b''))
    payload = b''.join(body)
    return b'RIFF' + struct.pack('<I', len(payload)) + payload + tail


def gif_subblocks(blob, offset, *, collect=False):
    data = bytearray()
    while offset < len(blob):
        length = blob[offset]
        offset += 1
        if not length:
            return offset, bytes(data)
        if offset + length > len(blob):
            break
        if collect:
            if len(data) + length > 1024**2:
                raise ValueError('GIF 扩展块超过读取上限')
            data.extend(blob[offset:offset + length])
        offset += length
    raise ValueError('GIF 子块不完整')


def gif_blocks(blob):
    if blob[:6] not in (b'GIF87a', b'GIF89a') or len(blob) < 14:
        raise ValueError('GIF 文件头无效')
    packed = blob[10]
    offset = 13 + (3 * (2 << (packed & 7)) if packed & 128 else 0)
    blocks = [Block(b'', blob[:offset])]
    while offset < len(blob):
        block_limit(blocks)
        start = offset
        marker = blob[offset]
        if marker == 0x3b:
            blocks.append(Block(b'', blob[offset:offset + 1]))
            if offset + 1 < len(blob):
                blocks.append(Block(b'tail', blob[offset + 1:], 'unknown'))
            return blocks
        if marker == 0x2c and offset + 10 < len(blob):
            packed = blob[offset + 9]
            offset += 10 + (3 * (2 << (packed & 7)) if packed & 128 else 0)
            offset, _ = gif_subblocks(blob, offset + 1)
            blocks.append(Block(b'', blob[start:offset]))
        elif marker == 0x21 and offset + 2 < len(blob):
            label = blob[offset + 1]
            role = '' if label in (0xf9, 0x01) else 'description' if label == 0xfe else 'unknown'
            if label == 0xff and blob[offset + 2] == 11:
                application = blob[offset + 3:offset + 14]
                if application in (b'NETSCAPE2.0', b'ANIMEXTS1.0'):
                    role = ''
                elif application == b'ICCRGBG1012':
                    role = 'render'
                elif application == b'XMP DataXMP':
                    role = 'gif_xmp'
            offset, _ = gif_subblocks(blob, offset + 2)
            blocks.append(Block(bytes((label,)), blob[start:offset], role))
        else:
            raise ValueError('GIF 结构或图像块无效')
    raise ValueError('GIF 缺少结束标记')


def bmp_blocks(blob):
    if len(blob) < 54 or blob[:2] != b'BM':
        raise ValueError('仅支持标准 Windows BMP 文件头')
    size, offset, dib = (struct.unpack_from('<I', blob, position)[0] for position in (2, 10, 14))
    if dib not in (40, 52, 56, 108, 124) or not 14 + dib <= offset <= len(blob) or size > len(blob):
        raise ValueError('BMP 文件头或像素偏移无法验证')
    width, height, planes, bits, compression, raster_size = struct.unpack_from('<iiHHII', blob, 18)
    if width < 1 or height == 0 or planes != 1 or not bits:
        raise ValueError('BMP 尺寸无效')
    if compression in (0, 3, 6):
        raster_size = ((width * bits + 31) // 32) * 4 * abs(height)
    elif compression not in (1, 2) or not raster_size:
        raise ValueError('BMP 压缩类型无法安全清理')
    raster_end = offset + raster_size
    if raster_end > len(blob):
        raise ValueError('BMP 像素数据不完整')
    colors = struct.unpack_from('<I', blob, 46)[0] or (1 << bits if bits <= 8 else 0)
    masks = (16 if compression == 6 else 12) if dib == 40 and compression in (3, 6) else 0
    header_end = 14 + dib + masks + 4 * colors
    if header_end > offset:
        raise ValueError('BMP 调色板或掩码长度无效')
    profile_start = profile_end = 0
    if dib == 124:
        space = struct.unpack_from('<I', blob, 70)[0]
        profile, length = struct.unpack_from('<II', blob, 126)
        if space == 0x4c494e4b:
            raise ValueError('BMP 使用外部色彩配置，无法安全清理')
        if length:
            if space != 0x4d424544 or profile < dib or profile + 14 + length > len(blob):
                raise ValueError('BMP 色彩配置范围无效')
            profile_start, profile_end = profile + 14, profile + 14 + length
            if not (header_end <= profile_start < profile_end <= offset or profile_start >= raster_end):
                raise ValueError('BMP 色彩配置与像素数据重叠')
    blocks = [Block(b'', blob[:6]), Block(b'resv', blob[6:10], 'bmp_reserved'), Block(b'', blob[10:header_end])]

    def gap(start, end):
        if end > start:
            data = blob[start:end]
            blocks.append(Block(b'BMP gap', data, 'bmp_gap' if any(data) else ''))

    if profile_end and profile_end <= offset:
        gap(header_end, profile_start)
        blocks.append(Block(b'ICC', blob[profile_start:profile_end], 'render'))
        gap(profile_end, offset)
    else:
        gap(header_end, offset)
    blocks.append(Block(b'', blob[offset:raster_end]))
    if profile_start >= raster_end:
        gap(raster_end, profile_start)
        blocks.append(Block(b'ICC', blob[profile_start:profile_end], 'render'))
    end = max(raster_end, profile_end)
    if end < len(blob):
        blocks.append(Block(b'tail', blob[end:], 'unknown'))
    return blocks


def encode_bmp(blocks):
    data = b''.join(block.data for block in blocks)
    return data[:2] + struct.pack('<I', len(data)) + data[6:]


READERS = {'JPEG': jpeg_blocks, 'PNG': png_blocks, 'WEBP': webp_blocks, 'GIF': gif_blocks, 'BMP': bmp_blocks}
WRITERS = {'JPEG': encode_jpeg, 'PNG': encode_png, 'WEBP': encode_webp,
           'GIF': lambda blocks: b''.join(block.data for block in blocks), 'BMP': encode_bmp}
