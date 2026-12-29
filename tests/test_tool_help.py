"""Check the embedded help schema against the real worker and page routes."""
from pathlib import Path
import json
import re

import pytest

from formabox.core import TOOLS, register_tools
from formabox.input_contract import contracts


ROOT = Path(__file__).resolve().parents[1]
HELP = ROOT / 'worker' / 'formabox' / 'help'
QML = ROOT / 'desktop' / 'qml'
PAGES = frozenset('page.' + name for name in (
    'feidu lueying zhaixing network image reader pages viewer projects pdf video audio documents data files privacy '
    'home catalog favorites automation history settings flowEditor flowRules flowPreview '
    'library studyArchive studyReview libraryReference results comparison draft engines update '
    'extension nativeExtension presets commandPalette applicationLog singleTaskLog executionLog taskDiagnostics'
).split())


def _object(pairs):
    result = {}
    for name, value in pairs:
        assert name not in result, f'duplicate JSON key {name!r}'
        result[name] = value
    return result


def _text(value, limit):
    assert isinstance(value, str) and 0 < len(value) <= limit and value == value.strip()
    assert not re.search(r'https?://|file:/|[\x00-\x08\x0b-\x1f\u202a-\u202e\u2066-\u2069]', value)
    assert not re.fullmatch(r'(?:待补|待完善|TODO)[。…!！ ]*', value, re.I)


@pytest.fixture(scope='module')
def merged():
    result = {'tools': {}, 'pages': {}}
    for path in sorted((HELP / 'zh-CN').glob('*.json')):
        assert path.stat().st_size < 1024 * 1024
        payload = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=_object)
        assert payload.keys() == result.keys()
        for category, entries in payload.items():
            assert isinstance(entries, dict)
            assert not entries.keys() & result[category].keys()
            result[category].update(entries)
    return result


def _check(guide):
    required = {'summary', 'steps', 'scenarios', 'cautions', 'limits'}
    assert required <= guide.keys() <= required | {'formats', 'tips', 'params'}
    _text(guide['summary'], 160)
    for field in ('steps', 'scenarios', 'cautions', 'limits'):
        values = guide[field]
        assert isinstance(values, list) and ((2 if field == 'steps' else 1) <= len(values) <= 6)
        for value in values:
            _text(value, 360)
    if 'formats' in guide:
        _text(guide['formats'], 500)
    for key, hint in guide.get('tips', {}).items():
        assert re.fullmatch(r'[a-z][a-z0-9_]*', key), key
        _text(hint, 360)


def test_help_has_exactly_one_entry_per_registered_tool(merged):
    register_tools()
    guides = merged['tools']
    assert guides.keys() == TOOLS.keys()
    assert len({g['summary'] for g in guides.values()}) == len(guides)
    for identifier, guide in guides.items():
        try:
            _check(guide)
            assert 'params' not in guide, 'the tool parameters come from the live worker'
            assert guide.get('formats') or contracts().get(identifier)
            spec, _ = TOOLS[identifier]
            fields = {p['key']: p for p in spec['params'] if p['kind'] != 'internal'}
            assert guide.get('tips', {}).keys() == fields.keys()
        except AssertionError as error:
            raise AssertionError(identifier, str(error)) from error


def test_distinct_help_pages_and_coverage(merged):
    assert merged['pages'].keys() == PAGES
    qml = '\n'.join(path.read_text('utf-8') for path in QML.glob('*.qml'))
    routes = {'page.' + key for key in re.findall(r'\{id: "([a-z]+)", label: ',
                  (QML / 'ToolNavigation.js').read_text('utf-8'))}
    bound = set(re.findall(r'"(page\.[A-Za-z]+)"', qml))
    # WorkWindowPage binds the help topic to the selected native registry entry.
    native = (ROOT / 'desktop/workspaces.cpp').read_text('utf8')
    assert '"page." + entry.id' in qml and '"page." + pane.entry.id' in qml
    windows = {'page.' + name for name in re.findall(r'\{"([a-z]+)", "[A-Z][a-z]+", QT_TRANSLATE_NOOP', native)}
    assert windows == {'page.feidu', 'page.lueying', 'page.zhaixing'}
    assert PAGES <= bound | routes | windows, (PAGES - bound - routes - windows)
    for identifier, guide in merged['pages'].items():
        try:
            _check(guide)
            _text(guide.get('formats'), 500)
            for parameter in guide.get('params', []):
                assert parameter.keys() == {'label', 'detail'}
                _text(parameter['label'], 80)
                _text(parameter['detail'], 360)
        except AssertionError as error:
            raise AssertionError(identifier, str(error)) from error


def test_offline_resource_and_package_routes():
    assert 'worker/formabox/help/*/*.json' in (ROOT / 'CMakeLists.txt').read_text('utf-8')
    assert '"help/*/*.json"' in (ROOT / 'worker' / 'pyproject.toml').read_text('utf-8')
    for name in ('ToolHelp.qml', 'ToolHelpButton.qml', 'ToolHelpTip.qml', 'ToolHelpData.js'):
        text = (QML / name).read_text('utf-8')
        assert 'Qt.openUrlExternally' not in text and 'XMLHttpRequest' not in text
