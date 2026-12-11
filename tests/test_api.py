import csv
import json
import re
import shutil
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from neuroretain import config
from neuroretain.api import create_app, level_of
from neuroretain.inference import Predictor
from neuroretain.practice import load_practice

SPLITS = {"val": {"auc": 0.7}, "test": {"auc": 0.8, "n": 10.0}, "test_future": {"auc": 0.6}}
SUMMARY = {"student_id", "display_name", "n_review_skills"}
COLUMNS = ["problem_id", "Problem Part", "Problem Type", "Problem Body"]
COLUMNS += ["Multiple Choice Options", "Multiple Choice Answers"]


@pytest.fixture(scope="module")
def model_dir(exported, tmp_path_factory):
    """Copy of the exported model with test metrics, in which the first skill has no known item."""
    target = tmp_path_factory.mktemp("api") / "model"
    shutil.copytree(exported[0], target)
    manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
    hidden = manifest["skills"][0]["skill_index"]
    for item in manifest["items"]:
        item["unseen"] = item["unseen"] or hidden in item["skill_indices"]
    assert any(not item["unseen"] for item in manifest["items"])
    manifest["metrics"] = {"splits": SPLITS}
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
    body = '<p onclick="x()">Berapa 2 + 3?<script>alert(1)</script></p>'
    rows = [
        (a["problem_id"], 1, mc, body, '4 || <b style="color:red">5</b> || 6', "<b>5</b>"),
        (f["problem_id"], 1, mc, plain, "ya || tidak", "tidak"),
        (b, 1, mc, '<p>Lihat <img src="x.png"></p>', "1 || 2", "1"),  # bergambar
        (c, 2, mc, plain, "1 || 2", "1"),  # bukan bagian pertama
        (d, 1, "Fill-in-the-blank(s)", plain, "", ""),  # isian
        (e, 1, mc, plain, "1 || 2", "3"),  # kunci tidak ada di opsi
        (999_999, 1, mc, plain, "1 || 2", "1"),  # tidak dikenal model
    ]
    path = tmp_path_factory.mktemp("bank") / "Problems.csv"
    with open(path, "w", encoding="utf-8", newline="") as file:
        csv.writer(file).writerows([COLUMNS, *rows])
    skill = {s["skill_index"]: s["skill_id"] for s in predictor.skills}
    skills_of = {i["problem_id"]: [skill[k] for k in i["skill_indices"]] for i in known}
    return {"path": path, "a": a["problem_id"], "f": f["problem_id"], "known": skills_of}


@pytest.fixture(scope="module")
def client(model_dir, bank):
    with TestClient(create_app(model_dir, bank["path"])) as test_client:
        yield test_client


def student(client, student_id="stu_002"):
    answer = client.get(f"/v1/students/{student_id}")
    assert answer.status_code == 200, answer.text
    return answer.json()


def test_model_card(client, model_dir):
    card = client.get("/v1/model").json()
    assert card.pop("metrics") == {name: SPLITS[name] for name in ("test", "test_future")}
    assert all(isinstance(text, str) and text for text in card.pop("limitations"))
    assert card.pop("created_at").endswith("Z") and len(card.pop("sha256")) == 64 and card["target"]
    predictor = Predictor(model_dir)
    sizes = {"n_skills": predictor.n_skills, "n_items": len(predictor.items)}
    assert card == sizes | {"name": "neuroretain-test", "target": card["target"]}


