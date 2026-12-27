"""Блоки README вокруг таблиц: главный результат, прогнозы, нагрузка, пример неудачи. Всё из results/*.json(l).

Файл отдельный от report.py: тот входит в хеш заморозки, и после прогона его не меняют.
"""
import json
import pathlib
import re
from collections import defaultdict

from stand.report import ROOT, SHARES, dialogs, main as tables, num, render, summary
from stand.score import interval, load, percentile

MACHINE = "MacBook на Apple M5, 16 ГБ, Ollama"
# Подпись из report.py неточна: метрика считает любую запись, которой нет в эталоне. Файл заморожен, поэтому имя меняем здесь.
OLD_NAME, WRONG = "Диалог с записью, на которую клиент не соглашался", "Диалог с записью, которой не должно быть"
FAILURE = "crm-silent-after-write-01"


def predictions(folder: pathlib.Path, d: dict) -> list[dict]:
    """Прогноз верен, только если весь интервал разницы по предсказанную сторону от нуля. Все четыре: «меньше»."""
    rows = {a: dialogs(load(folder / f"test-{a}.jsonl")[1]) for a in ("explicit", "agent")}
    pairs = [{"family": x["family"], "d": x["wrong_record"] - y["wrong_record"]}
             for x, y in zip(rows["explicit"], rows["agent"], strict=True)]
    assert [x["family"] for x in rows["explicit"]] == [y["family"] for y in rows["agent"]]
    low, high = interval(pairs, lambda r: float(r["d"]))
    wrong = {"diff": sum(p["d"] for p in pairs) / len(pairs), "low": low, "high": high}
    out = [{"name": SHARES[k][0], "scale": 100, "unit": "п. п.", **d[k]} for k in ("false_claim", "price_error")]
    out.append({"name": "p95 времени ответа", "scale": 0.001, "unit": "с", **d["p95_ms"]})
    out.append({"name": f"{WRONG} (прогноз добавлен после dev, до теста)",
                "scale": 100, "unit": "п. п.", **wrong})
    return [p | {"confirmed": p["high"] < 0} for p in out]


def headline(s: dict, preds: list[dict]) -> str:
    one, d = s["test"], s["test"]["difference"]["success"]
    a, b = (one["arms"][k]["success"] for k in ("explicit", "agent"))
    out = [f"На {one['dialogs']} отложенных диалогах ({one['families']} семейств, {one['runs']} повтора) явный сценарий верно "
           f"ответил и верно оставил CRM в **{num(100 * a['n'] / a['of'])} %** реплик, штатный узел AI Agent с той же моделью — "
           f"в **{num(100 * b['n'] / b['of'])} %**. Разница {num(100 * d['diff'])} п. п., 95 % интервал "
           f"от {num(100 * d['low'])} до {num(100 * d['high'])}.", "",
           f"Где измерено: {MACHINE}, `qwen2.5:3b` Q4_K_M, температура 0. Вывод относится к модели такого размера: "
           "`qwen2.5:7b` проверена отдельно, в разделе [«Модель побольше»](#модель-побольше).", "", *predicted(preds)]
    return "\n".join(out)


def predicted(preds: list[dict]) -> list[str]:
    out = ["Прогнозы, записанные до теста. Подтверждён тот, у которого весь интервал ниже нуля:", "",
           "| Явный сценарий минус агентский узел | Разница | 95 % интервал | Прогноз «меньше» |", "|---|---|---|---|"]
    for p in preds:
        diff, low, high = (num(p["scale"] * p[k]) for k in ("diff", "low", "high"))
        out.append(f"| {p['name']} | {diff} {p['unit']} | [{low}; {high}] | {'подтверждён' if p['confirmed'] else 'не подтверждён'} |")
    return out


def gap_change(small: dict, big: dict) -> dict:
    """На сколько разрыв «явный минус агент» на малой модели больше, чем на большой: те же реплики, среднее по повторам."""
    def wins(rows: list[dict]) -> dict:
        turns = defaultdict(list)
        for r in rows:
            turns[r["family"], r["scenario_id"], r["turn"]].append(r["success"])
        return {k: sum(v) / len(v) for k, v in turns.items()}
    e3, a3, e7, a7 = (wins(rows[a]) for rows in (small, big) for a in ("explicit", "agent"))
    assert e3.keys() == a3.keys() == e7.keys() == a7.keys(), "модели прошли разные диалоги"
    rows = [{"family": k[0], "d": (e3[k] - a3[k]) - (e7[k] - a7[k])} for k in e3]
    low, high = interval(rows, lambda r: float(r["d"]))
    return {"diff": sum(r["d"] for r in rows) / len(rows), "low": low, "high": high}


