"""Aturan orkestrasi demo: kapan siswa diajak berlatih dan kapan ajakan ditahan.

Semua fungsi murni (tanpa I/O dan tanpa jam sendiri). Ajakan (``offer``) adalah dict dengan
``skill_id``, ``reason``, ``at`` dan ``postponed_at``; jawaban adalah dict dengan
``answered_at``, ``skill_ids`` dan ``rapid``. Waktu dalam detik POSIX.
"""

import random
from datetime import datetime

from neuroretain import config

DAY = 86400.0


def is_rapid(seconds: float) -> bool:
    """Return whether an answer came too fast to be a real attempt."""
    # shortcut: batas tetap karena waktu rata-rata per soal belum tercatat; ganti dengan rumus
    # deck min(10 s, maks(3 s, 10% rerata soal)) begitu log jawaban cukup.
    return seconds < config.RAPID_SECONDS


def engagement(rapid_flags: list[bool]) -> float:
    """Return E, the EWMA of serious (not rapid) answers; 1 before any answer."""
    value = 1.0
    for rapid in rapid_flags:
        value += config.EWMA_ALPHA * ((0.0 if rapid else 1.0) - value)
    return value


def answered(offer: dict, answers: list[dict]) -> int:
    """Count serious (not rapid) answers on the offer's skill given after it was offered."""
    return sum(
        a["answered_at"] >= offer["at"] and offer["skill_id"] in a["skill_ids"] and not a["rapid"]
        for a in answers
    )


def offer_status(offer: dict, answers: list[dict], now: float) -> str:
    """Return ``postponed``, ``done``, ``expired`` or ``offered``."""
    if offer["postponed_at"] is not None:
        return "postponed"
    if answered(offer, answers) >= config.QUIZ_ITEMS:
        return "done"
    if now - offer["at"] > config.QUIZ_EXPIRY_HOURS * 3600:
        return "expired"
    return "offered"


def expired_share(offers: list[dict], answers: list[dict], now: float) -> float:
    """Return A, the share of recent offers that expired; postponing does not count."""
    statuses = [
        offer_status(o, answers, now)
        for o in offers
        if now - o["at"] < config.GUARD_WINDOW_DAYS * DAY
    ]
    counted = [s for s in statuses if s != "postponed"]
    return sum(s == "expired" for s in counted) / len(counted) if counted else 0.0


def next_guard(state: str, e: float, a: float) -> str:
    """Return the Fatigue Guard state (``go`` or ``hold``); entry and exit differ (hysteresis)."""
    if state == "go" and (e < config.HOLD_BELOW_E or a > config.HOLD_ABOVE_A):
        return "hold"
    if state == "hold" and e > config.RESUME_ABOVE_E and a < config.RESUME_BELOW_A:
        return "go"
    return state


def same_day(a: float, b: float) -> bool:
    """Return whether two times fall on the same local calendar day."""
    return datetime.fromtimestamp(a).date() == datetime.fromtimestamp(b).date()


def budget_left(offers: list[dict], now: float) -> bool:
    """Return whether another offer fits today's and this week's quota.

    Any offer today, postponed or not, uses today's slot; postponed offers do not use the week.
    """
    today = sum(same_day(o["at"], now) for o in offers)
    week = sum(now - o["at"] < 7 * DAY and o["postponed_at"] is None for o in offers)
    return today < config.QUIZ_PER_DAY and week < config.QUIZ_PER_WEEK


def choose_offer(
    skills: list[dict], offers: list[dict], now: float, rng: random.Random
) -> tuple[dict, str] | None:
    """Pick the skill to offer and why (``review`` or ``probe``), or None.

    Only skills with practice items and not offered in the last ``MIN_GAP_DAYS`` qualify. With
    probability ``PROBE_SHARE`` a skill rated ``ok`` is checked at random, so the model also sees
    outcomes on skills it believes are fine; otherwise the lowest estimate rated ``review`` wins.
    """
    recent = {o["skill_id"] for o in offers if now - o["at"] < config.MIN_GAP_DAYS * DAY}
    usable = [s for s in skills if s["practice_items"] and s["skill_id"] not in recent]
    ok = [s for s in usable if s["level"] == "ok"]
    review = sorted((s for s in usable if s["level"] == "review"), key=lambda s: s["mastery"])
    if rng.random() < config.PROBE_SHARE and ok:
        return rng.choice(ok), "probe"
    return (review[0], "review") if review else None
