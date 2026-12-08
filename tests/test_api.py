import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from neuroretain import config
from neuroretain.api import create_app
from neuroretain.inference import Predictor

PROBLEM = "application/problem+json"
T0 = datetime(2026, 3, 10, 8, 0, tzinfo=UTC)


@pytest.fixture(scope="module")
def model_dir(exported, tmp_path_factory):
    """Copy of the exported model in which the first skill has no known item."""
    target = tmp_path_factory.mktemp("api") / "model"
    shutil.copytree(exported[0], target)
    manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
    hidden = manifest["skills"][0]["skill_index"]
    for item in manifest["items"]:
        item["unseen"] = item["unseen"] or hidden in item["skill_indices"]
    assert any(not item["unseen"] for item in manifest["items"])
    (target / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return target


@pytest.fixture(scope="module")
def client(model_dir):
    with TestClient(create_app(model_dir)) as test_client:
        yield test_client


def problem(response, status, kind):
    assert response.status_code == status, response.text
    assert response.headers["content-type"] == PROBLEM
    body = response.json()
    assert body["status"] == status
    assert body["type"] == (kind if kind == "about:blank" else f"/problems/{kind}")
    return body.get("errors", [])


def event(minutes, correct, **what):
    return {"correct": correct, "end_time": (T0 + timedelta(minutes=minutes)).isoformat(), **what}


def test_model_card_and_skill_catalog(client, model_dir):
    assert client.get("/v1/health").json() == {"status": "ok", "model": "neuroretain-test"}
    card = client.get("/v1/model").json()
    assert card["max_horizon_days"] == config.API_MAX_HORIZON_DAYS and card["limitations"]
    skills = client.get("/v1/skills").json()["items"]
    assert len(skills) == Predictor(model_dir).n_skills
    assert [s["has_estimate"] for s in skills].count(False) >= 1
    elemen = skills[0]["elemen"]
    assert client.get("/v1/skills", params={"elemen": elemen}).json()["items"]
    errors = problem(client.get("/v1/skills?elemen=Sejarah"), 422, "validation-error")
    assert errors[0]["parameter"] == "elemen" and elemen in errors[0]["detail"]


def test_estimates_equal_the_inference_interface(client, model_dir):
    predictor = Predictor(model_dir)
    items = predictor.manifest["items"]  # skill 105 berindeks 5
    known = next(i for i in items if not i["unseen"] and 5 not in i["skill_indices"])["problem_id"]
    history = [
        event(0, True, problem_id=known),
        event(5, False, skill_ids=[105], hint_count=2, saw_answer=True),
        event(9, True, problem_id=999_999, skill_ids=[105]),  # soal di luar bank soal
    ]
    as_of = T0 + timedelta(days=2)
    body = {"history": history[::-1], "as_of": as_of.isoformat(), "horizons_days": [7, 0, 7]}
    answer = client.post("/v1/mastery-estimates", json=body)
    assert answer.status_code == 200, answer.text
    answer = answer.json()
    assert answer["model"]["name"] == "neuroretain-test"
    assert answer["as_of"] == "2026-03-12T08:00:00Z"
    assert answer["student"] == {
        "n_interactions": 3,
        "n_correct": 2,
        "n_outside_bank": 2,
        "last_interaction_at": "2026-03-10T08:09:00Z",
    }
    expected = predictor.predict_mastery(history, (0, 7), as_of)
    assert len(answer["skills"]) == len(expected)
    for got, want in zip(answer["skills"], expected, strict=True):
        assert got["skill_id"] == want["skill_id"] and got["n_practice"] == want["n_practice"]
        assert got["estimates"] == [
            {"horizon_days": h, "mastery": want["mastery"][str(h)]} for h in (0, 7)
        ]
        if got["estimates"][0]["mastery"] is None:
            assert got["basis"] == "unavailable"
        else:
            assert got["basis"] == ("practiced" if got["n_practice"] else "prior_only")
    by_basis = {s["basis"] for s in answer["skills"]}
    assert by_basis == {"practiced", "prior_only", "unavailable"}
    second = next(s for s in answer["skills"] if s["skill_id"] == 105)
    assert (second["n_practice"], second["n_correct"]) == (2, 1)
    assert second["last_practiced_at"] == "2026-03-10T08:09:00Z"
    assert second["days_since_practice"] == pytest.approx(2 - 9 / 1440)

    body["practiced_only"] = True
    only = client.post("/v1/mastery-estimates", json=body).json()["skills"]
    assert only and all(s["n_practice"] > 0 for s in only)
    empty = client.post("/v1/mastery-estimates", json={"history": []}).json()
    assert empty["as_of"] is None and all(s["n_practice"] == 0 for s in empty["skills"])


@pytest.mark.parametrize(
    ("change", "kind", "pointer"),
    [
        ({"history": [{"correct": True, "end_time": "2026-03-10T08:00:00", "skill_ids": [101]}]},
         "validation-error", "#/history/0/end_time"),  # tanpa zona waktu
        ({"horizons_days": [0, 30]}, "unsupported-horizon", "#/horizons_days"),
        ({"history": [event(0, True, skill_ids=[101]), event(1, True, problem_id=999_999)]},
         "validation-error", "#/history/1/problem_id"),
        ({"history": [event(0, True, skill_ids=[7])]}, "validation-error",
         "#/history/0/skill_ids/0"),
        ({"as_of": (T0 - timedelta(days=1)).isoformat()}, "validation-error", "#/as_of"),
        ({"horizon_days": [0]}, "validation-error", "#/horizon_days"),  # salah ketik nama field
    ],
)  # fmt: skip
def test_bad_estimate_requests_point_at_the_field(client, change, kind, pointer):
    body = {"history": [event(0, True, skill_ids=[101])]} | change
    errors = problem(client.post("/v1/mastery-estimates", json=body), 422, kind)
    assert [e["pointer"] for e in errors] == [pointer]


def test_class_roster_and_review_recommendations(client):
    classes = client.get("/v1/classes").json()["items"]
    assert len(classes) == 1 and classes[0]["synthetic"] is True
    class_id = classes[0]["class_id"]
    roster = client.get(f"/v1/classes/{class_id}/students").json()["items"]
    assert len(roster) == classes[0]["n_students"] == config.DEMO_STUDENTS
    means = [s["mean_mastery"] for s in roster]
    assert means == sorted(means) and all(0 < m < 1 for m in means)
    assert all(s["display_name"].startswith("Siswa ") for s in roster)
    assert client.get(f"/v1/students/{roster[0]['student_id']}").json() == roster[0]

    url = f"/v1/classes/{class_id}/review-recommendations"
    answer = client.get(url, params={"below": 0.99, "horizon_days": 3, "limit": 5}).json()
    assert answer["rule"] == {"horizon_days": 3, "below": 0.99, "basis": "practiced"}
    assert len(answer["items"]) == 5 < answer["n_total"]
    at_horizon = [r["skill"]["estimates"][-1] for r in answer["items"]]
    assert all(e["horizon_days"] == 3 and e["mastery"] < 0.99 for e in at_horizon)
    assert [e["mastery"] for e in at_horizon] == sorted(e["mastery"] for e in at_horizon)
    assert all(r["skill"]["basis"] == "practiced" for r in answer["items"])
    errors = problem(client.get(url, params={"horizon_days": 30}), 422, "unsupported-horizon")
    assert errors[0]["parameter"] == "horizon_days"
    problem(client.get("/v1/classes/cls_x/students"), 404, "not-found")


def test_student_history_pages_and_new_answers_change_the_estimate(client):
    url = "/v1/students/stu_001"
    before = client.get(url).json()
    pages, cursor = [], None
    while True:
        page = client.get(f"{url}/interactions", params={"limit": 20, "cursor": cursor}).json()
        pages += page["items"]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert len({i["interaction_id"] for i in pages}) == before["n_interactions"]
    times = [i["end_time"] for i in pages]
    assert times == sorted(times, reverse=True) and times[0].endswith("Z")
    problem(client.get(f"{url}/interactions?cursor=int_x"), 422, "validation-error")

    mastery = client.get(f"{url}/mastery", params={"practiced_only": True}).json()
    assert [e["horizon_days"] for e in mastery["skills"][0]["estimates"]] == [0, 7]
    skill = mastery["skills"][0]["skill_id"]
    now = datetime.now(UTC)
    for seconds in range(3):
        new = {"skill_ids": [skill], "correct": False, "hint_count": 3}
        new["end_time"] = (now + timedelta(seconds=seconds)).isoformat()
        created = client.post(f"{url}/interactions", json=new)
        assert created.status_code == 201, created.text
    assert client.get(created.headers["location"]).json() == created.json()
    after = client.get(url).json()
    assert after["n_interactions"] == before["n_interactions"] + 3
    again = client.get(f"{url}/mastery", params={"practiced_only": True}).json()
    assert again["skills"][0]["n_practice"] == mastery["skills"][0]["n_practice"] + 3
    assert again["skills"][0]["estimates"] != mastery["skills"][0]["estimates"]

    errors = problem(client.get(f"{url}/mastery?horizons_days=0,21"), 422, "unsupported-horizon")
    assert errors[0]["parameter"] == "horizons_days"
    problem(client.post(f"{url}/interactions", json=event(0, True)), 422, "validation-error")
    problem(client.get("/v1/students/stu_999/mastery"), 404, "not-found")
    problem(client.get(f"{url}/interactions/int_x"), 404, "not-found")
    problem(client.get("/v1/tidak-ada"), 404, "about:blank")


def test_missing_model_is_reported_as_a_problem(tmp_path):
    with TestClient(create_app(tmp_path / "tidak-ada")) as offline:
        problem(offline.get("/v1/health"), 503, "model-unavailable")
        problem(offline.get("/v1/classes"), 503, "model-unavailable")


def test_committed_contract_matches_the_app():
    # Perbarui dengan: uv run python -m neuroretain.api > reports/api/openapi.json
    saved = Path(config.ROOT / "reports" / "api" / "openapi.json").read_text(encoding="utf-8")
    assert json.loads(saved) == create_app().openapi()
