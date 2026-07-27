"""Достаёт текст из PDF книги и чинит страничные швы.

    python tools/extract.py "Ibodati Islomiya.pdf" book.txt

pdftotext раскладывает номера страниц отдельными строками прямо посреди абзаца,
разрывая фразы (в исходной книге таких швов 215, из них 65 режут предложение).
Без этой чистки генератор вопросов спотыкается на обрывках.

pdftotext идёт в комплекте с Git for Windows:
  C:\\Program Files\\Git\\mingw64\\bin\\pdftotext.exe
"""
import re, subprocess, sys, os, shutil

PDFTOTEXT = shutil.which("pdftotext") or r"C:\Program Files\Git\mingw64\bin\pdftotext.exe"

def extract(pdf, out):
    if not os.path.exists(PDFTOTEXT):
        sys.exit(f"pdftotext не найден: {PDFTOTEXT}")
    subprocess.run([PDFTOTEXT, "-enc", "UTF-8", pdf, out], check=True)
    return open(out, encoding="utf-8").read()

def clean(text):
    lines = text.split("\n")

    # строки-номера страниц вместе с пустыми строками вплотную к ним:
    # пустышку тоже надо убрать, иначе шов останется и фраза не сошьётся
    is_page = [bool(re.fullmatch(r"\s*\d{1,3}\s*", ln)) for ln in lines]
    drop = set()
    for i, p in enumerate(is_page):
        if not p:
            continue
        drop.add(i)
        for j in (i - 1, i + 1):
            if 0 <= j < len(lines) and not lines[j].strip():
                drop.add(j)
    kept = [lines[i].rstrip() for i in range(len(lines)) if i not in drop]

    # сшиваем фразу, разорванную швом: предыдущая строка не закончена,
    # следующая начинается со строчной буквы
    out, joined = [], 0
    for ln in kept:
        s = ln.strip()
        if out and s and out[-1] and not out[-1].endswith((".", "!", "?", ":", '"', "”")) and s[0].islower():
            out[-1] += " " + s
            joined += 1
            continue
        out.append(s)

    text = "\n".join(out)
    text = re.sub(r"[`´ʻʼ‘’]", "'", text)      # книга мешает пять видов апострофа
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text, sum(is_page), joined

if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    pdf, dst = sys.argv[1], sys.argv[2]
    raw = extract(pdf, dst)
    text, pages, joined = clean(raw)
    open(dst, "w", encoding="utf-8").write(text)
    qa = text.count("Savol:")
    print(f"убрано номеров страниц: {pages}, сшито фраз: {joined}")
    print(f"строк: {text.count(chr(10)) + 1}, пар Savol/Javob: {qa}")
    assert qa > 1000, "пары вопрос-ответ не найдены — проверь, что у PDF есть текстовый слой"
    assert not re.search(r"\n\s*\d{1,3}\s*\n", text), "остались страничные швы"
