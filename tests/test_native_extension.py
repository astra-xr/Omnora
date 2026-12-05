import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import stat
import struct
from threading import Barrier, Event
import zipfile

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from cryptography.hazmat.primitives.serialization import BestAvailableEncryption, Encoding, PrivateFormat, PublicFormat

from formabox.native_extension import MAX_EXECUTABLE, verify_package
from formabox.native_catalog import (MAX_CATALOG, PLAN_FORMAT, SIGNATURE_DOMAIN as CATALOG_DOMAIN, build_catalog,
                                     open_catalog, process_catalog, review_entry)
from formabox.native_plugin import NativePluginStore
from formabox.protocol import InvalidRequest, UnsupportedProtocol


@pytest.fixture
def signed_plugin(tmp_path):
    # A minimal PE32+ header fixture; the Windows CLI smoke run uses a built executable.
    executable = bytearray(256)
    executable[:2] = b'MZ'
    struct.pack_into('<I', executable, 60, 64)
    struct.pack_into('<4sHHIIIHHH', executable, 64, b'PE\0\0', 0x8664, 1, 0, 0, 0, 112, 2, 0x20b)
    manifest = {
        'format': 'omnora-native-1',
        'id': 'example.native-probe',
        'version': '1.0.0',
        'platform': 'windows-x64',
        'protocol': 1,
        'permissions': ['input.read', 'output.write'],
        'executable_sha256': hashlib.sha256(executable).hexdigest(),
    }
    key = Ed25519PrivateKey.generate()
    public_key = tmp_path / '发行方.pem'
    public_key.write_bytes(key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
    package = tmp_path / '插件.试用.omnora-native.zip'
    return package, public_key, key, manifest, bytes(executable)


def manifest_bytes(manifest):
    return json.dumps(manifest, ensure_ascii=False, indent=2).encode('utf-8') + b'\n'


def write_package(package, key, manifest, executable, *, unsigned=False, replace_entry=None,
                  extra_entry=None, compression=zipfile.ZIP_STORED):
    with zipfile.ZipFile(package, 'w', compression=compression) as archive:
        archive.writestr('manifest.json', manifest)
        if not unsigned:
            archive.writestr('signature.ed25519', key.sign(b'Omnora native plugin manifest v1\0' + manifest))
        archive.writestr('plugin.exe' if replace_entry is None else replace_entry, executable)
        if extra_entry:
            archive.writestr(extra_entry, b'unknown')


def test_accepts_only_verified_bytes_and_reports_fingerprints(signed_plugin):
    package, public_key, key, manifest, executable = signed_plugin
    write_package(package, key, manifest_bytes(manifest), executable)
    snapshot = package.read_bytes()
    verified = verify_package(str(package), str(public_key))
    assert verified == dict(manifest, state='verified', package_sha256=hashlib.sha256(snapshot).hexdigest(),
                            signer_sha256=hashlib.sha256(key.public_key().public_bytes_raw()).hexdigest())
    assert package.read_bytes() == snapshot
    assert set(package.parent.iterdir()) == {package, public_key}


def test_untrusted_or_wrong_type_of_key_is_rejected(signed_plugin):
    package, public_key, key, manifest, executable = signed_plugin
    write_package(package, key, manifest_bytes(manifest), executable)
    for new_key, reason in ((Ed25519PrivateKey.generate(), '签名与指定的可信公钥不匹配'),
                            (X25519PrivateKey.generate(), 'Ed25519 公钥')):
        public_key.write_bytes(new_key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
        with pytest.raises(InvalidRequest, match=reason):
            verify_package(str(package), str(public_key))


def test_unsigned_package_is_rejected(signed_plugin):
    package, public_key, key, manifest, executable = signed_plugin
    write_package(package, key, manifest_bytes(manifest), executable, unsigned=True)
    with pytest.raises(InvalidRequest, match='signature.ed25519'):
        verify_package(str(package), str(public_key))


def test_changed_manifest_with_original_signature_is_rejected(signed_plugin):
    package, public_key, key, manifest, executable = signed_plugin
    signed = manifest_bytes(manifest)
    with zipfile.ZipFile(package, 'w') as archive:
        archive.writestr('manifest.json', signed.replace(b'1.0.0', b'1.0.1'))
        archive.writestr('signature.ed25519', key.sign(b'Omnora native plugin manifest v1\0' + signed))
        archive.writestr('plugin.exe', executable)
    with pytest.raises(InvalidRequest, match='签名与指定的可信公钥不匹配'):
        verify_package(str(package), str(public_key))


def test_changed_executable_is_rejected_even_with_new_zip_crc(signed_plugin):
    package, public_key, key, manifest, executable = signed_plugin
    write_package(package, key, manifest_bytes(manifest), executable[:-1] + b'!')
    with pytest.raises(InvalidRequest, match='SHA-256'):
        verify_package(str(package), str(public_key))


@pytest.mark.parametrize('version', [2, True])
def test_incompatible_version_is_rejected_even_when_signed(signed_plugin, version):
    package, public_key, key, manifest, executable = signed_plugin
    manifest['protocol'] = version
    write_package(package, key, manifest_bytes(manifest), executable)
    with pytest.raises(UnsupportedProtocol, match='原生传输协议 1'):
        verify_package(str(package), str(public_key))


def test_signed_duplicate_field_is_rejected(signed_plugin):
    package, public_key, key, manifest, executable = signed_plugin
    data = manifest_bytes(manifest).replace(b'"protocol": 1', b'"protocol": 2, "protocol": 1')
    write_package(package, key, data, executable)
    with pytest.raises(InvalidRequest, match='重复字段'):
        verify_package(str(package), str(public_key))


@pytest.mark.parametrize('operation', ['traversal', 'extra_key', 'symlink', 'compressed', 'oversized'])
def test_package_structure_has_a_closed_file_set(signed_plugin, operation):
    package, public_key, key, manifest, executable = signed_plugin
    options = {}
    if operation == 'traversal':
        options['replace_entry'] = '../plugin.exe'
    elif operation == 'extra_key':
        options['extra_entry'] = 'public-key.pem'
    elif operation == 'symlink':
        link = zipfile.ZipInfo('plugin.exe')
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        options['replace_entry'] = link
    elif operation == 'compressed':
        options['compression'] = zipfile.ZIP_DEFLATED
    else:
        executable = b'\0' * (MAX_EXECUTABLE + 1)
    write_package(package, key, manifest_bytes(manifest), executable, **options)
    with pytest.raises(InvalidRequest):
        verify_package(str(package), str(public_key))


def test_signed_executable_still_needs_a_supported_pe_header(signed_plugin):
    package, public_key, key, manifest, executable = signed_plugin
    changed = bytearray(executable)
    struct.pack_into('<H', changed, 68, 0x014c)
    manifest['executable_sha256'] = hashlib.sha256(changed).hexdigest()
    write_package(package, key, manifest_bytes(manifest), changed)
    with pytest.raises(InvalidRequest, match=r'Windows x64 PE32\+'):
        verify_package(str(package), str(public_key))


def test_install_requires_signer_and_keeps_an_independent_disabled_snapshot(signed_plugin):
    package, public_key, key, manifest, executable = signed_plugin
    write_package(package, key, manifest_bytes(manifest), executable)
    fingerprint = hashlib.sha256(key.public_key().public_bytes_raw()).hexdigest()
    store = NativePluginStore(package.parent / 'store')
    with pytest.raises(InvalidRequest, match='发行方指纹'):
        store.install(str(package), str(public_key), '0' * 64)
    assert store.list() == []
    assert store.install(str(package), str(public_key), fingerprint)['enabled'] is False
    with pytest.raises(InvalidRequest, match='已安装'):
        store.install(str(package), str(public_key), fingerprint)
    package.unlink()
    public_key.unlink()

    reopened = NativePluginStore(store.directory)
    assert reopened.list()[0]['enabled'] is False
    with pytest.raises(InvalidRequest, match='未启用'):
        reopened.runnable(manifest['id'])
    reopened.set_enabled(manifest['id'], True)
    details, installed_program = store.runnable(manifest['id'])
    assert details['signer_sha256'] == fingerprint and installed_program == executable
    store.set_enabled(manifest['id'], False)
    with pytest.raises(InvalidRequest, match='未启用'):
        reopened.runnable(manifest['id'])
    reopened.uninstall(manifest['id'])
    with pytest.raises(InvalidRequest, match='未安装'):
        store.runnable(manifest['id'])
    assert store.list() == []


def test_desktop_install_must_match_reviewed_package_snapshot(signed_plugin):
    package, public_key, key, fields, executable = signed_plugin
    write_package(package, key, manifest_bytes(fields), executable)
    preview = verify_package(str(package), str(public_key))
    write_package(package, key, manifest_bytes(dict(fields, version='1.0.1')), executable)
    store = NativePluginStore(package.parent / 'store')
    with pytest.raises(InvalidRequest, match='自审核后已变化'):
        store.install(str(package), str(public_key), preview['signer_sha256'], preview['package_sha256'])
    assert store.list() == []


@pytest.mark.parametrize('field', ['package', 'signer_sha256', 'public_key'])
def test_installed_package_is_checked_again_before_running(signed_plugin, field):
    package, public_key, key, manifest, executable = signed_plugin
    write_package(package, key, manifest_bytes(manifest), executable)
    fingerprint = hashlib.sha256(key.public_key().public_bytes_raw()).hexdigest()
    store = NativePluginStore(package.parent / 'store')
    store.install(str(package), str(public_key), fingerprint)
    store.set_enabled(manifest['id'], True)
    replacements = {
        'package': package.read_bytes()[:-1] + b'x',
        'signer_sha256': '0' * 64,
        'public_key': Ed25519PrivateKey.generate().public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo),
    }
    with store.connect() as database:
        database.execute(f'UPDATE plugins SET {field}=?', (replacements[field],))
    with pytest.raises(InvalidRequest, match='变化|不匹配'):
        store.runnable(manifest['id'])


@pytest.fixture
def installed_plugin(signed_plugin):
    package, public_key, key, manifest, executable = signed_plugin
    write_package(package, key, manifest_bytes(manifest), executable)
    fingerprint = hashlib.sha256(key.public_key().public_bytes_raw()).hexdigest()
    store = NativePluginStore(package.parent / 'store')
    before = store.install(str(package), str(public_key), fingerprint)

    def release(version, *, filename='更新', publisher=key, **fields):
        target = package.with_name(filename + '.omnora-native.zip')
        changed = executable[:-1] + bytes([len(version)])
        template = dict(manifest, version=version, executable_sha256=hashlib.sha256(changed).hexdigest(), **fields)
        write_package(target, publisher, manifest_bytes(template), changed)
        return target

    return store, manifest['id'], before, release


def apply_review(store, plugin_id, package, review):
    return store.update(plugin_id, str(package), review['current_sha256'], review['package_sha256'])


@pytest.mark.parametrize('enabled', [True, False])
def test_numeric_update_and_single_rollback_preserve_enabled_state(installed_plugin, enabled):
    store, plugin_id, first, release = installed_plugin
    store.set_enabled(plugin_id, enabled)
    interim = release('1.2.0', filename='临时')
    reviewed = store.preview_update(plugin_id, str(interim))
    apply_review(store, plugin_id, interim, reviewed)
    next_package = release('1.10.0')
    review = store.preview_update(plugin_id, str(next_package))
    assert review['current_version'] == '1.2.0' and review['signer_sha256'] == first['signer_sha256']
    applied = apply_review(store, plugin_id, next_package, review)
    assert applied['enabled'] is enabled and applied['rollback']['version'] == '1.2.0'
    interim.unlink()
    reopened = NativePluginStore(store.directory)
    listing, = reopened.list()
    assert listing['highest_version'] == '1.10.0' and listing['rollback'] == applied['rollback']
    rolled = reopened.rollback(plugin_id, applied['package_sha256'], listing['rollback']['package_sha256'])
    assert rolled['version'] == '1.2.0' and rolled['enabled'] is enabled
    if enabled:
        assert reopened.runnable(plugin_id)[0]['package_sha256'] == reviewed['package_sha256']
    else:
        with pytest.raises(InvalidRequest, match='未启用'):
            reopened.runnable(plugin_id)
    assert 'rollback' not in reopened.list()[0]
    for version in ('1.0.0', '1.2.0', '1.9.9', '1.10.0'):
        with pytest.raises(InvalidRequest, match='最高版本 1.10.0'):
            reopened.preview_update(plugin_id, str(release(version)))
    with pytest.raises(InvalidRequest, match='没有可回退'):
        reopened.rollback(plugin_id, rolled['package_sha256'], first['package_sha256'])
    higher = release('1.10.1')
    assert apply_review(reopened, plugin_id, higher, reopened.preview_update(plugin_id, str(higher)))['version'] == '1.10.1'
    reopened.uninstall(plugin_id)
    with reopened.connect() as database:
        assert database.execute('SELECT count(*) FROM plugin_releases').fetchone()[0] == 0


def test_update_uses_existing_trust_anchor_and_binds_review_to_both_snapshots(installed_plugin):
    store, plugin_id, first, release = installed_plugin
    wrong_key = release('1.1.0', publisher=Ed25519PrivateKey.generate())
    with pytest.raises(InvalidRequest, match='可信公钥不匹配'):
        store.preview_update(plugin_id, str(wrong_key))
    wrong_id = release('1.1.0', id='example.another')
    with pytest.raises(InvalidRequest, match='编号或发行方'):
        store.preview_update(plugin_id, str(wrong_id))
    update = release('1.1.0')
    reviewed = store.preview_update(plugin_id, str(update))
    changed = release('1.1.1')
    with pytest.raises(InvalidRequest, match='更新包自审核后'):
        apply_review(store, plugin_id, changed, reviewed)
    second = store.preview_update(plugin_id, str(changed))
    another = release('1.1.2', filename='并行')
    apply_review(store, plugin_id, another, store.preview_update(plugin_id, str(another)))
    with pytest.raises(InvalidRequest, match='当前插件自审核后'):
        apply_review(store, plugin_id, changed, second)
    row, = store.list()
    assert row['version'] == '1.1.2' and row['rollback']['package_sha256'] == first['package_sha256']


def test_rollback_revalidates_backup_and_rejects_stale_confirmation(installed_plugin):
    store, plugin_id, first, release = installed_plugin
    package = release('1.1.0')
    applied = apply_review(store, plugin_id, package, store.preview_update(plugin_id, str(package)))
    with pytest.raises(InvalidRequest, match='当前插件自审核后'):
        store.rollback(plugin_id, '0' * 64, first['package_sha256'])
    with pytest.raises(InvalidRequest, match='回退快照自审核后'):
        store.rollback(plugin_id, applied['package_sha256'], '0' * 64)
    foreign = release('1.0.0', publisher=Ed25519PrivateKey.generate()).read_bytes()
    with store.connect() as database:
        database.execute('UPDATE plugin_releases SET previous_package=?, previous_sha256=? WHERE id=?',
                         (foreign, hashlib.sha256(foreign).hexdigest(), plugin_id))
    confirmed = store.list()[0]['rollback']['package_sha256']
    with pytest.raises(InvalidRequest, match='可信公钥不匹配'):
        store.rollback(plugin_id, applied['package_sha256'], confirmed)
    assert store.list()[0]['package_sha256'] == applied['package_sha256']


def test_legacy_database_and_failed_update_keep_one_atomic_state(installed_plugin):
    store, plugin_id, first, release = installed_plugin
    with store.connect() as database:
        database.execute('DROP TABLE plugin_releases')
    reopened = NativePluginStore(store.directory)
    assert reopened.list()[0]['package_sha256'] == first['package_sha256']
    package = release('1.1.0')
    reviewed = reopened.preview_update(plugin_id, str(package))
    with reopened.connect() as database:
        database.execute("CREATE TRIGGER failed_update BEFORE UPDATE OF version ON plugins "
                         "BEGIN SELECT RAISE(ABORT, 'fixture write failure'); END")
    with pytest.raises(sqlite3.IntegrityError, match='fixture write failure'):
        apply_review(reopened, plugin_id, package, reviewed)
    assert reopened.list()[0]['package_sha256'] == first['package_sha256']
    assert 'rollback' not in reopened.list()[0]


def test_concurrent_updates_from_one_review_allow_only_one_commit(installed_plugin):
    store, plugin_id, first, release = installed_plugin
    packages = [release(version, filename=version) for version in ('1.1.0', '1.2.0')]
    reviews = [store.preview_update(plugin_id, str(package)) for package in packages]
    barrier = Barrier(2)

    def compete(number):
        barrier.wait(timeout=5)
        try:
            return apply_review(store, plugin_id, packages[number], reviews[number])
        except InvalidRequest as error:
            return str(error)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(compete, range(2)))
    committed, = [result for result in results if isinstance(result, dict)]
    rejected, = [result for result in results if isinstance(result, str)]
    assert '当前插件自审核后' in rejected
    row, = store.list()
    assert row['package_sha256'] == committed['package_sha256']
    assert row['rollback']['package_sha256'] == first['package_sha256']