def test_roster_and_student_detail(client, model_dir):
    roster = client.get("/v1/students").json()["items"]
    assert len(roster) == config.DEMO_STUDENTS
    assert [s["display_name"] for s in roster] == [f"Siswa {n:02d}" for n in range(1, 31)]
    details = [student(client, s["student_id"]) for s in roster]
    for summary, detail in zip(roster, details, strict=True):
        assert set(summary) == SUMMARY and all(detail[key] == summary[key] for key in SUMMARY)
        assert detail["review_below"] == config.REVIEW_BELOW
        skills = detail["skills"]
        assert len(skills) == Predictor(model_dir).n_skills
        assert len({(skill["title"], skill["node_code"]) for skill in skills}) == len(skills)
        for skill in skills:
            assert (skill["mastery"] is None) == (skill["basis"] == "unavailable")
            assert (skill["n_practice"] > 0) == (skill["basis"] == "practiced")
            if skill["basis"] != "practiced":
                assert skill["level"] is None
            elif skill["n_practice"] < config.MIN_PRACTICE:  # terlalu sedikit untuk saran
                assert skill["level"] == "insufficient"
            else:
                below = skill["mastery"] < config.REVIEW_BELOW
                assert skill["level"] == ("review" if below else "ok")
        assert detail["n_review_skills"] == sum(skill["level"] == "review" for skill in skills)
        history = detail["history"]
        assert len(history) == min(50, detail["n_interactions"])
        assert set(history[0]) == {"correct", "problem_id", "skill_ids", "hint_count", "end_time"}
        times = [datetime.fromisoformat(answer["end_time"]) for answer in history]
        assert times == sorted(times, reverse=True)
        assert times[0] == datetime.fromisoformat(detail["last_interaction_at"])
    assert {skill["basis"] for skill in details[0]["skills"]} >= {"practiced", "unavailable"}
    levels = {skill["level"] for detail in details for skill in detail["skills"]}
    assert levels & {"review", "ok"}
    assert any(detail["n_interactions"] > 50 for detail in details)
    missing = client.get("/v1/students/stu_999")
    assert missing.status_code == 404 and "stu_999" in missing.json()["detail"]


def test_level_needs_enough_answers():
    skill = {"basis": "practiced", "n_practice": config.MIN_PRACTICE - 1, "mastery": 0.1}
    assert level_of(skill, 0.5) == "insufficient"  # perkiraan rendah, tetapi baru sedikit jawaban
    assert level_of(skill | {"n_practice": config.MIN_PRACTICE}, 0.5) == "review"
    assert level_of(skill | {"n_practice": 9, "mastery": 0.5}, 0.5) == "ok"
    assert level_of(skill | {"basis": "prior_only"}, 0.5) is None


def test_review_rule_and_order(client):
    answer = client.get("/v1/review", params={"below": 0.99}).json()
    assert answer["rule"] == {"below": 0.99, "min_practice": config.MIN_PRACTICE}
    skills = [item["skill"] for item in answer["items"]]
    estimates = [skill["mastery"] for skill in skills]
    assert estimates and estimates == sorted(estimates) and estimates[-1] < 0.99
    assert all(skill["level"] == "review" for skill in skills)
    assert all(skill["n_practice"] >= config.MIN_PRACTICE for skill in skills)
    assert answer["items"][0]["display_name"].startswith("Siswa ")

    default = client.get("/v1/review").json()
    assert default["rule"]["below"] == config.REVIEW_BELOW
    roster = client.get("/v1/students").json()["items"]
    assert len(default["items"]) == sum(s["n_review_skills"] for s in roster)
    assert client.get("/v1/review", params={"below": 0}).status_code == 422


def test_practice_bank_keeps_only_gradable_plain_items_and_strips_markup(bank):
    items = load_practice(bank["path"], bank["known"])
    assert set(items) == {bank["a"], bank["f"]}
    item = items[bank["a"]]
    assert item["options"] == ["4", "<b>5</b>", "6"] and item["answer"] == 1
    assert item["body_html"] == "<p>Berapa 2 + 3?</p>"  # atribut dan isi <script> hilang


