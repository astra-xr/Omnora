import assert from 'node:assert/strict';
import fs from 'node:fs';

const source = fs.readFileSync(new URL('../desktop/qml/ToolNavigation.js', import.meta.url), 'utf8');
const navigation = new Function(source.replace(/^\.pragma library\s*/, '') + `
    return {workspaces, workspace, workspaceCommands, sectionWorkspaces, recommendations,
            toolEntry, toolOperation, toolIcon, imageSuffixes, previewToolIds, recommendationRules};
`)();

const {recommendations, workspace, workspaceCommands, sectionWorkspaces, toolEntry, toolOperation} = navigation;
const ids = [...new Set([...source.matchAll(/"([a-z_]+\.[a-z_]+)"/g)].map(match => match[1]))].reverse();
const tools = ids.map(id => ({id, minimum: 1, maximum: 0, missing_engines: []}));
const pick = (suffixes, count = suffixes.length, catalog = tools) =>
    recommendations(suffixes, count, catalog).map(tool => tool.id);
const manyPdf = ['pdf.merge', 'pdf.scan_library', 'pdf.compose', 'pdf.compress_target', 'pdf.text',
    'pdf.number', 'pdf.watermark', 'pdf.crop', 'pdf.clean_scan', 'pdf.compare', 'pdf.docx',
    'pdf.ocr_layout', 'pdf.text_compare', 'pdf.reverse_pages'];
assert.deepEqual(pick(['pdf']), [...manyPdf.slice(1), 'pdf.split_parity', 'pdf.page_labels_index', 'pdf.insert_separators', 'pdf.duplicate_page_report', 'pdf.booklet', 'pdf.split_spread']);
assert.deepEqual(pick(['pdf', 'pdf']), [...manyPdf, 'pdf.duplex_interleave']);
assert.deepEqual(pick(['pdf', 'png']), ['pdf.compose']);
assert.deepEqual(pick(['gif', 'gif']), ['image.animation', 'image.privacy_clean']);
assert.deepEqual(pick(['tif', 'tiff']).slice(0, 5),
    ['image.compress', 'image.convert', 'pdf.from_images', 'image.privacy_clean', 'image.tiff_pages']);
assert.ok(pick(['png','jpg']).includes('image.contact_sheet'));
assert.deepEqual(pick(['ico']).slice(0, 4), ['image.compress', 'image.convert', 'pdf.from_images', 'image.ocr']);
assert.deepEqual(pick(['srt', 'vtt']), ['subtitle.convert', 'subtitle.shift', 'subtitle.transcript', 'subtitle.edit', 'subtitle.audit_health', 'subtitle.split_at', 'subtitle.merge_duplicates', 'subtitle.clip_range']);
assert.deepEqual(pick(['docx']), ['doc.pdf', 'privacy.docx_text', 'privacy.office_copy']);
assert.deepEqual(pick(['xlsx']), ['doc.pdf', 'doc.sheet_to_word', 'privacy.office_copy']);
assert.deepEqual(pick(['pptx']), ['doc.pdf', 'privacy.office_copy']);
assert.deepEqual(pick(['docx', 'docx']), ['doc.pdf', 'privacy.docx_text']);
assert.deepEqual(pick(['xlsx', 'docx']), ['doc.pdf']);
assert.deepEqual(pick(['zip']), ['file.archive', 'file.unzip', 'file.verify_zip_handoff']);
assert.deepEqual(pick(['zip', 'tgz']), ['file.archive']);
assert.deepEqual(pick(['']), ['folder.batch', 'file.index', 'folder.tree_inventory', 'folder.extension_summary', 'folder.file_hash_manifest']);
assert.deepEqual(pick(['', '']), []);
assert.deepEqual(pick(['', 'json']), ['folder.verify_hash_manifest']);
assert.deepEqual(pick(['json', '']), ['folder.verify_hash_manifest']);
assert.deepEqual(pick(['json', '', '']), []);
assert.deepEqual(pick(['csv', 'csv']), ['data.csv_compare', 'data.csv_join', 'data.csv_append_rows', 'data.convert']);
assert.deepEqual(pick(['csv']), ['data.convert', 'data.csv_split_rows', 'data.csv_duplicate_keys', 'data.csv_column_profile', 'data.csv_unpivot', 'data.csv_group']);
assert.deepEqual(pick(['tsv']), ['data.convert', 'data.csv_split_rows', 'data.csv_duplicate_keys', 'data.csv_column_profile', 'data.csv_unpivot', 'data.csv_group']);
assert.deepEqual(pick(['csv', 'tsv']), ['data.csv_join', 'data.convert']);
assert.deepEqual(pick(['tsv', 'csv']), ['data.csv_join', 'data.convert']);
assert.deepEqual(pick(['tsv', 'tsv']), ['data.csv_join', 'data.convert']);
assert.deepEqual(pick(['csv', 'csv', 'csv']), ['data.csv_append_rows', 'data.convert']);
assert.deepEqual(pick(['txt']), ['text.clean', 'text.encoding', 'text.normalize_newlines', 'text.extract_lines', 'text.number_lines', 'text.find_context']);
assert.deepEqual(pick(['txt', 'txt']), ['text.clean', 'text.encoding', 'text.join_with_index']);
for (const extension of ['md', 'markdown'])
    assert.deepEqual(pick([extension]), ['doc.markdown', 'doc.split_markdown', 'text.normalize_newlines']);
