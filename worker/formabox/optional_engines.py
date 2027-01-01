"""Check optional native capabilities without loading a user file or a model."""
import importlib.util

from .core import MissingDependency


def heic_encoder():
    try:
        import pillow_heif
        if pillow_heif.libheif_info().get('HEIF') and callable(pillow_heif.register_heif_opener):
            return pillow_heif.register_heif_opener
    except Exception:
        # An installed extension can still fail when its DLLs cannot be loaded.
        pass
    raise MissingDependency('导出 HEIC 需要 pillow-heif 与可用的 HEVC 编码器，请核对本机编码组件及运行库')


def cpu_runtime(runtime):
    try:
        runtime.disable_telemetry_events()
    except Exception:
        raise MissingDependency('无法关闭 ONNX Runtime 遥测，未启动模型推理；请核对可选运行库版本') from None
    try:
        if 'CPUExecutionProvider' in runtime.get_available_providers():
            return
    except Exception:
        pass
    raise MissingDependency('本机 ONNX Runtime 缺少可用的 CPUExecutionProvider，未启动模型推理')


def available(module):
    try:
        if importlib.util.find_spec(module) is None:
            return False
        if module == 'pillow_heif':
            heic_encoder()
        elif module == 'onnxruntime':
            import onnxruntime
            cpu_runtime(onnxruntime)
        elif module == 'onnx':
            import onnx
            return callable(onnx.load_model_from_string)
        else:
            return False
        return True
    except Exception:
        return False
