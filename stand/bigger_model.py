"""Тот же тест на модели побольше: из условий заморозки меняется только модель.

make freeze-7b      записать модель в docs/frozen-7b.json, один раз и до теста
make experiment-7b  обе сборки на отложенных диалогах, результаты в results/qwen-7b

Сценарии n8n должны быть с версии aab1204, иначе хеши не сойдутся и прогон не начнётся:
git checkout aab1204 -- workflows, а после прогона git checkout HEAD -- workflows.
stand/experiment.py входит в хеш заморозки, поэтому проверка подменяется здесь, а не там.
"""
import json
import sys
from datetime import datetime, timezone

from stand import experiment
from stand.client import ROOT, Stand

FROZEN, NAMED = ROOT / "docs/frozen.json", ROOT / "docs/frozen-7b.json"


def check(now: dict, frozen: dict, named: dict) -> None:
    changed = [k for k in frozen if k != "model" and frozen[k] != now.get(k)]
    if changed:
        sys.exit(f"кроме модели изменилось: {', '.join(changed)}")
    if now["model"] != named:
        sys.exit(f"модель не та, что названа до теста: {now['model']}")


def main() -> None:
    frozen = json.loads(FROZEN.read_text())["conditions"]
    if sys.argv[1:] == ["freeze"]:
        stand = Stand()
        model = stand.mode()
        model |= experiment.weights(model)
        check(experiment.conditions(stand, frozen["prompts"]), frozen, model)
        doc = {"frozen_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "everything_else": "docs/frozen.json", "model": model}
        with NAMED.open("x") as f:
            f.write(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
        print("модель названа:", model)
        return
    experiment.check_frozen = lambda now: check(now, frozen, json.loads(NAMED.read_text())["model"])
    experiment.main()


if __name__ == "__main__":
    main()