def test_revocation_cannot_be_undone_by_enable_update_or_rollback(installed_plugin):
    store, plugin_id, initial, release = installed_plugin
    store.set_enabled(plugin_id, True)
    package = release('1.1.0')
    new = apply_review(store, plugin_id, package, store.preview_update(plugin_id, str(package)))
    previous_grant = initial['grant_id']
    revoked = store.revoke(plugin_id, previous_grant)
    assert revoked['grant_id'] != previous_grant
    reopened = NativePluginStore(store.directory)
    row, = reopened.list()
    assert row['revoked'] and not row['enabled'] and row['rollback'] == new['rollback']
    later = release('1.2.0')
    blocked = [
        lambda: reopened.runnable(plugin_id),
        lambda: reopened.set_enabled(plugin_id, True),
        lambda: reopened.preview_update(plugin_id, str(later)),
        lambda: reopened.update(plugin_id, str(later), new['package_sha256'], hashlib.sha256(later.read_bytes()).hexdigest()),
        lambda: reopened.rollback(plugin_id, new['package_sha256'], initial['package_sha256']),
    ]
    for operation in blocked:
        with pytest.raises(PermissionError, match='已撤销'):
            operation()
    assert reopened.revoke(plugin_id)['grant_id'] == revoked['grant_id']
    with pytest.raises(PermissionError, match='授权已变化'):
        reopened.authorize(plugin_id, previous_grant, initial['signer_sha256'])
    with pytest.raises(PermissionError, match='发行方指纹'):
        reopened.authorize(plugin_id, revoked['grant_id'], '0' * 64)
    authorized = reopened.authorize(plugin_id, revoked['grant_id'], initial['signer_sha256'])
    assert not authorized['revoked'] and not authorized['enabled']
    reopened.set_enabled(plugin_id, True)
    rolled = reopened.rollback(plugin_id, new['package_sha256'], initial['package_sha256'])
    assert rolled['version'] == '1.0.0'
    with pytest.raises(PermissionError, match='授权已撤销或变化'):
        reopened.runnable(plugin_id, previous_grant)
    assert reopened.runnable(plugin_id, authorized['grant_id'])[0]['package_sha256'] == initial['package_sha256']


