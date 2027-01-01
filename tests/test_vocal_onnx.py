import hashlib
import shutil
import struct
import wave

import pytest

from formabox.core import Context
from formabox.vocal_onnx import verified_model, split_vocal, check_onnx


def test_verify_before_parse(tmp_path):
    model = tmp_path/'model.onnx'
    model.write_bytes(b'not a model')
    with pytest.raises(ValueError, match='不匹配'):
        verified_model(model,'a'*64)
    with pytest.raises(ValueError, match='SHA-256'):
        verified_model(model,'')
    assert verified_model(model,hashlib.sha256(b'not a model').hexdigest()) == b'not a model'


@pytest.mark.skipif(not shutil.which('ffmpeg'),reason='needs FFmpeg')
def test_actual_onnx_inference_residual(tmp_path):
    onnx = pytest.importorskip('onnx')
    pytest.importorskip('onnxruntime')
    from onnx import helper as h, TensorProto as T
    # Small generated open fixture, not a trained source-separation model.
    x=h.make_tensor_value_info('wave',T.FLOAT,[1,2,'length'])
    y=h.make_tensor_value_info('vocal',T.FLOAT,[1,2,'length'])
    half=h.make_tensor('half',T.FLOAT,[],[.5])
    g=h.make_graph([h.make_node('Mul',['wave','half'],['vocal'])],'fixture',[x],[y],[half])
    model=h.make_model(g,opset_imports=[h.make_opsetid('',13)],ir_version=9)
    data=model.SerializeToString()
    mp=tmp_path/'fixture.onnx'; mp.write_bytes(data)
    source=tmp_path/'audio.wav'
    with wave.open(str(source),'wb') as f:
        f.setparams((2,2,44100,0,'NONE','not compressed'))
        f.writeframes(struct.pack('<hh',10000,-10000)*50000)
    vocal, music=split_vocal(Context(tmp_path,progress=lambda *a,**k:None),[mp,source],
                             {'sha256':hashlib.sha256(data).hexdigest(),'chunk_seconds':'1'})
    for path in [vocal,music]:
        with wave.open(str(path),'rb') as f:
            assert f.getnframes()==50000
            assert f.readframes(50000)==struct.pack('<hh',5000,-5000)*50000
    assert source.is_file() and mp.read_bytes()==data
    half.data_location=T.EXTERNAL
    model.graph.initializer[0].CopyFrom(half)
    with pytest.raises(ValueError,match='外部数据'):
        check_onnx(onnx,model.SerializeToString())


@pytest.mark.parametrize('mode', ['missing', 'failed', 'ready'])
def test_telemetry_opt_out_precedes_model_and_session(tmp_path, monkeypatch, mode):
    import sys
    from types import SimpleNamespace
    from formabox import vocal_onnx

    seen = []
    def disable():
        seen.append('opt-out')
        if mode == 'failed':
            raise RuntimeError('sensitive test detail')

    def parse(*_):
        seen.append('parse')
        raise ValueError('fixture: stop before loading')

    runtime = SimpleNamespace(get_available_providers=lambda: ['CPUExecutionProvider'])
    if mode != 'missing':
        runtime.disable_telemetry_events = disable
    for module in ('numpy', 'onnx'):
        monkeypatch.setitem(sys.modules, module, SimpleNamespace())
    monkeypatch.setitem(sys.modules, 'onnxruntime', runtime)
    monkeypatch.setattr(vocal_onnx, 'check_onnx', parse)
    model = tmp_path / 'voice.onnx'
    model.write_bytes(b'fixture')
    options = {'sha256': hashlib.sha256(b'fixture').hexdigest(), 'chunk_seconds': '1'}
    error = ValueError if mode == 'ready' else vocal_onnx.MissingDependency
    with pytest.raises(error, match='fixture: stop' if mode == 'ready' else '无法关闭') as info:
        split_vocal(Context(tmp_path), [model, tmp_path / 'sample.wav'], options)
    assert 'sensitive test detail' not in str(info.value)
    assert seen == {'missing': [], 'failed': ['opt-out'], 'ready': ['opt-out', 'parse']}[mode]
