from app.core.icpc import score_icpc
from app.core.lockout import decided, open_points, score_lockout
from app.core.team import score_team, team_input
from app.models import PlayerInput, Sub

START = 18 * 3600  # "18:00"
END = START + 3600
PROBS = ("A", "B", "C")


def t(hh, mm, ss=0):
    return hh * 3600 + mm * 60 + ss


def player(pid, problems=PROBS, end=END, bonus=0, forfeited=False):
    return PlayerInput(pid, end, problems, bonus, forfeited)


def sub(i, pid, prob, verdict, time):
    return Sub(i, pid, prob, verdict, time)


def by_player(rows):
    return {r.player: r for r in rows}


# ---------------- ICPC ----------------

def test_icpc_example_62_vs_30():
    subs = [
        sub(1, "p1", "A", "WRONG_ANSWER", t(18, 10)),
        sub(2, "p1", "A", "WRONG_ANSWER", t(18, 15)),
        sub(3, "p1", "A", "OK", t(18, 22)),
        sub(4, "p2", "A", "OK", t(18, 30)),
    ]
    rows = score_icpc(START, [player("p1"), player("p2")], subs)
    r = by_player(rows)
    assert r["p1"].penalty == 62 and r["p2"].penalty == 30
    assert r["p2"].place == 1 and r["p1"].place == 2
    assert rows[0].player == "p2"


def test_icpc_more_solved_beats_lower_penalty():
    subs = [sub(1, "p1", "A", "OK", t(18, 50)), sub(2, "p1", "B", "OK", t(18, 55)),
            sub(3, "p2", "A", "OK", t(18, 1))]
    r = by_player(score_icpc(START, [player("p1"), player("p2")], subs))
    assert r["p1"].place == 1 and r["p2"].place == 2


def test_icpc_compilation_error_no_penalty():
    subs = [sub(1, "p1", "A", "COMPILATION_ERROR", t(18, 5)), sub(2, "p1", "A", "OK", t(18, 10))]
    r = by_player(score_icpc(START, [player("p1")], subs))
    assert r["p1"].penalty == 10 and r["p1"].cells["A"].tries == 0


def test_icpc_all_rejected_verdicts_count():
    verdicts = ["WRONG_ANSWER", "TIME_LIMIT_EXCEEDED", "RUNTIME_ERROR", "MEMORY_LIMIT_EXCEEDED",
                "IDLENESS_LIMIT_EXCEEDED", "CHALLENGED", "SKIPPED"]
    subs = [sub(i, "p1", "A", v, t(18, 1, i)) for i, v in enumerate(verdicts)]
    subs.append(sub(99, "p1", "A", "OK", t(18, 3)))
    r = by_player(score_icpc(START, [player("p1")], subs))
    assert r["p1"].penalty == 3 + 20 * len(verdicts)


def test_icpc_submissions_outside_window_ignored():
    subs = [
        sub(1, "p1", "A", "WRONG_ANSWER", START - 1),   # before start
        sub(2, "p1", "A", "OK", START),                  # exactly at start counts
        sub(3, "p1", "B", "OK", END),                    # exactly at end does not
        sub(4, "p1", "C", "OK", END + 100),
        sub(5, "p1", "Z", "OK", t(18, 5)),               # not a match problem
    ]
    r = by_player(score_icpc(START, [player("p1")], subs))
    assert r["p1"].solved == 1 and r["p1"].penalty == 0


def test_icpc_wrong_after_ok_ignored():
    subs = [sub(1, "p1", "A", "OK", t(18, 10)), sub(2, "p1", "A", "WRONG_ANSWER", t(18, 11)),
            sub(3, "p1", "A", "OK", t(18, 12))]
    r = by_player(score_icpc(START, [player("p1")], subs))
    assert r["p1"].penalty == 10 and r["p1"].cells["A"].solved_at == t(18, 10)


def test_icpc_unsolved_adds_no_penalty_but_shows_tries():
    subs = [sub(1, "p1", "B", "WRONG_ANSWER", t(18, 10)), sub(2, "p1", "A", "OK", t(18, 20))]
    r = by_player(score_icpc(START, [player("p1")], subs))
    assert r["p1"].penalty == 20 and r["p1"].cells["B"].tries == 1


