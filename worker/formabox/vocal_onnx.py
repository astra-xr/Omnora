"""Opt-in CPU inference for a trusted local waveform ONNX vocal model."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import hmac
import re
import wave

from .core import MissingDependency, integer, param, tool
from .mediaops import ffmpeg_input
from .media_sandbox import run_ffmpeg

MODEL_LIMIT = 256 * 1024**2
SAMPLE_RATE = 44100
MAX_SECONDS = 600


def verified_model(path, digest):
    if not re.fullmatch(r'[0-9a-fA-F]{64}',digest):
        raise ValueError('需要先提供可信发布方公布的模型 SHA-256')
    if not path.is_file() or path.suffix.lower() != '.onnx':
        raise ValueError('请选择本机 ONNX 模型文件')
    with path.open('rb') as source:
        data = source.read(MODEL_LIMIT+1)
    if not data or len(data)>MODEL_LIMIT:
        raise ValueError('模型为空或超过 256 MiB')
    if not hmac.compare_digest(sha256(data).hexdigest(),digest.lower()):
        raise ValueError('模型 SHA-256 不匹配，未加载模型')
    return data


def check_onnx(onnx, data):
    model=onnx.load_model_from_string(data)
    standard={'','ai.onnx'}
    if model.functions or any(x.domain not in standard for x in model.opset_import):
        raise ValueError('仅接受标准 ONNX 算子，禁止自定义操作')
    def tensor(t):
        if t.data_location == onnx.TensorProto.EXTERNAL or t.external_data:
            raise ValueError('模型必须自包含，禁止外部数据')
    def sparse(t):
        tensor(t.values); tensor(t.indices)
    def graph(g):
        for t in g.initializer: tensor(t)
        for t in g.sparse_initializer: sparse(t)
        for node in g.node:
            if node.domain not in standard or node.op_type in {'Loop','Scan','If'}:
                raise ValueError('不支持自定义或控制流算子')
            for a in node.attribute:
                if a.HasField('t'): tensor(a.t)
                if a.HasField('sparse_tensor'): sparse(a.sparse_tensor)
                if a.HasField('g'): graph(a.g)
                for t in a.tensors: tensor(t)
                for t in a.sparse_tensors: sparse(t)
                for child in a.graphs: graph(child)
    graph(model.graph)


@tool('audio.vocal_onnx','音频','本地模型分离人声与伴奏',[
    param('sha256','模型 SHA-256'),
    param('chunk_seconds','模型时窗秒数（动态输入时使用）','6','number'),
],minimum=2,maximum=2,engines=['ffmpeg', 'onnx', 'onnxruntime', 'numpy'],
description='同时选择一份音视频和一份可信、自包含的波形 ONNX 人声模型。校验 SHA-256 后本地 CPU 推理、不下载模型。仅支持 44.1kHz 双声道 [1,2,采样点] 进出模型。')
def split_vocal(ctx, inputs, params):
    models=[p for p in inputs if p.suffix.lower()=='.onnx']
    if len(inputs)!=2 or len(models)!=1:
        raise ValueError('请选择一份音视频和一份 ONNX 人声模型')
    source=next(p for p in inputs if p!=models[0])
    width = integer(params,'chunk_seconds',1,16)*SAMPLE_RATE
    data = verified_model(models[0],params['sha256'])
    ctx.check()
    try:
        import numpy as np
        import onnx
        import onnxruntime as ort
    except ImportError:
        raise MissingDependency('需要本地安装可选 vocal 运行依赖（onnx、onnxruntime、numpy），未发起下载') from None
    # The optional runtime has process-wide telemetry. Do not start a
    # session with model or audio data if its opt-out is unavailable.
    try:
        ort.disable_telemetry_events()
    except Exception:
        raise MissingDependency('无法关闭 ONNX Runtime 遥测，未启动模型推理；请核对可选运行库版本') from None
    check_onnx(onnx,data)
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=2
    opts.inter_op_num_threads=1
    opts.enable_mem_pattern=False
    opts.graph_optimization_level=ort.GraphOptimizationLevel.ORT_DISABLE_ALL
    session=ort.InferenceSession(data,sess_options=opts,providers=['CPUExecutionProvider'])
    if len(session.get_inputs())!=1 or len(session.get_outputs())!=1:
        raise ValueError('模型应只有一个波形输入和一个人声输出')
    shape=session.get_inputs()[0].shape
    if len(shape)!=3 or shape[0] not in (1,None,'batch') or shape[1]!=2 or session.get_inputs()[0].type!='tensor(float)':
        raise ValueError('模型输入必须为 float32 [1,2,N]')
    if isinstance(shape[2],int): width=shape[2]
    if not SAMPLE_RATE//4 <= width <= 16*SAMPLE_RATE:
        raise ValueError('模型时窗须在 0.25–16 秒范围内')
    input_name=session.get_inputs()[0].name
    vocals, music = ctx.path('人声.wav'),ctx.path('伴奏.wav')
    with TemporaryDirectory(prefix='omnora-vocal-') as folder:
        wav = Path(folder)/'input.wav'
        run_ffmpeg(ctx, [*ffmpeg_input(source),'-map','0:a:0','-t',str(MAX_SECONDS+1),'-ar',str(SAMPLE_RATE),
                 '-ac','2','-c:a','pcm_s16le',str(wav)], source=source, target=wav, timeout=120)
        with wave.open(str(wav),'rb') as src, wave.open(str(vocals),'wb') as va, wave.open(str(music),'wb') as ma:
            total=src.getnframes()
            if not 0 < total <= MAX_SECONDS*SAMPLE_RATE:
                raise ValueError('音轨为空或超过十分钟')
            for f in (va,ma): f.setparams((2,2,SAMPLE_RATE,0,'NONE','not compressed'))
            for at in range(0,total,width):
                ctx.tick(at,total,'本地人声分离')
                ns=min(width,total-at)
                pcm=np.frombuffer(src.readframes(ns),dtype='<i2').reshape(-1,2)
                x=np.zeros((1,2,width),dtype=np.float32)
                x[0,:,:ns]=pcm.T/32768.0
                y=session.run(None,{input_name:x})[0]
                if y.shape!=x.shape or y.dtype!=np.float32 or not np.isfinite(y).all():
                    raise ValueError('模型输出不符合有限 float32 [1,2,N] 波形')
                for f,samples in ((va,y),(ma,x-y)):
                    f.writeframesraw(np.rint(np.clip(samples[0,:,:ns].T,-1,32767/32768)*32768).astype('<i2').tobytes())
    return [vocals,music]
