# HEIC export, PDF-to-Word and library validation

## Real iPhone HEIC (opt-in)

The upstream Pillow-Heif repository provides an existing test image, [arrow.heic at fa3f436](https://github.com/bigcat88/pillow_heif/blob/fa3f436057900c424d4dd3aba6a4d8ade2ecc3ce/tests/images/heif_other/arrow.heic). Pillow-Heif's [BSD 3-Clause software notice](https://github.com/bigcat88/pillow_heif/blob/fa3f436057900c424d4dd3aba6a4d8ade2ecc3ce/LICENSE.txt) credits its contributors. We found no fixture-specific rights statement, so no original or derivative is redistributed here. Use the explicitly public upstream testing fixture in-place; the test does not fetch any files or print private metadata. SHA-256: `73f604d7353df4848505a1f45a5517f736857fe047372f95c2f3d671df92c22c`.

```sh
OMNORA_TEST_IPHONE_HEIC=/path/to/arrow.heic PYTHONPATH=worker python -m pytest -q -rs tests/test_heic_export_iphone.py
```

A real HEVC encoder and decoder are required; this was run with pillow-heif 1.9.0/Pillow 12.3.0. Asserts portrait dimensions, original EXIF orientation 6, canonical decoded orientation, no frame loss for this single-frame sample, low decoded RGB error versus correct orientation, a negative upside-down control, and byte-identical source. This is lossy export validation, not an assertion of bitstream, HDR, ICC or auxiliary image preservation.

## Editable Word

```sh
PYTHONPATH=worker python -m pytest -q tests/test_pdf_word_layout.py tests/test_workflow_graph.py -k 'pdf_word or parallel_prose or right_aligned'
```

With table reconstruction enabled, regular two-column prose is emitted as editable paragraphs in column reading order. The geometric table fixture tests left/right alignment and preservation of a sparse middle cell as an editable Word cell. This remains a geometry heuristic for aligned native text, not arbitrary columns, merged cells, OCR tables, or pixel-perfect layout.

## Library scale

```sh
PYTHONPATH=worker python tests/bench_library_search.py
# Using the Qt 6 pkg-config prefix suitable for the machine:
g++ -O2 -std=c++20 -Idesktop tests/bench_library_catalog.cpp desktop/projectcatalog.cpp \
    desktop/taskstore.cpp desktop/committedoutput.cpp $(pkg-config --cflags --libs Qt6Core Qt6Sql) \
    -o /tmp/omnora-bench-catalog
/tmp/omnora-bench-catalog
```

One warm-up, median of seven repeats; ephemeral synthetic data only. Catalog bench opens persisted v3 JSON and filters by a tag (10% of records are tagged); it measures actual Qt C++ code, not full QML display. Search bench generates real empty .txt files, with one match every 500 entries, and uses the native Python worker metadata-search function (not full-text search). At 50k, metadata search correctly reports a partial result after the built-in 20,000-file limit. Timing varies by machine and is diagnostic, not a pass/fail threshold.

Measured on the same Dot Cloud machine (Qt 6.8.2, optimized C++ build, equal fixture sizes before and after changing tag membership checks from list scans to a set):

| Snapshot size | C++ open before → after | C++ tag filter before → after | Metadata search |
|---|---:|---:|---:|
| 10,000 | 35.70 → 20.73 ms | 3.48 → 3.54 ms | 101.35 ms; all 10,000 scanned |
| 50,000 | 407.78 → 135.97 ms | 25.52 → 28.01 ms | 246.30 ms; capped at 20,000 scanned |
