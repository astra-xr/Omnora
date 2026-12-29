import json
import os
import subprocess
from pathlib import Path

import pytest

from formabox.shiguang_handoff import LIMIT, SCHEMA, preview, reason


@pytest.fixture
def sample(tmp_path):
    folder = tmp_path/"本地 下载"
    folder.mkdir()
    source = folder/"1.md"
    source.write_text("# 作品", encoding="utf8")
    manifest = folder/"交接.omnora.json"
    obj = dict(schema=SCHEMA, title="<img src=x>", source="BV123?p=2", files=[str(source)])
    def export(**fields):
        manifest.write_text(json.dumps({**obj, **fields}), encoding="utf8")
        return str(manifest)
    return folder, manifest, source, export


def test_read_only_and_recheck(sample):
    root, m, f, export = sample
    second = root/"2.json"
    second.write_text("{}")
    export(files=[str(second), str(f), str(second)])
    assert preview(str(m)) == {"selectFolder": True}
    result = preview(str(m), str(root))
    assert result["files"] == [second.as_posix(), f.as_posix()]
    assert result["title"] == "<img src=x>"
    f.write_text("Different contents")
    assert preview(str(m), str(root))["stamp"] != result["stamp"]
    f.unlink()
    with pytest.raises(ValueError, match="第 2 项"):
        preview(str(m), str(root))


@pytest.mark.parametrize("extra", [
    {"files":[]}, {"files":[0]}, {"files":["a"]*65}, {"title":[]}, {"source":42},
    {"title":"a"*4097}, {"files":["../other.md"]}, {"files":[r"\\server\share\file.md"]},
    {"files":[r"\\?\C:\abc.md"]}, {"files":[r"\\.\device.txt"]}, {"files":["relative.md"]},
])
def test_bad_fields(sample, extra):
    root, _, _, export = sample
    with pytest.raises(ValueError):
        preview(export(**extra), str(root))


@pytest.mark.parametrize("name,content", [
    ("evil.mp4",b"MZfake"), ("movie.mp4",b"\0\0\0\x10ftypisomxxxx"), ("evil.exe",b"test"),
    ("x.mp3",b"not music"), ("t.txt",b"\0abc"), ("evil.webp",b"unknown"),
    ("empty.md",b""), ("x.omnora.json",b"{}"), ("nested.json",b'{"schema":"shiguang.files.v1"}'),
    ("evil.json",b"{"), ("x.srt",b"fake"),
])
def test_wrong_content(sample, name, content):
    root, _, f, export = sample
    item = root/name
    item.write_bytes(content)
    with pytest.raises(ValueError, match="第 2 项"):
        preview(export(files=[str(f),str(item)]), str(root))


def test_scope_and_size(sample):
    root, m, f, export = sample
    other = root.parent/"outside.txt"
    other.write_text("outside")
    for bad in [str(other),str(f)+":secret.md",str(root/".."/root.name/f.name)]:
        with pytest.raises(ValueError):
            preview(export(files=[bad]), str(root))
    assert preview(export(schema="other")) == {"ordinary":True}
    assert preview(str(f)) == {"ordinary":True}
    with pytest.raises(ValueError):
        preview(export(), str(root.anchor))
    m.write_bytes(b" "*(LIMIT+1))
    with pytest.raises(ValueError, match="1 MiB"):
        preview(str(m))
    m.write_text('{"title":"","title":42}')
    with pytest.raises(ValueError, match="重复"):
        preview(str(m))
    assert "private" not in reason(ValueError("private"))


def test_directory_link(sample):
    root, _, _, export = sample
    external = root.parent/"elsewhere"
    external.mkdir()
    (external/"private.md").write_text("other")
    link = root/"junction"
    if os.name == "nt":
        subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",
                        "New-Item -ItemType Junction -Path $env:SG_LINK -Target $env:SG_TARGET"],
                       env=dict(os.environ, SG_LINK=str(link), SG_TARGET=str(external)), check=True)
    else:
        link.symlink_to(external, target_is_directory=True)
    with pytest.raises(ValueError, match="重解析点"):
        preview(export(files=[str(link/"private.md")]), str(root))


def test_xml_without_extra_dependencies(sample):
    root, m, f, export = sample
    data = root/"sample.danmu.xml"
    data.write_text('<i><d p="0">test</d></i>')
    assert preview(export(files=[str(data)]), str(root))["files"] == [data.as_posix()]
    data.write_text('<!DOCTYPE i [<!ENTITY a "external">]><i>&a;</i>')
    with pytest.raises(ValueError, match="XML"):
        preview(str(m), str(root))
    data.write_text('<unclosed>')
    with pytest.raises(ValueError):
        preview(str(m), str(root))
