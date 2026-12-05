"""Offline admission for signed Windows native plugin packages."""

import hashlib
from io import BytesIO
import json
import re
import stat
import struct
import zipfile

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key

from .core import checked_path
from .protocol import InvalidRequest, UnsupportedProtocol


FORMAT = 'omnora-native-1'
NATIVE_PROTOCOL = 1
SIGNATURE_DOMAIN = b'Omnora native plugin manifest v1\0'
MAX_EXECUTABLE = 16 * 1024**2
MAX_MANIFEST = 64 * 1024
MAX_ARCHIVE = MAX_EXECUTABLE + 128 * 1024
MEMBER_LIMITS = {'manifest.json': MAX_MANIFEST, 'signature.ed25519': 64, 'plugin.exe': MAX_EXECUTABLE}
ZIP_END = struct.Struct('<4s4H2IH')
PLUGIN_ID = re.compile(r'[a-z][a-z0-9-]{0,23}(?:\.[a-z][a-z0-9-]{0,23}){1,3}')
PLUGIN_VERSION = re.compile(r'(?:0|[1-9][0-9]{0,3})(?:\.(?:0|[1-9][0-9]{0,3})){2}')
SHA256 = re.compile(r'[a-f0-9]{64}')


def read_file(path, limit, label):
    source = checked_path(path)
    if not source.is_file():
        raise InvalidRequest(f'{label}需要使用普通文件')
    with source.open('rb') as stream:
        content = stream.read(limit + 1)
    if not content or len(content) > limit:
        raise InvalidRequest(f'{label}为空或超过大小上限')
    return content


def check_zip_directory(blob):
    # Constrain the directory before ZipFile allocates one object per entry.
    if len(blob) < ZIP_END.size:
        raise InvalidRequest('插件包的 ZIP 目录无效')
    footer = len(blob) - ZIP_END.size
    magic, disk, directory_disk, local, total, size, start, comment = ZIP_END.unpack_from(blob, footer)
    zip64 = footer >= 20 and blob[footer - 20:footer - 16] == b'PK\x06\x07'
    if (magic != b'PK\x05\x06' or disk or directory_disk or comment or local != total or
            zip64 or size > 2048 or start + size != footer):
        raise InvalidRequest('插件包需要使用单卷、无注释的常规 ZIP')
    if total != len(MEMBER_LIMITS):
        raise InvalidRequest('插件包必须包含 manifest.json、signature.ed25519 和 plugin.exe')


def checked_members(archive):
    members = {}
    for item in archive.infolist():
        name = item.orig_filename
        limit = MEMBER_LIMITS.get(name)
        if limit is None or name != item.filename or name in members:
            raise InvalidRequest('插件包含额外条目、重复名称或无效路径')
        mode = stat.S_IFMT(item.external_attr >> 16)
        if (item.is_dir() or mode not in (0, stat.S_IFREG) or
                item.external_attr & (stat.FILE_ATTRIBUTE_DIRECTORY | stat.FILE_ATTRIBUTE_REPARSE_POINT)):
            raise InvalidRequest('插件包只接受普通文件条目')
        if item.compress_type != zipfile.ZIP_STORED or item.flag_bits & ~0x800 or item.extra or item.comment:
            raise InvalidRequest('插件包条目需要使用 ZIP Stored 且省略扩展字段')
        if not 0 < item.file_size <= limit or item.compress_size != item.file_size:
            raise InvalidRequest('插件包条目长度无效')
        members[name] = item
    if members.keys() != MEMBER_LIMITS.keys():
        raise InvalidRequest('插件包缺少必需的条目')
    return members


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidRequest('签名清单包含重复字段')
        result[key] = value
    return result


