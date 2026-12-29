"""Offline release checks. Never contact GitHub or execute the installer."""
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest
import yaml

from scripts import preview_sync, windows_release as release


def test_preview_keeps_unrelated_files_out(tmp_path):
    repo, local = tmp_path / "baseline", tmp_path / "local"
    repo.mkdir()
    local.mkdir()

    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), "-c", "core.autocrlf=false", *args])

    git("init", "-q")
    for name in ["missing", "same", "eol", "binary", "edit", "site/index.html", "packaging/windows/release-notes.md"]:
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_bytes(b"a\n")
        if name != "missing":
            (local / name).parent.mkdir(parents=True, exist_ok=True)
            (local / name).write_bytes(b"b\n")
    (repo / "binary").write_bytes(b"\0a\n")
    (local / "binary").write_bytes(b"\0a\r\n")
    (local / "same").write_bytes(b"a\n")
    (local / "eol").write_bytes(b"a\r\n")
    for root in (repo, local):
        (root / ".gitignore").write_bytes(b"build/\n")
    git("add", ".")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")
    (local / "build").mkdir()
    (local / "build/ignored.exe").write_bytes(b"ignored")
    (local / "new.txt").write_bytes(b"new")
    result = preview_sync.preview(repo, local)
    assert result["changed"] == ["binary", "edit"]
    assert result["eol_only"] == ["eol"]
    assert result["missing"] == ["missing"]
    assert result["new"] == ["new.txt"]
    assert result["pages"] == ["site/index.html"]
    assert result["release"] == ["packaging/windows/release-notes.md"]
    assert git("status", "--porcelain") == b""


def test_workflow_gates():
    folder = release.ROOT / ".github/workflows"
    jobs = yaml.load((folder / "release-windows.yml").read_text("utf8"), Loader=yaml.BaseLoader)["jobs"]
    steps = jobs["build"]["steps"]
    qt = next(i for i, step in enumerate(steps) if "install-qt-action" in step.get("uses", ""))
    worker = next(i for i, step in enumerate(steps) if "test-release-worker.ps1" in step.get("run", ""))
    python = [step["with"]["python-version"] for step in steps[qt + 1:worker]
              if "actions/setup-python@" in step.get("uses", "")]
    assert python and python[-1] == "3.13"
    assert jobs["smoke"]["needs"] == jobs["upgrade"]["needs"] == "build"
    assert set(jobs["publish"]["needs"]) == {"build", "smoke", "upgrade"}
    assert "3.1.0" in jobs["upgrade"]["strategy"]["matrix"]["previous"]
    for job in ("smoke", "upgrade", "publish"):
        assert any("needs.build.outputs.installer_sha" in step.get("env", {}).get("EXPECTED_SHA", "")
                   for step in jobs[job]["steps"])
    uploads = [s["with"]["name"] for s in jobs["build"]["steps"] if "upload-artifact" in s.get("uses", "")]
    assert uploads.count("windows-release-installer") == 1
    fixtures = next(s["with"]["path"] for s in jobs["build"]["steps"]
                    if s.get("with", {}).get("name") == "windows-release-sources")
    smoke = jobs["smoke"]["steps"][-1]["run"]
    for name in ("FSRCNN_x2.pb", "Whisper-Multilingual-Tiny.bin", "speech-test.wav"):
        assert name in fixtures and name in smoke
    assert "FORMABOX_MODEL_DIR" in smoke
    ci = yaml.load((folder / "ci.yml").read_text("utf8"), Loader=yaml.BaseLoader)
    assert "docs/**" not in ci["on"]["push"]["paths-ignore"]
    assert "pull_request" in ci["on"]


def test_version_preflight(tmp_path):
    for file, content in [("CMakeLists.txt", "project(Omnora VERSION 1.2.3 LANGUAGES CXX)"),
                          ("worker/pyproject.toml", 'version = "1.2.3"'),
                          ("worker/formabox/__init__.py", "__version__ = '1.2.3'"),
                          ("packaging/windows/release-notes.md", "## 万象 1.2.3")]:
        (tmp_path / file).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / file).write_text(content, "utf8")
    assert release.read_version(tmp_path) == "1.2.3"
    (tmp_path / "worker/pyproject.toml").write_text('version = "1.2.4"', "utf8")
    with pytest.raises(ValueError, match="Inconsistent"):
        release.read_version(tmp_path)


