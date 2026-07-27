"""Собирает questions.json из результатов воркфлоу генерации.

    python tools/bank.py <workflow.output> [<workflow.output> ...]

Файлы применяются по порядку. Форма определяется автоматически:
  {questions:[...]}          — начальный банк (поле verdict: ok/fixed/dropped)
  {repairs:[...], fresh:[…]} — расширение: правка вариантов + новые вопросы

Пересборка идемпотентна: банк каждый раз строится с нуля.
"""
import json, re, sys, os, collections, difflib

DST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "questions.json")

# ---------- разделы ----------
# ponytail: тема -> раздел по первому совпавшему ключу; порядок правил важен
#   ("Ro'za fidyasi" должен попасть в Ro'za раньше, чем в Zakot по слову "fidya")
SECTIONS = [
    ("Ro'za",             ["ro'za", "oy ko'rmak", "i'tikof", "qazo va kafforat", "kafforat"]),
    ("Namoz",             ["namoz", "nomoz", "azon", "iqomat", "raka'at", "jamoat", "imom",
                           "mudrik", "masbuq", "masjid", "sajdai sahv", "sajda", "musofir",
                           "juma", "xutba", "iyd", "takbir", "tarovix", "makruh vaqt",
                           "tasbeh", "zaif kishi", "qibla", "vitr"]),
    ("Tahorat",           ["tahorat", "mas'h", "masx", "g'usl", "suv", "najosat", "najas",
                           "tayammum", "quduq", "istinjo", "tathir", "avrat", "hayz", "nifos"]),
    ("Zakot va sadaqa",   ["zakot", "ushr", "sadaqa", "fitr", "fidya", "nisob", "uzxiya",
                           "qurbonlik", "nazr", "aqiqa"]),
    ("Haj",               ["haj", "ixrom", "muhrim", "madina", "makka", "ka'ba", "tavof",
                           "umra", "arafot", "safar"]),
    ("Janoza va vasiyat", ["vasiyat", "qabr", "mayyit", "janoza", "qasam", "yamin", "ta'ziya",
                           "navxa", "dafn", "kafan"]),
]
DEFAULT_SEC = "Aqida va iymon"

def section(topic):
    t = topic.lower()
    for name, keys in SECTIONS:
        if any(k in t for k in keys):
            return name
    return DEFAULT_SEC

# ---------- чистка пояснений ----------
# агенты иногда вшивают в "why" служебные пометки — ссылки на строки книги и разбор дистракторов
LINEREF = re.compile(r"^(kitobda\s*)?\(?\s*\d[\d\s,/–—-]*(va\s*\d[\d\s,/–—-]*)*-?\s*qator\w*\s*\)?\s*[:,\-–—]*\s*", re.I)
META = re.compile(r"chalg|distraktor|\d+\s*-\s*variant|variant\w*\s+(to'g'ri|matnga|xato)"
                  r"|javob\w*\s+(aynan\s+)?mos|matnga mos|tasdiqlaydi|takrorlaydi"
                  r"|^qolgan\b|^bu\s+savol\b|(birinchi|ikkinchi|uchinchi|to'rtinchi|boshqa)\s+variant", re.I)
SPLIT = re.compile(r'(?:(?<=[.;])|(?<=[.;]")|(?<=[.;]”))\s+|;\s+|\s+[—–]\s+'
                   r'|,\s*(?=\(?\d[\d\s,/-]*-?\s*qator)', re.I)

def apo(s):
    """книга мешает ' ` ʻ ʼ ’ — сводим к одному, иначе поиск и вид страдают"""
    return re.sub(r"[`´ʻʼ‘’]", "'", str(s)).strip()

def clean_why(s):
    keep = []
    for c in SPLIT.split(apo(s)):
        c = LINEREF.sub("", c.strip(), count=1).strip(" ,;")
        if c and not META.search(c):
            keep.append(c)
    s = " ".join(keep).strip(" ;,-–—")
    if s and s[0].islower():
        s = s[0].upper() + s[1:]
    return s if s.endswith((".", "!", "?", '"', "”")) else s + "."

def norm(q):
    return re.sub(r"\W+", " ", apo(q).lower()).strip()

def valid(opts, ans):
    return (len(opts) == 4 and isinstance(ans, int) and 0 <= ans <= 3
            and all(o.strip() for o in opts)
            and len({o.strip().lower() for o in opts}) == 4)

def same_meaning(old, new):
    """Правка длин не должна подменять смысл верного ответа.
    Пересечение слов ловит подмену, difflib — короткие ответы вида
    'Makruh' -> 'Makruhdur', где пересечение слов нулевое, а смысл тот же."""
    a, b = set(re.findall(r"\w+", old.lower())), set(re.findall(r"\w+", new.lower()))
    if len(a & b) / max(1, len(a | b)) >= 0.3:
        return True
    return difflib.SequenceMatcher(None, old.lower(), new.lower()).ratio() >= 0.45

# ---------- сборка ----------
bank, seen, suspect = [], set(), []
stats = collections.Counter()

def add(q):
    opts = [apo(o) for o in q["options"]]
    if not valid(opts, q["answer"]) or norm(q["q"]) in seen:
        stats["skipped"] += 1
        return
    seen.add(norm(q["q"]))
    bank.append({"sec": section(q["topic"]), "topic": apo(q["topic"]), "q": apo(q["q"]),
                 "options": opts, "answer": q["answer"], "why": clean_why(q.get("why", ""))})
    stats["added"] += 1

for path in sys.argv[1:]:
    raw = json.load(open(path, encoding="utf-8"))
    res = raw.get("result", raw)

    for q in res.get("questions", []):            # начальный банк
        if q.get("verdict") != "dropped":
            add(q)

    for r in res.get("repairs", []):              # правка длин по индексу в банке
        i = r.get("i")
        if not isinstance(i, int) or not (0 <= i < len(bank)):
            continue
        opts = [apo(o) for o in r["options"]]
        if not valid(opts, r["answer"]):
            continue
        old, new = bank[i]["options"][bank[i]["answer"]], opts[r["answer"]]
        if not same_meaning(old, new):
            suspect.append((i, old, new))
            continue
        bank[i]["options"], bank[i]["answer"] = opts, r["answer"]
        stats["repaired"] += 1

    for q in res.get("fresh", []):                # новые вопросы
        add(q)

for x in bank:
    assert valid(x["options"], x["answer"]), x
json.dump(bank, open(DST, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

# ---------- отчёт ----------
tell = sum(1 for x in bank if len(x["options"][x["answer"]]) == max(len(o) for o in x["options"]))
wide = sum(1 for x in bank if max(len(o) for o in x["options"]) > 1.4 * min(len(o) for o in x["options"]))
print(f"добавлено {stats['added']}, отброшено {stats['skipped']}, правок длин применено {stats['repaired']}")
for i, o, n in suspect:
    print(f"  ОТКЛОНЕНО #{i}: {o!r} -> {n!r}")
print(f"итого вопросов: {len(bank)}")
print(f"верный вариант самый длинный: {tell}/{len(bank)} ({tell*100//len(bank)}%)  [случайно ~25%]")
print(f"разброс длин >1.4x: {wide}/{len(bank)}")
print("индексы верного:", dict(sorted(collections.Counter(x["answer"] for x in bank).items())))
for s, n in collections.Counter(x["sec"] for x in bank).most_common():
    print(f"  {n:4}  {s}")
