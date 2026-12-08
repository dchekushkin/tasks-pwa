# -*- coding: utf-8 -*-
"""
Синхронизация задач: VS Code (Markdown) <-> tasks_data.json (GitHub, приватный repo tasks-data) <-> PWA на телефоне.

Использование (из папки tasks-pwa):
    python sync.py push   # MD-файлы -> tasks_data.json -> git commit+push (телефон подтянет)
    python sync.py pull   # git pull; tasks_data.json -> MD-файлы (после правок с телефона)

Источники и направления:
    Задачи_МБ_2026.md  -> МосБизнес  (таблица: №|Код|Задача|Срок|Статус|Комментарий)
    БА.md              -> БА         (таблицы по секциям: Код|Задача|Статус|Приоритет|Срок|Комментарий)
    task.md            -> Общее      (чек-листы: [ ] актуальные / [x] выполнено)

ID, подзадачи, приоритет и секции сохраняются по совпадению (код+название) при push.
🚨/🔥 в названии = приоритет high (эмодзи снимается при разборе и возвращается при записи).
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = r"C:\Users\ChekushkinDP\Documents\tasks-data"  # приватный репо dchekushkin/tasks-data
PN = r"C:\Users\ChekushkinDP\Documents\Работа\ИИ\Project_notes"
JSON_PATH = os.path.join(DATA_DIR, "tasks_data.json")

MB_MD = os.path.join(PN, "Задачи_МБ_2026.md")
BA_MD = os.path.join(PN, "БА.md")
TASK_MD = os.path.join(PN, "task.md")

ST_MD_TO_JSON = {"🕒 Новое": "todo", "⚙️ В работе": "doing", "✅ Готово": "done", "🛑 Блокировано": "doing"}
ST_JSON_TO_MD = {"todo": "🕒 Новое", "doing": "⚙️ В работе", "done": "✅ Готово"}
URGENT_RE = re.compile(r"^[\s🚨🔥]+")


def parse_date_any(s):
    m = re.search(r"(\d{2})\.(\d{2})\.(\d{4})", s or "")
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else ""


def date_to_md(iso):
    if not iso:
        return ""
    y, m, d = iso.split("-")
    return f"{d}.{m}.{y}"


def clean_title(t):
    return URGENT_RE.sub("", t or "").strip()


def load_json():
    with open(JSON_PATH, encoding="utf-8") as f:
        return json.load(f)


def save_json(data):
    with open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def read_lines(path):
    with open(path, encoding="utf-8") as f:
        return f.read().splitlines()


# ---------- Парсеры ----------

def parse_mb():
    """Задачи_МБ_2026.md: | № | Код | Задача | Срок | Статус | Комментарий |"""
    out = []
    for line in read_lines(MB_MD):
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 6 or not cells[0].strip().isdigit():
            continue
        num, code, title, due, status, comment = cells[:6]
        code = code.replace("**", "").strip()
        code = "" if code in ("-", "—") else code
        urgent = bool(URGENT_RE.match(title))
        out.append({"code": code, "title": clean_title(title), "due": parse_date_any(due),
                    "status": ST_MD_TO_JSON.get(status, "todo"),
                    "comment": comment.replace("<br>", "; "),
                    "prio": "high" if urgent else "normal", "section": ""})
    return out


def parse_ba():
    """БА.md: таблицы | Код | Задача | Статус | Приоритет | Срок | Комментарий | под секциями ##."""
    out, section = [], ""
    for line in read_lines(BA_MD):
        s = line.strip()
        if s.startswith("## "):
            section = s.lstrip("# ").strip()
            continue
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 6 or cells[0] in ("Код", ":---") or set(cells[0]) <= {":", "-"}:
            continue
        code, title, status, prio, due, comment = cells[:6]
        urgent = bool(URGENT_RE.match(title)) or prio == "Высокий" or "🚨" in due
        out.append({"code": code.replace("**", "").strip(), "title": clean_title(title),
                    "due": parse_date_any(due),
                    "status": ST_MD_TO_JSON.get(status, "todo"),
                    "comment": comment.replace("<br>", "; "),
                    "prio": "high" if urgent else "normal", "section": section})
    return out


def parse_task():
    """task.md: чек-листы в секциях 'Актуальные задачи' и 'Выполнено'."""
    out, section = [], ""
    for line in read_lines(TASK_MD):
        s = line.strip()
        if s.startswith("## "):
            section = s.lstrip("# ").strip()
            continue
        m = re.match(r"- \[( |x)\] (.*)", s)
        if not m:
            continue
        done = m.group(1) == "x"
        body = m.group(2).strip()
        sec_done = "Выполнено" in section
        dm = re.search(r"срок:\s*(\d{2}\.\d{2}\.\d{4})", body)
        due = parse_date_any(dm.group(1)) if dm else ""
        title = re.split(r"[, ]*—?\s*срок:", body)[0].rstrip(" ,—")
        urgent = bool(URGENT_RE.match(title))
        out.append({"code": "", "title": clean_title(title), "due": due,
                    "status": "done" if (done or sec_done) else "todo",
                    "comment": "", "prio": "high" if urgent else "normal", "section": section})
    return out


# ---------- Обратная запись ----------

