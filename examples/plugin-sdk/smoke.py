"""Exercise the desktop validation contract through the SDK and run the real worker."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def run():
    here = Path(__file__).resolve().parent
    repo = here.parents[1]
    binary = Path(sys.argv[1]).resolve()
    sample = here.parent / "extensions" / "text-audit.omnora-plugin.json"
    base = json.loads(sample.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="omnora-plugin-sdk-") as temp:
        scratch = Path(temp)
        for field, value in (
            ("api", 2), ("id", "BAD"), ("permissions", ["input.read", "network"]),
            ("steps", [{"tool": "text.clean", "params": {"blank": 1}}]),
            ("steps", [{"tool": "shell.run", "params": {}}]),
        ):
            manifest = copy.deepcopy(base)
            manifest[field] = value
            invalid = scratch / "invalid.omnora-plugin.json"
            invalid.write_text(json.dumps(manifest), encoding="utf-8")
            result = subprocess.run([binary, "graph", invalid], capture_output=True)
            if result.returncode != 1 or not result.stderr or result.stdout:
                raise RuntimeError(f"unexpected validator result for invalid {field}: {result}")
        output = scratch / "fixture-output"
        output.mkdir()
        graph = scratch / "graph.json"
        graph.write_bytes(subprocess.check_output([binary, "graph", sample]))
        result = subprocess.run(
            [sys.executable, "-m", "formabox", "apply-workflow", graph,
             "-i", here / "input.txt", "-o", output],
            cwd=repo, env={**os.environ, "PYTHONPATH": str(repo / "worker")},
            check=True, capture_output=True,
        )
        reply = json.loads(result.stdout.splitlines()[-1])
        files = reply["files"]
        if reply["event"] != "result" or len(files) != 1:
            raise RuntimeError(f"expected a workflow artifact: {reply}")
        report = json.loads(Path(files[0]).read_text(encoding="utf-8"))
        if len(report) != 1 or report[0]["lines"] != 2 or report[0]["whitespace_separated_tokens"] != 2:
            raise RuntimeError(f"unexpected statistics after removing duplicates: {report}")
    print("5 rejected manifests and a real two-step workflow passed.")


if __name__ == "__main__":
    run()
