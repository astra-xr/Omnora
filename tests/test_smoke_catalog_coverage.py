"""Fail fast in pytest if a new tool never enters the release smoke gate."""
import ast
from pathlib import Path

from formabox.core import TOOLS, register_tools


def test_release_smoke_has_a_case_for_every_registered_tool():
    script = Path(__file__).with_name('smoke_tools.py')
    tree = ast.parse(script.read_text(encoding='utf-8'))
    ids = set()

    def note(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            ids.add(node.value)

    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == 'check' and node.args):
            note(node.args[0])
        elif (isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store)
              and isinstance(node.value, ast.Name) and node.value.id == 'entries'):
            # Explicit optional-engine blocked cases. Dynamic entries[tool]
            # are deliberately not counted as evidence of coverage.
            note(node.slice)

    register_tools()
    missing, stale = set(TOOLS) - ids, ids - set(TOOLS)
    assert not missing and not stale, (
        f'发布冒烟脚本与注册表不同步；缺少: {sorted(missing)}；失效: {sorted(stale)}'
    )