def test_icpc_tie_broken_by_earlier_last_ok():
    # both: 2 solved, penalty 40. p1's last OK is earlier.
    subs = [sub(1, "p1", "A", "OK", t(18, 5)), sub(2, "p1", "B", "OK", t(18, 35)),
            sub(3, "p2", "A", "OK", t(18, 20)), sub(4, "p2", "B", "OK", t(18, 20, 30)),
            sub(5, "p2", "C", "COMPILATION_ERROR", t(18, 50))]
    r = by_player(score_icpc(START, [player("p1"), player("p2")], subs))
    assert r["p1"].penalty == r["p2"].penalty == 40
    assert r["p2"].place == 1 and r["p1"].place == 2  # p2 last OK 18:20:30 < p1 18:35


def test_icpc_full_tie_is_draw_and_zero_zero_is_draw():
    subs = [sub(1, "p1", "A", "OK", t(18, 5)), sub(2, "p2", "A", "OK", t(18, 5))]
    rows = score_icpc(START, [player("p1"), player("p2")], subs)
    assert [r.place for r in rows] == [1, 1]
    rows = score_icpc(START, [player("p1"), player("p2", bonus=-40)], [])
    assert [r.place for r in rows] == [1, 1]


def test_icpc_n_players_shared_ranks():
    subs = [sub(1, "a", "A", "OK", t(18, 10)), sub(2, "b", "A", "OK", t(18, 10)),
            sub(3, "c", "A", "OK", t(18, 30)), sub(4, "d", "B", "WRONG_ANSWER", t(18, 2))]
    rows = score_icpc(START, [player(x) for x in "abcde"], subs)
    places = {r.player: r.place for r in rows}
    assert places == {"a": 1, "b": 1, "c": 3, "d": 4, "e": 4}


def test_icpc_testing_marks_pending():
    subs = [sub(1, "p1", "A", "TESTING", t(18, 10))]
    r = by_player(score_icpc(START, [player("p1")], subs))
    assert r["p1"].cells["A"].pending and r["p1"].solved == 0


def test_icpc_penalty_bonus_handicap():
    subs = [sub(1, "p1", "A", "OK", t(18, 30)), sub(2, "p2", "A", "OK", t(18, 10))]
    r = by_player(score_icpc(START, [player("p1", bonus=-40), player("p2")], subs))
    assert r["p1"].penalty == -10 and r["p1"].place == 1


def test_icpc_late_start_adds_to_each_solve():
    subs = [sub(1, "p1", "A", "OK", t(18, 10)), sub(2, "p1", "B", "OK", t(18, 20)),
            sub(3, "p2", "A", "OK", t(18, 30)), sub(4, "p2", "B", "OK", t(18, 35))]
    late = PlayerInput("p1", END, PROBS, late_s=20 * 60)
    r = by_player(score_icpc(START, [late, player("p2")], subs))
    assert r["p1"].cells["A"].minute == 30 and r["p1"].penalty == 30 + 40
    assert r["p2"].penalty == 65 and r["p2"].place == 1


def test_icpc_one_shot_loses_problem_on_wrong_answer():
    subs = [sub(1, "p1", "A", "WRONG_ANSWER", t(18, 5)), sub(2, "p1", "A", "OK", t(18, 9)),
            sub(3, "p1", "B", "COMPILATION_ERROR", t(18, 6)), sub(4, "p1", "B", "OK", t(18, 12)),
            sub(5, "p2", "A", "WRONG_ANSWER", t(18, 5)), sub(6, "p2", "A", "OK", t(18, 9))]
    shot = PlayerInput("p1", END, PROBS, one_shot=True)
    r = by_player(score_icpc(START, [shot, player("p2")], subs))
    assert r["p1"].cells["A"].locked and not r["p1"].cells["A"].solved
    assert r["p1"].cells["B"].solved  # a compilation error is not a wrong answer
    assert r["p1"].solved == 1 and r["p2"].solved == 1 and r["p2"].penalty == 29


def test_icpc_one_shot_waits_for_testing():
    subs = [sub(1, "p1", "A", "TESTING", t(18, 5))]
    shot = PlayerInput("p1", END, PROBS, one_shot=True)
    cell = by_player(score_icpc(START, [shot], subs))["p1"].cells["A"]
    assert cell.pending and not cell.locked


def test_lockout_late_start_and_one_shot():
    pts = {"A": 1, "B": 2}
    subs = [sub(1, "p1", "A", "OK", t(18, 10)), sub(2, "p2", "A", "OK", t(18, 25)),
            sub(3, "p2", "B", "WRONG_ANSWER", t(18, 5)), sub(4, "p2", "B", "OK", t(18, 6)),
            sub(5, "p1", "B", "OK", t(18, 50))]
    p1 = PlayerInput("p1", END, ("A", "B"), late_s=20 * 60)  # A counts at 18:30, after p2's 18:25
    p2 = PlayerInput("p2", END, ("A", "B"), one_shot=True)   # B is lost to the wrong answer
    r = by_player(score_lockout(START, [p1, p2], pts, subs))
    assert r["p2"].cells["A"].first and r["p2"].points == 1
    assert r["p2"].cells["B"].locked and r["p1"].cells["B"].first and r["p1"].points == 2


