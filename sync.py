# -*- coding: utf-8 -*-
"""
Синхронизация задач: VS Code (Markdown) <-> tasks_data.json (GitHub) <-> PWA на телефоне.

Репозитории (оба приватные):
    tasks-data   — полный файл (все направления, включая «Личное») — только мой токен
    tasks-shared — общий файл (без «Личное») — токен коллеги

Использование (из папки tasks-pwa):
    python sync.py push   # MD-файлы -> JSON -> merge с общим репо -> git commit+push (оба)
    python sync.py pull   # git pull (оба) -> merge -> JSON -> MD-файлы

Источники и направления:
    Задачи_МБ_2026.md  -> МосБизнес  (таблица: №|Код|Задача|Срок|Статус|Комментарий)
    БА.md              -> БА         (таблицы по секциям: Код|Задача|Статус|Приоритет|Срок|Комментарий)
    task.md            -> Общее      (чек-листы: [ ] актуальные / [x] выполнено)

Мерж mine/shared: по полю updated (кто свежее), удаления — по снимку pushed_ids (sync_meta.json).
ID, подзадачи, приоритет и секции сохраняются по совпадению (код+название) при push.
🚨/🔥 в названии = приоритет high.
"""
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = r"C:\Users\ChekushkinDP\Documents\tasks-data"      # приватный репо dchekushkin/tasks-data
SHARED_DIR = r"C:\Users\ChekushkinDP\Documents\tasks-shared"  # приватный репо dchekushkin/tasks-shared
PN = r"C:\Users\ChekushkinDP\Documents\Работа\ИИ\Project_notes"
JSON_PATH = os.path.join(DATA_DIR, "tasks_data.json")
META_PATH = os.path.join(DATA_DIR, "sync_meta.json")
SHARED_JSON = os.path.join(SHARED_DIR, "tasks_data.json")
PERSONAL_DIRS = ("Личное", "Общее")

MB_MD = os.path.join(PN, "Задачи_МБ_2026.md")
BA_MD = os.path.join(PN, "БА.md")
TASK_MD = os.path.join(PN, "task.md")

ST_MD_TO_JSON = {"🕒 Новое": "todo", "⚙️ В работе": "doing", "✅ Готово": "done", "🛑 Блокировано": "doing"}
ST_JSON_TO_MD = {"todo": "🕒 Новое", "doing": "⚙️ В работе", "done": "✅ Готово"}
URGENT_RE = re.compile(r"^[\s🚨🔥]+")
ASSIGNEE_RE = re.compile(r"@([A-Za-zА-Яа-яЁё][\w.\-]*)")


def extract_assignee(r):
    """@Имя в названии (или комментарии) -> поле assignee; из названия метка убирается."""
    m = ASSIGNEE_RE.search(r["title"])
    if m:
        r["assignee"] = m.group(1)
        r["title"] = ASSIGNEE_RE.sub("", r["title"]).strip()
    else:
        m = ASSIGNEE_RE.search(r.get("comment", ""))
        r["assignee"] = m.group(1) if m else ""
    return r
FIELDS = ("code", "title", "due", "status", "comment", "prio", "section")


def now_ms():
    return int(time.time() * 1000)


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


def load_json(path, default=None):
    if not os.path.exists(path):
        return default if default is not None else {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def read_lines(path):
    with open(path, encoding="utf-8") as f:
        return f.read().splitlines()


def git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def git_push_repo(repo_dir, files, msg):
    subprocess.run(["git", "add", *files], cwd=repo_dir, check=True)
    r = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=repo_dir)
    if r.returncode == 0:
        return False
    subprocess.run(["git", "-c", "user.name=dchekushkin",
                    "-c", "user.email=dchekushkin@users.noreply.github.com",
                    "commit", "-q", "-m", msg], cwd=repo_dir, check=True)
    subprocess.run(["git", "push", "-q"], cwd=repo_dir, check=True)
    return True


# ---------- Парсеры ----------

def parse_mb():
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
        out.append(extract_assignee({"code": code, "title": clean_title(title), "due": parse_date_any(due),
                    "status": ST_MD_TO_JSON.get(status, "todo"),
                    "comment": comment.replace("<br>", "; "),
                    "prio": "high" if urgent else "normal", "section": ""}))
    return out


def parse_ba():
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
        out.append(extract_assignee({"code": code.replace("**", "").strip(), "title": clean_title(title),
                    "due": parse_date_any(due),
                    "status": ST_MD_TO_JSON.get(status, "todo"),
                    "comment": comment.replace("<br>", "; "),
                    "prio": "high" if urgent else "normal", "section": section}))
    return out


def parse_task():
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
        out.append(extract_assignee({"code": "", "title": clean_title(title), "due": due,
                    "status": "done" if (done or sec_done) else "todo",
                    "comment": "", "prio": "high" if urgent else "normal", "section": section}))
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
        if t.get("assignee"):
            title += f" @{t['assignee']}"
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
            if t.get("assignee"):
                title += f" @{t['assignee']}"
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
        if t.get("assignee"):
            title += f" @{t['assignee']}"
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


# ---------- Мерж mine <-> shared ----------

