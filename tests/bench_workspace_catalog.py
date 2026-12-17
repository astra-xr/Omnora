"""Compare R13 and current compatibility on one catalog, using the real Qt JS runtime."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile


QML = r"""
import QtQuick
import QtTest
import "before.js" as Before
import "after.js" as After
TestCase {
    name: "WorkspaceCatalogBench"
    readonly property var tools: __TOOLS__
    function evaluate(api, inputs) {
        const results = []
        for (const tool of tools)
            results.push(api.compatibility(tool, inputs))
        return results
    }
    function test_catalog() {
        for (const count of [8, 512, 2048]) {
            const rows = []
            for (let i = 0; i < count; ++i)
                rows.push({file:true, directory:false, suffix:"PNG"})
            const summarize = results => results.map(r => [r.state, r.reason, r.indices, r.missingEngines])
            const before = () => evaluate(Before, rows)
            const after = () => evaluate(After, After.inputProfile(rows))
            compare(JSON.stringify(summarize(after())), JSON.stringify(summarize(before())))
            const batch = count === 8 ? 25 : 5
            const measure = (fn, samples) => {
                const start = Date.now()
                let last
                for (let i = 0; i < batch; ++i) last = fn()
                samples.push((Date.now() - start) / batch)
                compare(last.length, tools.length)
            }
            const a = [], b = []
            for (let i = 0; i < 7; ++i) {
                if (i % 2) { measure(after, b); measure(before, a) }
                else { measure(before, a); measure(after, b) }
            }
            const median = values => values.sort((x, y) => x - y)[3]
            console.log("CATALOG_BENCH tools=" + tools.length + " count=" + count +
                        " before_ms=" + median(a) + " after_ms=" + median(b))
        }
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path, help="R13 desktop/qml/AllToolsState.js")
    parser.add_argument("catalog", type=Path, help="UTF-8 output of python -m formabox list --check-engines")
    parser.add_argument("--runner", default="qmltestrunner")
    args = parser.parse_args()
    tools = json.loads(args.catalog.read_text(encoding="utf-8-sig"))
    if not tools or not isinstance(tools, list):
        parser.error("empty or malformed tool catalog")
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        shutil.copyfile(args.baseline, tmp / "before.js")
        shutil.copyfile(Path(__file__).resolve().parents[1] / "desktop/qml/AllToolsState.js", tmp / "after.js")
        test = tmp / "tst_catalog.qml"
        test.write_text(QML.replace("__TOOLS__", json.dumps(tools)), encoding="utf-8")
        subprocess.run([args.runner, "-input", str(test)], check=True)


if __name__ == "__main__":
    main()
