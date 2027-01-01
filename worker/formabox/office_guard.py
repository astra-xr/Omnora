"""Fixed entry point for the packaged document inspectors and PDF renderer."""
import json
from pathlib import Path
import sys


def main(args):
    if args == ['thumbnail', '.image']:
        from .image_thumbnail import staged_thumbnail
        print(json.dumps(staged_thumbnail()))
        return 0
    if len(args) != 2 or args[1] not in ('.docx', '.xlsx', '.pptx', '.odt', '.ods', '.odp', '.pdf'):
        return 2
    operation, suffix = args
    source = Path('document' + suffix)
    if operation == 'reader' and suffix == '.pdf':
        request = json.loads(Path('request.json').read_bytes())
        if request['action'] in ('transform', 'check-transform'):
            import errno
            from .pdf_transform import staged_transform
            try:
                result = staged_transform(request)
            except OSError as exc:
                result = 'space' if exc.errno == errno.ENOSPC else 'invalid'
            except (ValueError, OverflowError, IndexError, KeyError, RecursionError):
                result = 'invalid'
        else:
            from .pdfreader import staged_reader
            result = staged_reader(source, request)
        sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False, allow_nan=False).encode('utf-8'))
        return 0
    if operation == 'raster' and suffix == '.pdf':
        from .pdf_raster import staged_render
        print(json.dumps(staged_render(source)))
        return 0
    from .core import Context
    from .officefiles import inspect_office_input, verify_office_format
    try:
        if operation == 'extract' and suffix in ('.docx', '.xlsx', '.pptx'):
            from .office_extract import extract
            payload = extract(Context(Path.cwd()), source, staged=True)
            sys.stdout.buffer.write(json.dumps(payload, ensure_ascii=False).encode('utf-8'))
            return 0
        if operation == 'inspect' and suffix != '.pdf':
            inspect_office_input(Context(Path.cwd()), source)
        elif operation == 'verify':
            with source.open('rb') as stream:
                verify_office_format(stream, source.stat().st_size, suffix[1:])
        else:
            return 2
    except Exception:
        print('OMNORA_OFFICE_REJECT')
        return 0
    print('OMNORA_OFFICE_OK')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
