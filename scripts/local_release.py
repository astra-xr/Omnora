"""Build once in a clean checkout. Test and publish only that exact Windows package."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

if __package__:
    from . import windows_release as release
else:
    import windows_release as release

ROOT = release.ROOT
EVIDENCE = ROOT / "build/local-validation"
WORKFLOW = ROOT / ".github/workflows/release-windows.yml"
MARKER = "[local-release]"


def git(*args):
    return subprocess.check_output(["git", "--no-optional-locks", *args], cwd=ROOT).decode("utf8").strip()


def checkout():
    if not (ROOT / ".git").exists() or Path(git("rev-parse", "--show-toplevel")).resolve() != ROOT:
        raise ValueError("Use a dedicated clean Git checkout, not the development folder")
    if git("status", "--porcelain", "--untracked-files=normal"):
        raise ValueError("Commit the intended release sources first. The checkout must be clean.")
    if not git("log", "-1", "--format=%B").startswith(MARKER):
        raise ValueError(f"Expected {MARKER} on the release commit to prevent a second build")
    return git("rev-parse", "HEAD")


def cases(version):
    import yaml
    jobs = yaml.load(WORKFLOW.read_text("utf8"), Loader=yaml.BaseLoader)["jobs"]
    previous = jobs["upgrade"]["strategy"]["matrix"]["previous"]
    if not previous or any(not re.fullmatch(r"\d+\.\d+\.\d+", v) for v in previous):
        raise ValueError("Invalid Windows upgrade matrix")
    if any(tuple(map(int, v.split("."))) >= tuple(map(int, version.split("."))) for v in previous):
        raise ValueError("All upgrade baselines must be older than the candidate")
    # A smoke run can leave app preferences. Run it last in a disposable account.
    return [*previous, "smoke"]


def snapshot(version, commit):
    files = release.assets(version)
    evidence = {"commit": commit, "version": version,
                "files": {p.name: sha for p, sha in files.items()}}
    return files, evidence


def record(step, evidence):
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    path = EVIDENCE / f"{step}.json"
    with path.open("x", encoding="utf8") as out:
        json.dump(evidence, out, sort_keys=True)


def complete(step, evidence):
    path = EVIDENCE / f"{step}.json"
    if not path.exists():
        return False
    if json.loads(path.read_text("utf8")) != evidence:
        raise ValueError(f"Stale validation record for {step}. Check commit and attachment hashes.")
    return True


def run(*args, env=None):
    subprocess.run(args, check=True, cwd=ROOT, env=env)


def powershell(name, *args, env=None):
    run("pwsh", "-NoProfile", "-NonInteractive", "-File", ROOT / f"scripts/{name}.ps1", *args, env=env)


def build(version, commit, qt, nsis):
    if os.name != "nt" or sys.prefix == sys.base_prefix:
        raise ValueError("Use a dedicated Windows Python virtual environment")
    if sys.version_info[:2] != (3, 13) or sys.maxsize <= 2**32:
        raise ValueError("Use Windows x64 Python 3.13 for the pinned release runtime")
    if not qt or not (qt / "sbom").is_dir() or not nsis or not nsis.is_file():
        raise ValueError("Supply --qt pointing at the Qt MSVC SDK and --nsis pointing at makensis.exe")
    if (ROOT / "build").exists():
        raise ValueError("Build in a fresh checkout with no build directory. Do not overwrite an old package.")
    run(nsis.resolve(), "/VERSION")
    qt_env = dict(os.environ, PATH=str(qt.resolve() / "bin") + os.pathsep + os.environ["PATH"],
                  FORMABOX_PYTHON=sys.executable, FORMABOX_WORKER_DIR=str(ROOT / "worker"))
    engines = "build/内置 引擎"
    if os.environ.get("OMNORA_RELEASE_CACHE"):
        run(sys.executable, ROOT / "scripts/release_cache.py", os.environ["OMNORA_RELEASE_CACHE"])
    else:
        powershell("stage-windows-engines", "-EngineDirectory", engines, "-SourceDirectory",
                   "build/engine-sources", "-WorkDirectory", "build/engine-work")
    powershell("test-release-worker", "-Python", sys.executable)
    run("cmake", "-S", ".", "-B", "build/release", "-G", "Visual Studio 17 2022", "-A", "x64",
        "-DOMNORA_BUILD_TESTS=ON", f"-DCMAKE_PREFIX_PATH={qt.resolve()}")
    run("cmake", "--build", "build/release", "--config", "Release", "--parallel",
        os.environ.get("CMAKE_BUILD_PARALLEL_LEVEL", "6"))
    run("ctest", "--test-dir", "build/release", "-C", "Release", "--output-on-failure",
        "--no-tests=error", env=qt_env)
    powershell("package-windows", "-BuildDirectory", "build/release", "-Python", sys.executable,
               "-MakeNsis", nsis.resolve(), "-QtPrefix", qt.resolve(), "-EngineBundleDirectory", engines,
               env=qt_env)
    if checkout() != commit:
        raise ValueError("Checkout changed during build")
    record("build", snapshot(version, commit)[1])


def exercise(step, version, commit, evidence, *, qa_account=False):
    if os.name != "nt":
        raise ValueError("Windows required")
    setup = ROOT / f"build/installers/Omnora-{version}-Windows-x64-Full-Setup.exe"
    env = dict(os.environ, OMNORA_VERIFY_EXCERPT_CLIPBOARD="1")
    if step == "smoke":
        sources = ROOT / "build/engine-sources"
        for name, expected in {
            "FSRCNN_x2.pb": "366b33f0084c7b3f2bf6724f0a2c77bca94fcec9d7b6d72389d330073b380d5c",
            "speech-test.wav": "59dfb9a4acb36fe2a2affc14bacbee2920ff435cb13cc314a08c13f66ba7860e",
            "Whisper-Multilingual-Tiny.bin": "be07e048e1e599ad46341c8d2a135645097a538221678b7acdd1b1919c6e1b21",
        }.items():
            if release.digest(sources / name) != expected:
                raise ValueError(f"Invalid smoke fixture: {name}")
        env.update(FORMABOX_MODEL_DIR=str(sources), FORMABOX_TEST_AUDIO=str(sources / "speech-test.wav"),
                   FORMABOX_TEST_MODEL=str(sources / "Whisper-Multilingual-Tiny.bin"))
    if qa_account:
        powershell("run-release-test", "-Setup", setup, "-Case", step)
    elif step == "smoke":
        powershell("test-windows-installer", "-Setup", setup, "-ExpectBundledEngines", env=env)
    else:
        powershell("check-release-upgrade", "-Setup", setup, "-Version", step, env=env)
    if checkout() != commit or snapshot(version, commit)[1] != evidence:
        raise ValueError("Candidate or checkout changed during verification")
    record(step, evidence)


def check_remote(commit):
    if release.api("branches/main")["commit"]["sha"] != commit:
        raise ValueError("Remote main does not match the tested commit")
    runs = release.api("actions/workflows/release-windows.yml/runs?branch=main&per_page=100")
    if any(r["status"] != "completed" for r in runs["workflow_runs"]):
        raise ValueError("A Windows release workflow is still active")


def preflight(version, previous):
    latest = release.api("releases/latest")["tag_name"]
    if latest not in {"v" + item for item in previous}:
        raise ValueError(f"Upgrade matrix must include the latest release {latest}")
    runs = release.api("actions/workflows/release-windows.yml/runs?branch=main&per_page=100")
    if any(r["status"] != "completed" for r in runs["workflow_runs"]):
        raise ValueError("A Windows release workflow is still active")
    if release.lookup("v" + version):
        raise ValueError("Draft exists. Resume the tested package instead of rebuilding.")


def upload(version, commit, files, previous):
    check_remote(commit)
    latest = release.api("releases/latest")["tag_name"]
    if latest not in {"v" + v for v in previous}:
        raise ValueError(f"Missing upgrade check for the current public release {latest}")
    author = subprocess.check_output(["gh", "api", "user", "--jq", ".login"], text=True).strip()
    if not author:
        raise ValueError("GitHub CLI authentication is required")
    notes = (ROOT / "packaging/windows/release-notes.md").read_text("utf-8-sig")

    def guard():
        check_remote(commit)
        if checkout() != commit or any(release.digest(p) != sha for p, sha in files.items()):
            raise ValueError("Source or release files changed")

    release.publish(version, commit, files, notes, author=author, before_write=guard)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["build", "test", "verify", "publish"])
    parser.add_argument("--qt", type=Path)
    parser.add_argument("--nsis", type=Path)
    parser.add_argument("--case", help="smoke, one previous version or all")
    parser.add_argument("--isolated-windows", action="store_true", help="Disposable Windows test account only")
    parser.add_argument("--qa-account", action="store_true", help="Run installers under OmnoraReleaseQA")
    parser.add_argument("--confirm-tag", help="Required for publication, for example v1.2.3")
    args = parser.parse_args()
    version = release.read_version()
    commit = checkout()
    required = cases(version)
    if args.command == "build":
        preflight(version, required[:-1])
        build(version, commit, args.qt, args.nsis)
        return
    files, evidence = snapshot(version, commit)
    if not complete("build", evidence):
        raise ValueError("Missing local release build record")
    pending = [step for step in required if not complete(step, evidence)]
    if args.command == "test":
        if args.isolated_windows == args.qa_account or args.case not in ["all", *required]:
            parser.error("Select --qa-account or --isolated-windows and --case smoke|<version>|all")
        for step in pending:
            if args.case in ["all", step]:
                if args.qa_account:
                    exercise(step, version, commit, evidence, qa_account=True)
                else:
                    exercise(step, version, commit, evidence)
        pending = [step for step in required if not complete(step, evidence)]
    print(json.dumps(dict(evidence, pending=pending), indent=2))
    if pending and args.command != "test":
        raise ValueError("Release tests incomplete")
    if args.command == "publish":
        if args.confirm_tag != "v" + version:
            parser.error("Explicit --confirm-tag matching the validated version required")
        upload(version, commit, files, required[:-1])


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(f"Local release stopped: {error}")
