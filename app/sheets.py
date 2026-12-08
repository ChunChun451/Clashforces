"""Practice sheets: lists of Codeforces problems in sections, with each user's progress.

- Built-in: the Clashforces ladder, built from the problem cache (the most-solved recent
  problems at each rating).
- Imported: a user pastes problem links or IDs (copied from any sheet). Lines starting
  with "#" start a section; without them, problems are grouped by their rating.
  Anyone with the link can open an imported sheet; it is listed only for its owner.

Progress comes from the `touched` table (the user's Codeforces history), so a
problem counts as solved however it was solved, Div.1/Div.2 copies included.
"""

import json
import random
import re
from pathlib import Path

from app import clock, db
from app.cf import cache
from app.cf.parse import is_gym, problem_url
from app.core import custom_list
from app.models import Problem

CP31_ID = "cp31"
CP31_FILE = Path(__file__).with_name("data") / "cp31.json"
LADDER_ID = "ladder"
LADDER_RATINGS = range(800, 2401, 100)
LADDER_PER_RATING = 30
LADDER_SINCE_YEAR = 2020

MAX_PROBLEMS = 2000
MAX_SECTIONS = 60
MAX_TITLE = 80
MAX_SHEETS_PER_USER = 30


class SheetError(Exception):
    pass


# ---------- built-in ladder ----------

_ladder: tuple | None = None  # (problemset_refreshed_at, sections)


def ladder_sections() -> list[dict]:
    """The most-solved problems at each rating from recent contests (built once per problemset refresh)."""
    global _ladder
    stamp = db.kv_get("problemset_refreshed_at")
    if _ladder is not None and _ladder[0] == stamp:
        return _ladder[1]
    solved = cache.solved_counts()
    since = cache.first_contest_id(LADDER_SINCE_YEAR)
    by_rating: dict[int, list[Problem]] = {r: [] for r in LADDER_RATINGS}
    for p in cache.problems():
        if (p.rating in by_rating and p.contest_id >= since and not is_gym(p.contest_id)
                and "interactive" not in p.tags and "*special" not in p.tags):
            by_rating[p.rating].append(p)
    sections = []
    for r in LADDER_RATINGS:
        # most solved first; without solve counts yet, newest first
        ps = sorted(by_rating[r], key=lambda p: (-solved.get(p.key, 0), -p.contest_id, p.index))
        seen, keys = set(), []
        for p in ps:
            if p.group not in seen:
                seen.add(p.group)
                keys.append(p.key)
            if len(keys) == LADDER_PER_RATING:
                break
        if keys:
            sections.append({"title": str(r), "problems": keys})
    _ladder = (stamp, sections)
    return sections


_cp31: list[dict] | None = None


def cp31_sections() -> list[dict]:
    """TLE Eliminators' CP-31: 31 problems at each rating from 800 to 1900 (stored in app/data)."""
    global _cp31
    if _cp31 is None:
        _cp31 = json.loads(CP31_FILE.read_text(encoding="utf-8"))
    return _cp31


BUILTIN = {
    CP31_ID: {
        "title": "CP-31",
        "description": "TLE Eliminators' sheet: 31 hand-picked problems at every rating from 800 to 1900.",
        "source": "https://www.tle-eliminators.com/cp-sheet",
    },
    LADDER_ID: {
        "title": "Clashforces ladder",
        "description": f"{LADDER_PER_RATING} problems at every rating from {LADDER_RATINGS[0]} to {LADDER_RATINGS[-1]}: "
                       f"the most-solved ones from contests since {LADDER_SINCE_YEAR}.",
    },
}


# ---------- import ----------

HEADING_RE = re.compile(r"^\s*#+\s*(.*?)\s*#*\s*$")


