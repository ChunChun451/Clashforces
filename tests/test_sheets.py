"""Practice sheets: the built-in ladder, importing, progress, and solo practice from a sheet."""

import json

import pytest

from app import db, sheets
from app.cf import cache
from app.cf.parse import parse_solved_counts
from app.matches import service, settings as settings_mod, store
from tests.test_match_flow import wait_running, world  # noqa: F401  (fixture)


def _touch(user_id, key, solved):
    db.execute("INSERT INTO touched(user_id, problem_key, solved) VALUES (?,?,?)", (user_id, key, solved))


def test_solved_counts_order_the_ladder(world):  # noqa: F811
    counts = parse_solved_counts({"problemStatistics": [{"contestId": 2001, "index": "B", "solvedCount": 5},
                                                         {"contestId": 2000, "index": "D", "solvedCount": 900}]})
    assert counts == {"2001B": 5, "2000D": 900}
    cache.store_solved_counts(counts)
    sheets._ladder = None
    by_title = {s["title"]: s["problems"] for s in sheets.ladder_sections()}
    assert by_title["1800"][0] == "2000D"  # the most solved 1800 comes first
    assert by_title["800"]
    assert all(cache.get(k).rating == 1800 for k in by_title["1800"])


def test_import_reads_sections_links_and_ratings(world):  # noqa: F811
    text = "# Warm-up\n2000A, 2000B\n# Harder\nhttps://codeforces.com/contest/2000/problem/D\n2000A again\n99999Z"
    secs, unknown = sheets.parse_import(text)
    assert [s["title"] for s in secs] == ["Warm-up", "Harder"]
    assert secs[0]["problems"] == ["2000A", "2000B"]
    # with links around, a line of words ("2000A again") is page text and is skipped
    assert secs[1]["problems"] == ["2000D"] and unknown == ["99999Z"]
    # no headings: grouped by rating, easiest first
    secs, unknown = sheets.parse_import("2000D 2000A 2000B 99999Z")
    assert [s["title"] for s in secs] == ["800", "1200", "1800"] and unknown == ["99999Z"]
    with pytest.raises(sheets.SheetError):
        sheets.parse_import("nothing here")


def test_create_view_progress_and_delete(world):  # noqa: F811
    w = world
    with pytest.raises(sheets.SheetError, match="name"):
        sheets.create(w.a["id"], " ", "2000A")
    preview = sheets.create(w.a["id"], "Mine", "2000A 2000B 2000C", dry_run=True)
    assert preview["total"] == 3 and "id" not in preview
    sid = sheets.create(w.a["id"], "Mine", "2000A 2000B 2000C")["id"]
    _touch(w.a["id"], "2000A", 1)
    _touch(w.a["id"], "2000B", 0)
    d = sheets.detail(sheets.get(sid), w.a["id"])
    states = {p["key"]: p["state"] for s in d["sections"] for p in s["problems"]}
    assert states == {"2000A": "solved", "2000B": "tried", "2000C": None}
    assert d["solved"] == 1 and d["total"] == 3 and d["mine"]
    assert [x["id"] for x in sheets.listing(w.a["id"])["mine"]] == [sid]
    assert sheets.listing(w.b["id"])["mine"] == []  # listed only for the owner...
    assert sheets.detail(sheets.get(sid), w.b["id"])["solved"] == 0  # ...but anyone with the link can open it
    with pytest.raises(sheets.SheetError):
        sheets.delete(w.b["id"], sid)
    sheets.delete(w.a["id"], sid)
    assert sheets.get(sid) is None


async def test_solo_practice_from_a_sheet_skips_solved(world):  # noqa: F811
    w = world
    sid = sheets.create(w.a["id"], "Mine", "# One\n2000A 2000B 2000C\n# Two\n2001A 2001B")["id"]
    _touch(w.a["id"], "2000A", 1)
    _touch(w.a["id"], "2000B", 0)  # tried but not solved: still offered
    code = service.create(w.a, "solo", "icpc", {"count": 5, "sheet": {"id": sid, "sections": [0]}})
    m = await wait_running(code)
    keys = [p["problem_key"] for p in store.problems(m["id"])]
    assert sorted(keys) == ["2000B", "2000C"]  # only section One, minus the solved one
    assert json.loads(m["settings"])["sheet"] == {"id": sid, "sections": [0]}
    service.forfeit(w.a, code)
    db.execute("UPDATE touched SET solved = 1 WHERE user_id = ? AND problem_key = '2000B'", (w.a["id"],))
    _touch(w.a["id"], "2000C", 1)
    with pytest.raises(service.MatchError, match="solved every problem"):
        service.create(w.a, "solo", "icpc", {"count": 2, "sheet": {"id": sid, "sections": [0]}})


def test_sheet_settings_validation(world):  # noqa: F811
    w = world
    sid = sheets.create(w.a["id"], "Mine", "2000A 2000B")["id"]
    with pytest.raises(settings_mod.SettingsError, match="solo practice"):
        settings_mod.clean({"sheet": {"id": sid}}, "icpc", "friend")
    with pytest.raises(settings_mod.SettingsError, match="doesn't exist"):
        settings_mod.clean({"sheet": {"id": "nope"}}, "icpc", "solo")
    with pytest.raises(settings_mod.SettingsError, match="section"):
        settings_mod.clean({"sheet": {"id": sid, "sections": [5]}}, "icpc", "solo")
    with pytest.raises(settings_mod.SettingsError, match="not both"):
        settings_mod.clean({"sheet": {"id": sid}, "custom_problems": "2000A"}, "icpc", "solo")
    assert settings_mod.clean({"sheet": {"id": "ladder"}}, "lockout", "solo")["sheet"] == {"id": "ladder", "sections": []}


def test_cp31_is_built_in():
    from app import sheets as sh
    secs = sh.cp31_sections()
    assert [s["title"] for s in secs] == [str(r) for r in range(800, 2000, 100)]
    assert all(len(s["problems"]) == 31 and len(set(s["problems"])) == 31 for s in secs)
    assert "1807G1" in secs[3]["problems"]  # listed upstream as 1807G
    assert sh.BUILTIN and list(sh.BUILTIN)[0] == "cp31"