for (const extension of ['mdown', 'mkd']) {
    assert.deepEqual(pick([extension]), ['doc.split_markdown', 'text.normalize_newlines']);
    assert.deepEqual(pick([extension], 2), ['doc.join_markdown']);
}
assert.deepEqual(pick(['markdown', 'md']), ['doc.join_markdown']);
assert.deepEqual(pick(['md', 'markdown', 'mdown', 'mkd']), ['doc.join_markdown']);
assert.deepEqual(pick(['md', 'txt']), []);
assert.deepEqual(pick(['md'], 201, [{id: 'doc.join_markdown', minimum: 2, maximum: 200}]), []);
for (const extension of ['log', 'text']) {
    assert.deepEqual(pick([extension]), ['text.normalize_newlines']);
    assert.deepEqual(pick([extension], 2), []);
}
assert.ok(pick(['png']).includes('image.trim_border'));
assert.ok(pick(['png']).includes('image.palette'));
assert.ok(pick(['png','jpg']).includes('image.pad_canvas'));
assert.ok(pick(['png']).includes('image.tile_split'));
assert.ok(pick(['png','png']).includes('image.tile_join'));
assert.ok(!pick(['png','jpg']).includes('image.tile_join'));
assert.ok(pick(['srt','srt']).includes('subtitle.join_segments'));
assert.ok(!pick(['srt','vtt']).includes('subtitle.join_segments'));
assert.deepEqual(pick(['json']), ['data.convert', 'data.json_extract_pointer']);
assert.deepEqual(pick(['json','json']), ['data.json_compare', 'data.convert']);
assert.deepEqual(pick(['json','yaml']), ['data.convert']);
assert.ok(pick(['png','jpg']).includes('image.resolution_audit'));
assert.deepEqual(pick(['unknown']), []);
assert.deepEqual(pick([]), []);
assert.equal(pick(['m4a']).at(-1), 'audio.tags');
assert.ok(!pick(['m4a', 'm4a']).includes('audio.tags'));
const limited = tools.filter(tool => tool.id !== 'pdf.text').map(tool =>
    tool.id === 'pdf.merge' ? {...tool, missing_engines: ['pypdf']} :
    tool.id === 'pdf.scan_library' ? {...tool, maximum: 1} :
    tool.id === 'pdf.compose' ? {...tool, minimum: 3} : tool);
assert.deepEqual(pick(['pdf', 'pdf'], 2, limited),
    [...manyPdf, 'pdf.duplex_interleave'].filter(id => !['pdf.merge', 'pdf.scan_library', 'pdf.compose', 'pdf.text'].includes(id)));

const commands = workspaceCommands();
assert.deepEqual(commands.map(command => command.id),
    ['image', 'reader', 'pages', 'pdf', 'video', 'audio', 'viewer', 'documents', 'data', 'files', 'privacy', 'projects']);
for (const command of commands) {
    assert.equal(command.kind, 'workspace');
    assert.equal(command.label, workspace(command.id).label);
    assert.ok(command.glyph);
}
assert.deepEqual(sectionWorkspaces('PDF').map(command => command.id), ['pages', 'reader', 'pdf']);
assert.deepEqual(sectionWorkspaces('文件管理').map(command => command.id), ['files', 'projects']);
assert.deepEqual(sectionWorkspaces('办公文档').map(command => command.id), ['documents', 'viewer']);
assert.equal(workspace('viewer').route, 'viewer');
assert.deepEqual(sectionWorkspaces('不存在'), []);
assert.equal(workspace('does-not-exist'), undefined);
assert.ok(workspace('video').tools.includes('subtitle.extract') && workspace('audio').tools.includes('subtitle.extract'));
assert.ok(['folder.verify_hash_manifest', 'folder.compare_hash_manifests', 'file.collect_delivery_reports']
    .every(id => workspace('files').tools.includes(id)));
