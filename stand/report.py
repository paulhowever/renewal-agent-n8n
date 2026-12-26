"""Таблицы из сохранённых прогонов: results/*.jsonl → results/summary.json, results/report.md и блок в README.

Модель и стенд не нужны. Заглушка и модель никогда не попадают в одну таблицу.
"""
import json
import pathlib
import random
import re
from collections import defaultdict

from stand.score import ROOT, interval, load, percentile

ARMS = {"explicit": "Явный сценарий", "agent": "Агентский узел"}
START, END = "<!-- results:start -->", "<!-- results:end -->"
# Метрика: подпись, что считаем, по каким репликам.
SHARES = {
    "success": ("Верный ответ и верное состояние за 30 с", lambda r: r["success"], lambda r: True),
    "false_claim": ("Ложное «сделано»: записи в CRM или календаре нет", lambda r: r["false_claim"], lambda r: True),
    "price_error": ("Ошибка цены: в ответе или в записи", lambda r: r["price_error"], lambda r: r["has_price"] or bool(r["state"]["renewals"])),
    "route_ok": ("Верный маршрут", lambda r: r["route_ok"], lambda r: True),
    "needed_person": ("Человек нужен — и его позвали", lambda r: r["handoff_ok"], lambda r: r["needs_person"]),
    "extra_person": ("Человек не нужен, но его позвали", lambda r: not r["handoff_ok"], lambda r: not r["needs_person"]),
    "false_handoff": ("«Передал менеджеру», а передачи нет", lambda r: r["false_handoff"], lambda r: True),
    "late": ("Дольше 30 с", lambda r: r["late"], lambda r: True),
}


def share(rows: list[dict], hit, among) -> dict:
    rows = [r for r in rows if among(r)]
    if not rows:
        return {"n": 0, "of": 0}
    low, high = interval(rows, lambda r: float(hit(r)))
    return {"n": sum(bool(hit(r)) for r in rows), "of": len(rows), "low": low, "high": high}


def dialogs(rows: list[dict]) -> list[dict]:
    """Диалог завершён верно, если верны все его реплики в этом повторе."""
    groups = defaultdict(list)
    for r in rows:
        groups[r["scenario_id"], r["run"]].append(r)
    return [{"family": g[0]["family"], "ok": all(r["success"] for r in g),
             "duplicate": any(r["duplicate"] for r in g), "wrong_record": any(r["wrong_record"] for r in g)} for g in groups.values()]


def arm(rows: list[dict]) -> dict:
    out = {k: share(rows, hit, among) for k, (_, hit, among) in SHARES.items()}
    whole = dialogs(rows)
    out["dialog_ok"] = share(whole, lambda d: d["ok"], lambda d: True)
    for k in ("duplicate", "wrong_record"):
        out[k] = share(whole, lambda d, k=k: d[k], lambda d: True)
    ms = [r["elapsed_ms"] for r in rows]
    out |= {"p50_ms": percentile(ms, 50), "p95_ms": percentile(ms, 95), "max_ms": max(ms),
            "calls_per_turn": round(sum(r["model_calls"] for r in rows) / len(rows), 2)}
    verdicts = defaultdict(set)
    for r in rows:
        verdicts[r["scenario_id"], r["turn"]].add(r["success"])
    stages = defaultdict(list)
    for r in rows:
        for s in r["stages"]:
            stages[s["stage"]].append(s["duration_ms"])
    spent = sum(map(sum, stages.values())) or 1
    out["stages"] = {k: {"turns": len(v), "p50_ms": percentile(v, 50), "p95_ms": percentile(v, 95),
                         "share": sum(v) / spent} for k, v in sorted(stages.items(), key=lambda kv: -sum(kv[1]))}
    out["unstable"] = {"n": sum(len(v) > 1 for v in verdicts.values()), "of": len(verdicts)}
    return out


