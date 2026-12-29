"""Shared Windows release checks and upload logic. The CLI here is for Actions."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
REPO = "astra-xr/Omnora"
SOURCES = (
    "FFmpeg-Windows-Build-Sources.tar.gz",
    "FFmpeg-Windows-Dependency-Sources.tar",
    "Tesseract-Windows-Build-Sources.tar.gz",
    "Whisper-Multilingual-Tiny.bin",
)


def read_version(root=ROOT):
    fields = (
        ("CMakeLists.txt", r"^project\(Omnora VERSION (\d+\.\d+\.\d+) "),
        ("worker/pyproject.toml", r'^version = "([^"]+)"'),
        ("worker/formabox/__init__.py", r"""^__version__ = ['"]([^'"]+)['"]"""),
        ("packaging/windows/release-notes.md", r"^## 万象 (\d+\.\d+\.\d+)$"),
    )
    versions = []
    for file, pattern in fields:
        matches = re.findall(pattern, (root / file).read_text("utf-8-sig"), re.M)
        if len(matches) != 1:
            raise ValueError(f"Expected one version in {file}")
        versions.extend(matches)
    if len(set(versions)) != 1:
        raise ValueError(f"Inconsistent release versions: {versions}")
    return versions[0]


def digest(path):
    if not path.is_file() or not path.stat().st_size:
        raise ValueError(f"Missing or empty asset: {path}")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def assets(version, root=ROOT, expected_sha=None):
    folder = root / "build/installers"
    setup = folder / f"Omnora-{version}-Windows-x64-Full-Setup.exe"
    if list(folder.glob("*-Full-Setup.exe")) != [setup]:
        raise ValueError("Expected exactly the installer for this project version")
    checksum = setup.with_suffix(".exe.sha256")
    sha = digest(setup)
    if expected_sha is not None and expected_sha.lower() != sha:
        raise ValueError("Installer differs from the tested candidate")
    if checksum.read_text("ascii").split() != [sha, setup.name]:
        raise ValueError("Installer SHA-256 or filename mismatch")
    sources = [root / "build/engine-sources" / name for name in SOURCES]
    return {setup: sha, **{p: digest(p) for p in [checksum, *sources]}}


def api(endpoint, method="GET", data=None, paginate=False):
    args = ["gh", "api", f"repos/{REPO}/{endpoint}", "--method", method]
    if paginate:
        args += ["--paginate", "--slurp"]
    if data is not None:
        args += ["--input", "-"]
    result = subprocess.run(args, input=json.dumps(data).encode() if data is not None else None,
                            stdout=subprocess.PIPE, check=True)
    return json.loads(result.stdout)


def lookup(tag):
    refs = api(f"git/matching-refs/tags/{tag}")
    if any(ref["ref"] == f"refs/tags/{tag}" for ref in refs):
        raise ValueError(f"{tag} already exists. Do not overwrite a tag.")
    pages = api("releases?per_page=100", paginate=True)
    matches = [r for page in pages for r in page if r["tag_name"] == tag]
    if len(matches) > 1 or (matches and not matches[0]["draft"]):
        raise ValueError(f"Duplicate or published release for {tag}")
    return matches[0] if matches else None


def missing_assets(release, expected, files, author="github-actions[bot]"):
    release = {**release, "body": (release.get("body") or "").replace("\r\n", "\n").rstrip("\n")}
    if (not release["draft"] or release["author"]["login"] != author
            or any(release[key] != value for key, value in expected.items())):
        raise ValueError("Existing release does not match this workflow, commit or release notes")
    pending = {p.name: p for p in files}
    for asset in release["assets"]:
        path = pending.pop(asset["name"], None)
        if (not path or asset["state"] != "uploaded"
                or asset.get("digest") != "sha256:" + files[path]):
            raise ValueError(f"Unexpected, incomplete or mismatched attachment: {asset['name']}")
    return list(pending.values())


def publish(version, sha, files, notes, *, author="github-actions[bot]", before_write=None):
    preview = version.startswith("0.")
    tag = "v" + version
    expected = dict(tag_name=tag, target_commitish=sha, prerelease=preview,
                    name=f"万象 Omnora {version} · Windows 完整{'预览' if preview else ''}版",
                    body=notes.replace("\r\n", "\n").rstrip("\n"), draft=True)
    draft = lookup(tag)
    if not draft:
        if before_write:
            before_write()
        draft = api("releases", "POST", expected)
    # Keep a record of verified attachments across eventually consistent reads.
    remaining = set(missing_assets(draft, expected, files, author))
    upload_succeeded = False
    for attempt in range(4):
        for delay in (0, 2, 4, 8, 16):
            if delay:
                time.sleep(delay)
            current = lookup(tag)
            if current is None:
                continue
            if current["id"] != draft["id"]:
                raise ValueError("Release draft changed during publication")
            pending = missing_assets(current, expected, files, author)
            remaining.intersection_update(pending)
            if len(remaining) != len(pending):
                # Keep newly confirmed files even when this read omits older ones.
                continue
            if not pending or not attempt:
                break
            if not upload_succeeded and delay >= 4:
                break
        else:
            raise ValueError("Release draft or attachment list not confirmed. Check the draft before retrying.")
        if not pending:
            break
        if attempt == 3:
            raise RuntimeError("Upload incomplete. Retry only the publish step with the same files.")
        if before_write:
            before_write()
        print(f"Uploading {len(pending)} remaining attachment(s)", flush=True)
        result = subprocess.run(["gh", "release", "upload", tag, *map(str, pending), "--repo", REPO])
        upload_succeeded = result.returncode == 0
    update = {"draft": False}
    if not preview:
        update["make_latest"] = "true"
    if before_write:
        before_write()
    released = api(f"releases/{draft['id']}", "PATCH", update)
    if released["draft"] or released["tag_name"] != tag or released["prerelease"] != preview:
        raise RuntimeError("Could not confirm publication")
    print(released["html_url"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["preflight", "verify", "publish"])
    mode = parser.parse_args().mode
    version = read_version()
    if mode == "verify":
        print(assets(version))
        return
    if os.environ.get("GITHUB_REPOSITORY") != REPO or os.environ.get("GITHUB_REF") != "refs/heads/main":
        raise ValueError("Releases must run from the Omnora main branch")
    if mode == "preflight":
        if lookup("v" + version):
            raise ValueError("Draft exists. Resume its original publish job.")
        print(f"Release preflight passed for v{version}")
        return
    notes = (ROOT / "packaging/windows/release-notes.md").read_text("utf-8-sig")
    publish(version, os.environ["GITHUB_SHA"], assets(version, expected_sha=os.environ["EXPECTED_SHA"]), notes)


if __name__ == "__main__":
    main()
