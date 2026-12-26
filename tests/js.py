"""Выполняет код узла Code тем же текстом, что попадает в n8n."""
import json
import pathlib
import re
import subprocess

SRC = pathlib.Path(__file__).resolve().parents[1] / "workflows" / "src" / "js"
RUNNER = """
const fs = require('fs');
const data = JSON.parse(fs.readFileSync(0, 'utf8'));
const wrap = (j) => ({ first: () => ({ json: j }), last: () => ({ json: j }), item: { json: j }, all: () => [{ json: j }] });
const out = new Function('$input', '$', '$json', data.code)(
  wrap(data.input), (n) => ({ ...wrap(data.nodes[n]), isExecuted: n in data.nodes }), data.input);
process.stdout.write(JSON.stringify(out[0].json));
"""


def source(name: str) -> str:
    text = (SRC / name).read_text()
    return re.sub(r"^//#include (\S+)\n", lambda m: (SRC / m[1]).read_text(), text, flags=re.M)


def run(name: str, input: dict, nodes: dict | None = None) -> dict:
    got = subprocess.run(["node", "-e", RUNNER], text=True, capture_output=True,
                         input=json.dumps({"code": source(name), "input": input, "nodes": nodes or {}}))
    assert got.returncode == 0, got.stderr
    return json.loads(got.stdout)
