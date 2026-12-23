"""Read-only comparison of the local source folder with a local Git checkout."""
import argparse
import json
import os
from pathlib import Path
import stat
import subprocess

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 16 * 1024 * 1024


def ordinary(root, name):
    relative = Path(name)
    if relative.anchor or ".." in relative.parts:
        return False
    path = root
    for part in relative.parts:
        path = path / part
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024:
            return False
    return stat.S_ISREG(info.st_mode) and info.st_size <= LIMIT


def preview(repo, root=ROOT):
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1")
    base = ["git", "-C", str(repo.resolve())]

    def git(*args):
        return subprocess.check_output([*base, *args], env=env).decode("utf-8")

    commit = git("rev-parse", "--verify", "HEAD").strip()
    git("diff-index", "--cached", "--quiet", commit, "--")
    tracked = {}
    for record in git("ls-tree", "-rz", "-l", commit).split("\0"):
        if record:
            meta, name = record.split("\t", 1)
            mode, kind, oid, size = meta.split()
            tracked[name] = (oid if mode in ("100644", "100755") and int(size) <= LIMIT else None)
    gitdir = git("rev-parse", "--absolute-git-dir").strip()
    extra = git("-C", str(root), "--git-dir=" + gitdir, "--work-tree=" + str(root),
                "ls-files", "--others", "--exclude-standard", "-z")
    groups = {k: [] for k in ("changed", "new", "eol_only", "missing", "review", "pages", "release")}
    with subprocess.Popen([*base, "cat-file", "--batch"], env=env,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as reader:
        try:
            for name in sorted(set(tracked) | set(extra.split("\0")) - {""}):
                try:
                    safe = ordinary(root, name)
                except FileNotFoundError:
                    groups["missing"].append(name)
                    continue
                if not safe or (name in tracked and not tracked[name]):
                    groups["review"].append(name)
                    continue
                if name in tracked:
                    oid = tracked[name]
                    reader.stdin.write((oid + "\n").encode("ascii"))
                    reader.stdin.flush()
                    header = reader.stdout.readline().decode("ascii").split()
                    if header[:2] != [oid, "blob"]:
                        raise RuntimeError(f"Missing Git object for {name}")
                    old = reader.stdout.read(int(header[2]))
                    if reader.stdout.read(1) != b"\n":
                        raise RuntimeError(f"Truncated Git object for {name}")
                    new = (root / name).read_bytes()
                    if old == new:
                        continue
                    if b"\0" not in old and old.replace(b"\r\n", b"\n") == new.replace(b"\r\n", b"\n"):
                        groups["eol_only"].append(name)
                        continue
                if name.startswith("site/") or name == ".github/workflows/pages.yml":
                    key = "pages"
                elif name == "packaging/windows/release-notes.md":
                    key = "release"
                else:
                    key = "changed" if name in tracked else "new"
                groups[key].append(name)
        finally:
            reader.stdin.close()
    if reader.returncode or git("rev-parse", "HEAD").strip() != commit:
        raise RuntimeError("Git comparison failed or HEAD changed")
    return {"base": commit, **groups}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path, help="Local Git checkout at the intended base commit")
    parser.add_argument("--json", action="store_true", help="Include every path, including line-ending differences")
    args = parser.parse_args()
    result = preview(args.repo)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(result.pop("base"))
        for group, paths in result.items():
            print(f"{group} ({len(paths)})")
            if group != "eol_only":
                for path in paths:
                    print(" ", repr(path))