def parse_manifest(data):
    try:
        fields = json.loads(data.decode('utf-8'), object_pairs_hook=unique_fields)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise InvalidRequest('签名清单必须是有效的 UTF-8 JSON') from error
    if not isinstance(fields, dict) or fields.keys() != {
        'format', 'id', 'version', 'protocol', 'platform', 'permissions', 'executable_sha256',
    } or fields['format'] != FORMAT:
        raise InvalidRequest('插件清单格式或字段无效')
    if type(fields['protocol']) is not int or fields['protocol'] != NATIVE_PROTOCOL:
        raise UnsupportedProtocol(f'可执行插件需要原生传输协议 {NATIVE_PROTOCOL}')
    if fields['platform'] != 'windows-x64':
        raise InvalidRequest('此版本只接受 Windows x64 可执行插件')
    if fields['permissions'] != ['input.read', 'output.write']:
        raise InvalidRequest('此版本只支持读取所选输入和生成一个产物')
    for field, pattern in (('id', PLUGIN_ID), ('version', PLUGIN_VERSION), ('executable_sha256', SHA256)):
        if not isinstance(fields[field], str) or not pattern.fullmatch(fields[field]):
            raise InvalidRequest(f'插件清单的 {field} 无效')
    return fields


def validate_executable(data):
    if len(data) < 64 or data[:2] != b'MZ':
        raise InvalidRequest('plugin.exe 缺少有效的 Windows 可执行文件头')
    offset, = struct.unpack_from('<I', data, 60)
    if offset < 64 or offset + 26 > len(data) or data[offset:offset + 4] != b'PE\0\0':
        raise InvalidRequest('plugin.exe 缺少有效的 PE 文件头')
    machine, sections = struct.unpack_from('<HH', data, offset + 4)
    optional_size, flags, optional_magic = struct.unpack_from('<HHH', data, offset + 20)
    if (machine != 0x8664 or optional_magic != 0x020b or not flags & 0x0002 or flags & 0x3000 or
            not 1 <= sections <= 96 or optional_size < 112 or offset + 24 + optional_size + 40 * sections > len(data)):
        raise InvalidRequest('plugin.exe 必须是 Windows x64 PE32+ 应用程序')


def read_package(package):
    if not package.lower().endswith('.omnora-native.zip'):
        raise InvalidRequest('请选择扩展名为 .omnora-native.zip 的插件包')
    return read_file(package, MAX_ARCHIVE, '插件包')


def read_sources(package, trusted_key):
    return read_package(package), read_file(trusted_key, 4096, '可信公钥')


def read_public_key(key_data):
    try:
        key = load_pem_public_key(key_data)
    except (ValueError, UnsupportedAlgorithm) as error:
        raise InvalidRequest('可信公钥需要使用 PEM 格式的 Ed25519 公钥') from error
    if not isinstance(key, Ed25519PublicKey):
        raise InvalidRequest('可信公钥需要使用 PEM 格式的 Ed25519 公钥')
    return key


def verified_payload(blob, key_data):
    key = read_public_key(key_data)

    check_zip_directory(blob)
    try:
        with zipfile.ZipFile(BytesIO(blob)) as archive:
            members = checked_members(archive)
            manifest = archive.read(members['manifest.json'])
            signature = archive.read(members['signature.ed25519'])
            if len(signature) != 64:
                raise InvalidRequest('插件签名长度无效')
            try:
                key.verify(signature, SIGNATURE_DOMAIN + manifest)
            except InvalidSignature as error:
                raise InvalidRequest('插件清单签名与指定的可信公钥不匹配') from error
            fields = parse_manifest(manifest)
            executable = archive.read(members['plugin.exe'])
    except (zipfile.BadZipFile, UnicodeError, EOFError, struct.error, NotImplementedError) as error:
        raise InvalidRequest('插件包的 ZIP 目录或内容损坏') from error

    if hashlib.sha256(executable).hexdigest() != fields['executable_sha256']:
        raise InvalidRequest('plugin.exe 的 SHA-256 与签名清单不匹配')
    validate_executable(executable)
    details = dict(fields, state='verified', package_sha256=hashlib.sha256(blob).hexdigest(),
                   signer_sha256=hashlib.sha256(key.public_bytes_raw()).hexdigest())
    return details, executable


def verify_package(package, trusted_key):
    details, _ = verified_payload(*read_sources(package, trusted_key))
    return details
