"""Test the local route without invoking a real installer or GitHub."""
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest
import yaml

from scripts import local_release as local


def test_local_marker_and_matrix():
    jobs = yaml.load(local.WORKFLOW.read_text("utf8"), Loader=yaml.BaseLoader)["jobs"]
    workflow = yaml.load(local.WORKFLOW.read_text("utf8"), Loader=yaml.BaseLoader)
    assert set(workflow["on"]) == {"workflow_dispatch"}
    assert "github.event_name == 'workflow_dispatch'" in jobs["build"]["if"]
    ci = yaml.load((local.WORKFLOW.parent / "ci.yml").read_text("utf8"), Loader=yaml.BaseLoader)
    assert local.MARKER in ci["jobs"]["desktop"]["if"]
    assert "**" in ci["on"]["push"]["branches"]
    assert "v*" in ci["on"]["push"]["tags-ignore"]
    assert "if" not in ci["jobs"]["worker"]
    assert "3.1.1" in local.cases("99.0.0")
    assert local.cases("3.1.6")[-2:] == ["3.1.5", "smoke"]
    assert local.cases("99.0.0")[-1] == "smoke"
    with pytest.raises(ValueError, match="older"):
        local.cases("3.1.1")


@pytest.fixture
def candidate(tmp_path, monkeypatch):
    monkeypatch.setattr(local, "EVIDENCE", tmp_path / "validation")
    monkeypatch.setattr(local, "checkout", lambda: "abc")
    monkeypatch.setattr(local.release, "read_version", lambda: "4.0.0")
    monkeypatch.setattr(local, "cases", lambda version: ["3.1.1", "smoke"])
    data = {"commit": "abc", "version": "4.0.0", "files": {"setup.exe": "sha"}}
    monkeypatch.setattr(local, "snapshot", lambda *args: ({Path("setup.exe"): "sha"}, data))
    monkeypatch.setattr(local.release, "api", lambda *a, **k: pytest.fail("unexpected API call"))
    monkeypatch.setattr(local, "run", lambda *a, **k: pytest.fail("unexpected build or install"))
    monkeypatch.setattr(local, "upload", lambda *a: pytest.fail("unexpected publish"))
    return data


def test_no_publish_without_build_and_tests(candidate, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["local", "publish", "--confirm-tag", "v4.0.0"])
    with pytest.raises(ValueError, match="build record"):
        local.main()
    local.record("build", candidate)
    local.record("smoke", candidate)
    with pytest.raises(ValueError, match="incomplete"):
        local.main()
    local.record("3.1.1", candidate)
    monkeypatch.setattr(sys, "argv", ["local", "verify"])
    local.main()
    monkeypatch.setattr(sys, "argv", ["local", "publish", "--confirm-tag", "v3.1.1"])
    with pytest.raises(SystemExit):
        local.main()
    monkeypatch.setattr(sys, "argv", ["local", "publish", "--confirm-tag", "v4.0.0"])
    uploads = []
    monkeypatch.setattr(local, "upload", lambda *args: uploads.append(args))
    local.main()
    assert uploads == [("4.0.0", "abc", {Path("setup.exe"): "sha"}, ["3.1.1"])]


@pytest.mark.parametrize("key", ["commit", "files", "version"])
def test_stale_record_is_not_reused(candidate, key):
    local.record("build", candidate)
    with pytest.raises(ValueError, match="Stale"):
        local.complete("build", dict(candidate, **{key: "changed"}))


def test_resume_only_pending_tests(candidate, monkeypatch):
    local.record("build", candidate)
    local.record("3.1.1", candidate)
    monkeypatch.setattr(sys, "argv", ["local", "test", "--case", "all"])
    with pytest.raises(SystemExit):
        local.main()
    sys.argv.append("--isolated-windows")
    calls = []
    monkeypatch.setattr(local, "exercise", lambda step, *args: calls.append(step))
    local.main()
    assert calls == ["smoke"]


def test_dedicated_account_routes_only_pending(candidate, monkeypatch):
    local.record("build", candidate)
    local.record("3.1.1", candidate)
    monkeypatch.setattr(sys, "argv", ["local", "test", "--qa-account", "--case", "all"])
    calls = []
    monkeypatch.setattr(local, "exercise", lambda step, *args, **kw: calls.append((step, kw)))
    local.main()
    assert calls == [("smoke", {"qa_account": True})]
    sys.argv.append("--isolated-windows")
    with pytest.raises(SystemExit):
        local.main()