def test_revoke_legacy_grant_and_remove_record_on_uninstall(installed_plugin):
    store, plugin_id, initial, _ = installed_plugin
    with store.connect() as database:
        database.execute('DROP TABLE plugin_permissions')
    store.set_enabled(plugin_id, True)
    assert store.runnable(plugin_id, '')[0]['grant_id'] == ''
    revocation = store.revoke(plugin_id, '')
    with pytest.raises(PermissionError, match='授权已变化'):
        store.revoke(plugin_id, initial['grant_id'])
    assert revocation['grant_id']
    store.uninstall(plugin_id)
    with store.connect() as database:
        assert database.execute('SELECT count(*) FROM plugin_permissions').fetchone()[0] == 0


def test_revoke_serializes_with_artifact_publication(installed_plugin):
    store, plugin_id, initial, _ = installed_plugin
    grant = initial['grant_id']
    revoke_started = Event()

    def revoke():
        revoke_started.set()
        return store.revoke(plugin_id)

    with ThreadPoolExecutor(1) as pool:
        with store.publication(plugin_id, grant):
            result = pool.submit(revoke)
            assert revoke_started.wait(timeout=2)
            assert not result.done()
        assert result.result(timeout=5)['revoked']
    with pytest.raises(PermissionError, match='授权已撤销或变化'):
        with store.publication(plugin_id, grant):
            pytest.fail('an artifact could be published after revocation')


