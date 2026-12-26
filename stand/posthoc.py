"""Разбор после теста: один диалог агентского узла при заданном окне модели. В таблицы отчёта не входит.

python -m stand.posthoc meeting-zone-asked-03 --runs 3 --out results/posthoc/имя.json
Заморозку не проверяет намеренно, поэтому пишет только в results/posthoc.
"""
import argparse
import json
import pathlib

from stand.experiment import Runner, weights
from stand.score import ROOT, judge


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("scenario")
    a.add_argument("--runs", type=int, default=3)
    a.add_argument("--out", type=pathlib.Path, required=True)
    args = a.parse_args()
    assert args.out.resolve().parent == ROOT / "results/posthoc", "результаты разбора хранятся отдельно от теста"
    dialog = next(d for d in map(json.loads, (ROOT / "dialogs/dialogs.jsonl").read_text().splitlines()) if d["scenario_id"] == args.scenario)
    expected = {e["turn"]: e for e in map(json.loads, (ROOT / "dialogs/expected.jsonl").read_text().splitlines()) if e["scenario_id"] == args.scenario}
    runner = Runner("agent")
    model = runner.stand.mode()
    turns = []
    for run in range(1, args.runs + 1):
        for sent, row in runner.play(dialog, run):
            verdict = judge(row, expected[row["turn"]])
            turns.append({k: row[k] for k in ("run", "turn", "text", "answer", "route", "state", "elapsed_ms")}
                         | {"success": verdict["success"], "wrong_record": verdict["wrong_record"],
                            "tokens_in": [c["tokens_in"] for c in sent],
                            "tools_called": [t["function"]["name"] for c in sent for m in c["request"]["messages"]
                                             if c is sent[-1] for t in m.get("tool_calls") or ()]})
    with args.out.open("x") as f:
        f.write(json.dumps({"scenario_id": args.scenario, "model": model | weights(model), "turns": turns}, ensure_ascii=False, indent=1) + "\n")
    for t in turns:
        print(t["run"], t["turn"], t["tokens_in"], t["success"], t["tools_called"], "|", (t["answer"] or "").replace("\n", " ")[:200], "|",
              {k: v for k, v in t["state"].items() if v})


if __name__ == "__main__":
    main()
