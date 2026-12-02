"""Forgiving time/date parsing: '2pm', '14:00', '2:30 pm', 'Gym @ 6.30am' ..."""
import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

TIME_RE = re.compile(
    r"""(?<![\d:.])
        (?:
            (?P<h12>\d{1,2})(?:[:.](?P<m12>\d{2}))?\s*(?P<ap>[ap])\.?m\.?
          |
            (?P<h24>\d{1,2})[:.](?P<m24>\d{2})
        )
        (?![\w:])""",
    re.IGNORECASE | re.VERBOSE,
)

_SEP = r"(?:\bat\b|@|-|–|—|:|,)"


def _match_to_time(m: re.Match) -> time | None:
    if m.group("ap"):
        h, mi = int(m.group("h12")), int(m.group("m12") or 0)
        if not 1 <= h <= 12:
            return None
        h = h % 12 + (12 if m.group("ap").lower() == "p" else 0)
    else:
        h, mi = int(m.group("h24")), int(m.group("m24"))
    if h > 23 or mi > 59:
        return None
    return time(h, mi)


def parse_time(text: str) -> time | None:
    """Parse a string that is *only* a time."""
    text = re.sub(r"^(?:at|@)\s*", "", text.strip(), flags=re.IGNORECASE)
    m = TIME_RE.fullmatch(text)
    return _match_to_time(m) if m else None


def extract_time(line: str) -> tuple[str, time | None]:
    """Find a time anywhere in a line. Returns (title_without_time, time|None)."""
    for m in TIME_RE.finditer(line):
        t = _match_to_time(m)
        if t is None:
            continue
        title = f"{line[:m.start()]} {line[m.end():]}"
        title = re.sub(r"\s+", " ", title).strip()
        title = re.sub(
            rf"^(?:\s*{_SEP})+\s*|\s*(?:{_SEP}\s*)+$", "", title, flags=re.IGNORECASE
        ).strip()
        return title, t
    return line.strip(), None


# ---------- dates / timezones ----------
def local_today(tz: ZoneInfo) -> date:
    return datetime.now(tz).date()


def build_remind_at(d: date, t: time, tz: ZoneInfo) -> datetime:
    """Local date+time -> aware UTC datetime."""
    return datetime.combine(d, t, tzinfo=tz).astimezone(timezone.utc)


def to_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def from_iso(s: str) -> datetime:
    return datetime.fromisoformat(s)


def parse_date_arg(arg: str, tz: ZoneInfo) -> date | None:
    arg = arg.strip().lower()
    today = local_today(tz)
    named = {"today": 0, "tomorrow": 1, "yesterday": -1}
    if arg in named:
        return today + timedelta(days=named[arg])
    try:
        return date.fromisoformat(arg)
    except ValueError:
        return None