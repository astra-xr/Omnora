"""Offline, explicitly trusted community listings for native plugins."""

import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unicodedata
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat, load_pem_private_key

from .core import checked_path, output_path
from .native_extension import PLUGIN_ID, PLUGIN_VERSION, SHA256, read_file, read_public_key, unique_fields, verify_package
from .protocol import InvalidRequest


FORMAT = 'omnora-community-catalog-1'
PLAN_FORMAT = 'omnora-community-catalog-plan-1'
SIGNATURE_DOMAIN = b'Omnora community catalog v1\0'
MAX_CATALOG = 128 * 1024
MAX_ENTRIES = 128


def label(value, limit):
    if (not isinstance(value, str) or not value.strip() or len(value) > limit or
            any(unicodedata.category(char).startswith('C') for char in value)):
        raise InvalidRequest('社区目录含有无效名称、说明或来源')
    return value


def source_url(value):
    label(value, 400)
    try:
        source = urlsplit(value)
        if (source.scheme != 'https' or not source.hostname or source.username is not None or
                source.password is not None or any(char.isspace() or char == '\\' for char in value)):
            raise ValueError
        _ = source.port
    except ValueError as error:
        raise InvalidRequest('目录来源需使用无登录信息的 HTTPS 地址') from error
    return value


def read_json(blob):
    try:
        return json.loads(blob.decode('utf-8'), object_pairs_hook=unique_fields)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise InvalidRequest('社区目录需要有效的 UTF-8 JSON') from error


def parse_catalog(blob):
    data = read_json(blob)
    if not isinstance(data, dict) or data.keys() != {'format', 'name', 'entries'} or data['format'] != FORMAT:
        raise InvalidRequest('社区目录格式或字段无效')
    label(data['name'], 80)
    if not isinstance(data['entries'], list) or len(data['entries']) > MAX_ENTRIES:
        raise InvalidRequest(f'社区目录最多包含 {MAX_ENTRIES} 个版本条目')
    identities, publishers = set(), {}
    for entry in data['entries']:
        if not isinstance(entry, dict) or entry.keys() != {
            'id', 'version', 'name', 'description', 'source', 'package_sha256', 'signer_sha256',
        }:
            raise InvalidRequest('目录版本条目字段无效')
        for key, pattern in (('id', PLUGIN_ID), ('version', PLUGIN_VERSION),
                             ('package_sha256', SHA256), ('signer_sha256', SHA256)):
            if not isinstance(entry[key], str) or not pattern.fullmatch(entry[key]):
                raise InvalidRequest(f'目录条目的 {key} 无效')
        label(entry['name'], 80)
        label(entry['description'], 240)
        source_url(entry['source'])
        identity = (entry['id'], entry['version'])
        if identity in identities or publishers.setdefault(entry['id'], entry['signer_sha256']) != entry['signer_sha256']:
            raise InvalidRequest('社区目录包含重复版本或同一编号的不同发行方')
        identities.add(identity)
    return data


def open_catalog(path, signature_path, key_path, confirmed_signer, expected_digest=None):
    blob = read_file(path, MAX_CATALOG, '社区目录')
    signature = read_file(signature_path, 64, '目录签名')
    key = read_public_key(read_file(key_path, 4096, '目录维护者公钥'))
    signer = hashlib.sha256(key.public_bytes_raw()).hexdigest()
    if signer != confirmed_signer:
        raise InvalidRequest('目录维护者公钥与已确认的指纹不匹配')
    digest = hashlib.sha256(blob).hexdigest()
    if expected_digest is not None and expected_digest != digest:
        raise InvalidRequest('社区目录自审核后已变化，请重新打开')
    try:
        key.verify(signature, SIGNATURE_DOMAIN + blob)
    except InvalidSignature as error:
        raise InvalidRequest('社区目录签名与维护者公钥不匹配') from error
    return dict(parse_catalog(blob), catalog_sha256=digest, catalog_signer_sha256=signer)


def review_entry(catalog, plugin_id, version, package, publisher_key):
    entry = next((entry for entry in catalog['entries'] if (entry['id'], entry['version']) == (plugin_id, version)), None)
    if entry is None:
        raise InvalidRequest('社区目录没有所选的插件版本')
    return verify_entry(entry, package, publisher_key)


