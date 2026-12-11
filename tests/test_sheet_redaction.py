import json
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook
from formabox.core import execute


def test_xlsx_preview_and_copy_preserve_formula_unselected_cells_and_original(tmp_path):
    source = tmp_path / '原件.xlsx'
    original = Workbook()
    sheet = original.active
    sheet.title = '目标'
    sheet['A1'] = '秘密在此'
    sheet['A2'] = '=LEN("秘密")'
    sheet['B1'] = '秘密'
    original.create_sheet('其他')['A1'] = '秘密'
    original.save(source)
    before = source.read_bytes()
    output = tmp_path / 'out'
    params = dict(worksheet='目标', columns='A', terms='秘密', numbers=False, preview=True)
    request = dict(tool='privacy.xlsx_text', inputs=[str(source)], output=str(output), params=params)
    result = execute(request, lambda *args, **kwargs: None)
    assert len(result['files']) == 1
    report = Path(result['files'][0]).read_text()
    assert '秘密' not in report
    assert json.loads(report) == dict(preview=True, matches=1, formulas_skipped=1,
                                      rich_text_skipped=0, sample_cells=['A1'])
    params['preview'] = False
    result = execute(request, lambda *args, **kwargs: None)
    target = next(Path(name) for name in result['files'] if name.endswith('.xlsx'))
    copy = load_workbook(target)
    assert copy['目标']['A1'].value == '████在此'
    assert copy['目标']['A2'].value == '=LEN("秘密")'
    assert copy['目标']['A2'].data_type == 'f'
    assert copy['目标']['B1'].value == copy['其他']['A1'].value == '秘密'
    assert source.read_bytes() == before
    params['columns'] = 'XFE'
    with pytest.raises(ValueError):
        execute(request, lambda *args, **kwargs: None)
