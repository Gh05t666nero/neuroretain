import csv
import json
import re
import shutil
import time
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from neuroretain import config
from neuroretain.api import create_app, level_of
from neuroretain.inference import Predictor
from neuroretain.practice import load_practice

SPLITS = {"val": {"auc": 0.7}, "test": {"auc": 0.8, "n": 10.0}, "test_future": {"auc": 0.6}}
SUMMARY = {"student_id", "display_name", "n_review_skills", "guard", "n_correct", "n_interactions"}
SUMMARY |= {"last_interaction_at", "invitation_status"}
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


class Clock:
    """Fake clock that moves ``step`` seconds on every reading, so answers take a set time."""

    def __init__(self, step):
        self.now, self.step = time.time(), step

    def __call__(self):
        self.now += self.step
        return self.now


def open_app(model_dir, bank, db, step=10.0):
    test_client = TestClient(create_app(model_dir, bank["path"], db))
    test_client.__enter__()
    test_client.app.state.service.clock = Clock(step)
    return test_client


@pytest.fixture(scope="module")
def client(model_dir, bank, tmp_path_factory):
    test_client = open_app(model_dir, bank, tmp_path_factory.mktemp("db") / "demo.sqlite")
    yield test_client
    test_client.__exit__(None, None, None)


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


def test_class_summary_counts_activity_and_averages_mastery(client):
    summary = client.get("/v1/class").json()
    days = summary["days"]
    assert len(days) == 28 and days == sorted(days, key=lambda d: d["date"])
    roster = client.get("/v1/students").json()["items"]
    assert sum(d["correct"] + d["wrong"] for d in days) <= sum(s["n_interactions"] for s in roster)
    assert sum(d["correct"] for d in days) > 0
    assert [s["student_id"] for s in summary["students"]] == [s["student_id"] for s in roster]
    detail = student(client, "stu_002")
    row = next(s for s in summary["students"] if s["student_id"] == "stu_002")
    assert list(row["elemen"]) == summary["elemen"]
    practiced = [k for k in detail["skills"] if k["basis"] == "practiced"]
    assert row["n_review"] == sum(k["level"] == "review" for k in practiced)
    for name, value in row["elemen"].items():
        mine = [k["mastery"] for k in practiced if k["elemen"] == name]
        assert (value is None) == (not mine)
        if mine:
            assert abs(value - sum(mine) / len(mine)) < 1e-9


def test_level_needs_enough_answers():
    skill = {"basis": "practiced", "n_practice": config.MIN_PRACTICE - 1, "mastery": 0.1}
    assert level_of(skill, 0.5) == "insufficient"  # perkiraan rendah, tetapi baru sedikit jawaban
    assert level_of(skill | {"n_practice": config.MIN_PRACTICE}, 0.5) == "review"
    assert level_of(skill | {"n_practice": 9, "mastery": 0.5}, 0.5) == "ok"
    assert level_of(skill | {"basis": "prior_only"}, 0.5) is None


def test_review_rule_and_order(client):
    answer = client.get("/v1/review", params={"below": 0.99}).json()
    rule = {"min_practice": config.MIN_PRACTICE, "escalate_share": config.ESCALATE_SHARE}
    assert answer["rule"] == rule | {"below": 0.99}
    assert answer["invitations"] is True and isinstance(answer["decisions"], list)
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
    assert wrong.json() | {"seconds": 0} == {
        "correct": False,
        "selected_option": 0,
        "correct_option": 1,
        "seconds": 0,
        "rapid": False,
    }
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


def test_practice_and_writes_are_refused_off_this_machine(model_dir, bank, tmp_path):
    url, skill = "/v1/students/stu_001/practice", {"skill_id": bank["known"][bank["a"]][0]}
    app = create_app(model_dir, bank["path"], tmp_path / "remote.sqlite")
    with TestClient(app, client=("10.0.0.5", 50000)) as remote:
        assert remote.get(url, params=skill).status_code == 403
        answer = {"problem_id": bank["a"], "selected_option": 0}
        assert remote.post(url, json=answer).status_code == 403
        decision = {"skill_id": skill["skill_id"], "decision": "review"}
        assert remote.post("/v1/decisions", json=decision).status_code == 403
        assert remote.put("/v1/settings", json={"invitations": False}).status_code == 403
        action = {"action": "resume"}
        assert remote.post("/v1/students/stu_001/invitation", json=action).status_code == 403
        assert remote.get("/v1/students").status_code == 200  # layar lain tetap jalan
    no_bank_app = create_app(model_dir, tmp_path / "tidak-ada.csv", tmp_path / "nobank.sqlite")
    with TestClient(no_bank_app) as no_bank:
        assert no_bank.get(url, params=skill).status_code == 404
        detail = student(no_bank, "stu_001")
        assert not any(s["practice_items"] for s in detail["skills"])
        assert detail["invitation"] is None and detail["invitation_status"] == "none"


def answer_once(client, student_id, skill_id):
    url = f"/v1/students/{student_id}/practice"
    served = client.get(url, params={"skill_id": skill_id}).json()
    body = {"problem_id": served["problem_id"], "selected_option": 0}
    return client.post(url, json=body).json()


