import csv
import json
import re
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from neuroretain import config
from neuroretain.api import create_app
from neuroretain.inference import Predictor
from neuroretain.practice import load_practice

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
def bank(model_dir, tmp_path_factory):
    """Synthetic problems file: two usable items (a, f) and five that must be dropped."""
    predictor = Predictor(model_dir)
    known = [item for item in predictor.manifest["items"] if not item["unseen"]]
    a, *rest = known
    f = next(i for i in rest if not set(i["skill_indices"]) & set(a["skill_indices"]))
    b, c, d, e = [i["problem_id"] for i in rest if i is not f][:4]
    mc, plain = "Multiple Choice (select 1)", "<p>Soal sintetis</p>"
    rows = [
        (
            a["problem_id"],
            1,
            mc,
            '<p onclick="x()">Berapa 2 + 3?<script>alert(1)</script></p>',
            '4 || <b style="color:red">5</b> || 6',
            "<b>5</b>",
        ),
        (f["problem_id"], 1, mc, plain, "ya || tidak", "tidak"),
        (b, 1, mc, '<p>Lihat <img src="x.png"></p>', "1 || 2", "1"),  # bergambar
        (c, 2, mc, plain, "1 || 2", "1"),  # bukan bagian pertama
        (d, 1, "Fill-in-the-blank(s)", plain, "", ""),  # isian
        (e, 1, mc, plain, "1 || 2", "3"),  # kunci tidak ada di opsi
        (999_999, 1, mc, plain, "1 || 2", "1"),  # tidak dikenal model
    ]
    path = tmp_path_factory.mktemp("bank") / "Problems.csv"
    with open(path, "w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(
            [
                "problem_id",
                "Problem Part",
                "Problem Type",
                "Problem Body",
                "Multiple Choice Options",
                "Multiple Choice Answers",
            ]
        )
        writer.writerows(rows)
    skill = {s["skill_index"]: s["skill_id"] for s in predictor.skills}
    skills_of = {i["problem_id"]: [skill[k] for k in i["skill_indices"]] for i in known}
    return {"path": path, "a": a["problem_id"], "f": f["problem_id"], "known": skills_of}


@pytest.fixture(scope="module")
def client(model_dir, bank):
    with TestClient(create_app(model_dir, bank["path"])) as test_client:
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


def test_practice_bank_keeps_only_gradable_plain_items_and_strips_markup(bank):
    items = load_practice(bank["path"], bank["known"])
    assert set(items) == {bank["a"], bank["f"]}
    item = items[bank["a"]]
    assert item["options"] == ["4", "<b>5</b>", "6"] and item["answer"] == 1
    assert item["body_html"] == "<p>Berapa 2 + 3?</p>"  # atribut dan isi <script> hilang


def test_practice_serves_grades_and_records_once(client, bank):
    url = "/v1/students/stu_002"
    skill = bank["known"][bank["a"]][0]
    catalog = client.get("/v1/skills").json()["items"]
    pairs = len(bank["known"][bank["a"]]) + len(bank["known"][bank["f"]])
    assert sum(s["practice_items"] for s in catalog) == pairs

    def serve():
        answer = client.get(f"{url}/practice-item", params={"skill_id": skill})
        assert answer.status_code == 200, answer.text
        return answer.json()

    def send(ticket, option):
        body = {"ticket": ticket, "selected_option": option}
        return client.post(f"{url}/practice-answers", json=body)

    served = serve()
    assert served["problem_id"] == bank["a"] and "answer" not in served
    assert served["options"] == ["4", "<b>5</b>", "6"] and "CC BY-NC" in served["attribution"]
    before = client.get(url).json()["n_interactions"]
    errors = problem(send(served["ticket"], 9), 422, "validation-error")
    assert errors[0]["pointer"] == "#/selected_option"
    wrong = send(served["ticket"], 0).json()
    assert (wrong["correct"], wrong["correct_option"]) == (False, 1)
    assert wrong["interaction"]["problem_id"] == bank["a"]
    assert send(served["ticket"], 1).json() == wrong  # kiriman ulang: hasil pertama
    assert client.get(url).json()["n_interactions"] == before + 1

    stale = serve()
    again = serve()
    assert again["repeated"] is True  # satu-satunya soal skill ini sudah dijawab
    problem(send(stale["ticket"], 1), 404, "not-found")  # tiket lama hangus
    other = client.post("/v1/students/stu_003/practice-answers",
                        json={"ticket": again["ticket"], "selected_option": 1})  # fmt: skip
    problem(other, 404, "not-found")
    assert send(again["ticket"], 1).json()["correct"] is True
    assert client.get(url).json()["n_interactions"] == before + 2

    empty = next(s["skill_id"] for s in catalog if not s["practice_items"])
    params = {"skill_id": empty}
    problem(client.get(f"{url}/practice-item", params=params), 404, "no-practice-item")
    errors = problem(client.get(f"{url}/practice-item?skill_id=7"), 422, "validation-error")
    assert errors[0]["parameter"] == "skill_id"

    mine = client.get(f"{url}/review-recommendations", params={"below": 0.99}).json()
    assert mine["items"] and {r["student_id"] for r in mine["items"]} == {"stu_002"}
    assert mine["rule"]["below"] == 0.99


def test_practice_is_refused_off_this_machine_or_without_a_bank(model_dir, bank, tmp_path):
    skill = {"skill_id": bank["known"][bank["a"]][0]}
    remote_client = TestClient(create_app(model_dir, bank["path"]), client=("10.0.0.5", 50000))
    with remote_client as remote:
        answer = remote.get("/v1/students/stu_001/practice-item", params=skill)
        problem(answer, 403, "local-only")
        assert remote.get("/v1/classes").status_code == 200  # layar lain tetap jalan
    with TestClient(create_app(model_dir, tmp_path / "tidak-ada.csv")) as no_bank:
        answer = no_bank.get("/v1/students/stu_001/practice-item", params=skill)
        problem(answer, 503, "practice-unavailable")
        assert not any(s["practice_items"] for s in no_bank.get("/v1/skills").json()["items"])


def test_demo_web_is_served_and_needs_no_internet(client):
    page = client.get("/")
    assert page.status_code == 200 and 'lang="id"' in page.text
    assets = [
        a for a in re.findall(r'(?:src|href)="([^"]+)"', page.text) if not a.startswith("data:")
    ]
    assert {"vendor/material.js", "vendor/theme.css", "app.js", "app.css"} <= set(assets)
    for asset in assets:
        assert "//" not in asset and client.get(f"/{asset}").status_code == 200, asset
    for own in (
        "app.js",
        "app.css",
        "vendor/theme.css",
    ):  # material.js hanya memuat URL di komentar lisensi
        assert "://" not in client.get(f"/{own}").text, own
    fonts = re.findall(r"url\(([^)]+)\)", client.get("/vendor/theme.css").text)
    assert fonts and all(client.get(f"/vendor/{font}").status_code == 200 for font in fonts)
    assert client.get("/v1/health").status_code == 200  # berkas statis tidak menutupi API
    assert client.get("/docs").status_code == 200


def test_missing_model_is_reported_as_a_problem(tmp_path):
    with TestClient(create_app(tmp_path / "tidak-ada")) as offline:
        problem(offline.get("/v1/health"), 503, "model-unavailable")
        problem(offline.get("/v1/classes"), 503, "model-unavailable")


def test_committed_contract_matches_the_app():
    # Perbarui dengan: uv run python -m neuroretain.api > reports/api/openapi.json
    saved = Path(config.ROOT / "reports" / "api" / "openapi.json").read_text(encoding="utf-8")
    assert json.loads(saved) == create_app().openapi()