def parse_import(text: str) -> tuple[list[dict], list[str]]:
    """Pasted text -> (sections, problems we couldn't find).

    IDs like 2043C and links are read. But when the text has links, a line that also has
    other words gives only its links: pages copied from a browser are full of words and
    numbers that look like IDs.
    """
    text = (text or "")[:200_000]
    links_only = bool(custom_list.URL_RE.search(text))
    headed: list[dict] = []
    loose: list[str] = []
    unknown: list[str] = []
    seen: set[str] = set()
    total = 0
    for line in text.splitlines():
        h = HEADING_RE.match(line)
        if h:
            headed.append({"title": h.group(1)[:MAX_TITLE] or f"Part {len(headed) + 1}", "problems": []})
            continue
        keys, leftovers = custom_list.parse(line)
        if links_only and leftovers and not custom_list.URL_RE.search(line):
            keys = []  # a line of words next to links: page text, not a list of IDs
        elif links_only and leftovers:
            keys = [f"{m.group(1) or m.group(2) or m.group(3)}{m.group(4).upper()}" for m in custom_list.URL_RE.finditer(line)]
        for key in keys:
            p = cache.get(key) or custom_list.gym_problem(key)
            if p is None:
                if key not in unknown:
                    unknown.append(key)
                continue
            if p.group in seen:
                continue
            seen.add(p.group)
            total += 1
            if total > MAX_PROBLEMS:
                raise SheetError(f"A sheet has at most {MAX_PROBLEMS} problems.")
            (headed[-1]["problems"] if headed else loose).append(p.key)
    if headed:
        if loose:
            headed.insert(0, {"title": "Problems", "problems": loose})
        sections = [s for s in headed if s["problems"]]
    else:
        sections = _by_rating(loose)
    if not sections:
        raise SheetError("No Codeforces problems found. Paste problem links or IDs like 2043C.")
    if len(sections) > MAX_SECTIONS:
        raise SheetError(f"A sheet has at most {MAX_SECTIONS} sections.")
    return sections, unknown


def _by_rating(keys: list[str]) -> list[dict]:
    groups: dict[int | None, list[str]] = {}
    for k in keys:
        p = cache.get(k)
        groups.setdefault(p.rating if p else None, []).append(k)
    order = sorted((r for r in groups if r is not None)) + ([None] if None in groups else [])
    return [{"title": str(r) if r else "Unrated", "problems": groups[r]} for r in order]


def create(owner_id: int, title: str, text: str, dry_run: bool = False) -> dict:
    title = (title or "").strip()[:MAX_TITLE]
    if not title:
        raise SheetError("Give the sheet a name.")
    sections, unknown = parse_import(text)
    out = {"title": title, "sections": [{"title": s["title"], "count": len(s["problems"])} for s in sections],
           "total": sum(len(s["problems"]) for s in sections), "unknown": unknown}
    if dry_run:
        return out
    if db.scalar("SELECT COUNT(*) FROM sheets WHERE owner_id = ?", (owner_id,)) >= MAX_SHEETS_PER_USER:
        raise SheetError(f"You can keep up to {MAX_SHEETS_PER_USER} sheets. Delete one first.")
    cur = db.execute("INSERT INTO sheets(owner_id, title, sections, created_at) VALUES (?,?,?,?)",
                     (owner_id, title, json.dumps(sections), clock.now()))
    out["id"] = str(cur.lastrowid)
    return out


def delete(owner_id: int, sheet_id: str) -> None:
    if not sheet_id.isdigit() or not db.execute("DELETE FROM sheets WHERE id = ? AND owner_id = ?",
                                                (int(sheet_id), owner_id)).rowcount:
        raise SheetError("That sheet isn't yours.")


# ---------- reading ----------