def verify_entry(entry, package, publisher_key):
    verified = verify_package(package, publisher_key)
    if any(verified[field] != entry[field] for field in ('id', 'version', 'package_sha256', 'signer_sha256')):
        raise InvalidRequest('本地包的编号、版本、摘要或发行方与已核验的目录条目不匹配')
    return verified


def catalog_from_plan(plan_path):
    path = checked_path(plan_path)
    plan = read_json(read_file(str(path), MAX_CATALOG, '目录编制清单'))
    if (not isinstance(plan, dict) or plan.keys() != {'format', 'name', 'entries'} or plan['format'] != PLAN_FORMAT or
            not isinstance(plan['entries'], list) or not 1 <= len(plan['entries']) <= MAX_ENTRIES):
        raise InvalidRequest('目录编制清单格式无效，需要至少一个版本条目')
    entries = []
    for row in plan['entries']:
        if not isinstance(row, dict) or row.keys() != {
            'id', 'version', 'name', 'description', 'source', 'package_sha256', 'signer_sha256', 'package', 'key',
        }:
            raise InvalidRequest('编制条目需要本地包、公钥、已审核摘要及目录字段')
        keys = ('id', 'version', 'name', 'description', 'source', 'package_sha256', 'signer_sha256')
        entries.append({field: row[field] for field in keys})
        for field in ('package', 'key'):
            if not isinstance(row[field], str) or not row[field].strip():
                raise InvalidRequest('编制条目的包与发行方公钥需要本地文件路径')
    try:
        blob = (json.dumps(dict(format=FORMAT, name=plan['name'], entries=entries),
                           ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    except UnicodeError as error:
        raise InvalidRequest('目录编制清单含有无效 Unicode 文本') from error
    if len(blob) > MAX_CATALOG:
        raise InvalidRequest('生成的社区目录超过大小上限')
    data = parse_catalog(blob)
    for entry, row in zip(data['entries'], plan['entries']):
        verify_entry(entry, str(path.parent / row['package']), str(path.parent / row['key']))
    return blob, data


def build_catalog(plan, output, signing_key, expected_curator, password=None):
    destination = checked_path(output, allow_missing=True)
    if not destination.parent.is_dir():
        raise InvalidRequest('请选择父目录已存在的新输出目录')
    if destination.exists():
        raise FileExistsError('社区目录输出已存在')
    try:
        key = load_pem_private_key(read_file(signing_key, 8192, '目录维护者私钥'), password)
    except (TypeError, ValueError, UnsupportedAlgorithm) as error:
        raise InvalidRequest('无法读取目录签名私钥，请核对 PEM 格式和密码') from error
    if not isinstance(key, Ed25519PrivateKey):
        raise InvalidRequest('社区目录需要 Ed25519 签名私钥')
    public_key = key.public_key()
    fingerprint = hashlib.sha256(public_key.public_bytes_raw()).hexdigest()
    if fingerprint != expected_curator:
        raise InvalidRequest('签名私钥对应的维护者公钥与预期指纹不匹配')
    blob, catalog = catalog_from_plan(plan)
    files = {
        'community.json': blob,
        'community.sig': key.sign(SIGNATURE_DOMAIN + blob),
        'curator.pem': public_key.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo),
    }
    with TemporaryDirectory(prefix='.omnora-catalog-', dir=destination.parent) as temporary:
        stage = Path(temporary) / 'release'
        stage.mkdir()
        for name, content in files.items():
            with (stage / name).open('xb') as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
        verified = open_catalog(str(stage / 'community.json'), str(stage / 'community.sig'),
                                str(stage / 'curator.pem'), fingerprint)
        if destination.exists():
            raise FileExistsError('社区目录输出已存在')
        # Windows refuses replacement if another process claims this name before the rename.
        stage.rename(destination)
    return dict(state='catalog_built', directory=output_path(destination), entries=len(catalog['entries']),
                catalog_sha256=verified['catalog_sha256'], catalog_signer_sha256=fingerprint)


def process_catalog(action, fields, store):
    from .native_plugin import text_field

    def value(name):
        return text_field(fields, name)

    catalog = open_catalog(value('catalog'), value('signature'), value('catalog_key'), value('catalog_signer'),
                           None if action == 'catalog-list' else value('catalog_sha256'))
    if action == 'catalog-list':
        return catalog
    package, key = value('package'), value('key')
    review = review_entry(catalog, value('id'), value('version'), package, key)
    if action == 'catalog-check':
        return review
    return store.install(package, key, value('signer'), review['package_sha256'])