def test_engine_cache_integrity(tmp_path, monkeypatch):
    from scripts import release_cache as cache
    monkeypatch.setattr(cache.subprocess, "run", lambda *a, **kw: pytest.fail("unexpected download"))
    payload = tmp_path / "engine"
    payload.mkdir()
    file = payload / "tool.exe"
    file.write_bytes(b"one")
    first = cache.inventory(payload)
    sha = cache.release.digest(file)
    assert cache.attachment(payload, file.name, sha) == file
    file.write_bytes(b"two")
    assert first != cache.inventory(payload)
    with pytest.raises(ValueError, match="Invalid cached"):
        cache.attachment(payload, file.name, sha)


def test_completed_part_recovers_without_download(tmp_path, monkeypatch):
    from scripts import release_cache as cache
    partial = tmp_path / "fixture.tar.part"
    partial.write_bytes(b"fully downloaded before interruption")
    expected = cache.release.digest(partial)
    monkeypatch.setattr(cache.subprocess, "run", lambda *a, **kw: pytest.fail("unneeded download"))
    target = cache.attachment(tmp_path, "fixture.tar", expected)
    assert target == tmp_path / "fixture.tar" and not partial.exists()
    assert cache.release.digest(target) == expected


@pytest.mark.parametrize("corrupt", [False, True])
def test_partial_download_rechecks_bytes_before_rename(tmp_path, monkeypatch, corrupt):
    import hashlib
    from scripts import release_cache as cache
    partial = tmp_path / "fixture.tar.part"
    partial.write_bytes(b"one")
    expected = hashlib.sha256(b"onetwo").hexdigest()

    def resume(cmd, check):
        assert check and cmd[cmd.index("--continue-at") + 1] == "-"
        assert cmd[cmd.index("--output") + 1] == partial
        with partial.open("ab") as stream:
            stream.write(b"bad" if corrupt else b"two")

    monkeypatch.setattr(cache.subprocess, "run", resume)
    if corrupt:
        with pytest.raises(ValueError, match="Corrupt download"):
            cache.attachment(tmp_path, "fixture.tar", expected)
        assert partial.exists() and not (tmp_path / "fixture.tar").exists()
    else:
        assert cache.attachment(tmp_path, "fixture.tar", expected).read_bytes() == b"onetwo"
        assert not partial.exists()


def test_engine_recipe_matches():
    import hashlib
    from scripts import release_cache as cache
    recipe = local.ROOT / "scripts/stage-windows-engines.ps1"
    assert hashlib.sha256(recipe.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == cache.RECIPE
    assert set(cache.ASSETS) == set(local.release.SOURCES)


@pytest.mark.parametrize("latest,status,draft", [
    ("v3.1.3", "completed", None),
    ("v3.1.2", "in_progress", None),
    ("v3.1.2", "completed", {"id": 1}),
])
def test_preflight_stops_before_build(latest, status, draft, monkeypatch):
    monkeypatch.setattr(local.release, "api", lambda endpoint:
                        {"tag_name": latest} if endpoint == "releases/latest" else
                        {"workflow_runs": [{"status": status}]})
    monkeypatch.setattr(local.release, "lookup", lambda tag: draft)
    with pytest.raises(ValueError):
        local.preflight("3.1.3", ["3.1.2"])


@pytest.mark.parametrize("sha,status", [("new", "completed"), ("abc", "in_progress"), ("abc", "queued")])
def test_remote_race(monkeypatch, sha, status):
    def api(endpoint):
        if endpoint == "branches/main":
            return {"commit": {"sha": sha}}
        return {"workflow_runs": [{"status": status}]}

    monkeypatch.setattr(local.release, "api", api)
    with pytest.raises(ValueError):
        local.check_remote("abc")


def test_human_draft_upload_once(monkeypatch):
    draft = {"id": 5, "author": {"login": "maintainer"}, "assets": []}
    calls = []

    def api(endpoint, method, data):
        if method == "POST":
            draft.update(data)
            return draft
        assert method == "PATCH" and len(draft["assets"]) == 1
        return dict(draft, draft=False, html_url="fixture")

    def send(args):
        assert args[4] == "fixture.exe" and "--clobber" not in args
        draft["assets"].append(dict(name="fixture.exe", state="uploaded", digest="sha256:ok"))
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(local.release, "lookup", lambda tag: draft if draft.get("draft") else None)
    monkeypatch.setattr(local.release, "api", api)
    monkeypatch.setattr(local.release.subprocess, "run", send)
    local.release.publish("4.0.0", "abc", {Path("fixture.exe"): "ok"}, "notes",
                          author="maintainer", before_write=lambda: calls.append("guard"))
    assert len(calls) == 3
