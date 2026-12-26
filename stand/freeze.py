"""Заморозка перед отложенной выборкой: модель, промпты и хеши всего, что влияет на ответ."""
import json
from datetime import datetime, timezone

from stand.client import ROOT, Stand
from stand.experiment import conditions


def main() -> None:
    stand = Stand()
    with stand.db("agent") as c:
        prompts = {p["kind"]: p["prompt_version"] for p in
                   c.execute("SELECT kind, prompt_version FROM agent.prompts WHERE active").fetchall()}
    split = json.loads((ROOT / "dialogs/split.json").read_text())
    doc = {"frozen_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "test_families": split["test_families"], "test_families_sha256": split["test_families_sha256"],
           "conditions": conditions(stand, prompts)}
    with (ROOT / "docs/frozen.json").open("x") as f:  # вторая заморозка поверх первой невозможна
        f.write(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
    print("заморожено:", doc["conditions"]["model"])


if __name__ == "__main__":
    main()