def test_candidate_digest(tmp_path):
    version = "1.2.3"
    folder = tmp_path / "build/installers"
    folder.mkdir(parents=True)
    setup = folder / f"Omnora-{version}-Windows-x64-Full-Setup.exe"
    setup.write_bytes(b"test input")
    sha = release.digest(setup)
    setup.with_suffix(".exe.sha256").write_text(f"{sha}  {setup.name}\n", "ascii")
    source = tmp_path / "build/engine-sources"
    source.mkdir()
    for name in release.SOURCES:
        (source / name).write_bytes(b"fixture")
    assert len(release.assets(version, tmp_path, sha.upper())) == 6
    with pytest.raises(ValueError, match="candidate"):
        release.assets(version, tmp_path, "0" * 64)
    setup.write_bytes(b"modified")
    with pytest.raises(ValueError, match="SHA-256"):
        release.assets(version, tmp_path)


def test_existing_tag(monkeypatch):
    monkeypatch.setattr(release, "api", lambda *a: [{"ref": "refs/tags/v1.2.3"}])
    with pytest.raises(ValueError, match="tag"):
        release.lookup("v1.2.3")


@pytest.mark.parametrize("items", [[False], [True, True]])
def test_published_or_duplicate(monkeypatch, items):
    pages = [[dict(tag_name="v1.2.3", draft=item) for item in items]]
    monkeypatch.setattr(release, "api", lambda *a, **k: pages if k else [])
    with pytest.raises(ValueError, match="Duplicate"):
        release.lookup("v1.2.3")


def candidate():
    return dict(id=123, author={"login": "github-actions[bot]"}, tag_name="v1.2.3",
                target_commitish="abcd", draft=True, prerelease=False,
                name="万象 Omnora 1.2.3 · Windows 完整版", body="test\nnotes", assets=[])


def uploaded(name):
    return dict(name=name, state="uploaded", digest="sha256:" + name)


@pytest.mark.parametrize("change", [
    {"target_commitish": "other"}, {"body": "different"}, {"author": {"login": "someone"}},
    {"assets": [dict(uploaded("a"), digest="sha256:other")]},
    {"assets": [dict(uploaded("a"), state="starter")]},
    {"assets": [uploaded("unknown")]}, {"assets": [uploaded("a"), uploaded("a")]},
])
def test_conflict_never_writes(monkeypatch, change):
    monkeypatch.setattr(release, "lookup", lambda tag: {**candidate(), **change})
    monkeypatch.setattr(release, "api", lambda *args: pytest.fail("unexpected write"))
    monkeypatch.setattr(release.subprocess, "run", lambda *args: pytest.fail("unexpected upload"))
    with pytest.raises(ValueError):
        release.publish("1.2.3", "abcd", {Path("a"): "a"}, "test\nnotes")


@pytest.mark.parametrize("interrupt", [True, False])
def test_partial_upload(monkeypatch, interrupt):
    draft = candidate()
    draft["assets"].append(uploaded("a"))
    calls = []

    def upload(args):
        assert "--clobber" not in args
        names = args[4:args.index("--repo")]
        calls.append(names)
        draft["assets"].extend(uploaded(n) for n in (names[:1] if interrupt else names))
        return SimpleNamespace(returncode=int(interrupt))

    def edit(endpoint, method, update):
        assert endpoint == "releases/123" and method == "PATCH"
        assert update == {"draft": False, "make_latest": "true"}
        assert len(draft["assets"]) == 3
        return dict(draft, draft=False, html_url="fixture")

    monkeypatch.setattr(release, "api", edit)
    monkeypatch.setattr(release, "lookup", lambda tag: draft)
    monkeypatch.setattr(release.subprocess, "run", upload)
    monkeypatch.setattr(release.time, "sleep", lambda seconds: None)
    release.publish("1.2.3", "abcd", {Path(k): k for k in "abc"}, "test\r\nnotes\r\n")
    assert calls == ([["b", "c"], ["c"]] if interrupt else [["b", "c"]])


