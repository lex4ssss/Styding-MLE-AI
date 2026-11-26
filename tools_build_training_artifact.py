import base64
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TRAINING = ROOT / "training"
FONTS = ROOT / "fonts"
TEMPLATE = ROOT / "template.html"
ARTIFACT = ROOT / "ai_engineer_training.html"

# Шрифты вшиваются в страницу, чтобы она выглядела одинаково без сети.
# Файлы и диапазоны взяты из пакетов @fontsource-variable 5.3.0 (лицензия OFL 1.1, тексты в fonts/).
LATIN = "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD"
CYRILLIC = "U+0301,U+0400-045F,U+0490-0491,U+04B0-04B1,U+2116"
GREEK = "U+0370-0377,U+037A-037F,U+0384-038A,U+038C,U+038E-03A1,U+03A3-03FF"
FONT_FACES = [
    ("Unbounded", "unbounded-cyrillic-wght-normal.woff2", "200 900", CYRILLIC),
    ("Unbounded", "unbounded-latin-wght-normal.woff2", "200 900", LATIN),
    ("Golos Text", "golos-text-cyrillic-wght-normal.woff2", "400 900", CYRILLIC),
    ("Golos Text", "golos-text-latin-wght-normal.woff2", "400 900", LATIN),
    ("JetBrains Mono", "jetbrains-mono-cyrillic-wght-normal.woff2", "100 800", CYRILLIC),
    ("JetBrains Mono", "jetbrains-mono-greek-wght-normal.woff2", "100 800", GREEK),
    ("JetBrains Mono", "jetbrains-mono-latin-wght-normal.woff2", "100 800", LATIN),
]


def font_css():
    rules = ["/* Unbounded, Golos Text, JetBrains Mono: SIL Open Font License 1.1, тексты лицензий в папке fonts репозитория */"]
    for family, name, weight, ranges in FONT_FACES:
        path = FONTS / name
        if not path.exists():
            raise SystemExit(f"нет шрифта: {path}")
        data = base64.b64encode(path.read_bytes()).decode("ascii")
        rules.append(
            f'@font-face{{font-family:"{family}";font-style:normal;font-weight:{weight};font-display:swap;'
            f'src:url(data:font/woff2;base64,{data}) format("woff2");unicode-range:{ranges}}}'
        )
    return "\n".join(rules)

QUIZ_FILES = sorted(p.name for p in TRAINING.glob("quiz_*.json"))
FAQ_FILES = sorted(p.name for p in TRAINING.glob("faq_*.json"))


def load(name):
    path = TRAINING / name
    if not path.exists():
        raise SystemExit(f"нет источника: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def rank(item):
    if "order" not in item:
        raise SystemExit(f"блоку не задан шаг маршрута: {item['id']}")
    return item["order"]


def main():
    blocks, questions, sections = [], [], []
    for name in QUIZ_FILES:
        data = load(name)
        blocks += data.get("blocks", [])
        questions += data.get("questions", [])
    for name in FAQ_FILES:
        sections += load(name).get("sections", [])

    tracks = load("tracks.json")
    library = load("library.json")
    route = load("route.json")
    interview = load("interview.json")

    orphans = sorted({b["id"] for b in blocks} - set(tracks["assignment"]))
    if orphans:
        raise SystemExit(f"блокам не назначен трек в tracks.json: {orphans}")

    known = {b["id"] for b in blocks}
    sec_ids = {s["id"] for s in sections}
    if known != sec_ids:
        raise SystemExit(f"блоки без раздела: {sorted(known - sec_ids)}, разделы без блока: {sorted(sec_ids - known)}")
    stray = sorted(({q["block"] for q in questions} | {i["block"] for i in interview["items"]}) - known)
    if stray:
        raise SystemExit(f"вопросы ссылаются на несуществующие блоки: {stray}")

    blocks.sort(key=rank)
    sections.sort(key=rank)
    tracks["tracks"].sort(key=lambda t: t["order"])

    if not TEMPLATE.exists():
        raise SystemExit(f"нет шаблона: {TEMPLATE}")

    payload = {
        "quiz": {"blocks": blocks, "questions": questions},
        "faq": {"sections": sections},
        "library": library,
        "tracks": tracks,
        "route": route,
        "interview": interview,
    }
    blob = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</script", "<\\/script")
    template = TEMPLATE.read_text(encoding="utf-8")
    if "/*__FONTS__*/" not in template:
        raise SystemExit("в шаблоне нет места для шрифтов: /*__FONTS__*/")
    page = template.replace("/*__FONTS__*/", font_css()).replace("__DATA__", blob)

    previous = ARTIFACT.read_text(encoding="utf-8") if ARTIFACT.exists() else ""
    if page != previous:
        ARTIFACT.write_text(page, encoding="utf-8")

    terms = sum(len(s.get("terms", [])) for s in sections)
    materials = {r["u"] for s in sections for r in s.get("resources", [])}
    materials |= {i["u"] for stage in library.get("roadmap", []) for i in stage["items"]}
    materials |= {i["u"] for g in library.get("catalog", {}).get("groups", []) for i in g["items"]}

    print(f"блоков: {len(blocks)} · вопросов: {len(questions)} · разделов: {len(sections)} · терминов: {terms} · собеседование: {len(interview['items'])}")
    print(f"треков: {len(tracks['tracks'])} · этапов: {len(route['stages'])} · материалов: {len(materials)}")
    print(f"страница: {'перезаписана' if page != previous else 'без изменений'}, {round(len(page.encode('utf-8')) / 1024, 1)} kb")
    return 0


if __name__ == "__main__":
    sys.exit(main())
