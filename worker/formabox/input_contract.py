"""Explicit path contracts for catalog consumers, not content-validation shortcuts.

Only reviewed tool IDs are listed here. A suffix hint for a content-based
decoder must not block renamed files. The worker still validates actual inputs.
"""
from functools import cache


@cache
def contracts():
    # Delay imports until catalog/preview time: flow_preview also loads during
    # worker startup, before all decorators and engine adapters are available.
    from .datatools import DATA_EXTENSIONS
    from .image_privacy import FORMATS
    from .pdfworkbench import IMAGE_EXTENSIONS
    from .office_batch import PDF_SUFFIXES
    from .split_markdown import EXTENSIONS as MARKDOWN_EXTENSIONS
    from .text_normalize_newlines import EXTENSIONS as NEWLINE_EXTENSIONS

    entries = {}

    def declare(ids, suffixes=(), *, kind='file', strict=True):
        if isinstance(suffixes, str):
            suffixes = suffixes.split()
        for tool in ids.split():
            entries[tool] = dict(kind=kind, suffixes=sorted(suffixes), strict=strict)

    declare('doc.template', kind='none')
    declare('folder.tree_inventory folder.extension_summary folder.file_hash_manifest '
            'file.empty_dirs file.compare folder.sync_plan folder.batch', kind='folder')
    declare('file.hash file.duplicates file.large file.identify file.zip file.classify '
            'file.index file.copy_tree file.zip_handoff', kind='either')
    declare('file.split text.encoding text.clean text.replace text.diff text.stats text.regex text.detect_encoding')
    declare('file.index_search', 'sqlite')
    declare('folder.compare_hash_manifests file.collect_delivery_reports', 'json', strict=False)
    declare('file.verify_zip_handoff', 'zip', strict=False)
    declare('folder.verify_hash_manifest', 'json', kind='either', strict=False)
    entries['folder.verify_hash_manifest']['one_file_one_folder'] = True
    declare('file.join folder.sync_apply', 'json', strict=False)
    declare('pdf.compose', {'pdf'} | {s.lstrip('.') for s in IMAGE_EXTENSIONS})
    declare('pdf.duplex_interleave pdf.split_parity pdf.reverse_pages pdf.insert_separators '
            'pdf.duplicate_page_report pdf.page_labels_index pdf.booklet pdf.split_spread', 'pdf')
    declare('pdf.merge pdf.split pdf.split_groups pdf.select pdf.compress pdf.compress_target '
            'pdf.encrypt pdf.decrypt pdf.text pdf.render pdf.number pdf.watermark pdf.crop pdf.ocr '
            'pdf.scan_library pdf.study_editions pdf.study_split_suggest pdf.study_outline_suggest', 'pdf', strict=False)
    declare('image.privacy_clean', {s.lstrip('.') for s in FORMATS}, kind='either')
    declare('image.tile_join', 'png', strict=False)
    declare('image.convert image.resize image.compress pdf.from_images',
            'bmp gif ico jpeg jpg png tif tiff webp avif heic heif', strict=False)
    declare('doc.markdown', 'md markdown txt')
    declare('doc.split_markdown doc.join_markdown', {s.lstrip('.') for s in MARKDOWN_EXTENSIONS})
    declare('doc.pdf', {s.lstrip('.') for s in PDF_SUFFIXES})
    declare('doc.epub doc.epub_pdf', 'epub')
    declare('doc.sheet_to_word privacy.xlsx_text', 'xlsx')
    declare('privacy.docx_text', 'docx')
    declare('privacy.office_copy', 'docx xlsx pptx')
    declare('text.join_with_index text.extract_lines text.number_lines text.find_context', 'txt')
    declare('text.normalize_newlines', {s.lstrip('.') for s in NEWLINE_EXTENSIONS})
    declare('data.convert data.table', DATA_EXTENSIONS)
    declare('data.json_extract_pointer data.json_compare', 'json')
    declare('data.json data.json_csv', 'json', strict=False)
    declare('data.csv_json', 'csv', strict=False)
    declare('data.csv_compare data.csv_join data.csv_split_rows data.csv_append_rows data.csv_duplicate_keys '
            'data.csv_column_profile data.csv_unpivot data.csv_group', 'csv tsv')
    declare('subtitle.convert subtitle.shift subtitle.transcript subtitle.audit_health subtitle.split_at '
            'subtitle.merge_duplicates subtitle.clip_range subtitle.align_dual subtitle.edit', 'srt vtt')
    declare('subtitle.join_segments', 'srt')
    return entries
