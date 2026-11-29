"""Office formats, local Markdown editing and EPUB reading-order export."""
from html import escape
from html.parser import HTMLParser
import posixpath
import re
from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree
from zipfile import ZipFile

from .core import choice, extended_path, param, tool
from .textops import office_export

OFFICE_GROUPS = {
    'docx': {'doc', 'docx', 'odt', 'rtf'}, 'odt': {'doc', 'docx', 'odt', 'rtf'},
    'xlsx': {'xls', 'xlsx', 'ods'}, 'ods': {'xls', 'xlsx', 'ods'},
    'pptx': {'ppt', 'pptx', 'odp'}, 'odp': {'ppt', 'pptx', 'odp'},
}
MARKDOWN_LIMIT = 250000
TEMPLATES = {
    '项目说明': [('背景', '说明项目要解决的问题。'), ('使用方法', '列出安装和使用步骤。'),
             ('当前进度', '- [ ] 待完成事项'), ('维护记录', '记录版本和变更。')],
    '会议纪要': [('会议信息', '- 时间\n- 地点\n- 参与人'), ('讨论与结论', '记下讨论点和最终决定。'),
             ('待办', '- [ ] 负责人 · 截止时间')],
    '学习笔记': [('知识点', '写下定义、条件和结论。'), ('例题', '记录题目与解法。'),
             ('易错点', '- 易错原因'), ('复习', '- [ ] 下次复习任务')],
}


@tool('doc.office_convert', '文档', 'Office / OpenDocument 批量互转',
      [param('format', '输出格式', 'docx', 'choice', list(OFFICE_GROUPS))], maximum=32, engines=['LibreOffice'],
      description='在文档、表格、演示文稿各自类别内批量转换。')
def convert_office(ctx, inputs, params):
    target = choice(params, 'format', OFFICE_GROUPS)
    for path in inputs:
        if path.suffix.lower().removeprefix('.') not in OFFICE_GROUPS[target]:
            raise ValueError(f'{path.name}: 与 {target.upper()} 不是同一文档类别')
    return office_export(ctx, inputs, target)


def template_text(template, title):
    if not isinstance(title, str) or any(char in title for char in '\r\n\0') or len(title.strip()) > 120:
        raise ValueError('标题最多 120 个字符，使用单行文字')
    return '# ' + (title.strip() or template) + '\n\n' + '\n\n'.join(
        f'## {heading}\n\n{body}' for heading, body in TEMPLATES[template]) + '\n'


@tool('doc.template', '文档', '创建 Markdown 模板',
      [param('template', '模板', '项目说明', 'choice', list(TEMPLATES)), param('title', '标题', '')],
      minimum=0, maximum=1, description='创建项目说明、会议纪要或学习笔记的 Markdown。')
def create_template(ctx, inputs, params):
    text = template_text(choice(params, 'template', TEMPLATES), params['title'])
    output = ctx.path('文档模板.md')
    output.write_text(text, encoding='utf-8')
    return [output]


def markdown_source(inputs, draft):
    if not isinstance(draft, str) or len(draft) > MARKDOWN_LIMIT:
        raise ValueError('编辑器支持最多 25 万字符')
    if draft or not inputs:
        result = draft
    else:
        path = extended_path(inputs[0])
        if path.suffix.lower() not in ('.md', '.markdown', '.txt') or not path.is_file():
            raise ValueError('请选择 Markdown 或 UTF-8 文本文件')
        with path.open('rb') as stream:
            data = stream.read(MARKDOWN_LIMIT * 4 + 1)
        if len(data) > MARKDOWN_LIMIT * 4:
            raise ValueError('Markdown 文件超过大小上限')
        result = data.decode('utf-8-sig')
    if '\0' in result or len(result) > MARKDOWN_LIMIT:
        raise ValueError('Markdown 文本过大或包含空字符')
    return result.replace('\r\n', '\n').replace('\r', '\n')


def inline(text):
    text = escape(text, quote=False)
    pieces = re.split(r'(`[^`]+?`)', text)
    for i, part in enumerate(pieces):
        if i % 2:
            pieces[i] = '<code>' + part[1:-1] + '</code>'
        else:
            part = re.sub(r'\*\*([^*]+)\*\*', r'<strong>\1</strong>', part)
            pieces[i] = re.sub(r'(?<!\*)\*([^*]+)\*(?!\*)', r'<em>\1</em>', part)
    return ''.join(pieces)


def markdown_html(text):
    body = []
    listing = None
    code = None
    for line in text.split('\n'):
        if line.startswith('```'):
            if code is None:
                if listing:
                    body.append(f'</{listing}>')
                    listing = None
                code = []
            else:
                body.append('<pre>' + escape('\n'.join(code)) + '</pre>')
                code = None
            continue
        if code is not None:
            code.append(line)
            continue
        bullet = re.match(r'^\s*([-*+]|\d+\.)\s+(.+)$', line)
        kind = ('ul' if bullet[1] in ('-', '*', '+') else 'ol') if bullet else None
        if listing != kind:
            if listing:
                body.append(f'</{listing}>')
            if kind:
                body.append(f'<{kind}>')
            listing = kind
        heading = re.match(r'^(#{1,6})\s+(.+)$', line)
        if bullet:
            body.append('<li>' + inline(bullet[2]) + '</li>')
        elif heading:
            level = len(heading[1])
            body.append(f'<h{level}>' + inline(heading[2]) + f'</h{level}>')
        elif line.startswith('> '):
            body.append('<blockquote>' + inline(line[2:]) + '</blockquote>')
        elif line.strip():
            body.append('<p>' + inline(line) + '</p>')
    if code is not None:
        body.append('<pre>' + escape('\n'.join(code)) + '</pre>')
    if listing:
        body.append(f'</{listing}>')
    return '\n'.join(body)