def merge_shared(mine, shared, prev_ids):
    """Правила как в PWA: конфликт по updated, удаления по снимку prev_ids."""
    prev = set(prev_ids)
    m_map = {t["id"]: t for t in mine.get("tasks", [])}
    s_map = {t["id"]: t for t in shared.get("tasks", [])}
    res, seen = [], set()

    def push_t(t):
        if t["id"] not in seen:
            seen.add(t["id"])
            res.append(t)

    for t in mine.get("tasks", []):
        s = s_map.get(t["id"])
        if s:
            push_t(s if (s.get("updated", 0) > t.get("updated", 0)) else t)
        elif t.get("dir") in PERSONAL_DIRS:
            push_t(t)
        elif t["id"] not in prev:
            push_t(t)  # моя новая, ещё не уходила в общий
        # иначе — удалена коллегой
    for t in shared.get("tasks", []):
        if t["id"] in seen:
            continue
        if t["id"] not in m_map and t["id"] not in prev:
            push_t(t)  # новая от коллеги
        # если была в prev, но нет у меня — удалена мной
    dirs = list(dict.fromkeys([*(mine.get("dirs") or []), *(shared.get("dirs") or [])]))
    return {"tasks": res, "dirs": dirs}


def filtered_shared(data):
    return {"tasks": [t for t in data["tasks"] if t.get("dir") not in PERSONAL_DIRS],
            "dirs": [d for d in data["dirs"] if d not in PERSONAL_DIRS]}


# ---------- Команды ----------

SOURCES = [
    {"dir": "МосБизнес", "prefix": "mb", "parse": parse_mb, "write": write_mb},
    {"dir": "БА", "prefix": "ba", "parse": parse_ba, "write": write_ba},
    {"dir": "Общее", "prefix": "ob", "parse": parse_task, "write": write_task},
]


def build_mine_from_md(data):
    report, new_all = [], []
    used_ids = {t.get("id") for t in data["tasks"]}
    for src in SOURCES:
        old_by_key = {(t.get("code", ""), t.get("title", "")): t
                      for t in data["tasks"] if t.get("dir") == src["dir"]}
        rows, n_new = [], 0
        for r in src["parse"]():
            key = (r["code"], r["title"])
            if key in old_by_key:
                t = dict(old_by_key.pop(key))
                changed = any(t.get(k, "") != r[k] for k in FIELDS)
                t.update({k: r[k] for k in FIELDS})
                if r.get("assignee") and t.get("assignee", "") != r["assignee"]:
                    t["assignee"] = r["assignee"]
                    changed = True
                if changed:
                    t["updated"] = now_ms()
            else:
                n_new += 1
                # уникальный id: пропускаем уже занятые номера
                cand = 100000 + n_new
                while f"{src['prefix']}{cand:05d}" in used_ids:
                    cand += 1
                tid = f"{src['prefix']}{cand:05d}"
                used_ids.add(tid)
                t = {"id": tid, "created": "", "subtasks": [],
                     "recur": "none", "dir": src["dir"], "assignee": "", "updated": now_ms(), **r}
            rows.append(t)
        report.append(f"{src['dir']}: {len(rows)} задач (+{n_new} новых, -{len(old_by_key)})")
        new_all.extend(rows)
    synced_dirs = {s["dir"] for s in SOURCES}
    others = [t for t in data["tasks"] if t.get("dir") not in synced_dirs]
    data["tasks"] = new_all + others
    return data, report


def cmd_push():
    git("pull", "-q", cwd=DATA_DIR)
    git("pull", "-q", cwd=SHARED_DIR)
    data = load_json(JSON_PATH, {"tasks": [], "dirs": []})
    meta = load_json(META_PATH, {"pushed_ids": []})
    shared = load_json(SHARED_JSON, {"tasks": [], "dirs": []})

    data, report = build_mine_from_md(data)
    merged = merge_shared(data, shared, meta.get("pushed_ids", []))
    save_json(JSON_PATH, merged)
    save_json(SHARED_JSON, filtered_shared(merged))
    save_json(META_PATH, {"pushed_ids": [t["id"] for t in merged["tasks"]]})
    print("MD -> JSON: " + "; ".join(report))

    ok1 = git_push_repo(DATA_DIR, ["tasks_data.json", "sync_meta.json"], "VS Code sync: update tasks_data.json")
    ok2 = git_push_repo(SHARED_DIR, ["tasks_data.json"], "VS Code sync (shared)")
    if ok1 or ok2:
        print("Запушено на GitHub (tasks-data%s, tasks-shared%s). Телефон подтянет при открытии." %
              (" ✓" if ok1 else " без изменений", " ✓" if ok2 else " без изменений"))
    else:
        print("Изменений нет, push не нужен")


def cmd_pull():
    git("pull", "-q", cwd=DATA_DIR)
    git("pull", "-q", cwd=SHARED_DIR)
    data = load_json(JSON_PATH, {"tasks": [], "dirs": []})
    meta = load_json(META_PATH, {"pushed_ids": []})
    shared = load_json(SHARED_JSON, {"tasks": [], "dirs": []})

    merged = merge_shared(data, shared, meta.get("pushed_ids", []))
    save_json(JSON_PATH, merged)
    save_json(SHARED_JSON, filtered_shared(merged))
    save_json(META_PATH, {"pushed_ids": [t["id"] for t in merged["tasks"]]})

    for src in SOURCES:
        tasks = [t for t in merged["tasks"] if t.get("dir") == src["dir"]]
        src["write"](tasks)
        print(f"JSON -> MD: {len(tasks)} задач -> направление «{src['dir']}»")

    git_push_repo(DATA_DIR, ["tasks_data.json", "sync_meta.json"], "VS Code sync: merge shared")
    git_push_repo(SHARED_DIR, ["tasks_data.json"], "VS Code sync (shared)")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("push", "pull"):
        print(__doc__)
        sys.exit(1)
    if sys.argv[1] == "push":
        cmd_push()
    else:
        cmd_pull()
