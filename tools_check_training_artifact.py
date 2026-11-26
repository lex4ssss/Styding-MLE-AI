import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TRAINING = ROOT / "training"
ARTIFACT = ROOT / "ai_engineer_training.html"
MAX_KB = 16 * 1024


def fail(problems):
    for p in problems:
        print("FAIL:", p)
    return 1


def load_sources():
    blocks, questions, sections = [], [], []
    for path in sorted(TRAINING.glob("quiz_*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        blocks += data.get("blocks", [])
        questions += data.get("questions", [])
    for path in sorted(TRAINING.glob("faq_*.json")):
        sections += json.loads(path.read_text(encoding="utf-8")).get("sections", [])
    tracks = json.loads((TRAINING / "tracks.json").read_text(encoding="utf-8"))
    route = json.loads((TRAINING / "route.json").read_text(encoding="utf-8"))
    return blocks, questions, sections, tracks, route


def load_page():
    page = ARTIFACT.read_text(encoding="utf-8")
    head = "const DATA = "
    start = page.find(head)
    if start < 0:
        raise SystemExit("в странице не найден литерал DATA")
    start += len(head)
    end = page.find(";\n</script>", start)
    return page, json.loads(page[start:end])


def main():
    problems = []
    blocks, questions, sections, tracks, route = load_sources()
    page, data = load_page()

    if len(data["quiz"]["blocks"]) != len(blocks):
        problems.append(f"блоков в странице {len(data['quiz']['blocks'])}, в источниках {len(blocks)}")
    if len(data["quiz"]["questions"]) != len(questions):
        problems.append(f"вопросов в странице {len(data['quiz']['questions'])}, в источниках {len(questions)}")
    if len(data["faq"]["sections"]) != len(sections):
        problems.append(f"разделов в странице {len(data['faq']['sections'])}, в источниках {len(sections)}")

    seen = {}
    for q in data["quiz"]["questions"]:
        if len(q["options"]) != 4:
            problems.append(f"не четыре варианта: {q['q'][:60]}")
        if not 0 <= q["correct"] < len(q["options"]):
            problems.append(f"неверный индекс ответа: {q['q'][:60]}")
        if not q.get("why"):
            problems.append(f"нет разбора: {q['q'][:60]}")
        if q["q"] in seen:
            problems.append(f"дубль вопроса: {q['q'][:60]}")
        seen[q["q"]] = True

    ids = {b["id"] for b in data["quiz"]["blocks"]}
    for block_id in sorted(ids):
        if block_id not in tracks["assignment"]:
            problems.append(f"блоку не назначен трек: {block_id}")
        if not any(q["block"] == block_id for q in data["quiz"]["questions"]):
            problems.append(f"блок без вопросов: {block_id}")

    sec_ids = {s["id"] for s in data["faq"]["sections"]}
    for block_id in sorted(ids - sec_ids):
        problems.append(f"блок без раздела справочника: {block_id}")
    for sec_id in sorted(sec_ids - ids):
        problems.append(f"раздел справочника без блока: {sec_id}")

    stages = set(route["stages"])
    steps = []
    for item in blocks + sections:
        for key in ("order", "stage"):
            if not item.get(key):
                problems.append(f"{item['id']}: не задан {key}")
        if item.get("stage") and item["stage"] not in stages:
            problems.append(f"{item['id']}: этап вне route.json — {item['stage']}")
    for b in blocks:
        if not b.get("hint"):
            problems.append(f"блок без подписи маршрута: {b['id']}")
        if b.get("order"):
            steps.append(b["order"])
    if sorted(steps) != list(range(min(steps), min(steps) + len(steps))):
        problems.append(f"шаги маршрута не подряд: {sorted(steps)}")

    for s in data["faq"]["sections"]:
        for key in ("lead", "terms", "pitfalls", "drill"):
            if not s.get(key):
                problems.append(f"раздел {s['id']}: пустое поле {key}")
        for t in s.get("terms", []):
            if not t.get("d") or not t.get("m"):
                problems.append(f"раздел {s['id']}: термин без описания — {t['t']}")
        for r in s.get("resources", []):
            if not re.match(r"^https://", r["u"]):
                problems.append(f"раздел {s['id']}: ссылка не по https — {r['u']}")

    iv = json.loads((TRAINING / "interview.json").read_text(encoding="utf-8"))["items"]
    if len(data.get("interview", {}).get("items", [])) != len(iv):
        problems.append("пунктов собеседования в странице и в источнике разное число")
    seen_iv = set()
    for it in iv:
        if it["id"] in seen_iv:
            problems.append(f"собеседование: дубль id {it['id']}")
        seen_iv.add(it["id"])
        if it["block"] not in ids:
            problems.append(f"собеседование {it['id']}: нет блока {it['block']}")
        if len(it.get("points", [])) < 3 or not it.get("answer"):
            problems.append(f"собеседование {it['id']}: меньше трёх пунктов или нет эталона")
        if it["kind"] == "code" and not (it.get("task") and it.get("solution")):
            problems.append(f"собеседование {it['id']}: задача на код без условия или решения")
    for block_id in sorted(ids - {it["block"] for it in iv}):
        problems.append(f"блок без вопроса для собеседования: {block_id}")

    if "__DATA__" in page:
        problems.append("страница не собрана: остался placeholder __DATA__")
    for token in ('id="app"', 'id="counters"', 'id="tab-today"', "prefers-color-scheme: dark", "prefers-reduced-motion"):
        if token not in page:
            problems.append(f"в странице нет обязательного фрагмента: {token}")

    size_kb = len(page.encode("utf-8")) / 1024
    if size_kb > MAX_KB:
        problems.append(f"страница больше лимита: {round(size_kb, 1)} kb")

    # Офлайн: страница ничего не грузит из сети, шрифты вшиты, файлы для установки согласованы.
    head = page.split("<script>", 1)[0]
    for pattern, what in ((r"<link[^>]+href=\"https?://", "внешний <link>"), (r"<script[^>]+src=", "внешний <script>"),
                          (r"url\(\s*['\"]?https?://", "внешний url() в стилях"), (r"@import", "@import в стилях")):
        if re.search(pattern, head if what != "внешний <script>" else page):
            problems.append(f"страница грузит ресурс из сети ({what}), без сети она сломается")
    if "/*__FONTS__*/" in page or head.count("@font-face") < 7:
        problems.append("шрифты не вшиты в страницу: запусти сборку")
    try:
        manifest = json.loads((ROOT / "manifest.webmanifest").read_text(encoding="utf-8"))
        for icon in manifest["icons"]:
            if not (ROOT / icon["src"]).exists():
                problems.append(f"в манифесте иконка, которой нет: {icon['src']}")
        if not (ROOT / manifest["start_url"]).exists():
            problems.append(f"start_url манифеста указывает на несуществующий файл: {manifest['start_url']}")
    except (OSError, ValueError, KeyError) as e:
        problems.append(f"манифест не читается: {e}")
    sw = (ROOT / "sw.js").read_text(encoding="utf-8") if (ROOT / "sw.js").exists() else ""
    core = re.search(r"const CORE = \[(.*?)\];", sw)
    if not core:
        problems.append("в sw.js нет списка CORE")
    else:
        for name in re.findall(r"\"\./([^\"]+)\"", core.group(1)) + re.findall(r"const PAGE = \"\./([^\"]+)\"", sw):
            if not (ROOT / name).exists():
                problems.append(f"sw.js кэширует файл, которого нет: {name}")

    if problems:
        return fail(problems)

    terms = sum(len(s.get("terms", [])) for s in data["faq"]["sections"])
    skews = []
    for q in data["quiz"]["questions"]:
        lens = [len(o) for o in q["options"]]
        others = [l for i, l in enumerate(lens) if i != q["correct"]]
        avg = sum(others) / len(others)
        skews.append(abs(lens[q["correct"]] - avg) / avg)
    balanced = sum(1 for s in skews if s < 0.2)
    places = [0] * max(len(q["options"]) for q in data["quiz"]["questions"])
    for q in data["quiz"]["questions"]:
        correct_len = len(q["options"][q["correct"]])
        places[sum(1 for i, o in enumerate(q["options"]) if i != q["correct"] and len(o) < correct_len)] += 1
    shares = [round(p / len(skews) * 100) for p in places]
    for q, s in zip(data["quiz"]["questions"], skews):
        if s >= 0.25:
            problems.append(f"верный вариант выдаёт себя длиной ({round(s * 100)}%): {q['q'][:60]}")
    if max(shares) > 35 or min(shares) < 15:
        problems.append(f"место верного варианта по длине перекошено: {'/'.join(map(str, shares))}%")
    for q in data["quiz"]["questions"]:
        if q["why"][:1].islower() or q["why"].startswith("…"):
            problems.append(f"разбор начинается с обрывка: {q['q'][:60]}")
        ex = q.get("ex")
        if ex is None:
            problems.append(f"нет разбора неверных вариантов (поле ex): {q['q'][:60]}")
        else:
            if len(ex) != len(q["options"]) or ex[q["correct"]]:
                problems.append(f"разбор вариантов не по числу вариантов или есть у верного: {q['q'][:60]}")
            for i, e in enumerate(ex):
                if i != q["correct"] and (not e or e[:1].islower() or e[-1:] not in ".!?»)"):
                    problems.append(f"пустой или оборванный разбор варианта {i}: {q['q'][:60]}")
        for text in [q["q"], q["why"], q.get("case", "")] + q["options"] + [e for e in (ex or []) if e]:
            if text.count("(") != text.count(")") or text.count("«") != text.count("»"):
                problems.append(f"незакрытая скобка или кавычка: {text[:60]}")
    if problems:
        return fail(problems)

    print(f"OK · блоков {len(ids)} · вопросов {len(data['quiz']['questions'])} · разделов {len(data['faq']['sections'])} · терминов {terms}")
    print(f"OK · треков {len(tracks['tracks'])} · этапов {len(route['stages'])} · размер {round(size_kb, 1)} kb")
    with_ex = sum(1 for q in data["quiz"]["questions"] if q.get("ex"))
    print(f"разбор неверных вариантов: {with_ex} из {len(data['quiz']['questions'])} вопросов")
    print(f"варианты: перекос длины меньше 20% у {balanced} из {len(skews)}, средний {round(sum(skews) / len(skews) * 100)}%, место верного по длине от короткого к длинному {'/'.join(map(str, shares))}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