@tool('doc.markdown', '文档', 'Markdown 编辑与导出',
      [param('format', '输出格式', 'html', 'choice', ['md', 'html', 'pdf']),
       param('draft', '本次编辑稿', '', 'internal')], minimum=0, maximum=1,
      description='本地编辑、预览和导出。可发送已有 Markdown 或创建新的文档。')
def export_markdown(ctx, inputs, params):
    text = markdown_source(inputs, params['draft'])
    if not text.strip():
        raise ValueError('请输入 Markdown 内容')
    target = choice(params, 'format', ('md', 'html', 'pdf'))
    if target == 'md':
        path = ctx.path('文档.md')
        path.write_text(text, encoding='utf-8')
        return [path]
    path = ctx.path('文档.html')
    path.write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
                    '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">'
                    '<title>Markdown 文档</title><style>body{font:16px system-ui;margin:2rem auto;max-width:56rem;'
                    'padding:0 1rem}pre{background:#eee;padding:1rem;white-space:pre-wrap}</style>'
                    + markdown_html(text), encoding='utf-8')
    if target != 'pdf':
        return [path]
    try:
        return office_export(ctx, [path], 'pdf')
    finally:
        path.unlink(missing_ok=True)


class ChapterText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.fragments = []
        self.title = ''
        self.in_title = False
        self.hidden = []

    def handle_starttag(self, tag, attrs):
        if tag == 'title':
            self.in_title = True
        elif tag in ('head', 'script', 'style'):
            self.hidden.append(tag)
        elif not self.hidden and tag in ('p', 'div', 'li', 'br', 'section', 'h1', 'h2', 'h3', 'blockquote'):
            self.fragments.append('\n')

    def handle_endtag(self, tag):
        if tag == 'title':
            self.in_title = False
        elif self.hidden and self.hidden[-1] == tag:
            self.hidden.pop()

    def handle_data(self, data):
        if self.in_title and not self.title:
            self.title = data.strip()[:160]
        if not self.hidden:
            self.fragments.append(re.sub(r'\s+', ' ', data))


def archive_path(base, value):
    parsed = urlsplit(value)
    path = unquote(parsed.path)
    if parsed.scheme or parsed.netloc or '\\' in path or path.startswith('/') or '\0' in path:
        raise ValueError('EPUB 引用了外部资源或无效路径')
    name = posixpath.normpath(posixpath.join(base, path))
    if name in ('.', '..') or name.startswith('../'):
        raise ValueError('EPUB 路径越出了电子书')
    return name


def epub_member(archive, path, maximum):
    try:
        info = archive.getinfo(path)
    except KeyError:
        raise ValueError(f'EPUB 缺少资源 {path[:100]}') from None
    if info.is_dir() or info.file_size > maximum:
        raise ValueError('EPUB 单个资源超过大小限制')
    return archive.read(info)


def epub_xml(archive, path):
    data = epub_member(archive, path, 1024**2)
    if b'<!doctype' in data.lower() or b'<!entity' in data.lower() or b'\0' in data:
        raise ValueError('EPUB XML 清单格式不受支持')
    return ElementTree.fromstring(data)


def epub_read(ctx, path):
    if path.suffix.lower() != '.epub' or path.stat().st_size > 64 * 1024**2:
        raise ValueError('请选择不超过 64 MiB 的 EPUB')
    chapters = []
    total = 0
    with ZipFile(extended_path(path)) as book:
        if len(book.infolist()) > 10000:
            raise ValueError('EPUB 资源数量超过限制')
        container = epub_xml(book, 'META-INF/container.xml')
        package_info = container.find('.//{*}rootfile')
        if package_info is None:
            raise ValueError('EPUB 缺少书籍清单')
        package_name = archive_path('', package_info.get('full-path', ''))
        package = epub_xml(book, package_name)
        items = {item.get('id'): item.get('href') for item in package.findall('./{*}manifest/{*}item')
                 if item.get('media-type') in ('application/xhtml+xml', 'text/html')}
        spine = package.findall('./{*}spine/{*}itemref')
        if not 1 <= len(spine) <= 300:
            raise ValueError('EPUB 需要有 1–300 个阅读顺序条目')
        base = PurePosixPath(package_name).parent.as_posix()
        for index, reference in enumerate(spine, 1):
            ctx.check()
            title = items.get(reference.get('idref'))
            if not title:
                continue
            name = archive_path(base, title)
            raw = epub_member(book, name, 4 * 1024**2)
            parser = ChapterText()
            parser.feed(raw.decode('utf-8-sig'))
            parser.close()
            text = re.sub(r' *\n *', '\n', ''.join(parser.fragments))
            text = re.sub(r'\n{3,}', '\n\n', text).strip()
            if text:
                total += len(text)
                if total > 1_000_000:
                    raise ValueError('电子书文字超过 100 万字符')
                chapters.append(dict(name=parser.title or f'第 {index} 章', text=text))
    if not chapters:
        raise ValueError('电子书没有可提取的文字')
    return chapters


@tool('doc.epub', '文档', 'EPUB 预览与提取',
      [param('format', '导出格式', 'md', 'choice', ['md', 'txt'])], maximum=1,
      description='按电子书阅读顺序预览章节，导出无 DRM 的 EPUB 文字。')
def export_epub(ctx, inputs, params):
    target = choice(params, 'format', ('md', 'txt'))
    chapters = epub_read(ctx, inputs[0])
    path = ctx.path(f'电子书文字.{target}')
    path.write_text('\n\n'.join((('## ' if target == 'md' else '') + row['name'] + '\n\n' + row['text'])
                                for row in chapters) + '\n', encoding='utf-8')
    return [path]
