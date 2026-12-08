"""Validate match settings coming from the API."""

import datetime

from app import config
from app.cf import cache
from app.core.selection import Filters, filter_errors


class SettingsError(Exception):
    pass


HANDICAPS = ("penalty", "extra_time", "per_player_range")


def clean(raw: dict, rules: str, mode: str) -> dict:
    if rules not in ("icpc", "lockout"):
        raise SettingsError("Rules must be ICPC or Lockout.")
    s = {
        "count": int(raw.get("count", 3)),
        "rating_min": int(raw.get("rating_min", 1200)),
        "rating_max": int(raw.get("rating_max", 1600)),
        "tags_include": sorted({str(t) for t in raw.get("tags_include") or []}),
        "tags_avoid": sorted({str(t) for t in raw.get("tags_avoid") or []}),
        "avoid_interactive": bool(raw.get("avoid_interactive", False)),
        "since_year": clean_year(raw.get("since_year")),
        "custom_problems": (str(raw.get("custom_problems") or "").strip() or None),
        "duration_min": int(raw.get("duration_min", 60)),
        "freeze_min": int(raw.get("freeze_min") or 0),
        "handicap": raw.get("handicap") or None,
        "late_start": raw.get("late_start") or None,
        "one_shot": raw.get("one_shot") or [],
        "exclude": list(raw.get("exclude") or []),
    }
    if mode == "team":
        s.update(clean_teams(raw))
        if has_handicap(s):
            raise SettingsError("Team duels have no handicaps.")
    if mode == "solo" and has_handicap(s):
        raise SettingsError("Solo practice has no handicaps.")
    if not config.DURATION_MIN <= s["duration_min"] <= config.DURATION_MAX:
        raise SettingsError(f"Duration must be {config.DURATION_MIN}–{config.DURATION_MAX} minutes.")
    if rules != "icpc":
        s["freeze_min"] = 0  # freeze only exists for ICPC rules
    if not 0 <= s["freeze_min"] < s["duration_min"]:
        raise SettingsError("The freeze must be shorter than the match.")
    if s["custom_problems"] is None:
        errors = filter_errors(filters(s))
        if errors:
            raise SettingsError(errors[0])
    s["handicap"] = clean_handicap(s["handicap"], rules, s, mode)
    s["late_start"] = clean_late_start(s["late_start"], mode)
    s["one_shot"] = clean_one_shot(s["one_shot"], mode)
    if raw.get("sheet"):
        s["sheet"] = clean_sheet(raw["sheet"], s, mode)
    if raw.get("sprint"):
        s.update(clean_sprint(raw, rules, s, mode))
    if raw.get("freestyle"):
        s.update(clean_freestyle(rules, s, mode))
    return s


def clean_sheet(raw, s: dict, mode: str) -> dict:
    """Practice from a sheet: {"id": sheet id, "sections": [section indexes]} (none = every section)."""
    from app import sheets
    if mode != "solo":
        raise SettingsError("Sheets are for solo practice.")
    if s.get("custom_problems"):
        raise SettingsError("Pick problems from a sheet or from your own list, not both.")
    sheet = sheets.get(str(raw.get("id") or "")) if isinstance(raw, dict) else None
    if sheet is None:
        raise SettingsError("That sheet doesn't exist.")
    try:
        sections = sorted({int(i) for i in raw.get("sections") or []})
    except (TypeError, ValueError):
        raise SettingsError("Unknown sheet section.")
    if any(not 0 <= i < len(sheet["sections"]) for i in sections):
        raise SettingsError("Unknown sheet section.")
    return {"id": sheet["id"], "sections": sections}


def clean_freestyle(rules: str, s: dict, mode: str) -> dict:
    """Freestyle: everyone gets the random problem(s), plus one problem set by each opponent."""
    if mode not in ("friend", "group"):
        raise SettingsError("Freestyle is for friend duels and group rooms.")
    if rules != "icpc":
        raise SettingsError("Freestyle uses ICPC rules.")
    if s.get("custom_problems"):
        raise SettingsError("Freestyle picks a random problem; the others come from the players.")
    if has_handicap(s):
        raise SettingsError("Freestyle has no handicaps.")
    if s.get("sprint"):
        raise SettingsError("Freestyle can't be combined with Sprint.")
    return {"freestyle": True}


SPRINT_LIMITS = (0, 5, 10, 15, 20, 30, 45, 60)  # minutes per problem; 0 = no limit


def clean_sprint(raw: dict, rules: str, s: dict, mode: str) -> dict:
    """Sprint: Lockout where problems open one at a time."""
    if rules != "lockout":
        raise SettingsError("Sprint is a Lockout mode.")
    if mode in ("ranked", "contest"):
        raise SettingsError("Sprint is for friend duels, group rooms and team duels.")
    if has_handicap(s):
        raise SettingsError("Sprint has no handicaps.")
    try:
        limit = int(raw.get("sprint_limit_min") or 0)
    except (TypeError, ValueError):
        raise SettingsError("Unknown time per problem.")
    if limit not in SPRINT_LIMITS:
        raise SettingsError("Unknown time per problem.")
    return {"sprint": True, "sprint_limit_min": limit}


