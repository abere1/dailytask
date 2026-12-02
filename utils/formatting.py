import html
from datetime import date

ICON = {"pending": "⏳", "done": "✅", "skipped": "⏭"}


def esc(s: str) -> str:
    return html.escape(s)


def date_heading(d: date, today: date) -> str:
    name = {0: "Today", 1: "Tomorrow", -1: "Yesterday"}.get((d - today).days)
    base = d.strftime("%a %d %b")
    return f"{name} — {base}" if name else base


def format_tasks(heading: str, rows) -> str:
    lines = [f"📅 <b>{esc(heading)}</b>", ""]
    if not rows:
        lines.append("<i>No tasks.</i>")
    else:
        for r in rows:
            lines.append(f"{ICON.get(r['status'], '•')} <code>{r['remind_time']}</code> {esc(r['title'])}")
        done = sum(1 for r in rows if r["status"] == "done")
        lines += ["", f"{done}/{len(rows)} done"]
    return "\n".join(lines)