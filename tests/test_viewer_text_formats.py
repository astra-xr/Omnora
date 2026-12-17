"""Representative local source fixtures for every registered text suffix/name."""

import json
import socket
import subprocess

import pytest

from formabox import viewer_text


TEXT_SAMPLES = {
    '.txt': '普通文本\r\n下一行。\r\n',
    '.text': '校园里的一段文字。\n',
    '.log': '2026-12-16T08:30:00 INFO 服务就绪\n',
    '.rst': 'Project title\n=============\n\n普通段落。\n',
    '.adoc': '= 开发手册\n\n* 第一项\n',
    '.org': '* 清单\n** TODO 整理笔记\n',
    '.tex': '\\documentclass{article}\n\\begin{document}Hello!\\end{document}\n',
    '.md': '# 标题\n- [x] 整理\n',
    '.markdown': '## 章节\n> 引用\n',
    '.mdown': '### 发布说明\n**重要内容**\n',
    '.mkd': '# Notes\n![图](file:///not-read.png)\n',
    '.json': '{"值":12345678901234567890,"值":1.25e-08}',
    '.jsonc': '{\n  // 注释\n  "language": "zh"\n}\n',
    '.json5': "{language: 'zh', count: +2,}\n",
    '.jsonl': '{"id":1,"文本":"你好"}\n{"id":2,"文本":"再见"}\n',
    '.ndjson': '{"name":"星星"}\n{"name":"月亮"}\n',
    '.csv': '名称,数值\r\n"甲,乙",42\r\n',
    '.tsv': '名称\t数值\n甲\t"带\t制表符"\n',
    '.yaml': 'hello:\n  - 你好\n  - 再见\n',
    '.yml': 'locale: zh-CN\n',
    '.toml': '[book]\ntitle = "笔记"\n',
    '.xml': '<?xml version="1.0"?>\n<note>书签</note>\n',
    '.xsd': ('<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">'
             '<xs:element name="note" type="xs:string"/></xs:schema>'),
    '.xsl': ('<xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">'
             '<xsl:template match="/">摘要</xsl:template></xsl:stylesheet>'),
    '.xslt': ('<xsl:transform version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">'
              '<xsl:template match="/">附录</xsl:template></xsl:transform>'),
    '.sql': "SELECT '标题' AS title;\n",
    '.graphql': 'query ReadTitle { book { title } }\n',
    '.html': '<!doctype html><html lang="zh"><title>标题</title><p>正文</p></html>',
    '.htm': '<!doctype html><html><title>Reference</title><p lang="zh">页脚</p></html>',
    '.css': ':root { --surface: #f2eae0; }\n',
    '.scss': '$surface: #eef;\nmain { background: $surface; }\n',
    '.less': '@accent: #2868ae;\na { color: @accent; }\n',
    '.svg': '<svg xmlns="http://www.w3.org/2000/svg"><text x="10" y="18">图示</text></svg>',
    '.vue': '<template><p>{{ title }}</p></template>\n<script setup>const title = "新工具";</script>',
    '.svelte': '<script>const title = "预览";</script>\n<h1>{title}</h1>\n',
    '.py': 'def title() -> str:\n    return "你好"\n',
    '.pyw': 'from tkinter import Tk\nroot = Tk()\nroot.title("窗口")\nroot.mainloop()\n',
    '.pyi': 'def scan(filename: str, /) -> bytes: ...\n',
    '.js': 'const title = "第一个文档";\n',
    '.mjs': 'export const title = "模块";\n',
    '.cjs': 'module.exports = { title: "模块对象" };\n',
    '.jsx': 'const view = <strong>标题</strong>;\n',
    '.ts': 'type Message = { title: string };\nconst msg: Message = {title: "示例"};\n',
    '.tsx': 'const Label = ({value}: {value: string}) => <span>{value}</span>;\n',
    '.c': '#include <stdio.h>\nint main(void) { puts("Hello"); return 0; }\n',
    '.h': '#ifndef NOTE_H\n#define NOTE_H\nint note_count(void);\n#endif\n',
    '.cc': '#include <string>\nstd::string title() { return "Note"; }\n',
    '.cpp': '#include <vector>\nint main() { const std::vector<int> rows{1, 2}; }\n',
    '.cxx': 'constexpr int count(int rows) { return rows + 1; }\n',
    '.hpp': '#pragma once\nnamespace notes { constexpr unsigned limit = 20; }\n',
    '.cs': 'public class Note { public string Title { get; } = "文档"; }\n',
    '.java': 'class Note { private final String name = "标题"; }\n',
    '.kt': 'data class Note(val title: String = "文档")\n',
    '.kts': 'val title = "脚本"\nprintln(title)\n',
    '.swift': 'struct Note { let title: String = "预览" }\n',
    '.rs': 'fn main() { println!("你好"); }\n',
    '.go': 'package main\nimport "fmt"\nfunc main() { fmt.Println("你好") }\n',
    '.rb': 'def title\n  "手册"\nend\n',
    '.php': '<?php\n$title = "笔记";\n',
    '.lua': 'local title = "速记"\nreturn title\n',
    '.r': 'markers <- c("页码", "书签")\n',
    '.dart': 'void main() { print("目录"); }\n',
    '.m': "title_text = '笔记';\ndisp(title_text);\n",
    '.mm': '#import <Foundation/Foundation.h>\n#include <vector>\nstatic NSString *title = @"文档";\n',
    '.vb': 'Module Note\n    Sub Main()\n        Console.WriteLine("你好")\n    End Sub\nEnd Module\n',
    '.fs': 'module Notes\n\nlet title = "正文"\n',
    '.fsx': 'let title = "摘要"\nprintfn "%s" title\n',
    '.sh': '#!/bin/sh\nprintf "%s\\n" "你好"\n',
    '.bash': '#!/usr/bin/env bash\nlocales=(zh-CN en)\nprintf "%s\\n" "${locales[@]}"\n',
    '.zsh': '#!/usr/bin/env zsh\nprint -r -- "预览"\n',
    '.fish': '#!/usr/bin/env fish\nset title 文档\nprintf "%s\\n" $title\n',
    '.ps1': '$title = "标题"\nWrite-Output $title\n',
    '.psm1': 'function Get-Title { "目录" }\nExport-ModuleMember -Function Get-Title\n',
    '.psd1': "@{ RootModule = 'Notes.psm1'; ModuleVersion = '1.0.0' }\n",
    '.bat': '@echo off\r\nset "title=Preview"\r\necho %title%\r\n',
    '.cmd': '@echo off\r\nsetlocal\r\necho Workbook\r\nendlocal\r\n',
    '.ini': '[viewer]\nlocale=zh-CN\n',
    '.cfg': '[metadata]\nname = sample_notes\n',
    '.conf': 'server {\n  listen 8080;\n  server_name localhost;\n}\n',
    '.config': '<configuration><appSettings><add key="Theme" value="Light"/></appSettings></configuration>',
    '.properties': 'viewer.locale=zh-CN\nviewer.title=笔记\n',
    '.reg': 'Windows Registry Editor Version 5.00\r\n\r\n[HKEY_CURRENT_USER\\Software\\SampleNotes]\r\n"Name"="文档"\r\n',
    '.service': '[Unit]\nDescription=Preview Sample\n[Service]\nType=oneshot\nExecStart=/usr/bin/true\n',
    '.desktop': '[Desktop Entry]\nType=Application\nName=文档预览\nExec=true\nTerminal=false\n',
    '.cmake': 'set(VIEWER_LOCALE "zh-CN")\n',
    '.mk': 'viewer_help:\n\t@echo "Available targets"\n',
    '.gradle': "plugins { id 'java' }\n",
    '.sln': 'Microsoft Visual Studio Solution File, Format Version 12.00\r\nGlobal\r\nEndGlobal\r\n',
    '.csproj': '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net8.0</TargetFramework></PropertyGroup></Project>',
    '.vcxproj': ('<Project DefaultTargets="Build" xmlns="http://schemas.microsoft.com/developer/msbuild/2003">'
                 '<ItemGroup><ClCompile Include="main.cpp"/></ItemGroup></Project>'),
    '.props': '<Project><PropertyGroup><WarningLevel>4</WarningLevel></PropertyGroup></Project>',
    '.targets': '<Project><Target Name="CheckNotes"><Message Text="仅显示"/></Target></Project>',
    '.xaml': '<TextBlock xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation" Text="文档"/>',
    '.qrc': '<RCC><qresource prefix="/sample"><file>preview.qml</file></qresource></RCC>',
    '.ui': ('<ui version="4.0"><class>Preview</class><widget class="QWidget" name="Preview">'
            '<property name="windowTitle"><string>预览</string></property></widget></ui>'),
    '.qml': 'import QtQuick\nRectangle { width: 200; height: 80; color: "wheat" }\n',
    '.patch': 'diff --git a/note.txt b/note.txt\n--- a/note.txt\n+++ b/note.txt\n@@ -1 +1 @@\n-旧\n+新\n',
    '.diff': '--- notes.old\n+++ notes.new\n@@ -1 +1 @@\n-a\n+b\n',
    '.srt': '1\r\n00:00:00,500 --> 00:00:03,500\r\n第一句。\r\n',
    '.vtt': 'WEBVTT\n\n00:00:00.500 --> 00:00:02.500\n下一句。\n',
    '.ass': ('[Script Info]\nTitle: 片头\nScriptType: v4.00+\n[Events]\n'
             'Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'
             'Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,字幕\n'),
    '.ssa': ('[Script Info]\nTitle: 片尾\nScriptType: v4.00\n[Events]\n'
             'Format: Marked, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'
             'Dialogue: Marked=0,0:00:01.00,0:00:04.00,Default,,0,0,0,,结尾\n'),
    '.lrc': '[ti:读书]\n[00:01.00]第一句歌词\n',
}

