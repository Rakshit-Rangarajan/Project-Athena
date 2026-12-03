"""Daily and weekly goals linked to measurable commitments."""

from datetime import date, timedelta

from app.office import bounded_minutes


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS office_goals (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, period TEXT NOT NULL,
            day TEXT NOT NULL, metric TEXT NOT NULL, target INTEGER NOT NULL, manual INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS office_goal_tasks (
            goal_id INTEGER NOT NULL, task_id INTEGER NOT NULL, PRIMARY KEY(goal_id, task_id)
        );
    """)


def save(db, fields, today):
    title = fields.get("title", "").strip()
    period, metric = fields.get("period"), fields.get("metric")
    if not 0 < len(title) <= 120 or period not in ("daily", "weekly") or metric not in ("completions", "minutes"):
        raise ValueError("Enter a goal title, period and metric.")
    start = date.fromisoformat(fields.get("day") or today)
    if period == "weekly":
        start -= timedelta(days=start.weekday())
    target = bounded_minutes(fields.get("target"), 1, 10000, "a target amount")
    manual = bounded_minutes(fields.get("manual", 0), 0, 10000, "a progress amount")
    data = (title, period, start.isoformat(), metric, target, manual)
    if fields.get("id"):
        result = db.execute("""UPDATE office_goals SET title=?, period=?, day=?,
                           metric=?, target=?, manual=? WHERE id=?""", (*data, int(fields["id"])))
        if result.rowcount != 1:
            raise ValueError("Goal was not found.")
    else:
        db.execute("INSERT INTO office_goals (title,period,day,metric,target,manual) VALUES (?,?,?,?,?,?)", data)


def link(db, goal_id, task_id, attach):
    if not db.execute("SELECT 1 FROM office_goals WHERE id=?", (goal_id,)).fetchone():
        raise ValueError("Goal was not found.")
    if attach:
        if not db.execute("SELECT 1 FROM tasks WHERE id=?", (task_id,)).fetchone():
            raise ValueError("Commitment was not found.")
        db.execute("INSERT OR IGNORE INTO office_goal_tasks VALUES (?,?)", (goal_id, task_id))
    else:
        db.execute("DELETE FROM office_goal_tasks WHERE goal_id=? AND task_id=?", (goal_id, task_id))


def delete(db, goal_id):
    db.execute("DELETE FROM office_goal_tasks WHERE goal_id=?", (goal_id,))
    db.execute("DELETE FROM office_goals WHERE id=?", (goal_id,))


def all_goals(db, zone, today):
    from datetime import datetime

    data = []
    for row in db.execute("SELECT * FROM office_goals ORDER BY day DESC, id DESC"):
        goal = dict(row)
        start = date.fromisoformat(goal["day"])
        end = start + timedelta(days=1 if goal["period"] == "daily" else 7)
        tasks = [dict(task) for task in db.execute("""
            SELECT t.id,t.title,t.status,est.minutes,
                (SELECT max(happened) FROM events WHERE task_id=t.id AND event='Status changed manually to completed') AS completed
            FROM office_goal_tasks links JOIN tasks t ON t.id=links.task_id
            LEFT JOIN office_estimates est ON est.task_id=t.id WHERE links.goal_id=? ORDER BY t.id
        """, (goal["id"],))]
        value = goal["manual"]
        for task in tasks:
            if task["status"] == "completed" and task["completed"]:
                completed = datetime.fromisoformat(task["completed"]).astimezone(zone).date()
                if start <= completed < end:
                    value += 1 if goal["metric"] == "completions" else (task["minutes"] or 0)
        data.append({**goal, "progress": value, "tasks": tasks, "active": start <= today < end})
    return data
