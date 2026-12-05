"""Current-user registry and isolated execution for signed native plugins."""

from contextlib import closing, contextmanager
import hashlib
import os
from pathlib import Path
import re
import sqlite3
import struct
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
import time
import uuid

from .core import checked_path, output_path, safe_name
from .native_extension import (MAX_ARCHIVE, NATIVE_PROTOCOL, PLUGIN_ID, PLUGIN_VERSION, SHA256,
                               read_file, read_package, read_sources, verified_payload, verify_package)
from .protocol import EngineFailed, InvalidRequest, MissingDependency


MAX_PLUGINS = 16
MAX_INPUT = 1024 * 1024
MAX_OUTPUT = 1024 * 1024
BRIDGE_REQUEST = struct.Struct('<4sIII')
GRANT_ID = re.compile('[a-f0-9]{32}')
LIST_FIELDS = 'id, version, signer_sha256, package_sha256, enabled'
SCHEMA = '''
    CREATE TABLE IF NOT EXISTS plugins (
        id TEXT PRIMARY KEY,
        version TEXT NOT NULL,
        signer_sha256 TEXT NOT NULL,
        package_sha256 TEXT NOT NULL,
        enabled INTEGER NOT NULL CHECK (enabled IN (0, 1)),
        package BLOB NOT NULL,
        public_key BLOB NOT NULL
    )
'''
RELEASE_SCHEMA = '''
    CREATE TABLE IF NOT EXISTS plugin_releases (
        id TEXT PRIMARY KEY REFERENCES plugins(id) ON DELETE CASCADE,
        highest_version TEXT NOT NULL,
        previous_version TEXT,
        previous_sha256 TEXT,
        previous_package BLOB,
        CHECK ((previous_version IS NULL AND previous_sha256 IS NULL AND previous_package IS NULL)
            OR (previous_version IS NOT NULL AND previous_sha256 IS NOT NULL AND previous_package IS NOT NULL))
    )
'''
PERMISSION_SCHEMA = '''
    CREATE TABLE IF NOT EXISTS plugin_permissions (
        id TEXT PRIMARY KEY REFERENCES plugins(id) ON DELETE CASCADE,
        grant_id TEXT NOT NULL,
        revoked INTEGER NOT NULL CHECK (revoked IN (0, 1))
    )
'''
JOIN_RELEASES = ('FROM plugins AS p LEFT JOIN plugin_releases AS r ON r.id=p.id '
                 'LEFT JOIN plugin_permissions AS g ON g.id=p.id')
RELEASE_FIELDS = 'r.highest_version, r.previous_version, r.previous_sha256'
GRANT_FIELDS = "COALESCE(g.grant_id, '') AS grant_id, COALESCE(g.revoked, 0) AS revoked"


def numeric_version(version):
    if not isinstance(version, str) or not PLUGIN_VERSION.fullmatch(version):
        raise InvalidRequest('已保存的签名插件版本记录无效')
    return tuple(map(int, version.split('.')))


def checked_snapshot(row, package, version, digest):
    if (not isinstance(package, bytes) or not isinstance(row['public_key'], bytes) or
            hashlib.sha256(package).hexdigest() != digest):
        raise InvalidRequest('已保存的原生插件快照已变化')
    details, executable = verified_payload(package, row['public_key'])
    if (details['id'], details['version'], details['signer_sha256']) != (row['id'], version, row['signer_sha256']):
        raise InvalidRequest('已保存插件的身份、版本或发行方已变化')
    return details, executable


