import random
import time

from neuroretain import config, rules

DAY = rules.DAY
NOW = time.time()


def offer(skill_id=1, days_ago=0.0, postponed=False):
    at = NOW - days_ago * DAY
    return {
        "skill_id": skill_id,
        "reason": "review",
        "at": at,
        "postponed_at": at if postponed else None,
    }


def answers(skill_id=1, n=1, after=NOW, rapid=False):
    return [{"answered_at": after + i, "skill_ids": [skill_id], "rapid": rapid} for i in range(n)]


def skill(skill_id, level, mastery, items=3):
    return {"skill_id": skill_id, "level": level, "mastery": mastery, "practice_items": items}


def test_rapid_and_engagement():
    assert rules.is_rapid(config.RAPID_SECONDS - 0.1) and not rules.is_rapid(config.RAPID_SECONDS)
    assert rules.engagement([]) == 1.0
    three_rapid = rules.engagement([True] * 3)
    assert three_rapid < config.HOLD_BELOW_E < rules.engagement([True] * 2)
    assert rules.engagement([True] * 3 + [False] * 2) > config.RESUME_ABOVE_E


def test_guard_has_hysteresis():
    mid = (config.HOLD_BELOW_E + config.RESUME_ABOVE_E) / 2  # di antara ambang masuk dan keluar
    assert rules.next_guard("go", mid, 0.0) == "go"
    assert rules.next_guard("hold", mid, 0.0) == "hold"
    assert rules.next_guard("go", 0.3, 0.0) == "hold" and rules.next_guard("go", 1.0, 0.6) == "hold"
    assert rules.next_guard("hold", 0.7, 0.2) == "go"
    assert rules.next_guard("hold", 0.7, 0.4) == "hold"  # A belum cukup turun


def test_offer_status_and_expired_share():
    fresh, old = offer(days_ago=0), offer(days_ago=3)
    assert rules.offer_status(fresh, [], NOW) == "offered"
    assert rules.offer_status(fresh, answers(n=config.QUIZ_ITEMS), NOW) == "done"
    assert rules.offer_status(fresh, answers(skill_id=2, n=5), NOW) == "offered"  # skill lain
    assert rules.offer_status(fresh, answers(n=5, rapid=True), NOW) == "offered"  # tebakan
    assert rules.offer_status(old, [], NOW) == "expired"
    assert rules.offer_status(offer(days_ago=3, postponed=True), [], NOW) == "postponed"
    assert rules.expired_share([], [], NOW) == 0.0
    postponed = offer(days_ago=3, postponed=True)
    assert rules.expired_share([old, fresh, postponed], [], NOW) == 0.5  # penundaan tidak dihitung
    assert rules.expired_share([offer(days_ago=30)], [], NOW) == 0.0  # di luar jendela


def test_budget_per_day_and_week():
    assert rules.budget_left([], NOW)
    assert not rules.budget_left([offer(days_ago=0)], NOW)
    assert not rules.budget_left([offer(days_ago=0, postponed=True)], NOW)  # tunda: hari ini habis
    week = [offer(days_ago=d) for d in (1.5, 2.5, 3.5)]
    assert not rules.budget_left(week, NOW)
    assert rules.budget_left([offer(days_ago=d, postponed=True) for d in (1.5, 2.5, 3.5)], NOW)
    assert rules.budget_left([offer(days_ago=d) for d in (1.5, 2.5, 8)], NOW)


def test_choose_offer_prefers_weakest_review_and_respects_gap():
    skills = [skill(1, "review", 0.3), skill(2, "review", 0.2), skill(3, "review", 0.1, items=0)]
    never_probe = random.Random(0)
    never_probe.random = lambda: 1.0
    assert rules.choose_offer(skills, [], NOW, never_probe)[0]["skill_id"] == 2  # 3 tanpa soal
    recent = [offer(skill_id=2, days_ago=1)]
    assert rules.choose_offer(skills, recent, NOW, never_probe)[0]["skill_id"] == 1
    assert rules.choose_offer([skill(4, "ok", 0.9)], [], NOW, never_probe) is None


def test_probe_share_is_about_fifteen_percent():
    skills = [skill(1, "review", 0.2), skill(2, "ok", 0.9), skill(3, "ok", 0.8)]
    reasons = [rules.choose_offer(skills, [], NOW, random.Random(seed))[1] for seed in range(4000)]
    share = reasons.count("probe") / len(reasons)
    assert abs(share - config.PROBE_SHARE) < 0.02