def get(sheet_id: str) -> dict | None:
    """{id, title, description, builtin, owner_id, sections} or None."""
    sheet_id = str(sheet_id)
    if sheet_id in BUILTIN:
        sections = cp31_sections() if sheet_id == CP31_ID else ladder_sections()
        return {"id": sheet_id, **BUILTIN[sheet_id], "builtin": True, "owner_id": None, "sections": sections}
    if not sheet_id.isdigit():
        return None
    r = db.one("SELECT s.*, u.handle FROM sheets s LEFT JOIN users u ON u.id = s.owner_id WHERE s.id = ?",
               (int(sheet_id),))
    if r is None:
        return None
    return {"id": sheet_id, "title": r["title"], "description": None, "builtin": False,
            "owner_id": r["owner_id"], "owner_handle": r["handle"], "sections": json.loads(r["sections"])}


def progress_sets(user_id: int | None) -> tuple[set[str], set[str]]:
    """(solved groups, tried-but-not-solved groups) for a user."""
    if user_id is None:
        return set(), set()
    solved, tried = set(), set()
    for r in db.all("SELECT COALESCE(p.dup_group, t.problem_key) AS g, t.solved FROM touched t"
                    " LEFT JOIN problems p ON p.key = t.problem_key WHERE t.user_id = ?", (user_id,)):
        (solved if r["solved"] else tried).add(r["g"])
    return solved, tried - solved


def _group(key: str) -> str:
    p = cache.get(key)
    return p.group if p else key


def summary(sheet: dict, solved: set[str]) -> dict:
    keys = [k for s in sheet["sections"] for k in s["problems"]]
    return {"id": sheet["id"], "title": sheet["title"], "description": sheet.get("description"),
            "builtin": sheet["builtin"], "sections": len(sheet["sections"]), "total": len(keys),
            "solved": sum(1 for k in keys if _group(k) in solved)}


def detail(sheet: dict, user_id: int | None) -> dict:
    solved, tried = progress_sets(user_id)
    sections = []
    for s in sheet["sections"]:
        items = []
        for key in s["problems"]:
            p = cache.get(key) or custom_list.gym_problem(key)
            g = p.group if p else key
            items.append({
                "key": key, "name": (p.name if p and p.name else key), "rating": p.rating if p else None,
                "tags": list(p.tags) if p else [],
                "url": problem_url(p.contest_id, p.index) if p else None,
                "state": "solved" if g in solved else "tried" if g in tried else None,
            })
        sections.append({"title": s["title"], "problems": items,
                         "solved": sum(1 for i in items if i["state"] == "solved")})
    out = summary(sheet, solved)
    out.update({"sections": sections, "owner_handle": sheet.get("owner_handle"), "source": sheet.get("source"),
                "mine": user_id is not None and sheet.get("owner_id") == user_id})
    return out


def listing(user_id: int) -> dict:
    solved, _ = progress_sets(user_id)
    builtin = [summary(get(sid), solved) for sid in BUILTIN]
    mine = [summary(get(str(r["id"])), solved)
            for r in db.all("SELECT id FROM sheets WHERE owner_id = ? ORDER BY created_at DESC, id DESC", (user_id,))]
    return {"builtin": builtin, "mine": mine}


# ---------- practice ----------

def candidates(sheet: dict, sections: list[int], solved: set[str], exclude: set[str], running: set[int]) -> list[Problem]:
    """Unsolved problems from the chosen sections (all sections when none are chosen)."""
    picked = sections or list(range(len(sheet["sections"])))
    out, seen = [], set()
    for i in picked:
        for key in sheet["sections"][i]["problems"]:
            p = cache.get(key) or custom_list.gym_problem(key)
            if p is None or p.group in seen or p.group in solved or p.group in exclude or p.contest_id in running:
                continue
            seen.add(p.group)
            out.append(p)
    return out


def pick(sheet: dict, sections: list[int], count: int, solved: set[str], exclude: set[str], running: set[int],
         rng: random.Random) -> list[Problem]:
    pool = candidates(sheet, sections, solved, exclude, running)
    chosen = rng.sample(pool, min(count, len(pool)))
    return sorted(chosen, key=lambda p: (p.rating is None, p.rating or 0, p.key))
