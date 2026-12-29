"""Reuse the verified 3.1.2 Windows engines only while their staging recipe matches."""
from pathlib import Path
import hashlib
import shutil
import stat
import subprocess
import sys

if __package__:
    from . import windows_release as release
else:
    import windows_release as release

RECIPE = "9216db267f7477db1eada5d77bfd306a17b80624b03ccf39ea1978fa94a0f25e"
INVENTORY = "8f7c196a293ea0ae64435d1ca5e27a73fd58e8e162221d34810062ab9c5ef142"
ASSETS = {
    "FFmpeg-Windows-Build-Sources.tar.gz": "1999c647b7945d2fddd9ff303dcc133a7740ad1e791c257afa5e8a7211782686",
    "FFmpeg-Windows-Dependency-Sources.tar": "f5375da5ffa4f85a7dac99108a2aa36d3030b8832b0008b6a453f747aa47fdbb",
    "Tesseract-Windows-Build-Sources.tar.gz": "6f50eb1db0cfebd6ade4a8d344dfa6cc752a71ed1ab2234cd98da616013fb18a",
    "Whisper-Multilingual-Tiny.bin": "be07e048e1e599ad46341c8d2a135645097a538221678b7acdd1b1919c6e1b21",
}
SPEECH = "59dfb9a4acb36fe2a2affc14bacbee2920ff435cb13cc314a08c13f66ba7860e"


def inventory(root):
    digest = hashlib.sha256()
    if not root.is_dir() or root.is_symlink() or getattr(root.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("Missing or linked engine cache")
    for path in sorted(root.rglob("*"), key=lambda p: p.as_posix()):
        info = path.lstat()
        if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT or path.is_symlink():
            raise ValueError("Linked release engine")
        if path.is_dir():
            continue
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Non-file in engine cache")
        with path.open("rb") as stream:
            checksum = hashlib.file_digest(stream, "sha256").digest()
        digest.update(path.relative_to(root).as_posix().encode("utf8") + b"\0" + checksum)
    return digest.hexdigest()


def attachment(folder, name, expected):
    target = folder / name
    if not target.exists():
        partial = target.with_suffix(target.suffix + ".part")
        if partial.is_symlink() or (partial.exists() and not partial.is_file()):
            raise ValueError("Linked download path")
        # A crash between finishing the download and renaming it leaves a full
        # .part file. Resuming at EOF can fail with HTTP 416.
        if not (partial.exists() and partial.stat().st_size and release.digest(partial) == expected):
            subprocess.run(["curl.exe", "--fail", "--show-error", "--location", "--proto", "=https",
                            "--retry", "5", "--retry-all-errors", "--continue-at", "-",
                            "--connect-timeout", "30", "--speed-time", "120", "--speed-limit", "512",
                            "--output", partial,
                            f"https://github.com/{release.REPO}/releases/download/v3.1.2/{name}"], check=True)
            if release.digest(partial) != expected:
                raise ValueError(f"Corrupt download: {partial}")
        partial.rename(target)
    if target.is_symlink() or release.digest(target) != expected:
        raise ValueError(f"Invalid cached release attachment: {name}")
    return target


def stage(cache):
    root = release.ROOT
    recipe = (root / "scripts/stage-windows-engines.ps1").read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(recipe).hexdigest() != RECIPE:
        raise ValueError("Engine recipe changed. Stage fresh engines without OMNORA_RELEASE_CACHE.")
    engines = cache / "engines"
    if inventory(engines) != INVENTORY:
        raise ValueError("Cached engine inventory differs from the published build")
    files = {name: attachment(cache, name, sha) for name, sha in ASSETS.items()}
    speech = cache / "speech-test.wav"
    if release.digest(speech) != SPEECH:
        raise ValueError("Wrong speech sample")
    dest = root / "build/内置 引擎"
    sources = root / "build/engine-sources"
    sources.mkdir(parents=True, exist_ok=False)
    shutil.copytree(engines, dest)
    if inventory(dest) != INVENTORY:
        raise ValueError("Staged engines changed while copying")
    for name, path in files.items():
        if release.digest(Path(shutil.copy2(path, sources))) != ASSETS[name]:
            raise ValueError(f"Attachment changed: {name}")
    shutil.copy2(speech, sources)
    model = cache / "FSRCNN_x2.pb"
    if model.is_file():
        shutil.copy2(model, sources)  # test-release-worker checks the pinned SHA before use.


if __name__ == "__main__":
    stage(Path(sys.argv[1]))
