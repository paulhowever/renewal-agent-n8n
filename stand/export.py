"""Выгрузка для второго проекта: запросы к модели, которые сценарий действительно отправил, и эталон отдельно.

python -m stand.export results/a.calls.jsonl [results/b.calls.jsonl …]
python -m stand.export --longest-agent results/test-agent.calls.jsonl
Источник — сохранённый журнал вызовов первого повтора каждого диалога, а не собранные заново промпты.
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]


def lines(path: pathlib.Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def request(call: dict) -> dict:
    body = call["request"]
    out = {"schema_version": "1.0", "scenario_id": call["scenario_id"], "family": call["family"],
           "split": call["split"], "turn": call["turn"], "call": call["call"],
           "request_id": f"{call['request_id']}-{call['call']}", "prompt_version": call["prompt_version"],
           # content = null бывает у вызова инструмента; контракт требует строку.
           "messages": [m | {"content": m.get("content") or ""} for m in body["messages"]],
           "max_tokens": body["max_tokens"], "temperature": body.get("temperature", 0), "load_type": "dialog_replay",
           "model": call["model"], "tokens_in": call["tokens_in"], "tokens_out": call["tokens_out"]}
    return out | {k: body[k] for k in ("response_format", "tools") if body.get(k)}


def export(files: list[pathlib.Path], out: pathlib.Path) -> tuple[int, int]:
    requests = [request(c) for f in files for c in lines(f)]
    ids = [r["request_id"] for r in requests]
    assert requests and len(ids) == len(set(ids)), "пустой журнал или повторный request_id"
    played = {(r["scenario_id"], r["turn"]) for r in requests}
    expected = [e for e in lines(ROOT / "dialogs/expected.jsonl") if (e["scenario_id"], e["turn"]) in played]
    out.mkdir(exist_ok=True)
    for name, rows in (("requests", requests), ("expected", expected)):
        (out / f"{name}.v1.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    return len(requests), len(expected)


def longest(file: pathlib.Path, out: pathlib.Path, count: int = 40) -> tuple[int, int]:
    """Самые длинные запросы агентского узла — отдельным файлом, основная выгрузка не меняется."""
    rows = sorted(map(request, lines(file)), key=lambda r: (-r["tokens_in"], r["request_id"]))[:count]
    (out / "requests.agent-arm.v1.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    return len(rows), rows[0]["tokens_in"]


if __name__ == "__main__":
    if sys.argv[1] == "--longest-agent":
        print("запросов агента: %d, самый длинный: %d токенов" % longest(pathlib.Path(sys.argv[2]), ROOT / "export"))
    else:
        print("запросов: %d, эталонных реплик: %d" % export([pathlib.Path(p) for p in sys.argv[1:]], ROOT / "export"))
