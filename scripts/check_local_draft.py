"""Verify a local NSIS draft on GitHub without rebuilding or publishing it."""
import argparse
import hashlib
import os
import re
import subprocess

if __package__:
    from . import release_cache as cache, windows_release as release
else:
    import release_cache as cache
    import windows_release as release


def checked_draft(version, sha, draft_id, expected):
    if not draft_id.isdecimal() or not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError("Invalid draft ID or installer digest")
    tag = f"v{version}"
    if release.api("branches/main")["commit"]["sha"] != sha:
        raise ValueError("Main changed")
    draft = release.lookup(tag)
    if not draft or str(draft["id"]) != draft_id or draft["target_commitish"] != sha:
        raise ValueError("Unexpected release or commit")
    notes = (release.ROOT / "packaging/windows/release-notes.md").read_text("utf-8-sig").strip()
    if (draft["prerelease"] or not draft["draft"] or draft["author"]["login"] != os.environ["GITHUB_ACTOR"]
            or draft["body"].replace("\r\n", "\n").strip() != notes):
        raise ValueError("Unexpected owner, release flags or notes")
    name = f"Omnora-{version}-Windows-x64-Full-Setup.exe"
    assets = {a["name"]: a for a in draft["assets"]}
    if (len(assets) != len(draft["assets"]) or set(assets) - {name, name+".sha256"} - set(cache.ASSETS)
            or not {name, name+".sha256"} <= assets.keys()):
        raise ValueError("Missing or unexpected assets")
    for asset, row in assets.items():
        if row["state"] != "uploaded" or not row["size"]:
            raise ValueError(f"Incomplete upload: {asset}")
        checksum = cache.ASSETS.get(asset, expected if asset == name else None)
        if checksum and row["digest"] != "sha256:"+checksum:
            raise ValueError(f"Wrong digest: {asset}")
    return assets, name


def run(mode, draft_id, expected):
    if (os.environ.get("GITHUB_REPOSITORY") != release.REPO or os.environ.get("GITHUB_REF") != "refs/heads/main"
            or os.environ["GITHUB_ACTOR"] != os.environ["GITHUB_REPOSITORY_OWNER"]):
        raise ValueError("Owner dispatch on main required")
    version = release.read_version()
    sha = os.environ["GITHUB_SHA"]

    def read():
        return checked_draft(version, sha, draft_id, expected)

    assets, name = read()
    if mode == "installer":
        dest = release.ROOT / "build/installers"
        dest.mkdir(parents=True, exist_ok=True)
        for filename in [name, name+".sha256"]:
            row = assets[filename]
            with (dest / filename).open("xb") as f:
                subprocess.run(["gh", "api", f"repos/{release.REPO}/releases/assets/{row['id']}",
                                "-H", "Accept: application/octet-stream"], stdout=f, check=True)
            if "sha256:"+release.digest(dest/filename) != row["digest"]:
                raise ValueError("Downloaded asset differs from draft")
        if (dest/(name+".sha256")).read_text("ascii").split() != [expected, name]:
            raise ValueError("Mismatch in checksum file")
        print("Verified local installer", name, expected)
        return

    recipe = (release.ROOT / "scripts/stage-windows-engines.ps1").read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(recipe).hexdigest() != cache.RECIPE:
        raise ValueError("Staging recipe changed")
    sources = release.ROOT / "build/engine-sources"
    sources.mkdir(parents=True, exist_ok=True)
    for filename, digest in cache.ASSETS.items():
        if filename in read()[0]:
            continue
        file = cache.attachment(sources, filename, digest)
        if filename not in read()[0]:
            subprocess.run(["gh", "release", "upload", "v"+version, str(file), "--repo", release.REPO], check=True)
    if not set(cache.ASSETS) <= read()[0].keys():
        raise ValueError("Not all source assets were verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("installer", "sources"))
    args = parser.parse_args()
    run(args.mode, os.environ["DRAFT_ID"], os.environ["EXPECTED_SHA"])