def test_icpc_extra_time_per_player_end():
    subs = [sub(1, "p1", "A", "OK", END + 300), sub(2, "p2", "A", "OK", END + 300)]
    r = by_player(score_icpc(START, [player("p1", end=END + 600), player("p2")], subs))
    assert r["p1"].solved == 1 and r["p2"].solved == 0


def test_icpc_per_player_problem_sets():
    subs = [sub(1, "p1", "X1", "OK", t(18, 10)), sub(2, "p2", "Y1", "OK", t(18, 20)),
            sub(3, "p2", "X1", "OK", t(18, 5))]  # p2 solving p1's problem does not count
    rows = score_icpc(START, [player("p1", ("X1", "X2")), player("p2", ("Y1", "Y2"))], subs)
    r = by_player(rows)
    assert r["p1"].place == 1 and r["p2"].penalty == 20


def test_icpc_forfeit_ranks_last():
    subs = [sub(1, "p1", "A", "OK", t(18, 10))]
    r = by_player(score_icpc(START, [player("p1", forfeited=True), player("p2")], subs))
    assert r["p2"].place == 1 and r["p1"].place == 2


# ---------------- Lockout ----------------

POINTS = {"A": 100, "B": 200, "C": 300, "D": 400, "E": 500}


def lp(pid, end=END):
    return PlayerInput(pid, end, tuple(POINTS))


def test_lockout_first_solver_gets_points():
    subs = [sub(1, "p1", "A", "OK", t(18, 10)), sub(2, "p2", "A", "OK", t(18, 5)),
            sub(3, "p1", "B", "OK", t(18, 20))]
    r = by_player(score_lockout(START, [lp("p1"), lp("p2")], POINTS, subs))
    assert r["p2"].points == 100 and r["p1"].points == 200
    assert r["p1"].cells["A"].solved and not r["p1"].cells["A"].first
    assert r["p1"].place == 1


def test_lockout_same_second_split():
    subs = [sub(1, "p1", "C", "OK", t(18, 10)), sub(2, "p2", "C", "OK", t(18, 10))]
    rows = score_lockout(START, [lp("p1"), lp("p2"), lp("p3")], POINTS, subs)
    r = by_player(rows)
    assert r["p1"].points == r["p2"].points == 150
    assert r["p1"].place == r["p2"].place == 1 and r["p3"].place == 3


def test_lockout_wrong_answers_cost_nothing():
    subs = [sub(1, "p1", "A", "WRONG_ANSWER", t(18, 1)), sub(2, "p1", "A", "OK", t(18, 2)),
            sub(3, "p2", "B", "OK", t(18, 30))]
    r = by_player(score_lockout(START, [lp("p1"), lp("p2")], POINTS, subs))
    assert r["p1"].points == 100 and r["p2"].points == 200 and r["p2"].place == 1


def test_lockout_tie_break_earlier_last_scoring_ok():
    subs = [sub(1, "p1", "C", "OK", t(18, 40)), sub(2, "p2", "A", "OK", t(18, 5)),
            sub(3, "p2", "B", "OK", t(18, 30))]
    r = by_player(score_lockout(START, [lp("p1"), lp("p2")], POINTS, subs))
    assert r["p1"].points == r["p2"].points == 300
    assert r["p2"].place == 1


def test_lockout_draw():
    subs = [sub(1, "p1", "A", "OK", t(18, 5)), sub(2, "p2", "A", "OK", t(18, 5))]
    rows = score_lockout(START, [lp("p1"), lp("p2")], POINTS, subs)
    assert [r.place for r in rows] == [1, 1]


def test_lockout_early_finish_with_default_points():
    # 1500 total. p1 takes D+A+C = 800, 700 still open: 0 + 700 < 800 -> decided.
    subs = [sub(1, "p1", "D", "OK", t(18, 10)), sub(2, "p1", "A", "OK", t(18, 11)),
            sub(3, "p1", "C", "OK", t(18, 12))]
    rows = score_lockout(START, [lp("p1"), lp("p2")], POINTS, subs)
    assert open_points(rows, POINTS) == 700
    assert decided(rows, POINTS, {"p1", "p2"})