def bigger(folder: pathlib.Path) -> str:
    """Тот же тест на qwen2.5:7b рядом с 3B. Правила чтения ответа — в docs/predictions-7b.md, записаны до прогона."""
    small, big = summary(folder)["test"], summary(folder / "qwen-7b")["test"]
    rows = [{a: load(f / f"test-{a}.jsonl")[1] for a in ("explicit", "agent")} for f in (folder, folder / "qwen-7b")]
    d, change = big["difference"]["success"], gap_change(*rows)

    def points(v: dict) -> str:
        return f"{num(100 * v['diff'])} п. п., 95 % интервал от {num(100 * v['low'])} до {num(100 * v['high'])}"
    a, b = (big["arms"][k]["success"] for k in ("explicit", "agent"))
    note = " (прогноз добавлен после dev, до теста)"  # это про 3B; для 7B все четыре записаны вместе
    preds = [p | {"name": p["name"].removesuffix(note)} for p in predictions(folder / "qwen-7b", big["difference"])]
    arms = [one["arms"][k] for one in (small, big) for k in ("explicit", "agent")]
    out = [f"На тех же {big['dialogs']} диалогах ({big['families']} семейств, повторов: {big['runs']}) с моделью `qwen2.5:7b` явный сценарий "
           f"верен в **{num(100 * a['n'] / a['of'])} %** реплик, штатный узел AI Agent — в **{num(100 * b['n'] / b['of'])} %**. "
           f"Разница {points(d)}.", "",
           f"Разрыв на 3B больше разрыва на 7B на {points(change)}.", "",
           f"Где измерено: {MACHINE}, `qwen2.5:7b` {big['model']['quantization']}, температура 0, окно 8192.", "",
           *predicted(preds), "",
           "| | 3B, явный | 3B, агент | 7B, явный | 7B, агент |", "|---|---|---|---|---|"]
    for name, k in ((SHARES["success"][0], "success"), ("Диалог верен целиком", "dialog_ok"), (SHARES["false_claim"][0], "false_claim"),
                    (SHARES["price_error"][0], "price_error"), (WRONG, "wrong_record"), (SHARES["route_ok"][0], "route_ok"),
                    (SHARES["needed_person"][0], "needed_person"), (SHARES["late"][0], "late")):
        out.append(f"| {name} | " + " | ".join(f"{m[k]['n']} из {m[k]['of']} = {num(100 * m[k]['n'] / m[k]['of'])} %" for m in arms) + " |")
    out.append("| Время ответа: p50 / p95, с | " + " | ".join(f"{num(m['p50_ms'] / 1000)} / {num(m['p95_ms'] / 1000)}" for m in arms) + " |")
    out.append("| Вызовов модели на реплику | " + " | ".join(num(m["calls_per_turn"], 2) for m in arms) + " |")
    return "\n".join(out)


def loads(folder: pathlib.Path) -> str:
    files = sorted(folder.glob("load-local-*.json"), key=lambda f: json.loads(f.read_text())["rate_per_s"])
    out = ["| Новых разговоров в секунду | Разговоров | Реплик | CRM верна | Повторных записей | Дольше 30 с | p50 / p95, с |",
           "|---|---|---|---|---|---|---|"]
    for r in (json.loads(f.read_text()) for f in files):
        assert r["model"]["mode"] == "local", "в таблицу нагрузки попал прогон не на локальной модели"
        out.append(f"| {num(r['rate_per_s'])} | {r['conversations']} | {r['turns']} | {r['crm_right']} из {r['conversations']} | "
                   f"{r['crm_duplicates']} | {r['late']} | {num(r['p50_ms'] / 1000)} / {num(r['p95_ms'] / 1000)} |")
    return "\n".join(out)


