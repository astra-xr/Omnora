"""Windows bundled engines only. Stage private copies, never change ACLs on originals."""
from contextlib import contextmanager
from pathlib import Path
import re
import stat
import tempfile

from .core import EngineFailed, MissingDependency, bundled_engine, checked_path, path_is_link, safe_name
from .file_snapshot import transfer_stable_file


def broker_for(name, executable):
    bundled = bundled_engine(name)
    if not executable or not bundled or Path(executable) != Path(bundled):
        return None
    package = Path(__file__).resolve().parents[2]
    broker = package / 'OmnoraOcrSandbox.exe'
    if not broker.is_file():
        raise MissingDependency('缺少随包媒体隔离组件，请修复万象安装')
    return checked_path(str(broker))


def stage(ctx, source, target, *, expected_hash=None):
    with target.open('xb') as output:
        size, checksum = transfer_stable_file(ctx, Path(source), '隔离输入已变化或不是普通文件',
                                              sink=output, hash_bytes=expected_hash is not None)
    if not size or (expected_hash is not None and checksum != expected_hash):
        raise EngineFailed('隔离输入为空或模型校验失败')


@contextmanager
def workspace(ctx, engine):
    with tempfile.TemporaryDirectory(prefix='omnora-media-') as temp:
        root = checked_path(temp)
        runtime = checked_path(str(engine))
        stage(ctx, runtime, root / runtime.name)
        for dll in runtime.parent.glob('*.dll'):
            stage(ctx, dll, root / dll.name)
        (root / 'out').mkdir()
        yield root


def accept_output(ctx, source, target, *, max_size=None, allow_empty=False):
    if path_is_link(source.parent) or path_is_link(source):
        raise EngineFailed('隔离引擎输出不能是链接')
    info = source.stat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or (not allow_empty and not info.st_size) or (max_size and info.st_size > max_size)):
        raise EngineFailed('隔离引擎输出为空、超限或不是独立普通文件')
    # Never move sandbox-owned files or their access rules into a result.
    with target.open('xb') as output:
        transfer_stable_file(ctx, source, '隔离引擎输出已变化', sink=output, expected=info)


def accept_sequence(ctx, folder, prefix, suffix, limit):
    if suffix not in ('.png', '.wav') or not 1 <= limit <= 257 or path_is_link(folder):
        raise EngineFailed('隔离输出目录或序列参数无效')
    parts = []
    for part in folder.iterdir():
        ctx.check()
        if len(parts) >= limit:
            raise EngineFailed('隔离引擎输出文件过多')
        parts.append(part)
    if not parts:
        raise EngineFailed('隔离引擎未生成文件序列')
    ordered = sorted(parts)
    names = [f'{n:04d}{suffix}' for n in range(1, len(parts) + 1)]
    if [part.name for part in ordered] != names:
        raise EngineFailed('隔离引擎输出序列不连续或存在额外文件')
    for part, name in zip(ordered, names):
        accept_output(ctx, part, ctx.root / safe_name(prefix + name),
                      max_size=20 * 1024**2 if suffix == '.png' else 120 * 1024**2)


def run_ffmpeg(ctx, args, *, source=None, target=None, sequence=None, **options):
    """Only explicitly supplied local inputs are exposed, in command order."""
    engine = args[0]
    broker = broker_for('ffmpeg', engine)
    if broker is None:
        return ctx.run(args, **options)
    with workspace(ctx, engine) as root:
        command = [broker, '--ffmpeg', *args[1:]]
        if source is not None:
            sources = source if isinstance(source, (list, tuple)) else [source]
            positions = [n + 1 for n, arg in enumerate(command) if arg == '-i' and
                         command[n-2:n+2] != ['-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo']]
            if not sources or len(positions) != len(sources):
                raise ValueError('隔离媒体输入与请求不匹配')
            for n, (index, path) in enumerate(zip(positions, sources)):
                if index >= len(command) or str(command[index]) != str(path):
                    raise ValueError('隔离媒体输入与请求不匹配')
                name = 'input.bin' if not n else f'input{n}.bin'
                stage(ctx, path, root / name)
                command[index] = name
        if sequence is not None:
            prefix, suffix, limit = sequence
            if target is not None or suffix not in ('.png', '.wav'):
                raise ValueError('隔离输出序列要求 PNG 或 WAV')
            options.pop('cwd', None)
            command[-1] = 'out/%04d' + suffix
        elif target is not None:
            if str(command[-1]) != str(target) or not re.fullmatch(r'\.[a-zA-Z0-9]{1,12}', target.suffix):
                raise ValueError('隔离媒体输出与请求不匹配')
            command[-1] = 'out/result' + target.suffix
        log = ctx.run(command, cwd=root, **options)
        if sequence is not None:
            accept_sequence(ctx, root / 'out', prefix, suffix, limit)
        elif target is not None:
            accept_output(ctx, root / command[-1], target)
        return log


