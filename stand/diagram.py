"""Рисует docs/workflows.md из самих файлов workflows/*.json: схема не может отстать от сценария."""
import json

from stand.client import ROOT

SHAPE = {"if": ("{", "}"), "switch": ("{", "}"), "webhook": ("([", "])"), "executeWorkflowTrigger": ("([", "])"),
         "errorTrigger": ("([", "])"), "respondToWebhook": ("([", "])"), "postgres": ("[(", ")]"),
         "postgresTool": ("[(", ")]"), "executeWorkflow": ("[[", "]]")}


def flow(doc: dict) -> str:
    ids = {n["name"]: f"n{i}" for i, n in enumerate(doc["nodes"])}
    out = ["flowchart LR"]
    for n in doc["nodes"]:
        a, b = SHAPE.get(n["type"].split(".")[-1], ("[", "]"))
        out.append(f'  {ids[n["name"]]}{a}"{n["name"]}"{b}')
    for src, kinds in doc["connections"].items():
        node = next(n for n in doc["nodes"] if n["name"] == src)
        rules = [r["outputKey"] for r in node["parameters"].get("rules", {}).get("values", [])]
        labels = ["да", "нет"] if node["type"].endswith(".if") else rules
        for kind, slots in kinds.items():
            for i, targets in enumerate(slots):
                for t in targets:
                    label = f"|{labels[i]}|" if i < len(labels) else ""
                    arrow = "-->" if kind == "main" else "-.->"
                    out.append(f"  {ids[src]} {arrow}{label} {ids[t['node']]}")
    return "\n".join(out)


def page() -> str:
    parts = ["# Схемы сценариев", "", "Собрано из `workflows/*.json` командой `make diagram`; руками не править.",
             "Цилиндр — запрос к PostgreSQL, двойная рамка — вызов другого сценария, ромб — решение кода."]
    for f in sorted((ROOT / "workflows").glob("*.json"), key=lambda p: json.loads(p.read_text())["name"]):
        doc = json.loads(f.read_text())
        parts += ["", f"## {doc['name']}", "", f"`workflows/{f.name}`", "", "```mermaid", flow(doc), "```"]
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    (ROOT / "docs/workflows.md").write_text(page())