class NativePluginStore:
    def __init__(self, directory):
        self.directory = Path(directory)

    @contextmanager
    def connect(self):
        path = checked_path(str(self.directory / 'native-plugins.sqlite3'), allow_missing=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=5)) as database:
            database.row_factory = sqlite3.Row
            database.execute('PRAGMA trusted_schema=OFF')
            database.execute('PRAGMA foreign_keys=ON')
            database.execute(SCHEMA)
            database.execute(RELEASE_SCHEMA)
            database.execute(PERMISSION_SCHEMA)
            with database:
                yield database

    @staticmethod
    def describe(row):
        info = {key: row[key] for key in LIST_FIELDS.split(', ')}
        info['enabled'] = bool(row['enabled'])
        info.update(grant_id=row['grant_id'], revoked=bool(row['revoked']))
        if row['highest_version'] is not None:
            info['highest_version'] = row['highest_version']
        if row['previous_version'] is not None:
            info['rollback'] = {'version': row['previous_version'], 'package_sha256': row['previous_sha256']}
        return info

    def list(self):
        with self.connect() as database:
            rows = database.execute(
                f'SELECT p.id, p.version, p.signer_sha256, p.package_sha256, p.enabled, {RELEASE_FIELDS}, {GRANT_FIELDS} '
                f'{JOIN_RELEASES} ORDER BY p.id LIMIT ?', (MAX_PLUGINS,)
            ).fetchall()
        return [self.describe(row) for row in rows]

    def install(self, path, key_path, confirmed_signer, confirmed_package=None):
        package, public_key = read_sources(path, key_path)
        details, _ = verified_payload(package, public_key)
        if not SHA256.fullmatch(confirmed_signer) or confirmed_signer != details['signer_sha256']:
            raise InvalidRequest('确认的发行方指纹与签名公钥不匹配')
        if confirmed_package is not None and confirmed_package != details['package_sha256']:
            raise InvalidRequest('插件包自审核后已变化，请重新校验')
        grant = uuid.uuid4().hex
        with self.connect() as database:
            database.execute('BEGIN IMMEDIATE')
            if database.execute('SELECT 1 FROM plugins WHERE id=?', (details['id'],)).fetchone():
                raise InvalidRequest('此原生插件编号已安装')
            if database.execute('SELECT count(*) FROM plugins').fetchone()[0] >= MAX_PLUGINS:
                raise InvalidRequest(f'最多安装 {MAX_PLUGINS} 个原生插件')
            database.execute(
                'INSERT INTO plugins (id, version, signer_sha256, package_sha256, enabled, package, public_key) '
                'VALUES (?, ?, ?, ?, 0, ?, ?)',
                (*[details[field] for field in ('id', 'version', 'signer_sha256', 'package_sha256')], package, public_key),
            )
            database.execute('INSERT INTO plugin_permissions VALUES (?, ?, 0)', (details['id'], grant))
        return dict(details, state='installed', enabled=False, grant_id=grant, revoked=False)

    def release_row(self, database, plugin_id, package_column=None):
        self.check_id(plugin_id)
        package = {
            'active': ', CASE WHEN length(p.package)<=? THEN p.package END AS snapshot',
            'previous': ', CASE WHEN length(r.previous_package)<=? THEN r.previous_package END AS snapshot',
        }.get(package_column, '')
        row = database.execute(
            'SELECT p.id, p.version, p.signer_sha256, p.package_sha256, p.enabled, '
            'CASE WHEN length(p.public_key)<=4096 THEN p.public_key END AS public_key, '
            f'{RELEASE_FIELDS}, {GRANT_FIELDS}{package} {JOIN_RELEASES} WHERE p.id=?',
            (MAX_ARCHIVE, plugin_id) if package else (plugin_id,)
        ).fetchone()
        if row is None:
            raise InvalidRequest('原生插件未安装')
        return row

    @staticmethod
    def check_current(row, expected_current):
        if not SHA256.fullmatch(expected_current) or expected_current != row['package_sha256']:
            raise InvalidRequest('当前插件自审核后已变化，请重新校验')

    @staticmethod
    def check_update(row, package):
        if row['revoked']:
            raise PermissionError('签名插件的运行授权已撤销，请先重新授权')
        if not isinstance(row['public_key'], bytes):
            raise InvalidRequest('已保存的发行方公钥无效')
        details, _ = verified_payload(package, row['public_key'])
        if details['id'] != row['id'] or details['signer_sha256'] != row['signer_sha256']:
            raise InvalidRequest('更新包的插件编号或发行方与已安装记录不匹配')
        highest = row['highest_version'] if row['highest_version'] is not None else row['version']
        if numeric_version(highest) < numeric_version(row['version']):
            raise InvalidRequest('已保存的签名插件版本记录无效')
        if numeric_version(details['version']) <= numeric_version(highest):
            raise InvalidRequest(f'更新版本必须高于此安装曾使用的最高版本 {highest}')
        return dict(details, state='update_verified', current_version=row['version'],
                    current_sha256=row['package_sha256'], highest_version=highest)

    def preview_update(self, plugin_id, path):
        package = read_package(path)
        with self.connect() as database:
            return self.check_update(self.release_row(database, plugin_id), package)

    def update(self, plugin_id, path, expected_current, confirmed_package):
        package = read_package(path)
        if not SHA256.fullmatch(confirmed_package) or confirmed_package != hashlib.sha256(package).hexdigest():
            raise InvalidRequest('更新包自审核后已变化，请重新校验')
        with self.connect() as database:
            database.execute('BEGIN IMMEDIATE')
            row = self.release_row(database, plugin_id, 'active')
            self.check_current(row, expected_current)
            details = self.check_update(row, package)
            checked_snapshot(row, row['snapshot'], row['version'], row['package_sha256'])
            database.execute(
                'INSERT INTO plugin_releases (id, highest_version, previous_version, previous_sha256, previous_package) '
                'VALUES (?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET highest_version=excluded.highest_version, '
                'previous_version=excluded.previous_version, previous_sha256=excluded.previous_sha256, '
                'previous_package=excluded.previous_package',
                (plugin_id, details['version'], row['version'], row['package_sha256'], row['snapshot'])
            )
            database.execute('UPDATE plugins SET version=?, package_sha256=?, package=? WHERE id=?',
                             (details['version'], details['package_sha256'], package, plugin_id))
        return dict(details, state='updated', enabled=bool(row['enabled']), highest_version=details['version'],
                    rollback={'version': row['version'], 'package_sha256': row['package_sha256']})

    def rollback(self, plugin_id, expected_current, confirmed_package):
        with self.connect() as database:
            database.execute('BEGIN IMMEDIATE')
            row = self.release_row(database, plugin_id, 'previous')
            if row['revoked']:
                raise PermissionError('签名插件的运行授权已撤销，请先重新授权')
            self.check_current(row, expected_current)
            if row['previous_version'] is None:
                raise InvalidRequest('没有可回退的上一版快照')
            if not SHA256.fullmatch(confirmed_package) or confirmed_package != row['previous_sha256']:
                raise InvalidRequest('回退快照自审核后已变化，请刷新插件列表')
            if (numeric_version(row['previous_version']) >= numeric_version(row['version']) or
                    row['highest_version'] != row['version']):
                raise InvalidRequest('已保存的回退版本记录无效')
            details, _ = checked_snapshot(row, row['snapshot'], row['previous_version'], confirmed_package)
            database.execute('UPDATE plugins SET version=?, package_sha256=?, package=? WHERE id=?',
                             (details['version'], confirmed_package, row['snapshot'], plugin_id))
            database.execute('UPDATE plugin_releases SET previous_version=NULL, previous_sha256=NULL, '
                             'previous_package=NULL WHERE id=?', (plugin_id,))
        return dict(details, state='rolled_back', enabled=bool(row['enabled']), highest_version=row['highest_version'])

    def set_enabled(self, plugin_id, enabled):
        self.check_id(plugin_id)
        with self.connect() as database:
            database.execute('BEGIN IMMEDIATE')
            if enabled:
                row = self.release_row(database, plugin_id)
                if row['revoked']:
                    raise PermissionError('签名插件的运行授权已撤销，请先重新授权')
            result = database.execute('UPDATE plugins SET enabled=? WHERE id=?', (int(enabled), plugin_id))
            if not result.rowcount:
                raise InvalidRequest('原生插件未安装')
        return dict(id=plugin_id, enabled=enabled)

    def revoke(self, plugin_id, expected_grant=None):
        with self.connect() as database:
            database.execute('BEGIN IMMEDIATE')
            row = self.release_row(database, plugin_id)
            if expected_grant is not None and expected_grant != row['grant_id']:
                raise PermissionError('签名插件授权已变化，请刷新后再操作')
            grant = row['grant_id']
            if not row['revoked']:
                grant = uuid.uuid4().hex
                database.execute(
                    'INSERT INTO plugin_permissions VALUES (?, ?, 1) '
                    'ON CONFLICT(id) DO UPDATE SET grant_id=excluded.grant_id, revoked=1', (plugin_id, grant)
                )
            database.execute('UPDATE plugins SET enabled=0 WHERE id=?', (plugin_id,))
        return dict(id=plugin_id, state='revoked', grant_id=grant, revoked=True, enabled=False)

    def authorize(self, plugin_id, expected_grant, confirmed_signer):
        with self.connect() as database:
            database.execute('BEGIN IMMEDIATE')
            row = self.release_row(database, plugin_id, 'active')
            if not row['revoked'] or expected_grant != row['grant_id']:
                raise PermissionError('签名插件授权已变化，请刷新后再操作')
            if confirmed_signer != row['signer_sha256']:
                raise PermissionError('确认的发行方指纹与已安装记录不匹配')
            checked_snapshot(row, row['snapshot'], row['version'], row['package_sha256'])
            database.execute('UPDATE plugin_permissions SET revoked=0 WHERE id=?', (plugin_id,))
            database.execute('UPDATE plugins SET enabled=0 WHERE id=?', (plugin_id,))
        return dict(id=plugin_id, state='authorized', grant_id=expected_grant, revoked=False, enabled=False)

    def uninstall(self, plugin_id):
        self.check_id(plugin_id)
        with self.connect() as database:
            result = database.execute('DELETE FROM plugins WHERE id=?', (plugin_id,))
            if not result.rowcount:
                raise InvalidRequest('原生插件未安装')
        return dict(id=plugin_id, state='uninstalled')

    @staticmethod
    def check_id(plugin_id):
        if not PLUGIN_ID.fullmatch(plugin_id):
            raise InvalidRequest('原生插件编号无效')

    @staticmethod
    def check_grant(database, plugin_id, expected_grant):
        row = database.execute(f'SELECT {GRANT_FIELDS} {JOIN_RELEASES} WHERE p.id=?', (plugin_id,)).fetchone()
        if row is None or row['revoked'] or row['grant_id'] != expected_grant:
            raise PermissionError('签名插件授权已撤销或变化，请重新提交任务')

    @contextmanager
    def publication(self, plugin_id, expected_grant):
        with self.connect() as database:
            database.execute('BEGIN IMMEDIATE')
            self.check_grant(database, plugin_id, expected_grant)
            yield

    def runnable(self, plugin_id, expected_grant=None):
        self.check_id(plugin_id)
        with self.connect() as database:
            row = database.execute(
                f'SELECT p.id, p.version, p.signer_sha256, p.package_sha256, p.enabled, {GRANT_FIELDS}, '
                'CASE WHEN p.enabled=1 AND length(p.package)<=? THEN p.package END AS package, '
                'CASE WHEN p.enabled=1 AND length(p.public_key)<=4096 THEN p.public_key END AS public_key '
                f'{JOIN_RELEASES} WHERE p.id=?', (MAX_ARCHIVE, plugin_id)
            ).fetchone()
        if row is None:
            raise InvalidRequest('原生插件未安装')
        if row['revoked'] or (expected_grant is not None and row['grant_id'] != expected_grant):
            raise PermissionError('签名插件授权已撤销或变化，请重新提交任务')
        if row['enabled'] != 1:
            raise InvalidRequest('原生插件未启用')
        details, executable = checked_snapshot(row, row['package'], row['version'], row['package_sha256'])
        return dict(details, grant_id=row['grant_id']), executable