def write_mb(tasks):
    lines = ["# 📋 Задачи МБ 2026", "",
             "| № | Код | Задача | Срок | Статус | Комментарий |",
             "| :---: | :---: | :--- | :---: | :---: | :--- |"]
    for i, t in enumerate(tasks, 1):
        code = f"**{t['code']}**" if t.get("code") else "-"
        title = t["title"].replace("|", "/")
        if t.get("prio") == "high":
            title = "🚨 " + title
        comment = (t.get("comment") or "").replace("|", "/")
        lines.append(f"| {i} | {code} | {title} | {date_to_md(t.get('due',''))} | "
                     f"{ST_JSON_TO_MD.get(t.get('status'), '🕒 Новое')} | {comment} |")
    with open(MB_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def write_ba(tasks):
    lines = ["# 📌 Дневник Проекта: БА", ""]
    sections, order = {}, []
    for t in tasks:
        sec = t.get("section", "")
        if sec not in sections:
            sections[sec] = []
            order.append(sec)
        sections[sec].append(t)
    header = "| Код | Задача | Статус | Приоритет | Срок | Комментарий |"
    sep = "| :--- | :--- | :---: | :---: | :---: | :--- |"
    for sec in order:
        if sec:
            lines += [f"## {sec}", ""]
        lines += [header, sep]
        for t in sections[sec]:
            title = t["title"].replace("|", "/")
            if t.get("prio") == "high":
                title = "🚨 " + title
            comment = (t.get("comment") or "").replace("|", "/")
            lines.append(f"| {t.get('code','')} | {title} | {ST_JSON_TO_MD.get(t.get('status'), '🕒 Новое')} | "
                         f"{'Высокий' if t.get('prio')=='high' else '—'} | {date_to_md(t.get('due',''))} | {comment} |")
        lines.append("")
    with open(BA_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines).rstrip() + "\n")


def write_task(tasks):
    active = [t for t in tasks if t.get("status") != "done"]
    done = [t for t in tasks if t.get("status") == "done"]
    lines = ["# 📋 Задачи", "", "## 📝 Актуальные задачи"]
    for t in active:
        title = t["title"]
        if t.get("prio") == "high":
            title = "🚨 " + title
        line = f"- [ ] {title}"
        if t.get("comment"):
            line += f" — {t['comment']}"
        if t.get("due"):
            line += f" — срок: {date_to_md(t['due'])}"
        lines.append(line)
    lines += ["", "## ✅ Выполнено"]
    for t in done:
        line = f"- [x] {t['title']}"
        if t.get("due"):
            line += f" — срок: {date_to_md(t['due'])}"
        lines.append(line)
    with open(TASK_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


# ---------- Команды ----------

SOURCES = [
    {"dir": "МосБизнес", "prefix": "mb", "parse": parse_mb, "write": write_mb},
    {"dir": "БА", "prefix": "ba", "parse": parse_ba, "write": write_ba},
    {"dir": "Общее", "prefix": "ob", "parse": parse_task, "write": write_task},
]


def cmd_push():
    data = load_json()
    report = []
    new_all = []
    for src in SOURCES:
        old_by_key = { (t.get("code", ""), t.get("title", "")): t
                       for t in data["tasks"] if t.get("dir") == src["dir"] }
        rows, n_new = [], 0
        for r in src["parse"]():
            key = (r["code"], r["title"])
            if key in old_by_key:
                t = dict(old_by_key.pop(key))
                t.update({k: r[k] for k in ("code", "title", "due", "status", "comment", "prio", "section")})
            else:
                n_new += 1
                t = {"id": f"{src['prefix']}{n_new + 100000:05d}", "created": "", "subtasks": [],
                     "recur": "none", "dir": src["dir"], **r}
            rows.append(t)
        report.append(f"{src['dir']}: {len(rows)} задач (+{n_new} новых, -{len(old_by_key)})")
        new_all.extend(rows)

    synced_dirs = {s["dir"] for s in SOURCES}
    others = [t for t in data["tasks"] if t.get("dir") not in synced_dirs]
    data["tasks"] = new_all + others
    save_json(data)
    print("MD -> JSON: " + "; ".join(report) + f"; прочие: {len(others)}")

    subprocess.run(["git", "add", "tasks_data.json"], cwd=DATA_DIR, check=True)
    r = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=DATA_DIR)
    if r.returncode == 0:
        print("Изменений нет, push не нужен")
        return
    subprocess.run(["git", "-c", "user.name=dchekushkin",
                    "-c", "user.email=dchekushkin@users.noreply.github.com",
                    "commit", "-q", "-m", "VS Code sync: update tasks_data.json"], cwd=DATA_DIR, check=True)
    subprocess.run(["git", "push", "-q"], cwd=DATA_DIR, check=True)
    print("Запушено на GitHub. Телефон подтянет при открытии приложения.")


def cmd_pull():
    subprocess.run(["git", "pull", "-q"], cwd=DATA_DIR, check=True)
    data = load_json()
    for src in SOURCES:
        tasks = [t for t in data["tasks"] if t.get("dir") == src["dir"]]
        src["write"](tasks)
        print(f"JSON -> MD: {len(tasks)} задач -> направление «{src['dir']}»")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("push", "pull"):
        print(__doc__)
        sys.exit(1)
    if sys.argv[1] == "push":
        cmd_push()
    else:
        cmd_pull()
