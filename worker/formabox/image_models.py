"""Offline foreground segmentation and FSRCNN image upscaling."""
from pathlib import Path
from urllib.request import urlopen

from PIL import Image, ImageChops

from .core import MissingDependency, checked_path, digest, integer, param, tool, truth
from .imageops import each, load
from .studio_speech import model_directory, response_temp


FSRCNN_NAME = 'FSRCNN_x2.pb'
FSRCNN_SHA = '366b33f0084c7b3f2bf6724f0a2c77bca94fcec9d7b6d72389d330073b380d5c'
FSRCNN_URL = ('https://raw.githubusercontent.com/Saafke/FSRCNN_Tensorflow/'
              '6a4812c4ef1c4f5947d79beafa32a05a6eb4a94d/models/FSRCNN_x2.pb')


def opencv_modules():
    try:
        import cv2
        import numpy
    except ImportError as error:
        raise MissingDependency('此工具需要 OpenCV 本地组件') from error
    return cv2, numpy


def fsrcnn_model(ctx, download):
    cache = model_directory()
    model = checked_path(str(cache / FSRCNN_NAME), allow_missing=True)
    if not model.exists():
        if not download:
            raise MissingDependency('缺少 FSRCNN 模型，请勾选首次下载公开模型')
        cache.mkdir(exist_ok=True, parents=True)
        with response_temp(cache) as temporary, urlopen(FSRCNN_URL, timeout=20) as response:
            contents = response.read(64 * 1024 + 1)
            if len(contents) > 64 * 1024:
                raise ValueError('FSRCNN 模型超过大小上限')
            ctx.check()
            temporary.write_bytes(contents)
            if digest(temporary, ctx=ctx) != FSRCNN_SHA:
                raise ValueError('FSRCNN 模型摘要不符')
            temporary.replace(checked_path(str(model), allow_missing=True))
    if not model.is_file() or model.stat().st_size > 64 * 1024 or digest(model, ctx=ctx) != FSRCNN_SHA:
        raise ValueError('FSRCNN 模型摘要不符')
    return model


@tool('image.subject_cutout', '图片', '主体抠图（矩形引导）', [
    param('margin', '四周背景宽度 %', '8', 'number'),
    param('passes', '分割迭代次数', '4', 'number'),
], maximum=12, engines=['OpenCV'],
      description='使用 GrabCut 分离主体与背景。将主体放在图像中央，四周留出背景。')
def subject_cutout(ctx, inputs, params):
    cv2, np = opencv_modules()
    margin = integer(params, 'margin', 1, 35)
    iterations = integer(params, 'passes', 1, 8)

    def convert(path, index):
        with load(path) as source:
            image = source.convert('RGBA')
            if min(image.size) < 16 or image.width * image.height > 36_000_000:
                raise ValueError('主体抠图支持边长至少 16 像素、总像素不超过 3600 万的图片')
            sample = image.copy()
            sample.thumbnail((1400, 1400))
            rgb = np.asarray(sample.convert('RGB'))
            width, height = sample.size
            x, y = max(1, width * margin // 100), max(1, height * margin // 100)
            mask = np.zeros((height, width), np.uint8)
            bg, fg = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
            cv2.grabCut(rgb, mask, (x, y, width-2*x, height-2*y), bg, fg, iterations, cv2.GC_INIT_WITH_RECT)
            visible = (mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD)
            if not visible.any():
                raise ValueError(f'{path.name}：未找到主体，请调整四周背景宽度')
            alpha = Image.fromarray(visible.astype(np.uint8)*255).resize(image.size, Image.Resampling.BILINEAR)
            image.putalpha(ImageChops.multiply(alpha, image.getchannel('A')))
            out = ctx.path(f'{index+1:04d}-{path.stem}-主体.png')
            image.save(out)
            return out
    return each(ctx, inputs, convert)


@tool('image.super_resolution', '图片', 'FSRCNN 2 倍超分辨率', [
    param('download_model', '允许首次下载公开模型', 'false', 'bool'),
], maximum=12, engines=['OpenCV'], description='本地运行 FSRCNN 补充亮度细节，将分辨率放大两倍。')
def super_resolution(ctx, inputs, params):
    cv2, np = opencv_modules()
    model = fsrcnn_model(ctx, truth(params['download_model']))

    def output_size(shape):
        batch, channels, height, width = shape
        return batch, channels // 4, height * 2, width * 2

    class PixelShuffle:
        def __init__(self, options, weights):
            if options.get('block_size') != 2:
                raise ValueError('模型只支持 2 倍重排')

        def getMemoryShapes(self, inputs):
            return [list(output_size(inputs[0]))]

        def forward(self, inputs):
            value, = inputs
            n, c, h, w = value.shape
            shuffled = value.reshape(n, 2, 2, c//4, h, w).transpose(0, 3, 4, 1, 5, 2)
            return [shuffled.reshape(output_size(value.shape))]

    def convert(path, index):
        with load(path) as source:
            if source.width * source.height > 1_200_000:
                raise ValueError('FSRCNN 单张最多处理 120 万像素，请先裁剪或缩小输入')
            rgb = np.asarray(source.convert('RGB'))
            luminance, cr, cb = cv2.split(cv2.cvtColor(rgb, cv2.COLOR_RGB2YCrCb))
            blob = luminance.astype(np.float32)[None, None] / 255
            net.setInput(blob)
            up = net.forward()[0, 0]
            size = (source.width*2, source.height*2)
            if up.shape != size[::-1] or not np.isfinite(up).all():
                raise RuntimeError('FSRCNN 模型输出无效')
            channels = [np.clip(np.rint(up*255), 0, 255).astype(np.uint8),
                        cv2.resize(cr, size, interpolation=cv2.INTER_CUBIC),
                        cv2.resize(cb, size, interpolation=cv2.INTER_CUBIC)]
            result = Image.fromarray(cv2.cvtColor(cv2.merge(channels), cv2.COLOR_YCrCb2RGB))
            if 'A' in source.getbands() or 'transparency' in source.info:
                result.putalpha(source.convert('RGBA').getchannel('A').resize(size, Image.Resampling.LANCZOS))
            out = ctx.path(f'{index+1:04d}-{path.stem}-超分.png')
            result.save(out)
            return out

    cv2.dnn_registerLayer('DepthToSpace', PixelShuffle)
    try:
        model_bytes = np.frombuffer(model.read_bytes(), dtype=np.uint8)
        net = cv2.dnn.readNetFromTensorflow(bufferModel=model_bytes)
        return each(ctx, inputs, convert)
    finally:
        cv2.dnn_unregisterLayer('DepthToSpace')