def joint(folder: pathlib.Path) -> str:
    """Стенд и отдельный сервер модели. Сравнение с Ollama — только на первых 40 разговорах: расписание у них общее."""
    about = json.loads((folder / "joint/run.json").read_text())
    runs = [json.loads(f.read_text()) for f in sorted((folder / "joint").glob("load-*.json"))]
    assert all(r["model"] == {"ok": True, "mode": "remote", "model": about["model"]} for r in runs)

    def spread(values: list[float]) -> str:
        low, mid, high = sorted(values)
        return f"{num(mid / 1000)} [{num(low / 1000)}; {num(high / 1000)}]"
    out = ["| Новых разговоров в секунду | Повторов × разговоров | CRM верна | Повторных записей | Ошибок модели | p50, с | p95, с |",
           "|---|---|---|---|---|---|---|"]
    for rate in sorted({r["rate_per_s"] for r in runs}):
        same = [r for r in runs if r["rate_per_s"] == rate]
        total = sum(r["conversations"] for r in same)
        bad = sum(n for r in same for status, n in r["model_statuses"].items() if status != "200")
        out.append(f"| {num(rate)} | {len(same)} × {same[0]['conversations']} | {sum(r['crm_right'] for r in same)} из {total} | "
                   f"{sum(r['crm_duplicates'] for r in same)} | {bad} | {spread([r['p50_ms'] for r in same])} | {spread([r['p95_ms'] for r in same])} |")
    ollama = json.loads((folder / "load-local-1.0.json").read_text())
    first = [percentile([t["ms"] for t in r["each_turn"][:ollama["turns"]]], 95) for r in runs if r["rate_per_s"] == 1.0]
    out += ["", f"Медиана трёх повторов, в скобках наименьший и наибольший. На одних и тех же первых {ollama['conversations']} разговорах "
            f"при 1,0 в секунду p95 через Ollama — {num(ollama['p95_ms'] / 1000)} с, через этот сервер — {spread(first)} с.", "",
            f"Из кэша префиксов сервер взял {num(100 * about['cached_tokens_share'])} % токенов запросов "
            f"({about['cached_tokens_source']})."]
    return "\n".join(out)


def failure(folder: pathlib.Path) -> str:
    rows = [r for r in load(folder / "test-explicit.jsonl")[1] if r["scenario_id"] == FAILURE and r["run"] == 1]
    out = ["| Клиент | Бот | Этапы и время, мс |", "|---|---|---|"]
    for r in sorted(rows, key=lambda r: r["turn"]):
        stages = " → ".join(f"`{s['stage']}` {s['duration_ms']}" + (f" ({s['error_code']})" if s["error_code"] else "") for s in r["stages"])
        out.append(f"| {r['text']} | {r['answer']} | {stages} |")
    record = rows[-1]["state"]["renewals"][0]
    out += ["", f"В CRM после диалога: мест — {record['seats']}, месяцев — {record['months']}, сумма — "
            f"{num(float(record['total']), 2)} ₽."]
    return "\n".join(out)


def results(s: dict) -> str:
    return render(s).replace(OLD_NAME, WRONG)


def blocks(folder: pathlib.Path) -> dict[str, str]:
    s = summary(folder)
    return {"results": results(s), "headline": headline(s, predictions(folder, s["test"]["difference"])), "bigger": bigger(folder), "load": loads(folder), "joint": joint(folder), "failure": failure(folder)}


def put(readme: str, name: str, block: str) -> str:
    start, end = f"<!-- {name}:start -->", f"<!-- {name}:end -->"
    assert start in readme and end in readme, f"в README нет места для блока {name}"
    return re.sub(re.escape(start) + r".*?" + re.escape(end), lambda _: f"{start}\n{block}\n{end}", readme, flags=re.S)


if __name__ == "__main__":
    tables()
    page = ROOT / "README.md"
    text = page.read_text()
    for name, block in blocks(ROOT / "results").items():
        text = put(text, name, block)
    page.write_text(text)
    for folder in (ROOT / "results", ROOT / "results/qwen-7b"):
        s = summary(folder)
        (folder / "summary.json").write_text(json.dumps(s, ensure_ascii=False, indent=2) + "\n")
        (folder / "report.md").write_text(results(s) + "\n")