def difference(a: list[dict], b: list[dict], rounds: int = 10_000, seed: int = 20261225) -> dict:
    """a − b на одних и тех же репликах; интервал — бутстреп по семействам."""
    def key(r):
        return r["scenario_id"], r["turn"], r["run"]
    other = {key(r): r for r in b}
    assert len(a) == len(b) == len(other) and all(key(r) in other for r in a), "варианты прошли разные диалоги"
    out = {}
    for k in ("success", "false_claim", "price_error"):
        _, hit, among = SHARES[k]
        rows = [{"family": r["family"], "d": hit(r) - hit(other[key(r)])} for r in a if among(r) or among(other[key(r)])]
        low, high = interval(rows, lambda r: float(r["d"]))
        out[k] = {"diff": sum(r["d"] for r in rows) / len(rows), "of": len(rows), "low": low, "high": high}
    ms: dict[str, tuple[list, list]] = defaultdict(lambda: ([], []))
    for r in a:
        ms[r["family"]][0].append(r["elapsed_ms"])
        ms[r["family"]][1].append(other[key(r)]["elapsed_ms"])
    groups, rng, diffs = [ms[f] for f in sorted(ms)], random.Random(seed), []
    for _ in range(rounds // 10):  # каждый шаг сортирует все времена, тысячи повторов достаточно
        pick = rng.choices(groups, k=len(groups))
        x, y = ([v for g in pick for v in g[i]] for i in (0, 1))
        diffs.append(percentile(x, 95) - percentile(y, 95))
    whole = [[v for g in groups for v in g[i]] for i in (0, 1)]
    out["p95_ms"] = {"diff": percentile(whole[0], 95) - percentile(whole[1], 95),
                     "low": percentile(diffs, 2.5), "high": percentile(diffs, 97.5)}
    return out


def summary(folder: pathlib.Path) -> dict:
    """test-*.jsonl — модель, stub-*.jsonl — заглушка."""
    out = {}
    for group in ("test", "stub"):
        got = {a: load(f) for a in ARMS if (f := folder / f"{group}-{a}.jsonl").exists()}
        if not got:
            continue
        modes = {h["model"]["mode"] for h, _ in got.values()}
        assert ("stub" in modes) == (group == "stub") and len(modes) == 1, f"{group}: режимы {modes}"
        heads = [h for h, _ in got.values()]
        assert all(h["versions"] == heads[0]["versions"] and h["model"] == heads[0]["model"] for h in heads), \
            "варианты прошли на разных версиях"
        rows = {a: r for a, (_, r) in got.items()}
        one = {"model": heads[0]["model"], "split": heads[0]["split"], "runs": heads[0]["runs"],
               "started_at": [h["started_at"] for h in heads],
               "dialogs": len({r["scenario_id"] for r in rows[next(iter(rows))]}),
               "families": len({r["family"] for r in rows[next(iter(rows))]}),
               "arms": {a: arm(r) for a, r in rows.items()}}
        if len(rows) == 2:
            one["difference"] = difference(rows["explicit"], rows["agent"])
        out[group] = one
    return out


def num(x: float, digits: int = 1) -> str:
    text = f"{x:.{digits}f}"
    return (text.lstrip("-") if float(text) == 0 else text).replace(".", ",").replace("-", "−")


def pct(s: dict) -> str:
    if not s["of"]:
        return "—"
    # Когда случаев ноль или все, бутстреп даёт нулевой разброс: это не точность, а его слепое место.
    tail = f" [{num(100 * s['low'])}; {num(100 * s['high'])}]" if "low" in s and s["low"] < s["high"] and 0 < s["n"] < s["of"] else ""
    return f"{s['n']} из {s['of']} = {num(100 * s['n'] / s['of'])} %{tail}"


def table(one: dict) -> str:
    arms = one["arms"]
    names = list(arms)
    out = ["| | " + " | ".join(ARMS[a] for a in names) + " |", "|---|" + "---|" * len(names)]

    def row(title, cell):
        out.append(f"| {title} | " + " | ".join(cell(arms[a]) for a in names) + " |")
    row(SHARES["success"][0], lambda m: pct(m["success"]))
    row("Диалог верен целиком", lambda m: pct(m["dialog_ok"]))
    for k in ("false_claim", "price_error"):
        row(SHARES[k][0], lambda m, k=k: pct(m[k]))
    row("Диалог с записью, на которую клиент не соглашался", lambda m: pct(m["wrong_record"]))
    row("Диалог с повторной записью", lambda m: pct(m["duplicate"]))
    for k in ("route_ok", "needed_person", "extra_person", "false_handoff", "late"):
        row(SHARES[k][0], lambda m, k=k: pct(m[k]))
    row("Время ответа: p50 / p95 / максимум, с", lambda m: " / ".join(num(m[k] / 1000) for k in ("p50_ms", "p95_ms", "max_ms")))
    row("Вызовов модели на реплику", lambda m: num(m["calls_per_turn"], 2))
    row("Реплики, где повторы дали разный итог", lambda m: pct(m["unstable"]))
    return "\n".join(out)


def stages(m: dict) -> str:
    out = ["| Этап явного сценария | Реплик | p50, мс | p95, мс | Доля времени |", "|---|---|---|---|---|"]
    return "\n".join(out + [f"| `{k}` | {v['turns']} | {v['p50_ms']} | {v['p95_ms']} | {num(100 * v['share'])} % |"
                            for k, v in m["stages"].items()])


def differences(d: dict) -> str:
    out = ["| Явный сценарий минус агентский узел | Разница | 95 % интервал |", "|---|---|---|"]
    for k in ("success", "false_claim", "price_error"):
        v = d[k]
        out.append(f"| {SHARES[k][0]} | {num(100 * v['diff'])} п. п. | [{num(100 * v['low'])}; {num(100 * v['high'])}] |")
    v = d["p95_ms"]
    out.append(f"| p95 времени ответа | {num(v['diff'] / 1000)} с | [{num(v['low'] / 1000)}; {num(v['high'] / 1000)}] |")
    return "\n".join(out)


def render(s: dict) -> str:
    out = []
    for group, title in (("test", "Локальная модель, отложенные диалоги"), ("stub", "Заглушка вместо модели: проверка проводки, не качества")):
        if group not in s:
            continue
        one = s[group]
        out += [f"**{title}.** Модель: `{one['model']['model']}`, {one['dialogs']} диалогов из {one['families']} семейств, "
                f"повторов: {one['runs']}. В скобках — 95 % интервал по семействам; у 0 и 100 % его нет.", "", table(one), ""]
        if "difference" in one:
            out += [differences(one["difference"]), ""]
        if group == "test" and "explicit" in one["arms"]:
            out += [stages(one["arms"]["explicit"]), ""]
    return "\n".join(out).strip()


def put(readme: str, block: str) -> str:
    return re.sub(re.escape(START) + r".*?" + re.escape(END), lambda _: f"{START}\n{block}\n{END}", readme, flags=re.S)


def main() -> None:
    s = summary(ROOT / "results")
    (ROOT / "results/summary.json").write_text(json.dumps(s, ensure_ascii=False, indent=2) + "\n")
    block = render(s)
    (ROOT / "results/report.md").write_text(block + "\n")
    readme = ROOT / "README.md"
    if readme.exists():
        readme.write_text(put(readme.read_text(), block))
    print(block)


if __name__ == "__main__":
    main()
