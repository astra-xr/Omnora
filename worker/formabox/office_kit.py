"""Run one hidden, read-only UNO conversion with a private LibreOfficeKit profile."""
import ctypes as c
import os
from pathlib import Path
import sys
import threading


FILTERS = {
    'writer': {'.doc', '.docx', '.rtf', '.odt', '.html'},
    'calc': {'.xls', '.xlsx', '.ods'},
    'impress': {'.ppt', '.pptx', '.odp'},
}
EXPORT = {'odt': 'writer8', 'ods': 'calc8', 'odp': 'impress8',
          'docx': 'Office Open XML Text', 'xlsx': 'Calc MS Excel 2007 XML',
          'pptx': 'Impress MS PowerPoint 2007 XML'}


def isolated_runtime(root):
    if os.name != 'nt' or not root.name.startswith('omnora-office-'):
        return False
    expected = root / 'runtime/python.exe'
    launched = Path(sys.executable)
    # An 8.3 alias can name the same file. Compare file identity without
    # opening ancestors, which the AppContainer may not be allowed to read.
    if launched != expected and not launched.samefile(expected):
        return False
    # GetCurrentProcessToken pseudo-handle, TokenIsAppContainer.
    flag, size = c.c_uint32(), c.c_uint32()
    query = c.WinDLL('advapi32').GetTokenInformation
    return bool(query(c.c_void_p(-4), 29, c.byref(flag), c.sizeof(flag), c.byref(size))
                and size.value == c.sizeof(flag) and flag.value == 1)


def save_document(context, source, destination, export_filter):
    import uno

    def prop(name, value):
        item = uno.createUnoStruct('com.sun.star.beans.PropertyValue')
        item.Name = name
        item.Value = value
        return item

    desktop = context.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop', context)
    options = (prop('Hidden', True), prop('ReadOnly', True), prop('Silent', True),
               prop('MacroExecutionMode', uno.Any('short', 0)),  # NEVER_EXECUTE
               prop('UpdateDocMode', uno.Any('short', 0)))       # NO_UPDATE
    doc = desktop.loadComponentFromURL(source.as_uri(), '_blank', 0, options)
    if doc is None:
        return 3
    try:
        doc.storeToURL(destination.as_uri(), (prop('FilterName', export_filter), prop('Overwrite', False)))
    finally:
        doc.close(True)
    return 0


def dispatch(program, source, destination, export_filter):
    """Run on LibreOffice's event thread. Impress can block on a foreign thread."""
    sys.path.insert(0, str(program))
    import uno
    import unohelper
    from com.sun.star.awt import XCallback

    context = uno.getComponentContext()
    dispatcher = context.ServiceManager.createInstanceWithContext('com.sun.star.awt.AsyncCallback', context)
    done = threading.Event()

    class Conversion(unohelper.Base, XCallback):
        status = 3

        def notify(self, data):
            try:
                self.status = save_document(context, source, destination, export_filter)
            except Exception:
                self.status = 3
            finally:
                done.set()

    task = Conversion()
    dispatcher.addCallback(task, None)
    # The supervising worker enforces the per-conversion timeout and cancellation.
    done.wait()
    return task.status


def convert(suffix, target):
    family = next((name for name, types in FILTERS.items() if suffix in types), None)
    if not family or (target != 'pdf' and (target not in EXPORT or '.' + target not in FILTERS[family])):
        return 2
    root = Path.cwd()
    if not isolated_runtime(root):
        return 2
    program = root / 'office/program'
    out = root / 'out'
    profile = (out / 'profile').as_uri()
    with os.add_dll_directory(str(program)):
        # Initialize the native application before importing its Python bridge.
        library = c.CDLL(str(program / 'mergedlo.dll'))
        start = library.libreofficekit_hook_2
        start.argtypes = [c.c_char_p, c.c_char_p]
        start.restype = c.c_void_p
        kit = start(str(program).encode(), profile.encode())
        if not kit:
            return 3
        os.environ['URE_BOOTSTRAP'] = 'vnd.sun.star.pathname:' + str(program / 'fundamental.ini')
        os.environ['UserInstallation'] = profile
        export_filter = family + '_pdf_Export' if target == 'pdf' else EXPORT[target]
        destination = out / ('document.' + target)
        status = dispatch(program, root / ('document' + suffix), destination, export_filter)
        if suffix == '.html' and status == 0 and destination.stat().st_size:
            # Windows HTML filter blocks during DLL detach even after storeToURL
            # and close(True) returned. Exit only this single-use process. The
            # parent still requires independent validation before publishing.
            c.windll.kernel32.TerminateProcess(c.c_void_p(-1), 0)
            return 3
        return status


if __name__ == '__main__':
    try:
        status = convert(*sys.argv[1:])
    except Exception:
        status = 3
    sys.exit(status)