def test_practice_serves_grades_and_records_once(client, bank):
    url = "/v1/students/stu_002/practice"
    skill_id = bank["known"][bank["a"]][0]

    def serve():
        answer = client.get(url, params={"skill_id": skill_id})
        assert answer.status_code == 200, answer.text
        return answer.json()

    def send(problem_id, option, url=url):
        return client.post(url, json={"problem_id": problem_id, "selected_option": option})

    def state():
        detail = student(client)
        skill = next(s for s in detail["skills"] if s["skill_id"] == skill_id)
        return detail["n_interactions"], skill

    assert send(bank["a"], 1).status_code == 409  # belum ada soal yang disajikan
    served = serve()
    assert set(served) == {"problem_id", "body_html", "options", "repeated", "attribution"}
    assert served["problem_id"] == bank["a"] and served["body_html"] == "<p>Berapa 2 + 3?</p>"
    assert served["options"] == ["4", "<b>5</b>", "6"] and "CC BY-NC" in served["attribution"]
    n, before = state()
    assert before["practice_items"] == 1
    assert send(bank["f"], 0).status_code == 409  # bukan soal aktif
    assert send(bank["a"], 0, url.replace("stu_002", "stu_003")).status_code == 409
    assert send(bank["a"], 9).status_code == 422 and send(bank["a"], -1).status_code == 422
    assert state() == (n, before)

    wrong = send(bank["a"], 0)
    assert wrong.json() == {"correct": False, "selected_option": 0, "correct_option": 1}
    assert send(bank["a"], 1).json() == wrong.json()  # kiriman ulang: hasil pertama
    recorded, after = state()
    assert recorded == n + 1 and after["n_practice"] == before["n_practice"] + 1
    assert after["mastery"] != before["mastery"]
    newest = student(client)["history"][0]
    assert (newest["problem_id"], newest["correct"], newest["hint_count"]) == (bank["a"], False, 0)

    assert serve()["repeated"] is True  # satu-satunya soal skill ini sudah dijawab
    assert send(bank["a"], 1).json()["correct"] is True
    assert state()[0] == n + 2
    empty = next(s["skill_id"] for s in student(client)["skills"] if not s["practice_items"])
    assert client.get(url, params={"skill_id": empty}).status_code == 404
    assert client.get(url, params={"skill_id": 7}).status_code == 404  # skill tidak dikenal
    assert client.get(url.replace("stu_002", "stu_999"), params={"skill_id": 1}).status_code == 404


def test_practice_is_refused_off_this_machine_and_optional(model_dir, bank, tmp_path):
    url, skill = "/v1/students/stu_001/practice", {"skill_id": bank["known"][bank["a"]][0]}
    remote_client = TestClient(create_app(model_dir, bank["path"]), client=("10.0.0.5", 50000))
    with remote_client as remote:
        assert remote.get(url, params=skill).status_code == 403
        answer = {"problem_id": bank["a"], "selected_option": 0}
        assert remote.post(url, json=answer).status_code == 403
        assert remote.get("/v1/students").status_code == 200  # layar lain tetap jalan
    with TestClient(create_app(model_dir, tmp_path / "tidak-ada.csv")) as no_bank:
        assert no_bank.get(url, params=skill).status_code == 404
        assert not any(s["practice_items"] for s in student(no_bank, "stu_001")["skills"])


def test_demo_web_is_served_and_needs_no_internet(client):
    page = client.get("/")
    assert page.status_code == 200 and 'lang="id"' in page.text
    assets = [
        a for a in re.findall(r'(?:src|href)="([^"]+)"', page.text) if not a.startswith("data:")
    ]
    assert {"vendor/material.js", "vendor/theme.css", "app.js", "app.css"} <= set(assets)
    for asset in assets:
        assert "//" not in asset and client.get(f"/{asset}").status_code == 200, asset
    for own in ("app.js", "app.css", "vendor/theme.css"):  # material.js memuat URL lisensi
        assert "://" not in client.get(f"/{own}").text, own
    fonts = re.findall(r"url\(([^)]+)\)", client.get("/vendor/theme.css").text)
    assert fonts and all(client.get(f"/vendor/{font}").status_code == 200 for font in fonts)
    assert client.get("/v1/model").status_code == 200  # berkas statis tidak menutupi API
    assert client.get("/docs").status_code == 200


def test_missing_model_fails_at_startup_naming_the_path(tmp_path):
    with (
        pytest.raises(RuntimeError, match="tidak-ada"),
        TestClient(create_app(tmp_path / "tidak-ada")),
    ):
        pass


def test_committed_contract_matches_the_app():
    # Perbarui dengan: uv run python -X utf8 -m neuroretain.api > docs/api/openapi.json
    saved = (config.ROOT / "docs" / "api" / "openapi.json").read_text(encoding="utf-8")
    assert json.loads(saved) == create_app().openapi()