NAMED_SAMPLES = {
    '.editorconfig': 'root = true\n[*]\ncharset = utf-8\n',
    '.gitignore': '__pycache__/\n*.pyc\n',
    '.gitattributes': '*.sh text eol=lf\n',
    '.dockerignore': '.git\nbuild/\n',
    'Makefile': 'test:\n\t@echo "Checks passed"\n',
    'Dockerfile': 'FROM scratch\nLABEL title="笔记"\n',
    'meson.build': "project('notes', 'cpp')\n",
}


def test_registry_equals_actual_fixtures():
    assert set(TEXT_SAMPLES) == set(viewer_text.TEXT_EXTENSIONS)
    assert set(NAMED_SAMPLES) == set(viewer_text.TEXT_FILENAMES)
    assert len(viewer_text.TEXT_EXTENSIONS) == len(TEXT_SAMPLES) >= 80
    assert len({name.casefold() for name in viewer_text.TEXT_FILENAMES}) == len(NAMED_SAMPLES)


@pytest.mark.parametrize('name,source', [*TEXT_SAMPLES.items(), *NAMED_SAMPLES.items()])
def test_each_registered_text_format_has_an_inert_local_preview(tmp_path, monkeypatch, name, source):
    def must_not_call(*_args, **_kwargs):
        pytest.fail('source preview must not invoke a command or network')

    monkeypatch.setattr(subprocess, 'Popen', must_not_call)
    monkeypatch.setattr(socket, 'socket', must_not_call)
    ext = name in TEXT_SAMPLES
    path = tmp_path / ('中文源文件 🐇' + name.upper() if ext else name.swapcase())
    original = source.encode('utf-8-sig')
    path.write_bytes(original)
    stamp = path.stat().st_mtime_ns
    preview = viewer_text.read_text(path)
    assert preview['encoding'] == 'utf-8' and preview['encodingLabel'] == 'UTF-8 BOM'
    assert not preview['limited'] and not preview['sourceLimited']
    assert path.read_bytes() == original and path.stat().st_mtime_ns == stamp
    assert list(tmp_path.iterdir()) == [path]

    sections = preview['sections']
    if name in ('.csv', '.tsv'):
        assert preview['kind'] == 'table' and len(sections) == 1
        separator = ',' if name == '.csv' else '\t'
        assert sections[0]['rows'][0] == ['名称', '数值']
        assert separator in ''.join(sections[0]['rows'][1])
    else:
        assert preview['kind'] == 'text'
        assert sections[-1]['text'] == source and '原文' in sections[-1]['title']
        if name in ('.md', '.markdown', '.mdown', '.mkd'):
            reading, _raw = sections
            assert 'Markdown 阅读' == reading['title']
            assert reading['outline'][0]['offset'] == 0
            assert 'file:///' not in reading['text']
        elif name == '.json':
            pretty, _raw = sections
            assert '\n' in pretty['text'] and pretty['text'].count('"值"') == 2
            assert '12345678901234567890' in pretty['text'] and '1.25e-08' in pretty['text']
            assert json.loads(pretty['text']) == json.loads(source)
        else:
            assert len(sections) == 1  # HTML semantic projection is a separate dispatcher stage.