def collect_artifact(store, plugin_id, input_path, *, expected_package=None, expected_grant=None, ctx=None):
    if os.name != 'nt':
        raise MissingDependency('原生插件隔离运行需要 Windows x64')
    details, executable = store.runnable(plugin_id, expected_grant)
    if expected_package is not None and details['package_sha256'] != expected_package:
        raise InvalidRequest('已安装的插件版本已变化，请重新选择插件')
    source = read_file(input_path, MAX_INPUT, '插件输入')
    broker = Path(__file__).resolve().parents[2] / 'OmnoraExtensionIsolation.exe'
    if not broker.is_file():
        raise MissingDependency('找不到随程序部署的 Windows 插件隔离宿主')
    broker = checked_path(str(broker))
    packet = BRIDGE_REQUEST.pack(b'OMXB', NATIVE_PROTOCOL, len(executable), len(source))
    if ctx is not None:
        ctx.tick(0, 0, '正在隔离运行插件')
    with TemporaryDirectory(prefix='omnora-native-monitor-') as directory, store.connect() as database:
        marker = Path(directory) / 'cancel'
        with subprocess.Popen([str(broker), '--run', '--cancel', str(marker)], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW) as process:
            deadline = time.monotonic() + 25
            payload = packet + executable + source
            try:
                while True:
                    if ctx is not None:
                        ctx.check()
                    store.check_grant(database, plugin_id, details['grant_id'])
                    if time.monotonic() >= deadline:
                        raise TimeoutError('Windows 插件隔离宿主等待超时')
                    try:
                        stdout, stderr = process.communicate(input=payload, timeout=0.2)
                        break
                    except subprocess.TimeoutExpired:
                        payload = None
            except BaseException:
                if process.poll() is None:
                    try:
                        marker.touch()
                        process.communicate(timeout=3)
                    except (OSError, subprocess.TimeoutExpired):
                        process.kill()
                raise
            store.check_grant(database, plugin_id, details['grant_id'])
    if ctx is not None:
        ctx.check()
    if process.returncode:
        diagnostic = ' '.join(stderr.decode('utf-8', errors='replace').split())[:220]
        raise EngineFailed(f'原生插件运行失败（{process.returncode}） {diagnostic}'.rstrip())
    if not 0 < len(stdout) <= MAX_OUTPUT:
        raise EngineFailed('隔离宿主返回的产物大小无效')
    return details, stdout