def test_lockout_not_finished_while_catchable():
    # p1 has C+D = 700, 800 open: p2 could still reach 800.
    subs = [sub(1, "p1", "D", "OK", t(18, 10)), sub(2, "p1", "C", "OK", t(18, 11))]
    rows = score_lockout(START, [lp("p1"), lp("p2")], POINTS, subs)
    assert not decided(rows, POINTS, {"p1", "p2"})


def test_lockout_exactly_801_wins_immediately():
    pts = {"A": 100, "B": 200, "C": 301, "D": 400, "E": 499}  # 1500 total, 801 reachable
    subs = [sub(1, "p1", "A", "OK", t(18, 1)), sub(2, "p1", "C", "OK", t(18, 2)),
            sub(3, "p1", "D", "OK", t(18, 3))]
    rows = score_lockout(START, [lp("p1"), lp("p2")], pts, subs)
    assert by_player(rows)["p1"].points == 801
    assert open_points(rows, pts) == 699
    assert decided(rows, pts, {"p1", "p2"})


def test_lockout_not_decided_when_testing_pending():
    subs = [sub(1, "p1", "E", "OK", t(18, 10)), sub(2, "p1", "D", "OK", t(18, 11)),
            sub(3, "p2", "C", "TESTING", t(18, 12))]
    rows = score_lockout(START, [lp("p1"), lp("p2")], POINTS, subs)
    assert by_player(rows)["p1"].points == 900
    assert not decided(rows, POINTS, {"p1", "p2"})


def test_lockout_player_out_of_time_cannot_catch_up():
    subs = [sub(1, "p1", "A", "OK", t(18, 10))]
    rows = score_lockout(START, [lp("p1"), lp("p2")], POINTS, subs)
    assert not decided(rows, POINTS, {"p1", "p2"})
    assert decided(rows, POINTS, {"p1"})


def test_lockout_n_players():
    subs = [sub(1, "a", "E", "OK", t(18, 5)), sub(2, "b", "D", "OK", t(18, 6)),
            sub(3, "c", "C", "OK", t(18, 7)), sub(4, "d", "C", "OK", t(18, 8))]
    rows = score_lockout(START, [lp(x) for x in "abcd"], POINTS, subs)
    assert [(r.player, r.points, r.place) for r in rows] == [
        ("a", 500, 1), ("b", 400, 2), ("c", 300, 3), ("d", 0, 4)]


def test_lockout_all_taken_is_decided_even_if_tied():
    pts = {"A": 100, "B": 100}
    subs = [sub(1, "p1", "A", "OK", t(18, 5)), sub(2, "p2", "B", "OK", t(18, 6))]
    rows = score_lockout(START, [PlayerInput("p1", END, ("A", "B")), PlayerInput("p2", END, ("A", "B"))], pts, subs)
    assert decided(rows, pts, {"p1", "p2"})
    assert by_player(rows)["p1"].place == 1  # earlier last scoring OK


# ---------------- Team ----------------

def test_team_penalty_across_members():
    teams = {"T1": team_input("T1", END, PROBS), "T2": team_input("T2", END, PROBS)}
    members = {"m1": "T1", "m2": "T1", "x1": "T2"}
    subs = [sub(1, "m1", "A", "WRONG_ANSWER", t(18, 20)), sub(2, "m2", "A", "OK", t(18, 35)),
            sub(3, "m1", "A", "WRONG_ANSWER", t(18, 40)),   # after the team's OK: ignored
            sub(4, "x1", "A", "OK", t(18, 50))]
    r = by_player(score_team(START, teams, members, subs))
    assert r["T1"].penalty == 55 and r["T1"].solved == 1
    assert r["T2"].penalty == 50
    assert r["T2"].place == 1


