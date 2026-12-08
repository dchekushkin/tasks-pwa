# -*- coding: utf-8 -*-
"""
Синхронизация задач: VS Code (Markdown) <-> tasks_data.json (GitHub) <-> PWA на телефоне.

Использование (из папки tasks-pwa):
    python sync.py push   # Задачи_МБ_2026.md -> tasks_data.json -> git commit+push (телефон подтянет)
    python sync.py pull   # git pull; tasks_data.json -> Задачи_МБ_2026.md (после правок с телефона)

Синхронизируется направление «МосБизнес» из файла Задачи_МБ_2026.md.
ID, подзадачи и приоритет сохраняются по совпадению (код+название) при push.
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = r"C:\Users\ChekushkinDP\Documents\tasks-data"  # приватный репо dchekushkin/tasks-data
MD_PATH = r"C:\Users\ChekushkinDP\Documents\Работа\ИИ\Project_notes\Задачи_МБ_2026.md"
JSON_PATH = os.path.join(DATA_DIR, "tasks_data.json")
DIR_NAME = "МосБизнес"

ST_MD_TO_JSON = {"🕒 Новое": "todo", "⚙️ В работе": "doing", "✅ Готово": "done", "🛑 Блокировано": "doing"}
ST_JSON_TO_MD = {"todo": "🕒 Новое", "doing": "⚙️ В работе", "done": "✅ Готово"}


def parse_date_md(s):
    m = re.match(r"\s*(\d{2})\.(\d{2})\.(\d{4})", s or "")
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else ""


def date_to_md(iso):
    if not iso:
        return ""
    y, m, d = iso.split("-")
    return f"{d}.{m}.{y}"


def load_json():
    with open(JSON_PATH, encoding="utf-8") as f:
        return json.load(f)


def save_json(data):
    with open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def parse_md():
    with open(MD_PATH, encoding="utf-8") as f:
        lines = f.read().splitlines()
    rows = []
    for line in lines:
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 6 or not cells[0].strip().isdigit():
            continue
        rows.append(cells[:6])
    return rows


def cmd_push():
    data = load_json()
    old_by_key = {}
    for t in data["tasks"]:
        if t.get("dir") == DIR_NAME:
            old_by_key[(t.get("code", ""), t.get("title", ""))] = t

    new_tasks, n_new = [], 0
    for num, code, title, due, status, comment in parse_md():
        code = code.replace("**", "").strip()
        code = "" if code in ("-", "—") else code
        key = (code, title)
        if key in old_by_key:
            t = dict(old_by_key.pop(key))
        else:
            n_new += 1
            t = {"id": f"mb{n_new + 100000:05d}", "code": "", "created": "", "title": "",
                 "dir": DIR_NAME, "due": "", "prio": "normal", "status": "todo",
                 "comment": "", "subtasks": [], "recur": "none"}
        t.update(code=code, title=title, due=parse_date_md(due),
                 status=ST_MD_TO_JSON.get(status, "todo"),
                 comment=comment.replace("<br>", "; "))
        new_tasks.append(t)

    others = [t for t in data["tasks"] if t.get("dir") != DIR_NAME]
    removed = len(old_by_key)
    data["tasks"] = new_tasks + others
    save_json(data)
    print(f"MD -> JSON: {len(new_tasks)} задач ({n_new} новых, {removed} удалены из MD), "
          f"остальных направлений: {len(others)}")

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
    mb = [t for t in data["tasks"] if t.get("dir") == DIR_NAME]
    lines = [
        "# 📋 Задачи МБ 2026",
        "",
        "| № | Код | Задача | Срок | Статус | Комментарий |",
        "| :---: | :---: | :--- | :---: | :---: | :--- |",
    ]
    for i, t in enumerate(mb, 1):
        code = f"**{t['code']}**" if t.get("code") else "-"
        comment = (t.get("comment") or "").replace("|", "/")
        lines.append(f"| {i} | {code} | {t['title'].replace('|','/')} | {date_to_md(t.get('due',''))} | "
                     f"{ST_JSON_TO_MD.get(t.get('status'), '🕒 Новое')} | {comment} |")
    with open(MD_PATH, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"JSON -> MD: {len(mb)} задач записано в {os.path.basename(MD_PATH)}")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("push", "pull"):
        print(__doc__)
        sys.exit(1)
    if sys.argv[1] == "push":
        cmd_push()
    else:
        cmd_pull()
