"""Time both Windows worker requests behind a selected two-file library merge."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from pypdf import PdfWriter
from formabox.pdf_sandbox import packaged_broker


def request(args, data):
    start = time.perf_counter()
    process = subprocess.run([sys.executable, '-B', '-X', 'utf8', '-m', 'formabox', *args],
                             input=json.dumps(data).encode(), capture_output=True, check=True, timeout=180)
    elapsed = time.perf_counter() - start
    print(args[0], round(elapsed, 3), 'seconds', flush=True)
    return json.loads(process.stdout.splitlines()[-1]), elapsed


def main():
    assert packaged_broker()
    with tempfile.TemporaryDirectory(prefix='merge-stages-') as tmp:
        root = Path(tmp)
        docs = {}
        for title, width in [('资料甲.pdf', 222), ('移走的资料丙.pdf', 333)]:
            pdf = PdfWriter()
            pdf.add_blank_page(width, 444)
            source = root / title
            pdf.write(source)
            docs[source] = source.read_bytes()
        target = root / 'merge'
        paths = dict(inputs=list(map(str, docs)), output=str(target))
        step = dict(tool='pdf.merge', params={})
        pre, admission = request(['check-tool-inputs'], dict(**paths, steps=[step]))
        assert not pre['result'].get('error') and not pre['result']['failedInputs']
        assert not target.exists()
        print('preflight deferred', pre['result']['deferred'], flush=True)
        reply, task = request(['run', '--request', '-'], dict(**paths, **step, cancel=str(root/'cancel')))
        output, = reply['files']
        result = Path(output)
        assert result.parent.parent.samefile(target) and result.name == 'merged.pdf'
        with result.open('rb') as f:
            assert f.read(5) == b'%PDF-'
        assert all(doc.read_bytes() == original for doc, original in docs.items())
        total = admission + task
        print('Delivery verified. Combined seconds', round(total, 3), 'desktop limit 20 seconds')
        return 2 if total > 20 else 0


if __name__ == '__main__':
    sys.exit(main())