@pytest.fixture
def community(signed_plugin):
    package, publisher_key, publisher, manifest, executable = signed_plugin
    write_package(package, publisher, manifest_bytes(manifest), executable)
    publisher_sha = hashlib.sha256(publisher.public_key().public_bytes_raw()).hexdigest()
    curator = Ed25519PrivateKey.generate()
    root = package.parent
    curator_pem = root / '目录维护者.pem'
    curator_pem.write_bytes(curator.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
    file, signature = root / '社区目录.json', root / '社区目录.sig'
    entry = dict(id=manifest['id'], version=manifest['version'], name='样本', description='本地处理示例',
                 source='https://example.org/plugins/sample', signer_sha256=publisher_sha,
                 package_sha256=hashlib.sha256(package.read_bytes()).hexdigest())
    index = dict(format='omnora-community-catalog-1', name='社区测试', entries=[entry])
    curator_sha = hashlib.sha256(curator.public_key().public_bytes_raw()).hexdigest()

    def sign(value):
        blob = json.dumps(value, ensure_ascii=False).encode('utf-8') if not isinstance(value, bytes) else value
        file.write_bytes(blob)
        signature.write_bytes(curator.sign(CATALOG_DOMAIN + blob))

    sign(index)
    fields = dict(catalog=str(file), signature=str(signature), catalog_key=str(curator_pem), catalog_signer=curator_sha,
                  id=entry['id'], version=entry['version'], package=str(package), key=str(publisher_key), signer=publisher_sha)
    return NativePluginStore(root / 'registry'), fields, index, sign


def test_community_catalog_and_publisher_have_distinct_confirmation(community):
    store, fields, index, _ = community
    catalog = process_catalog('catalog-list', fields, store)
    assert catalog['entries'] == index['entries'] and store.list() == []
    fields['catalog_sha256'] = catalog['catalog_sha256']
    with pytest.raises(InvalidRequest, match='可信公钥不匹配'):
        process_catalog('catalog-check', dict(fields, key=fields['catalog_key']), store)
    checked = process_catalog('catalog-check', fields, store)
    assert checked['signer_sha256'] == fields['signer']
    with pytest.raises(InvalidRequest, match='发行方指纹'):
        process_catalog('catalog-install', dict(fields, signer='0' * 64), store)
    assert store.list() == []
    assert not process_catalog('catalog-install', fields, store)['enabled']
    assert store.list()[0]['package_sha256'] == checked['package_sha256']


def test_catalog_and_package_replacements_are_rejected(community):
    store, fields, index, sign = community
    catalog = process_catalog('catalog-list', fields, store)
    fields['catalog_sha256'] = catalog['catalog_sha256']
    sign(dict(index, name='另一个有效目录'))
    with pytest.raises(InvalidRequest, match='目录自审核后'):
        process_catalog('catalog-install', fields, store)
    sign(index)
    with Path(fields['package']).open('ab') as package:
        package.write(b'changed')
    with pytest.raises(InvalidRequest):
        process_catalog('catalog-install', fields, store)
    assert store.list() == []


def test_catalog_rejects_wrong_curator_and_modified_signature(community):
    store, fields, _, _ = community
    with pytest.raises(InvalidRequest, match='维护者公钥'):
        process_catalog('catalog-list', dict(fields, catalog_signer=fields['signer']), store)
    Path(fields['signature']).write_bytes(bytes(64))
    with pytest.raises(InvalidRequest, match='目录签名'):
        process_catalog('catalog-list', fields, store)


@pytest.mark.parametrize('variant', ['duplicate', 'unknown', 'bad_link', 'controls', 'oversized', 'conflicting_publisher'])
def test_community_catalog_schema_is_bounded_even_when_signed(community, variant):
    store, fields, index, sign = community
    entry = index['entries'][0]
    if variant == 'duplicate':
        index['entries'].append(dict(entry))
    elif variant == 'unknown':
        entry['path'] = 'plugin.exe'
    elif variant == 'bad_link':
        entry['source'] = 'https://user:password@example.org/package'
    elif variant == 'controls':
        entry['name'] = 'sample\u202efile'
    elif variant == 'conflicting_publisher':
        index['entries'].append(dict(entry, version='1.0.1', signer_sha256='a' * 64))
    sign(b' ' * (MAX_CATALOG + 1) if variant == 'oversized' else index)
    with pytest.raises(InvalidRequest):
        process_catalog('catalog-list', fields, store)


def test_verified_package_must_match_exact_catalog_entry(community, signed_plugin):
    _, fields, index, sign = community
    package, publisher_pem, key, manifest, executable = signed_plugin
    write_package(package, key, manifest_bytes(dict(manifest, version='1.0.1')), executable)
    sign(index)
    catalog = open_catalog(fields['catalog'], fields['signature'], fields['catalog_key'], fields['catalog_signer'])
    with pytest.raises(InvalidRequest, match='目录条目不匹配'):
        review_entry(catalog, fields['id'], fields['version'], str(package), str(publisher_pem))


@pytest.fixture
def catalog_plan(community, tmp_path):
    _, fields, index, _ = community
    plan = tmp_path / '编制清单.json'
    private = tmp_path / '维护者-本机私钥.pem'
    curator = Ed25519PrivateKey.generate()
    fingerprint = hashlib.sha256(curator.public_key().public_bytes_raw()).hexdigest()
    password = b'test fixture password'
    private.write_bytes(curator.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, BestAvailableEncryption(password)))
    entry = dict(index['entries'][0], package=Path(fields['package']).name, key=Path(fields['key']).name)
    data = dict(format=PLAN_FORMAT, name=index['name'], entries=[entry])
    plan.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    return plan, private, fingerprint, password, data


