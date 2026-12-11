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
    'pdf.ocr_layout', 'pdf.text_compare'];
assert.deepEqual(pick(['pdf']), manyPdf.slice(1));
assert.deepEqual(pick(['pdf', 'pdf']), manyPdf);
assert.deepEqual(pick(['pdf', 'png']), ['pdf.compose']);
assert.deepEqual(pick(['gif', 'gif']), ['image.animation', 'image.privacy_clean']);
assert.deepEqual(pick(['tif', 'tiff']).slice(0, 5),
    ['image.compress', 'image.convert', 'pdf.from_images', 'image.privacy_clean', 'image.tiff_pages']);
assert.deepEqual(pick(['ico']).slice(0, 4), ['image.compress', 'image.convert', 'pdf.from_images', 'image.ocr']);
assert.deepEqual(pick(['srt', 'vtt']), ['subtitle.convert', 'subtitle.shift', 'subtitle.transcript', 'subtitle.edit']);
assert.deepEqual(pick(['docx']), ['doc.pdf', 'privacy.docx_text']);
assert.deepEqual(pick(['xlsx']), ['doc.pdf', 'doc.sheet_to_word']);
assert.deepEqual(pick(['xlsx', 'docx']), ['doc.pdf']);
assert.deepEqual(pick(['zip']), ['file.archive', 'file.unzip']);
assert.deepEqual(pick(['zip', 'tgz']), ['file.archive']);
assert.deepEqual(pick(['']), ['folder.batch', 'file.index']);
assert.deepEqual(pick(['', '']), []);
assert.deepEqual(pick(['txt']), ['text.clean', 'text.encoding']);
assert.deepEqual(pick(['unknown']), []);
assert.deepEqual(pick([]), []);
assert.equal(pick(['m4a']).at(-1), 'audio.tags');
assert.ok(!pick(['m4a', 'm4a']).includes('audio.tags'));
const limited = tools.filter(tool => tool.id !== 'pdf.text').map(tool =>
    tool.id === 'pdf.merge' ? {...tool, missing_engines: ['pypdf']} :
    tool.id === 'pdf.scan_library' ? {...tool, maximum: 1} :
    tool.id === 'pdf.compose' ? {...tool, minimum: 3} : tool);
assert.deepEqual(pick(['pdf', 'pdf'], 2, limited),
    manyPdf.filter(id => !['pdf.merge', 'pdf.scan_library', 'pdf.compose', 'pdf.text'].includes(id)));

const commands = workspaceCommands();
assert.deepEqual(commands.map(command => command.id),
    ['image', 'reader', 'pages', 'pdf', 'video', 'audio', 'documents', 'data', 'files', 'privacy', 'projects']);
for (const command of commands) {
    assert.equal(command.kind, 'workspace');
    assert.equal(command.label, workspace(command.id).label);
    assert.ok(command.glyph);
}
assert.deepEqual(sectionWorkspaces('PDF').map(command => command.id), ['pages', 'reader', 'pdf']);
assert.deepEqual(sectionWorkspaces('文件管理').map(command => command.id), ['files', 'projects']);
assert.deepEqual(sectionWorkspaces('不存在'), []);
assert.equal(workspace('does-not-exist'), undefined);
assert.ok(workspace('video').tools.includes('subtitle.extract') && workspace('audio').tools.includes('subtitle.extract'));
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
    const lookup = suffixes => assert.deepEqual(pick(suffixes), Array.from(before(suffixes), tool => tool.id));
    lookup([]);
    for (const a of allFormats) {
        lookup([a]);
        for (const b of allFormats)
            lookup([a, b]);
    }
    console.log(`Matched original generated recommendations in ${1 + allFormats.length + allFormats.length ** 2} cases`);
}
