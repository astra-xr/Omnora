"""Single-frame image inserts for the PDF workbench's isolated preview."""
import errno
from pathlib import Path

from PIL import Image, ImageOps

FORMATS = ('JPEG', 'PNG', 'WEBP', 'BMP', 'TIFF', 'AVIF', 'ICO')


def white_background(image):
    with image.convert('RGBA') as transparent:
        result = Image.new('RGB', transparent.size, 'white')
        with transparent.getchannel('A') as alpha:
            result.paste(transparent, mask=alpha)
        return result


def staged_thumbnail():
    try:
        with Path('document.image').open('rb') as stream, Image.open(stream, formats=FORMATS) as source:
            if source.width * source.height > 80_000_000:
                return 'too_large'
            if getattr(source, 'n_frames', 1) != 1:
                return 'multiple'
            with ImageOps.exif_transpose(source) as image:
                image.thumbnail((160, 210), Image.Resampling.LANCZOS)
                with white_background(image) as rgb:
                    data = rgb.tobytes()
                    with Path('out/pages.rgb').open('xb') as output:
                        if output.write(data) != len(data):
                            return 'bad_image'
                    return [1, [[0, rgb.width, rgb.height]]]
    except Image.DecompressionBombError:
        return 'too_large'
    except OSError as exc:
        return 'space' if exc.errno == errno.ENOSPC else 'bad_image'
    except (SyntaxError, ValueError, OverflowError, IndexError):
        return 'bad_image'