def test_catalog_build_is_reproducible_and_only_exports_public_files(catalog_plan, tmp_path):
    plan, private, fingerprint, password, data = catalog_plan
    first, second = tmp_path / '准备分发', tmp_path / '复现'
    before = private.read_bytes()
    result = build_catalog(str(plan), str(first), str(private), fingerprint, password)
    assert result['entries'] == 1 and result['catalog_signer_sha256'] == fingerprint
    build_catalog(str(plan), str(second), str(private), fingerprint, password)
    expected = {'community.json', 'community.sig', 'curator.pem'}
    assert {path.name for path in first.iterdir()} == expected
    for name in expected:
        assert (first / name).read_bytes() == (second / name).read_bytes()
    catalog = open_catalog(str(first / 'community.json'), str(first / 'community.sig'), str(first / 'curator.pem'), fingerprint)
    assert catalog['catalog_sha256'] == result['catalog_sha256']
    entry, = catalog['entries']
    assert entry['package_sha256'] == data['entries'][0]['package_sha256']
    assert 'key' not in entry and 'package' not in entry and private.read_bytes() == before
    assert b'PRIVATE KEY' not in (first / 'curator.pem').read_bytes()


@pytest.mark.parametrize('problem', ['password', 'curator', 'package', 'publisher', 'existing'])
def test_catalog_build_failure_preserves_user_files_and_leaves_no_release(catalog_plan, tmp_path, problem):
    plan, private, fingerprint, password, data = catalog_plan
    output = tmp_path / '需要新目录'
    if problem == 'password':
        password = b'wrong'
    elif problem == 'curator':
        fingerprint = 'a' * 64
    elif problem in ('package', 'publisher'):
        field = 'package_sha256' if problem == 'package' else 'signer_sha256'
        data['entries'][0][field] = 'b' * 64
        plan.write_text(json.dumps(data), encoding='utf-8')
    else:
        output.mkdir()
        (output / 'existing.txt').write_bytes(b'existing')
    before = private.read_bytes()
    expected = FileExistsError if problem == 'existing' else InvalidRequest
    with pytest.raises(expected):
        build_catalog(str(plan), str(output), str(private), fingerprint, password)
    assert private.read_bytes() == before and not list(tmp_path.glob('.omnora-catalog-*'))
    if problem == 'existing':
        assert (output / 'existing.txt').read_bytes() == b'existing'
    else:
        assert not output.exists()
