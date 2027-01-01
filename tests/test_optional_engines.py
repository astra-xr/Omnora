import importlib.util
import sys
from types import SimpleNamespace

import pytest

from formabox import optional_engines as probes


@pytest.mark.parametrize('encoder', ['', None, 'x265'])
def test_check_encoder_not_just_import(monkeypatch, encoder):
    module = SimpleNamespace(libheif_info=lambda: {'HEIF': encoder}, register_heif_opener=lambda: None)
    monkeypatch.setitem(sys.modules, 'pillow_heif', module)
    monkeypatch.setattr(importlib.util, 'find_spec', lambda name: object())
    assert probes.available('pillow_heif') is bool(encoder)
    if not encoder:
        with pytest.raises(probes.MissingDependency, match='HEVC'):
            probes.heic_encoder()


def test_broken_heif_dll_is_unavailable(monkeypatch):
    def broken():
        raise OSError('private DLL path')
    monkeypatch.setitem(sys.modules, 'pillow_heif', SimpleNamespace(libheif_info=broken))
    with pytest.raises(probes.MissingDependency, match='HEVC') as error:
        probes.heic_encoder()
    assert 'private' not in str(error.value)


@pytest.mark.parametrize('providers', [[], ['CPUExecutionProvider']])
def test_probe_cpu_and_opt_out_first(monkeypatch, providers):
    seen = []
    def get_providers():
        seen.append('providers')
        return providers
    runtime = SimpleNamespace(disable_telemetry_events=lambda: seen.append('disabled'),
                              get_available_providers=get_providers)
    monkeypatch.setitem(sys.modules, 'onnxruntime', runtime)
    monkeypatch.setattr(importlib.util, 'find_spec', lambda name: object())
    assert probes.available('onnxruntime') is bool(providers)
    assert seen == ['disabled', 'providers']
    if not providers:
        with pytest.raises(probes.MissingDependency, match='CPUExecutionProvider'):
            probes.cpu_runtime(runtime)
