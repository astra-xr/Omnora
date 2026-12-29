import pytest
import yaml

from scripts import check_local_draft as checks


@pytest.fixture
def draft(monkeypatch):
    r = checks.release
    version = r.read_version()
    name = f"Omnora-{version}-Windows-x64-Full-Setup.exe"
    data = dict(id=42, target_commitish="mainsha", author={"login": "owner"}, prerelease=False, draft=True,
                body=(r.ROOT/"packaging/windows/release-notes.md").read_text("utf-8-sig"),
                assets=[dict(name=n, state="uploaded", size=10, digest="sha256:"+"a"*64)
                        for n in (name, name+".sha256")])
    monkeypatch.setenv("GITHUB_ACTOR", "owner")
    monkeypatch.setattr(r, "api", lambda endpoint: {"commit": {"sha": "mainsha"}})
    monkeypatch.setattr(r, "lookup", lambda tag: data)
    return data, lambda: checks.checked_draft(version, "mainsha", "42", "a"*64)


def test_local_candidate_only(draft):
    data, read = draft
    assert len(read()[0]) == 2
    data["assets"][0]["digest"] = "sha256:"+"b"*64
    with pytest.raises(ValueError):
        read()


@pytest.mark.parametrize("field,bad", [
    ("id", 41), ("target_commitish", "wrong"), ("author", {"login":"other"}),
    ("draft", False), ("prerelease", True), ("body", "other"), ("assets", []),
])
def test_refuse_foreign_draft(draft, field, bad):
    data, read = draft
    data[field] = bad
    with pytest.raises(ValueError):
        read()


def test_only_manual_verification():
    workflow = checks.release.ROOT/".github/workflows/verify-local.yml"
    content = workflow.read_text("utf8")
    jobs = yaml.load(content, Loader=yaml.BaseLoader)
    assert set(jobs["on"]) == {"workflow_dispatch"}
    assert set(jobs["jobs"]) == {"candidate", "upgrade", "sources"}
    assert "github.actor == github.repository_owner" in jobs["jobs"]["candidate"]["if"]
    assert jobs["jobs"]["sources"]["runs-on"].startswith("windows-")
    assert "check-release-upgrade.ps1" in content
    assert "cmake" not in content and "pages:" not in content