def join_segments(ctx, engine, folder, names, output):
    """Only concatenate numbered segments produced by the timeline encoder."""
    if not 1 <= len(names) <= 24 or names != [f'segment-{i:03d}.mp4' for i in range(len(names))]:
        raise ValueError('视频片段序列无效')
    broker = broker_for('ffmpeg', engine)
    args = ['-hide_banner', '-loglevel', 'error', '-nostdin', '-n',
            '-protocol_whitelist', 'file,pipe', '-f', 'concat', '-safe', '1', '-i', 'clips.txt',
            '-c', 'copy', '-movflags', '+faststart']
    playlist = ''.join(f"file '{name}'\n" for name in names)
    if broker is None:
        (folder / 'clips.txt').write_text(playlist, encoding='ascii')
        return ctx.run([engine, *args, output], cwd=folder)
    with workspace(ctx, engine) as root:
        for name in names:
            stage(ctx, folder / name, root / name)
        (root / 'clips.txt').write_text(playlist, encoding='ascii')
        ctx.run([broker, '--ffmpeg', *args, 'out/result.mp4'], cwd=root)
        accept_output(ctx, root / 'out/result.mp4', output)


def prepare_pass_logs(ctx, root):
    """After a successful first pass, import only the two expected x264 logs."""
    folder = root / 'out'
    if path_is_link(folder):
        raise EngineFailed('编码日志目录无效')
    # The restricted token cannot rename files. Some builds leave .temp
    # files on successful close. Do not give the encoder delete privileges.
    expected = ('encode-0.log', 'encode-0.log.mbtree')
    entries = {}
    for part in folder.iterdir():
        name = part.name.removesuffix('.temp')
        if name not in expected or name in entries:
            raise EngineFailed('编码日志包含额外文件')
        entries[name] = part
    if len(entries) != len(expected):
        raise EngineFailed('编码日志不完整')
    for name, part in entries.items():
        accept_output(ctx, part, root / name, max_size=2 * 1024**3)
        part.unlink()
    folder.rmdir()
    folder.mkdir()


def two_pass(ctx, inputs, options, sound, output, folder, next_pass):
    engine, *flags, source = inputs
    if flags[-1] != '-i' or flags.count('-i') != 1:
        raise ValueError('两遍编码需要一个本地文件')
    broker = broker_for('ffmpeg', engine)
    analysis = ['-an', '-pass', '1', '-f', 'null', '-']
    render = ['-pass', '2', *sound, '-map_metadata', '-1', '-movflags', '+faststart']
    if broker is None:
        args = [*inputs, *options, '-passlogfile', 'encode']
        ctx.run([*args, *analysis], cwd=folder)
        next_pass()
        ctx.run([*args, *render, output], cwd=folder)
        return
    with workspace(ctx, engine) as root:
        stage(ctx, source, root / 'input.bin')
        args = [broker, '--ffmpeg', *flags, 'input.bin', *options, '-passlogfile']
        ctx.run([*args, 'out/encode', *analysis], cwd=root)
        prepare_pass_logs(ctx, root)
        next_pass()
        ctx.run([*args, 'encode', *render, 'out/result.mp4'], cwd=root)
        accept_output(ctx, root / 'out/result.mp4', output)


def run_whisper(ctx, engine, model, wave, folder, language, threads, *, probe=False):
    from .studio_speech import MODEL_SHA
    broker = broker_for('whisper-cli', engine)
    name = 'probe' if probe else 'speech'
    args = ['-m', 'model.bin', '-f', 'audio.wav', '-l', language, '-t', str(threads),
            '-ng', '-nt', '-otxt', *([] if probe else ['-osrt']), '-of']
    timeout = 30 if probe else 7200
    if broker is None:
        stage(ctx, model, folder / 'model.bin', expected_hash=MODEL_SHA)
        args[3] = wave.name
        ctx.run([engine, *args, name], cwd=folder, timeout=timeout)
        return
    with workspace(ctx, engine) as root:
        stage(ctx, model, root / 'model.bin', expected_hash=MODEL_SHA)
        stage(ctx, wave, root / 'audio.wav')
        ctx.run([broker, '--whisper', *args, 'out/' + name], cwd=root, timeout=timeout)
        for ext in (['txt'] if probe else ['txt', 'srt']):
            filename = f'{name}.{ext}'
            accept_output(ctx, root / 'out' / filename, folder / filename,
                          max_size=16 * 1024**2, allow_empty=probe)
