"""Наименьшая разница, которую различит отложенный тест: по разбросу между семействами на dev. До прогона теста."""
import statistics
from collections import defaultdict

from stand.score import ROOT, load

TEST_FAMILIES = 11
Z = 1.96 + 0.84  # двусторонний уровень 5 %, мощность 80 %


def by_family(rows: list[dict], key: str) -> dict[str, float]:
    got = defaultdict(list)
    for r in rows:
        got[r["family"]].append(r[key])
    return {f: statistics.mean(v) for f, v in got.items()}


def main() -> None:
    explicit, agent = (load(ROOT / f"results/dev/{a}-final.jsonl")[1] for a in ("explicit", "agent"))
    for key in ("success", "false_claim", "price_error"):
        a, b = by_family(explicit, key), by_family(agent, key)
        diffs = [a[f] - b[f] for f in a]
        sd = statistics.stdev(diffs)
        print(f"{key}: разница на dev {100 * statistics.mean(diffs):.1f} п. п., разброс между семействами {100 * sd:.1f}, "
              f"наименьшая различимая разница на {TEST_FAMILIES} семействах {100 * Z * sd / TEST_FAMILIES ** 0.5:.1f} п. п.")


if __name__ == "__main__":
    main()
