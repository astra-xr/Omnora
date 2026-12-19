"""Run python scripts/build_tool_docs.py [--check] from a source checkout."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def cell(value):
    return " ".join(value.split()).replace("|", r"\|").replace("<", "&lt;")


def render():
    tools = read(ROOT / "docs/tools-manifest.json")
    entries = {}
    for path in sorted((ROOT / "worker/formabox/help/zh-CN").glob("*.json")):
        items = read(path).get("tools", {})
        if entries.keys() & items.keys():
            raise ValueError(f"Duplicate help entries in {path}")
        entries.update(items)
    if len(tools) != len(entries) or {t["id"] for t in tools} != entries.keys():
        raise ValueError("Check tool IDs against Chinese help")
    groups = {}
    for tool in tools:
        groups.setdefault(tool["category"], []).append(tool)
    lines = [f"# 万象工具目录 · {len(tools)} 项", "",
             "[用户手册](../user/README.md) · [查看器格式](../user/viewer.md) · [可选组件](../user/faq.md)", "",
             "按 Ctrl+K 搜索工具名。在工具页按 F1 查看步骤、参数和限制。部分工具需要额外组件或模型。", "",
             " · ".join(f"[{k}（{len(v)}）](#{k.lower()})" for k, v in groups.items()), ""]
    for category, rows in groups.items():
        lines.extend([f"## {category}", "", "| 工具 | 用途 | 输入与输出 |", "| --- | --- | --- |"])
        for tool in rows:
            info = entries[tool["id"]]
            lines.append("| " + " | ".join(map(cell, [tool["label"], info["summary"], info["formats"]])) + " |")
        lines.append("")
    lines.append("本页由 [工具清单](../tools-manifest.json) 和中文离线帮助生成。更新后运行 `python scripts/build_tool_docs.py`。")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    dest = ROOT / "docs/features/README.md"
    content = render()
    if parser.parse_args().check:
        if not dest.exists() or dest.read_text(encoding="utf-8") != content:
            raise SystemExit("Regenerate docs/features/README.md")
    else:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8", newline="\n")