def clean_teams(raw: dict) -> dict:
    try:
        size = int(raw.get("team_size", 2))
        count = int(raw.get("team_count", 2))
    except (TypeError, ValueError):
        raise SettingsError("Team size and team count must be numbers.")
    if not config.TEAM_SIZE_MIN <= size <= config.TEAM_SIZE_MAX:
        raise SettingsError(f"Teams have {config.TEAM_SIZE_MIN}–{config.TEAM_SIZE_MAX} players.")
    if not config.TEAM_COUNT_MIN <= count <= config.TEAM_COUNT_MAX:
        raise SettingsError(f"A match has {config.TEAM_COUNT_MIN}–{config.TEAM_COUNT_MAX} teams.")
    fill = raw.get("fill", "free")
    if fill not in ("free", "draft"):
        raise SettingsError("Teams are filled freely or by a captains' draft.")
    return {"team_size": size, "team_count": count, "fill": fill, "uneven_ok": bool(raw.get("uneven_ok", False))}


def clean_handicap(h, rules: str, s: dict, mode: str):
    if not h:
        return None
    if mode == "ranked":
        raise SettingsError("Ranked matches have no handicap.")
    kind = h.get("type")
    if kind not in HANDICAPS:
        raise SettingsError("Unknown handicap.")
    if kind == "penalty":
        if rules != "icpc":
            raise SettingsError("The penalty handicap only works with ICPC rules.")
        minutes = int(h.get("minutes", 0))
        if not 1 <= minutes <= 300:
            raise SettingsError("Penalty bonus must be 1–300 minutes.")
        return {"type": kind, "user_id": _uid(h), "minutes": minutes}
    if kind == "extra_time":
        minutes = int(h.get("minutes", 0))
        if not 1 <= minutes <= 120:
            raise SettingsError("Extra time must be 1–120 minutes.")
        return {"type": kind, "user_id": _uid(h), "minutes": minutes}
    # per_player_range
    if rules != "icpc":
        raise SettingsError("Per-player rating ranges only work with ICPC rules.")
    if s["custom_problems"]:
        raise SettingsError("Per-player rating ranges can't be used with a custom problem list.")
    ranges = {}
    for uid, rng in (h.get("ranges") or {}).items():
        lo, hi = int(rng[0]), int(rng[1])
        if lo % 100 or hi % 100 or not config.RATING_MIN <= lo <= hi <= config.RATING_MAX:
            raise SettingsError("Each player's range must be multiples of 100 within 800–3500.")
        ranges[str(int(uid))] = [lo, hi]
    return {"type": kind, "ranges": ranges}


def has_handicap(s: dict) -> bool:
    return bool(s.get("handicap") or s.get("late_start") or s.get("one_shot"))


def clean_late_start(h, mode: str):
    """Late start: {user_id, minutes} added to each of that player's solve times."""
    if not h:
        return None
    if mode == "ranked":
        raise SettingsError("Ranked matches have no handicap.")
    try:
        minutes = int(h.get("minutes", 0))
        uid = int(h["user_id"])
    except (KeyError, TypeError, ValueError):
        raise SettingsError("Pick a player and minutes for the late start.")
    if not 1 <= minutes <= 120:
        raise SettingsError("A late start must be 1–120 minutes.")
    return {"user_id": uid, "minutes": minutes}


def clean_one_shot(ids, mode: str) -> list[int]:
    """One shot: these players lose a problem on their first rejected try."""
    if not ids:
        return []
    if mode == "ranked":
        raise SettingsError("Ranked matches have no handicap.")
    try:
        return sorted({int(i) for i in ids})
    except (TypeError, ValueError):
        raise SettingsError("Unknown one-shot player.")


def _uid(h) -> int | None:
    uid = h.get("user_id")
    return None if uid in (None, "") else int(uid)


def clean_year(raw) -> int | None:
    """Only problems from contests of this year or later (None = any year)."""
    if raw in (None, "", 0, "any"):
        return None
    try:
        year = int(raw)
    except (TypeError, ValueError):
        raise SettingsError("Pick a year for the problems, or any year.")
    if not config.SINCE_YEAR_MIN <= year <= datetime.date.today().year:
        raise SettingsError(f"The year must be between {config.SINCE_YEAR_MIN} and this year.")
    return year


def filters(s: dict) -> Filters:
    year = s.get("since_year")
    return Filters(s["count"], s["rating_min"], s["rating_max"], tuple(s["tags_include"]),
                   tuple(s["tags_avoid"]), s["avoid_interactive"],
                   since_year=year, min_contest_id=cache.first_contest_id(year) if year else 0)


def default_range(cf_rating: int) -> list[int]:
    """1300 -> 1200-1500, 1900 -> 1800-2100."""
    r = cf_rating if cf_rating > 0 else config.UNRATED_START
    base = int(round(r / 100.0)) * 100
    lo = max(config.RATING_MIN, base - config.PER_PLAYER_RANGE_BELOW)
    hi = min(config.RATING_MAX, base + config.PER_PLAYER_RANGE_ABOVE)
    return [lo, max(lo, hi)]