def run_plugin(store, plugin_id, input_path, destination):
    output = checked_path(destination, allow_missing=True)
    safe_name(output.name)
    if not output.parent.is_dir():
        raise InvalidRequest('请选择已存在的输出目录')
    if output.exists():
        raise FileExistsError('指定的输出已存在')
    details, artifact = collect_artifact(store, plugin_id, input_path)

    temporary = None
    try:
        with NamedTemporaryFile(prefix='.omnora-plugin-', dir=output.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(artifact)
            stream.flush()
            os.fsync(stream.fileno())
        # On Windows rename fails if the destination was created while the plugin ran.
        with store.publication(plugin_id, details['grant_id']):
            temporary.rename(output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return dict(id=plugin_id, version=details['version'], state='completed', path=output_path(output),
                bytes=len(artifact), sha256=hashlib.sha256(artifact).hexdigest())


def default_store():
    local = os.environ.get('LOCALAPPDATA')
    if os.name != 'nt' or not local:
        raise MissingDependency('原生插件管理需要 Windows 用户本地数据目录')
    return NativePluginStore(Path(local) / 'Omnora')


def text_field(fields, name):
    value = fields.get(name)
    if not isinstance(value, str) or not value:
        raise InvalidRequest(f'原生插件请求缺少 {name}')
    return value


def manage(request):
    store = default_store()
    action = text_field(request, 'action')
    if action in ('catalog-list', 'catalog-check', 'catalog-install'):
        from .native_catalog import process_catalog
        return process_catalog(action, request, store)
    if action == 'list':
        return {'plugins': store.list()}
    if action in ('verify', 'install'):
        package, key = (text_field(request, name) for name in ('package', 'key'))
        if action == 'verify':
            return verify_package(package, key)
        return store.install(package, key, text_field(request, 'signer'), text_field(request, 'package_sha256'))
    plugin_id = text_field(request, 'id')
    if action == 'preview-update':
        return store.preview_update(plugin_id, text_field(request, 'package'))
    if action in ('update', 'rollback'):
        current, package = (text_field(request, field) for field in ('current_sha256', 'package_sha256'))
        if action == 'update':
            return store.update(plugin_id, text_field(request, 'package'), current, package)
        return store.rollback(plugin_id, current, package)
    if action in ('enable', 'disable'):
        return store.set_enabled(plugin_id, action == 'enable')
    if action == 'uninstall':
        return store.uninstall(plugin_id)
    if action == 'revoke':
        expected = request.get('grant_id')
        if not isinstance(expected, str):
            raise InvalidRequest('撤销需要当前授权编号')
        return store.revoke(plugin_id, expected)
    if action == 'authorize':
        return store.authorize(plugin_id, text_field(request, 'grant_id'), text_field(request, 'signer'))
    raise InvalidRequest('未知的签名插件管理操作')


def execute_task(ctx, request, inputs):
    if not isinstance(request, dict) or len(inputs) != 1:
        raise InvalidRequest('签名插件需要一个输入文件')
    plugin_id, package_digest, name = (text_field(request, key) for key in ('id', 'package_sha256', 'filename'))
    grant = request.get('grant_id', '')
    if (not isinstance(grant, str) or (grant and not GRANT_ID.fullmatch(grant)) or
            not SHA256.fullmatch(package_digest) or name.casefold() == '.omnora-commit.json'):
        raise InvalidRequest('签名插件任务的摘要或产物名称无效')
    output = ctx.path(name)
    ctx.check()
    store = default_store()
    details, artifact = collect_artifact(store, plugin_id, str(inputs[0]), expected_package=package_digest,
                                         expected_grant=grant, ctx=ctx)
    with output.open('xb') as stream:
        stream.write(artifact)
        stream.flush()
        os.fsync(stream.fileno())
    return [output], store.publication(plugin_id, details['grant_id'])


def cli(args):
    store = default_store()
    command = args.native_action
    if command == 'catalog-build':
        from .native_catalog import build_catalog
        password = None
        if args.password_stdin:
            password = sys.stdin.buffer.readline(1026).rstrip(b'\r\n')
            if not password or len(password) > 1024:
                raise InvalidRequest('私钥密码需为不超过 1024 字节的一行')
        return build_catalog(args.plan, args.output, args.signing_key, args.expect_curator, password)
    if command in ('catalog-list', 'catalog-check', 'catalog-install'):
        from .native_catalog import process_catalog
        return process_catalog(command, vars(args), store)
    if command == 'list':
        return {'plugins': store.list()}
    if command == 'install':
        return store.install(args.package, args.trusted_key, args.confirm_signer)
    if command == 'preview-update':
        return store.preview_update(args.id, args.package)
    if command == 'update':
        return store.update(args.id, args.package, args.expect_current, args.confirm_package)
    if command == 'rollback':
        return store.rollback(args.id, args.expect_current, args.confirm_package)
    if command in ('enable', 'disable'):
        return store.set_enabled(args.id, command == 'enable')
    if command == 'uninstall':
        return store.uninstall(args.id)
    if command == 'revoke':
        return store.revoke(args.id)
    if command == 'authorize':
        return store.authorize(args.id, args.expect_grant, args.confirm_signer)
    return run_plugin(store, args.id, args.input, args.output)
