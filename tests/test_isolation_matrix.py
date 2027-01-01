from scripts import build_isolation_matrix as matrix


def test_registry_links_and_worker_boundaries():
    rendered = matrix.render()
    rows = [line.split('|') for line in rendered.splitlines() if '#L' in line]
    assert len(rows) == 185
    assert all((matrix.ROOT / row[5].split('](../../')[1].split('#L')[0]).is_file() for row in rows)
    tools = {row[1]: row[2:4] for row in rows}
    assert len(tools) == 185
    assert tools['pdf.render'] == ['A · PDF 逐文档', 'A · PDF 页数']
    assert tools['pdf.compose'][0] == 'W'
    assert tools['image.ocr'][0] == 'W + A · tesseract'
    assert tools['file.archive'][0] == 'W'
    assert tools['privacy.office_copy'][0] == 'W + A · Office 正文提取'


def test_matrix_rejects_manifest_drift(monkeypatch):
    import pytest
    monkeypatch.setattr(matrix, 'implementations', lambda: {})
    with pytest.raises(ValueError, match='不一致'):
        matrix.render()