def test_delayed_draft_read_does_not_create_another(monkeypatch):
    draft = candidate()
    reads = iter([None, None, draft])
    writes = []

    def write(endpoint, method, data):
        writes.append(method)
        return draft if method == "POST" else dict(draft, draft=False, html_url="fixture")

    monkeypatch.setattr(release, "lookup", lambda tag: next(reads))
    monkeypatch.setattr(release, "api", write)
    monkeypatch.setattr(release.time, "sleep", lambda seconds: None)
    release.publish("1.2.3", "abcd", {}, "test\nnotes")
    assert writes == ["POST", "PATCH"]


@pytest.mark.parametrize("exit_code", [0, 1])
def test_delayed_attachment_read_never_reuploads(monkeypatch, exit_code):
    draft = candidate()
    ready = dict(draft, assets=[uploaded("a")])
    reads = iter([draft, draft, draft, ready])
    attempts = []
    monkeypatch.setattr(release, "lookup", lambda tag: next(reads))
    monkeypatch.setattr(release.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(release.subprocess, "run",
                        lambda args: attempts.append(args) or SimpleNamespace(returncode=exit_code))
    monkeypatch.setattr(release, "api", lambda *args: dict(ready, draft=False, html_url="fixture"))
    release.publish("1.2.3", "abcd", {Path("a"): "a"}, "test\nnotes")
    assert len(attempts) == 1


@pytest.mark.parametrize("disappears", [False, True])
def test_unconfirmed_attachments_never_repeat_or_publish(monkeypatch, disappears):
    draft = candidate()
    if disappears:
        draft["assets"] = [uploaded("a")]
    attempts = []
    monkeypatch.setattr(release, "lookup", lambda tag: candidate() if attempts else draft)
    monkeypatch.setattr(release.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(release.subprocess, "run",
                        lambda args: attempts.append(args) or SimpleNamespace(returncode=int(disappears)))
    monkeypatch.setattr(release, "api", lambda *args: pytest.fail("unexpected publish"))
    with pytest.raises(ValueError, match="not confirmed"):
        release.publish("1.2.3", "abcd", {Path("a"): "a", Path("b"): "b"}, "test\nnotes")
    assert len(attempts) == 1
    assert attempts[0][4:-2] == (["b"] if disappears else ["a", "b"])


def test_alternating_asset_subsets_do_not_repeat_uploads(monkeypatch):
    draft = dict(candidate(), assets=[uploaded("a")])
    other = dict(candidate(), assets=[uploaded("b")])
    complete = dict(candidate(), assets=[uploaded("a"), uploaded("b")])
    reads = iter([draft, draft, other, draft, draft, complete])
    attempts = []
    monkeypatch.setattr(release, "lookup", lambda tag: next(reads))
    monkeypatch.setattr(release.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(release.subprocess, "run",
                        lambda args: attempts.append(args) or SimpleNamespace(returncode=1))
    monkeypatch.setattr(release, "api", lambda *args: dict(complete, draft=False, html_url="fixture"))
    release.publish("1.2.3", "abcd", {Path("a"): "a", Path("b"): "b"}, "test\nnotes")
    assert len(attempts) == 1 and attempts[0][4:-2] == ["b"]


def test_new_draft_and_retry_limit(monkeypatch):
    state = []

    def create(endpoint, method, data):
        assert method == "POST" and endpoint == "releases" and data["draft"]
        state.append(candidate())
        return state[0]

    monkeypatch.setattr(release, "api", create)
    monkeypatch.setattr(release, "lookup", lambda tag: state[0] if state else None)
    attempts = []
    monkeypatch.setattr(release.subprocess, "run", lambda args: attempts.append(args) or SimpleNamespace(returncode=1))
    monkeypatch.setattr(release.time, "sleep", lambda seconds: None)
    with pytest.raises(RuntimeError, match="incomplete"):
        release.publish("1.2.3", "abcd", {Path("a"): "a"}, "test\nnotes")
    assert len(state) == 1 and len(attempts) == 3
