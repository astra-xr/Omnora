"""Read a staged document. Only extract returns text via a private output stream."""
import json
from pathlib import Path
import sys

from .core import Context
from .officefiles import inspect_office_input, verify_office_format


def main(args):
    if len(args) != 2 or args[1] not in ('.docx', '.xlsx', '.pptx', '.odt', '.ods', '.odp', '.pdf'):
        return 2
    operation, suffix = args
    source = Path('document' + suffix)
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