assert.ok(workspace('data').tools.includes('data.csv_compare'));
assert.ok(workspace('data').tools.includes('data.csv_join'));
assert.ok(workspace('data').tools.includes('data.csv_unpivot'));
assert.ok(workspace('pdf').tools.includes('pdf.booklet'));
assert.ok(workspace('pdf').tools.includes('pdf.split_spread'));
assert.ok(workspace('data').tools.includes('data.csv_group'));
assert.ok(workspace('documents').tools.includes('text.normalize_newlines'));
assert.ok(workspace('documents').tools.includes('doc.split_markdown'));
assert.equal(toolOperation('doc.split_markdown', {}), 'submit');
assert.ok(workspace('documents').tools.includes('doc.join_markdown'));
assert.equal(toolOperation('doc.join_markdown', {}), 'submit');
assert.ok(workspace('data').tools.includes('text.normalize_newlines'));
assert.ok(workspace('audio').tools.includes('subtitle.audit_health'));
assert.equal(toolEntry({id: 'pdf.compose'}), 'pages');
assert.equal(toolEntry({id: 'pdf.compose', missing_engines: ['pypdf']}), 'pagesUnavailable');
assert.equal(toolEntry({id: 'image.privacy_clean'}), 'imagePrivacy');
assert.equal(toolEntry({id: 'image.privacy_clean', missing_engines: ['pillow']}), 'tool');
assert.equal(toolEntry({id: 'text.clean'}), 'tool');
assert.equal(toolOperation('image.privacy_clean', {}), 'imagePrivacy');
assert.equal(toolOperation('file.rename', {}), 'rename');
assert.equal(toolOperation('file.archive', {operation: '创建 ZIP'}), 'submit');
assert.equal(toolOperation('file.archive', {operation: '查看'}), 'studio');
assert.equal(toolOperation('pdf.redact', {}), 'studio');
assert.equal(toolOperation('text.clean', {}), 'submit');

// Compare to the actual previous QML implementation when supplied explicitly.
// This is optional in CI; the fixed expected cases above are always run.
if (process.env.OMNORA_PREVIOUS_MAIN_QML) {
    const old = fs.readFileSync(process.env.OMNORA_PREVIOUS_MAIN_QML, 'utf8');
    const previous = old.slice(old.indexOf('    function recommendationsFor('), old.indexOf('    function openWorkbench('));
    const before = new Function('backend', 'workbenchImages', previous + '\nreturn recommendationsFor;')({
        inputSuffixes: paths => paths, tools
    }, navigation.imageSuffixes());
    const allFormats = [...new Set(navigation.recommendationRules.flatMap(rule => rule.formats).concat('unknown'))];
    const newRecommendations = new Set(['file.verify_zip_handoff', 'data.csv_compare', 'data.csv_join', 'data.csv_unpivot', 'data.csv_group', 'pdf.split_spread', 'subtitle.audit_health', 'image.contact_sheet', 'subtitle.split_at', 'folder.tree_inventory',
        'data.csv_append_rows', 'image.trim_border', 'pdf.duplex_interleave', 'text.join_with_index', 'pdf.split_parity', 'data.csv_split_rows',
        'text.extract_lines', 'image.palette', 'image.resolution_audit', 'text.number_lines', 'text.normalize_newlines', 'doc.split_markdown', 'doc.join_markdown',
        'image.pad_canvas', 'pdf.page_labels_index', 'data.csv_duplicate_keys', 'subtitle.merge_duplicates', 'image.tile_split', 'pdf.reverse_pages',
        'subtitle.clip_range', 'data.csv_column_profile', 'data.json_extract_pointer',
        'image.tile_join', 'subtitle.join_segments', 'pdf.insert_separators', 'data.json_compare', 'folder.extension_summary', 'folder.file_hash_manifest', 'text.find_context', 'pdf.duplicate_page_report']);
    const lookup = suffixes => assert.deepEqual(
        pick(suffixes).filter(id => !newRecommendations.has(id)), Array.from(before(suffixes), tool => tool.id));
    lookup([]);
    for (const a of allFormats) {
        lookup([a]);
        for (const b of allFormats)
            lookup([a, b]);
    }
    console.log(`Matched original generated recommendations in ${1 + allFormats.length + allFormats.length ** 2} cases`);
}