def test_team_icpc_penalties_from_several_members():
    from app.core.team import solvers
    teams = {0: team_input(0, END, PROBS), 1: team_input(1, END, PROBS)}
    members = {"a": 0, "b": 0, "c": 1, "d": 1}
    subs = [
        sub(1, "a", "A", "WRONG_ANSWER", t(18, 5)),
        sub(2, "b", "A", "TIME_LIMIT_EXCEEDED", t(18, 8)),
        sub(3, "b", "A", "COMPILATION_ERROR", t(18, 9)),   # never counts
        sub(4, "a", "A", "OK", t(18, 30)),                 # team A: 30 + 2*20 = 70
        sub(5, "b", "A", "OK", t(18, 31)),                 # later OK by a teammate: ignored
        sub(6, "c", "B", "WRONG_ANSWER", t(18, 2)),
        sub(7, "d", "B", "OK", t(18, 10)),                 # team B: 10 + 20 = 30
        sub(8, "c", "C", "WRONG_ANSWER", t(18, 20)),       # unsolved: no penalty
    ]
    r = by_player(score_team(START, teams, members, subs))
    assert (r[0].solved, r[0].penalty) == (1, 70)
    assert (r[1].solved, r[1].penalty) == (1, 30)
    assert r[1].place == 1 and r[0].place == 2
    assert r[1].cells["C"].tries == 1 and not r[1].cells["C"].solved
    who = solvers(subs, members)
    assert who[(0, "A")] == "a" and who[(1, "B")] == "d"


def test_team_member_window_after_forfeit():
    """A member who forfeited stops counting; their teammate keeps playing."""
    teams = {0: team_input(0, END, PROBS), 1: team_input(1, END, PROBS)}
    members = {"a": 0, "b": 0, "c": 1, "d": 1}
    ends = {"a": t(18, 10), "b": END, "c": END, "d": END}
    subs = [sub(1, "a", "A", "OK", t(18, 20)),   # after a's forfeit: ignored
            sub(2, "b", "B", "OK", t(18, 25))]
    r = by_player(score_team(START, teams, members, subs, ends))
    assert r[0].solved == 1 and r[0].cells["B"].solved and not r[0].cells["A"].solved


def test_team_lockout_claim_tie_and_clinch():
    from app.core.team import score_team_lockout
    pts = {"A": 100, "B": 200, "C": 300}
    teams = {0: team_input(0, END, PROBS), 1: team_input(1, END, PROBS)}
    members = {"a": 0, "b": 0, "c": 1, "d": 1}
    subs = [
        sub(1, "b", "A", "OK", t(18, 5)),     # team 0 claims A
        sub(2, "c", "A", "OK", t(18, 6)),     # too late
        sub(3, "a", "B", "OK", t(18, 9)),     # same second as d: B is split
        sub(4, "d", "B", "OK", t(18, 9)),
        sub(5, "a", "B", "WRONG_ANSWER", t(18, 1)),  # wrong tries cost nothing
    ]
    rows = score_team_lockout(START, teams, members, pts, subs)
    r = by_player(rows)
    assert r[0].points == 200 and r[1].points == 100
    assert r[0].cells["A"].first and not r[1].cells["A"].first
    assert r[0].cells["B"].points == 100 and r[1].cells["B"].points == 100
    # C (300) is still open: team 1 can reach 400 > 200, so not decided
    assert not decided(rows, pts, {0, 1})
    # team 1 can no longer score (all members out of time): decided for team 0
    assert decided(rows, pts, {0})
    # team 0 takes C: 500 vs 100 with nothing open
    rows = score_team_lockout(START, teams, members, pts, subs + [sub(6, "b", "C", "OK", t(18, 20))])
    assert decided(rows, pts, {0, 1}) and by_player(rows)[0].place == 1


def test_team_balance_shuffle_and_can_start():
    import random

    from app.core.team import balance, can_start, gap, shuffle
    ratings = {"a": 2400, "b": 1200, "c": 1900, "d": 1700}
    teams = balance(ratings, 2)
    assert sorted(teams.values()) == [0, 0, 1, 1]
    assert gap(ratings, teams) == 0  # 2400+1200 vs 1900+1700
    assert teams["a"] == teams["b"]
    six = {"p1": 2100, "p2": 2000, "p3": 1500, "p4": 1400, "p5": 1300, "p6": 900}
    t6 = balance(six, 3)
    assert sorted(t6.values()) == [0, 0, 0, 1, 1, 1] and gap(six, t6) == 200  # best possible split
    three = balance({"x": 1500, "y": 1600, "z": 1400}, 2)
    assert sorted(list(three.values()).count(t) for t in (0, 1)) == [1, 2]  # sizes as even as possible
    sh = shuffle(list(ratings), 2, random.Random(3))
    assert sorted(sh.values()) == [0, 0, 1, 1]
    assert can_start({"a": 0, "b": 0, "c": 1, "d": 1}, 2) is None
    assert "1 more player" in can_start({"a": 0, "b": 0, "c": 1}, 2)
    msg = can_start({"a": 0, "b": 0, "c": 0, "d": 1}, 3)
    assert "2 more players" in msg
    msg = can_start({"a": 0, "b": 0, "c": 0, "d": 1}, 2)
    assert "even" in msg
