# Reproduce the independent image-privacy samples

Install the worker's test dependencies and run from the repository root:

```sh
PYTHONPATH=worker python -m pytest -q tests/test_image_privacy.py tests/test_image_privacy_encoder_samples.py
```

The tests generate their own image patterns. A recent FFmpeg with the AVIF muxer and `libaom-av1` or `librav1e` is needed to exercise the corresponding encoder. The AVIF tests compare each AV1 item's bytes and the exact decoded pixels; existing Pillow fixtures independently cover alpha, color profiles and metadata. BigTIFF and CCITT Group 4 are **refusal** fixtures, not newly supported rewrites. AVIF and Group 4 need the relevant Pillow codecs.

## Optional true camera MakerNote

The network is not accessed by pytest. To run this optional test, manually obtain the following original test fixture in a separate directory, verify the SHA-256, and pass the path as `OMNORA_TEST_FUJIFILM_EXIF_SAMPLE`. Do not commit the image or print its original metadata. Neither the source image nor its cleaned derivative is part of this project.

- [Pinned test fixture at ianare/exif-samples](https://github.com/ianare/exif-samples/blob/5332a9cf0220e9c6c93f88a187daa90808051e10/jpg/Fujifilm_FinePix6900ZOOM.jpg)
- SHA-256: `40afc753b4e83d72cfa1080ae7a10310e0fcbb9e4f6ebdf32c7b2f1553c83fe3`
- Photograph: *Hylidae cinerea*, Ianaré Sévi, [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/), [Wikimedia Commons source](https://commons.wikimedia.org/wiki/File:Hylidae_cinerea.JPG). The test repository credits the Commons photograph in its [image index](https://github.com/ianare/exif-samples/blob/5332a9cf0220e9c6c93f88a187daa90808051e10/jpg/README) and documents resizing the image for metadata testing. The sample contains an actual Fujifilm MakerNote, not hand-authored stand-in metadata.