def test_rapid_answers_are_logged_not_counted_and_hold_offers(model_dir, bank, tmp_path):
    test_client = open_app(model_dir, bank, tmp_path / "demo.sqlite", step=0.5)
    skill_id = bank["known"][bank["a"]][0]
    before = student(test_client, "stu_004")
    assert before["guard"] == "go" and before["engagement"] == 1.0
    for _ in range(3):
        result = answer_once(test_client, "stu_004", skill_id)
        assert result["rapid"] is True and result["seconds"] < config.RAPID_SECONDS
    after = student(test_client, "stu_004")
    assert after["n_interactions"] == before["n_interactions"]  # tebakan tidak masuk riwayat
    assert after["skills"] == before["skills"]
    assert after["guard"] == "hold" and after["invitation_status"] == "hold"
    assert after["engagement"] < config.HOLD_BELOW_E and after["invitation"] is None
    roster = {s["student_id"]: s["guard"] for s in test_client.get("/v1/students").json()["items"]}
    assert roster["stu_004"] == "hold"
    url = "/v1/students/stu_004/invitation"
    resumed = test_client.post(url, json={"action": "resume"}).json()
    assert resumed["guard"] == "go" and resumed["engagement"] == 1.0
    test_client.__exit__(None, None, None)


def test_offer_postpone_kill_switch_and_restart(model_dir, bank, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROBE_SHARE", 1.0)  # tiap ajakan menjadi cek acak: pasti ada
    db = tmp_path / "demo.sqlite"
    test_client = open_app(model_dir, bank, db)
    details = [student(test_client, s["student_id"]) for s in roster_of(test_client)]
    offered = [d for d in details if d["invitation_status"] == "offered"]
    assert offered, "kelas uji harus punya sekurangnya satu ajakan"
    first = offered[0]
    invitation = first["invitation"]
    assert invitation["needed"] == config.QUIZ_ITEMS and invitation["answered"] == 0
    assert invitation["reason"] == "probe"
    skill = next(k for k in first["skills"] if k["skill_id"] == invitation["skill_id"])
    assert skill["level"] == "ok" and skill["practice_items"] > 0
    assert student(test_client, first["student_id"])["invitation"] == invitation  # stabil

    url = f"/v1/students/{first['student_id']}/invitation"
    postponed = test_client.post(url, json={"action": "postpone"}).json()
    assert postponed["invitation_status"] == "postponed"
    assert postponed["invitation"]["offer_id"] == invitation["offer_id"]
    assert test_client.post(url, json={"action": "postpone"}).status_code == 409
    assert student(test_client, first["student_id"])["invitation_status"] == "postponed"

    assert (
        test_client.put("/v1/settings", json={"invitations": False}).json()["invitations"] is False
    )
    assert all(
        student(test_client, s["student_id"])["invitation_status"] == "off"
        for s in roster_of(test_client)
    )
    decision = {"skill_id": invitation["skill_id"], "decision": "skip", "reason": "sudah dibahas"}
    saved = test_client.post("/v1/decisions", json=decision).json()
    assert saved | {"decided_at": None} == decision | {"decided_at": None}
    missing = test_client.post("/v1/decisions", json=decision | {"skill_id": 7})
    assert missing.status_code == 404
    review = test_client.get("/v1/review").json()
    assert review["invitations"] is False and review["decisions"] == [saved]
    test_client.__exit__(None, None, None)

    with TestClient(create_app(model_dir, bank["path"], db)) as restarted:  # log diputar ulang
        review = restarted.get("/v1/review").json()
        assert review["invitations"] is False and review["decisions"] == [saved]
        again = student(restarted, first["student_id"])
        assert again["invitation_status"] == "off"


def roster_of(client):
    return client.get("/v1/students").json()["items"]


def test_demo_web_is_served_and_needs_no_internet(client):
    page = client.get("/")
    assert page.status_code == 200 and 'lang="id"' in page.text
    assert page.headers["cache-control"] == "no-cache"
    assets = re.findall(r'(?:src|href)="([^"]+)"', page.text)
    assert any(a.endswith(".js") for a in assets) and any(a.endswith(".css") for a in assets)
    for asset in assets:
        assert "//" not in asset, asset  # tidak ada berkas dari internet
        answer = client.get(asset)
        assert answer.status_code == 200, asset
        if asset.startswith("/assets/"):
            assert "immutable" in answer.headers["cache-control"]
    css = next(a for a in assets if a.endswith(".css"))
    fonts = re.findall(r"url\(([^)]+\.woff2)\)", client.get(css).text)
    assert fonts and all(client.get(font).status_code == 200 for font in fonts)
    assert client.get("/v1/model").status_code == 200  # berkas statis tidak menutupi API
    assert client.get("/docs").status_code == 200


def test_client_routes_get_the_app_shell_but_real_misses_stay_404(client):
    shell = client.get("/").text
    for route in ("/guru", "/guru/siswa/stu_001", "/siswa/stu_002/latihan/5", "/model"):
        answer = client.get(route)
        assert answer.status_code == 200 and answer.text == shell, route
    assert client.get("/v1/tidak-ada").status_code == 404
    assert client.get("/assets/tidak-ada.js").status_code == 404
    assert client.get("/gambar.png").status_code == 404


def test_missing_model_fails_at_startup_naming_the_path(tmp_path):
    with (
        pytest.raises(RuntimeError, match="tidak-ada"),
        TestClient(create_app(tmp_path / "tidak-ada", db_path=tmp_path / "x.sqlite")),
    ):
        pass


def test_committed_contract_matches_the_app():
    # Perbarui dengan: uv run python -X utf8 -m neuroretain.api > docs/api/openapi.json
    saved = (config.ROOT / "docs" / "api" / "openapi.json").read_text(encoding="utf-8")
    assert json.loads(saved) == create_app().openapi()
