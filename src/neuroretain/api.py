"""API HTTP untuk demo web: perkiraan penguasaan satu kelas sintetis, ajakan latihan, dan soal.

Setiap kejadian (ajakan, penundaan, jawaban, keputusan guru, tombol henti) dicatat sebagai satu
baris di SQLite dan diputar ulang saat server menyala, jadi keadaan demo bertahan.

Jalankan dengan ``uv run fastapi dev src/neuroretain/api.py``; kontraknya ada di ``/docs``.
"""

import json
import mimetypes
import os
import random
import sqlite3
import threading
import time
from collections import Counter, defaultdict
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from neuroretain import config, rules
from neuroretain.demo import build_class
from neuroretain.inference import Predictor
from neuroretain.practice import load_practice

mimetypes.add_type("font/woff2", ".woff2")  # tidak dikenal di Windows; perlu untuk preload fon
LOCAL_HOSTS = ("127.0.0.1", "::1", "testclient")  # "testclient" = klien uji Starlette
HISTORY_SHOWN = 50
ACTIVITY_DAYS = 28
ELEMEN_ORDER = ("Bilangan", "Aljabar", "Pengukuran", "Geometri", "Analisis Data dan Peluang")
ATTRIBUTION = (
    "Soal: kurikulum Illustrative Mathematics lewat ASSISTments (FoundationalASSIST, "
    "arXiv:2602.00070), lisensi CC BY-NC 4.0."
)
DESCRIPTION = f"""
Perkiraan penguasaan per skill matematika untuk satu kelas demo. Semua siswa dan riwayat
jawabannya **sintetis** dan dibuat ulang tiap server dinyalakan.

- `mastery` adalah peluang siswa menjawab benar pada percobaan pertama tanpa bantuan saat ini,
  dirata-rata atas soal skill itu yang dikenal model. Angka ini banyak diwarnai performa umum
  terakhir siswa, jadi tampilkan bersama `n_practice`, `n_correct`, dan `last_practiced_at`.
- `basis` menjelaskan asal angka: `practiced` (pernah dilatih), `prior_only` (belum pernah;
  hanya perkiraan awal), `unavailable` (`mastery` kosong: model tidak mengenal soal skill itu).
- `level` adalah status untuk ditampilkan: `review` (perlu diulang), `ok`, atau `insufficient`
  (kurang dari {config.MIN_PRACTICE} jawaban, jadi perkiraannya belum dipakai untuk saran).
- Ajakan latihan dibuat penjadwal harian: paling banyak {config.QUIZ_PER_DAY} per hari dan
  {config.QUIZ_PER_WEEK} per minggu, {config.QUIZ_ITEMS} soal, {config.PROBE_SHARE:.0%} di antaranya
  kuis cek acak atas skill berstatus cukup.
- Fatigue Guard (`guard`): jawaban di bawah {config.RAPID_SECONDS:g} detik dianggap tebakan dan
  tidak dihitung ke perkiraan. Ajakan ditahan (`hold`) bila keterlibatan
  E < {config.HOLD_BELOW_E} atau porsi ajakan kedaluwarsa A > {config.HOLD_ABOVE_A}; dilanjutkan
  bila E > {config.RESUME_ABOVE_E} dan A < {config.RESUME_BELOW_A},
  atau bila siswa memilih mulai lagi.
- Semua tulisan hanya diterima dari mesin yang sama; API tanpa autentikasi.
- Soal latihan berisi teks soal asli dari dataset dan hanya dilayani untuk peramban di mesin
  yang sama; jangan disalin ke luar demo.
- Galat berbentuk `{{"detail": ...}}`: kalimat, atau daftar letak kesalahan pada galat validasi.
"""
LIMITATIONS = [
    "Model dilatih dengan data siswa Amerika Serikat dan belum diuji pada siswa Indonesia.",
    "Pengelompokan materi ke elemen Fase D disusun tim dan belum diverifikasi.",
    "Peluang benar tiap materi banyak dipengaruhi hasil siswa akhir-akhir ini di semua materi. "
    "Baca bersama jumlah jawaban benarnya.",
    "Peluang benar berlaku untuk saat ini. Model tidak memperkirakan kapan siswa akan lupa.",
    "Peluang benar kurang akurat untuk siswa yang baru sedikit menjawab dan untuk soal baru.",
]


# Waktu disimpan sebagai detik POSIX; Pydantic mengubahnya menjadi datetime UTC di respons.
class ModelCard(BaseModel):
    """Kartu model dari manifest."""

    name: str
    sha256: str
    created_at: datetime
    target: str
    n_skills: int
    n_items: int
    metrics: dict[str, dict[str, float]] = Field(description="Metrik per bagian data uji.")
    limitations: list[str]


class Skill(BaseModel):
    """Perkiraan satu skill beserta fakta mentah yang harus ditampilkan bersamanya."""

    skill_id: int
    title: str = Field(description="Nama skill; bernomor bila beberapa skill bernama sama.")
    node_code: str = Field(description="Kode standar CCSS.")
    elemen: str = Field(description="Elemen Fase D (pemetaan asumsi).")
    basis: Literal["practiced", "prior_only", "unavailable"]
    n_practice: int
    n_correct: int
    last_practiced_at: datetime | None
    mastery: float | None = Field(description="Perkiraan peluang benar saat ini.")
    level: Literal["review", "ok", "insufficient"] | None = Field(
        description="Status skill yang pernah dilatih; kosong bila belum pernah dilatih."
    )
    practice_items: int = Field(description="Jumlah soal latihan yang tersedia di server ini.")


class StudentSummary(BaseModel):
    """Ringkasan satu siswa demo."""

    student_id: str
    display_name: str
    n_review_skills: int
    guard: Literal["go", "hold"] = Field(description="Fatigue Guard: `hold` = ajakan ditahan.")
    n_correct: int
    n_interactions: int
    last_interaction_at: datetime
    invitation_status: Literal["offered", "done", "postponed", "budget", "hold", "off", "none"] = (
        Field(
            description="Keadaan ajakan: tiga status pertama punya `invitation` di rincian siswa; "
            "`budget` = kuota habis, `hold` = ditahan Fatigue Guard, `off` = dihentikan guru, "
            "`none` = tidak ada skill untuk diajak."
        )
    )


class Students(BaseModel):
    """Daftar siswa kelas demo."""

    items: list[StudentSummary]


class Answer(BaseModel):
    """Satu jawaban di riwayat."""

    correct: bool
    problem_id: int
    skill_ids: list[int]
    hint_count: int
    end_time: datetime


class Invitation(BaseModel):
    """Ajakan latihan yang sedang berlaku untuk seorang siswa."""

    offer_id: int
    skill_id: int
    reason: Literal["review", "probe"] = Field(
        description="`review`: skill perlu diulang; `probe`: kuis cek acak atas skill "
        "berstatus cukup."
    )
    offered_at: datetime
    status: Literal["offered", "done", "postponed"]
    answered: int = Field(description="Soal skill ini yang sudah dijawab sejak ajakan dibuat.")
    needed: int


class StudentDetail(StudentSummary):
    """Semua yang ditampilkan tentang satu siswa."""

    review_below: float = Field(description="Ambang status `review`; asumsi, bukan validasi.")
    min_practice: int = Field(description="Jawaban minimum sebelum perkiraan dipakai untuk saran.")
    skills: list[Skill]
    history: list[Answer] = Field(description=f"{HISTORY_SHOWN} jawaban terbaru, terbaru dulu.")
    invitation: Invitation | None
    engagement: float = Field(description="E: rerata bergerak jawaban serius sejak mulai lagi.")
    expired_share: float = Field(description="A: porsi ajakan terbaru yang kedaluwarsa.")


class ReviewRule(BaseModel):
    """Aturan daftar ulang, untuk ditampilkan ke guru. Ambang bawaan asumsi, bukan validasi."""

    below: float
    min_practice: int
    escalate_share: float = Field(description="Porsi kelas sebelum sebuah skill naik ke guru.")


class DecisionIn(BaseModel):
    """Keputusan guru atas satu skill yang diusulkan untuk diulang di kelas."""

    skill_id: int
    decision: Literal["review", "skip"] = Field(description="`review`: diulang; `skip`: tidak.")
    reason: str | None = Field(None, max_length=200)


class Decision(DecisionIn):
    """Keputusan guru yang tercatat."""

    decided_at: datetime


class Settings(BaseModel):
    """Tombol henti: `invitations` false menghentikan semua ajakan otomatis."""

    invitations: bool


class InvitationAction(BaseModel):
    """Tindakan siswa atas ajakannya."""

    action: Literal["postpone", "resume"] = Field(
        description="`postpone`: Nanti saja (tidak dianggap mengabaikan); `resume`: mulai lagi "
        "setelah ajakan ditahan."
    )


class ReviewItem(BaseModel):
    """Satu pasangan siswa–skill yang perlu diulang."""

    student_id: str
    display_name: str
    skill: Skill


class DayActivity(BaseModel):
    """Jawaban seluruh kelas pada satu hari (waktu lokal server)."""

    date: date
    correct: int
    wrong: int


class StudentMastery(BaseModel):
    """Rata-rata perkiraan seorang siswa per elemen, atas skill yang pernah dilatih."""

    student_id: str
    display_name: str
    n_review: int
    n_ok: int
    elemen: dict[str, float | None] = Field(description="Kosong bila elemen itu belum dilatih.")


class ClassSummary(BaseModel):
    """Ringkasan kelas untuk dasbor guru."""

    elemen: list[str] = Field(description="Urutan elemen Fase D.")
    days: list[DayActivity] = Field(description=f"{ACTIVITY_DAYS} hari terakhir, terlama dulu.")
    students: list[StudentMastery]


class Review(BaseModel):
    """Skill yang pernah dilatih dengan perkiraan di bawah ambang, dari yang terendah."""

    rule: ReviewRule
    items: list[ReviewItem]
    decisions: list[Decision] = Field(description="Keputusan terakhir guru per skill.")
    invitations: bool = Field(description="False bila guru menghentikan ajakan otomatis.")


class PracticeItem(BaseModel):
    """Soal aktif siswa: belum pernah dijawab bila masih ada; kunci jawaban tidak ikut dikirim."""

    problem_id: int
    body_html: str = Field(description="HTML yang sudah dibersihkan: tanpa atribut dan skrip.")
    options: list[str]
    repeated: bool = Field(description="True bila semua soal skill ini sudah pernah dijawab.")
    attribution: str


class PracticeAnswer(BaseModel):
    """Jawaban atas soal yang sedang disajikan."""

    problem_id: int
    selected_option: int = Field(ge=0, description="Indeks opsi yang dipilih, mulai dari 0.")


class PracticeResult(BaseModel):
    """Hasil penilaian. Kiriman ulang mengembalikan hasil pertama tanpa mencatat jawaban baru."""

    correct: bool
    selected_option: int
    correct_option: int
    seconds: float = Field(description="Waktu dari soal disajikan sampai jawaban diterima.")
    rapid: bool = Field(description="True bila terlalu cepat: dicatat, tetapi tidak dihitung.")


def level_of(skill: dict, below: float) -> str | None:
    """Return the status of a practised skill, or None when it was never practised."""
    if skill["basis"] != "practiced":
        return None
    if skill["n_practice"] < config.MIN_PRACTICE:
        return "insufficient"
    return "review" if skill["mastery"] < below else "ok"


def display_name(student_id: str) -> str:
    """Return the pseudonym shown for a demo student."""
    return f"Siswa {int(student_id[4:]):02d}"


class Service:
    """The loaded model, the demo class, and the event log that drives offers and the guard."""

    def __init__(self, model_dir: Path, problems_csv: Path, db_path: Path) -> None:
        """Load the model and the practice bank, simulate the class, then replay the event log."""
        if not model_dir.is_dir():
            raise RuntimeError(f"Folder model tidak ditemukan: {model_dir}")
        self.clock = time.time  # diganti di pengujian
        self.predictor = Predictor(model_dir)
        self.model_sha = self.predictor.manifest["model"]["sha256"]
        skill_id = {s["skill_index"]: s["skill_id"] for s in self.predictor.skills}
        self.known = known = {  # problem_id -> skill_id, untuk soal yang dikenal model
            item["problem_id"]: [skill_id[index] for index in item["skill_indices"]]
            for item in self.predictor.manifest["items"]
            if not item["unseen"]
        }
        # Bank soal bersifat opsional: tanpa data mentah di mesin ini, latihan dimatikan saja.
        self.practice = load_practice(problems_csv, known) if problems_csv.exists() else {}
        self.pool: dict[int, list[int]] = defaultdict(list)  # skill_id -> soal latihannya
        for item in self.practice.values():
            for skill in item["skill_ids"]:
                self.pool[skill].append(item["problem_id"])
        names = Counter((s["node_code"], s["node_name"]) for s in self.predictor.skills)
        seen: Counter = Counter()
        self.title = {}  # skill_id -> nama; skill kembar (kode dan nama sama) diberi nomor
        for s in self.predictor.skills:
            key = (s["node_code"], s["node_name"])
            seen[key] += 1
            number = f", bagian {seen[key]}" if names[key] > 1 else ""
            self.title[s["skill_id"]] = s["node_name"] + number
        self.now = time.time()
        prefer = frozenset(self.predictor.skill_index[skill] for skill in self.pool)
        self.students = {  # student_id -> jawaban berurut waktu; kelas hanya memakai soal dikenal
            student_id: [event | {"skill_ids": known[event["problem_id"]]} for event in events]
            for student_id, events in build_class(self.predictor, self.now, prefer).items()
        }
        self.lock = threading.RLock()
        self.active: dict[str, dict] = {}  # student_id -> soal yang sedang disajikan
        self.estimates = lru_cache(maxsize=512)(self._estimates)
        self.live: dict[str, list[dict]] = defaultdict(list)  # jawaban demo, termasuk tebakan
        self.offers: dict[str, list[dict]] = defaultdict(list)
        self.guard: dict[str, str] = dict.fromkeys(self.students, "go")
        self.resumed_at: dict[str, float] = {}
        self.decisions: dict[int, dict] = {}  # skill_id -> keputusan terakhir guru
        self.invitations_on = True
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS log (id INTEGER PRIMARY KEY, at REAL NOT NULL, "
            "student_id TEXT, kind TEXT NOT NULL, data TEXT NOT NULL)"
        )
        for row_id, at, student_id, kind, data in self.db.execute(
            "SELECT id, at, student_id, kind, data FROM log ORDER BY id"
        ):
            self.apply(row_id, at, student_id, kind, json.loads(data))
        for events in self.students.values():  # jawaban lama terselip di antara riwayat sintetis
            events.sort(key=lambda event: event["end_time"])

    def record(self, kind: str, student_id: str | None, data: dict) -> int:
        """Append one event to the log and apply it; returns its id. Never stores problem text."""
        with self.lock:
            at = self.clock()
            row = (at, student_id, kind, json.dumps(data))
            row_id = self.db.execute(
                "INSERT INTO log (at, student_id, kind, data) VALUES (?, ?, ?, ?)", row
            ).lastrowid
            self.db.commit()
            self.apply(row_id, at, student_id, kind, data)
            return row_id

    def apply(self, row_id: int, at: float, student_id: str | None, kind: str, data: dict) -> None:
        """Change the in-memory state for one logged event (live or replayed)."""
        if student_id is not None and student_id not in self.students:
            return  # kelas demo berubah sejak kejadian ini dicatat
        if kind == "answer":
            if not data["rapid"] and data["problem_id"] in self.known:
                self.students[student_id].append(
                    {
                        "problem_id": data["problem_id"],
                        "skill_ids": self.known[data["problem_id"]],
                        "correct": data["correct"],
                        "end_time": at,
                        "hint_count": 0,
                        "saw_answer": False,
                    }
                )
            self.live[student_id].append(
                {"answered_at": at, "skill_ids": data["skill_ids"], "rapid": data["rapid"]}
            )
            self.update_guard(student_id, at)
        elif kind == "offer":
            offer = {"id": row_id, "at": at, "postponed_at": None}
            self.offers[student_id].append(offer | data)
        elif kind == "postpone":
            for offer in self.offers[student_id]:
                if offer["id"] == data["offer_id"]:
                    offer["postponed_at"] = at
        elif kind == "resume":
            self.guard[student_id], self.resumed_at[student_id] = "go", at
        elif kind == "decision":
            self.decisions[data["skill_id"]] = data | {"decided_at": at}
        elif kind == "setting":
            self.invitations_on = data["invitations"]

    def update_guard(self, student_id: str, now: float) -> tuple[float, float]:
        """Re-evaluate the Fatigue Guard from activity since the last resume; returns (E, A)."""
        since = self.resumed_at.get(student_id, 0.0)
        answers = [a for a in self.live[student_id] if a["answered_at"] > since]
        offers = [o for o in self.offers[student_id] if o["at"] > since]
        e = rules.engagement([a["rapid"] for a in answers])
        a = rules.expired_share(offers, self.live[student_id], now)
        self.guard[student_id] = rules.next_guard(self.guard[student_id], e, a)
        return e, a

    def current_offer(self, student_id: str, now: float) -> dict | None:
        """Return the latest offer with its status while it still applies: open, or made today."""
        offers = self.offers[student_id]
        if not offers:
            return None
        offer = offers[-1]
        status = rules.offer_status(offer, self.live[student_id], now)
        if status == "offered" or (status != "expired" and rules.same_day(offer["at"], now)):
            return offer | {"status": status}
        return None

    def tick(self, student_id: str) -> None:
        """Run the daily scheduler for one student: re-check the guard, then offer if allowed."""
        with self.lock:
            now = self.clock()
            self.update_guard(student_id, now)
            offers = self.offers[student_id]
            if (
                not self.invitations_on
                or self.guard[student_id] == "hold"
                or self.current_offer(student_id, now)
                or not rules.budget_left(offers, now)
            ):
                return
            day = datetime.fromtimestamp(now).date().isoformat()
            rng = random.Random(f"{student_id}:{day}")  # stabil sepanjang hari
            pick = rules.choose_offer(self.skills(student_id), offers, now, rng)
            if pick:
                skill, reason = pick
                data = {"skill_id": skill["skill_id"], "reason": reason, "model": self.model_sha}
                self.record("offer", student_id, data)

    def events(self, student_id: str) -> list[dict]:
        """Return a demo student's answers in time order, or raise the 404."""
        if student_id not in self.students:
            raise HTTPException(404, detail=f"Siswa '{student_id}' tidak ada.")
        return self.students[student_id]

    def _estimates(self, student_id: str, n_events: int) -> list[dict]:
        """Estimate every skill from a student's first ``n_events`` answers (cached on them).

        The estimate is as of start-up or the student's last answer, whichever is later.
        """
        events = self.students[student_id][:n_events]
        correct, practiced_at = defaultdict(int), {}
        for event in events:
            for skill in event["skill_ids"]:
                correct[skill] += event["correct"]
                practiced_at[skill] = event["end_time"]
        as_of = max(self.now, events[-1]["end_time"])
        skills = self.predictor.predict_mastery(events, (0,), as_of)
        for skill in skills:
            skill["mastery"] = skill["mastery"]["0"]
            practiced = "practiced" if skill["n_practice"] else "prior_only"
            skill["basis"] = "unavailable" if skill["mastery"] is None else practiced
            skill["title"] = self.title[skill["skill_id"]]
            skill["n_correct"] = correct[skill["skill_id"]]
            skill["last_practiced_at"] = practiced_at.get(skill["skill_id"])
            skill["practice_items"] = len(self.pool.get(skill["skill_id"], ()))
        return skills

    def skills(self, student_id: str, below: float = config.REVIEW_BELOW) -> list[dict]:
        """Estimate a student's skills and give each practised one its status."""
        skills = self.estimates(student_id, len(self.events(student_id)))
        return [skill | {"level": level_of(skill, below)} for skill in skills]

    def student(self, student_id: str) -> dict:
        """Build everything shown about a demo student, using the default review rule."""
        events = self.events(student_id)
        self.tick(student_id)
        skills = self.skills(student_id)
        with self.lock:
            now = self.clock()
            e, a = self.update_guard(student_id, now)
            offer = self.current_offer(student_id, now)
            if not self.invitations_on:
                status = "off"
            elif self.guard[student_id] == "hold":
                status = "hold"
            elif offer:
                status = offer["status"]
            else:
                budget = rules.budget_left(self.offers[student_id], now)
                status = "none" if budget else "budget"
            invitation = offer and {
                "offer_id": offer["id"],
                "skill_id": offer["skill_id"],
                "reason": offer["reason"],
                "offered_at": offer["at"],
                "status": offer["status"],
                "answered": rules.answered(offer, self.live[student_id]),
                "needed": config.QUIZ_ITEMS,
            }
            guard = self.guard[student_id]
        return {
            "student_id": student_id,
            "display_name": display_name(student_id),
            "n_review_skills": sum(skill["level"] == "review" for skill in skills),
            "guard": guard,
            "invitation": invitation if status in ("offered", "done", "postponed") else None,
            "invitation_status": status,
            "engagement": e,
            "expired_share": a,
            "n_correct": sum(event["correct"] for event in events),
            "n_interactions": len(events),
            "last_interaction_at": events[-1]["end_time"],
            "review_below": config.REVIEW_BELOW,
            "min_practice": config.MIN_PRACTICE,
            "skills": skills,
            "history": events[: -HISTORY_SHOWN - 1 : -1],
        }


class SinglePage(StaticFiles):
    """Static files for the demo; unknown page paths get index.html so the router can take over.

    Paths under the API, under ``assets/``, or naming a file stay a real 404.
    """

    async def get_response(self, path: str, scope):
        """Serve ``path``, or the app shell for a client-side route."""
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as error:
            parts = Path(path).parts  # Starlette memberi path berpemisah OS (\ di Windows)
            if (
                error.status_code != 404
                or parts[:1] in (("v1",), ("assets",))
                or (parts and "." in parts[-1])
            ):
                raise
            return await super().get_response("index.html", scope)


def create_app(
    model_dir: str | Path | None = None,
    problems_csv: str | Path | None = None,
    db_path: str | Path | None = None,
) -> FastAPI:
    """Build the app.

    The model directory defaults to ``NEURORETAIN_MODEL_DIR`` or v1; the practice bank to
    ``NEURORETAIN_PROBLEMS_CSV`` or the raw problems file; the event log to ``NEURORETAIN_DB`` or
    ``data/demo.sqlite``.
    """
    default = os.environ.get("NEURORETAIN_MODEL_DIR", config.MODELS_DIR / "neuroretain-v1")
    model_dir = Path(model_dir or default)
    default = os.environ.get("NEURORETAIN_PROBLEMS_CSV", config.RAW_DIR / "Problems.csv")
    problems_csv = Path(problems_csv or default)
    db_path = Path(db_path or os.environ.get("NEURORETAIN_DB", config.DEMO_DB))
    state: dict = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        state["service"] = app.state.service = Service(model_dir, problems_csv, db_path)
        yield
        state["service"].db.close()

    app = FastAPI(title="neuroretain", version="1.0.0", description=DESCRIPTION, lifespan=lifespan)

    Loaded = Annotated[Service, Depends(lambda: state["service"])]

    def local_only(svc: Loaded, request: Request) -> Service:
        # Teks soal terikat perjanjian data: hanya untuk peramban di mesin yang sama.
        # Tulisan juga: API tanpa autentikasi, jadi hanya mesin yang sama yang boleh mengubah.
        if request.client is None or request.client.host not in LOCAL_HOSTS:
            detail = "Hanya dilayani untuk peramban di mesin yang sama."
            raise HTTPException(403, detail=detail)
        return svc

    Local = Annotated[Service, Depends(local_only)]

    @app.get("/v1/model", summary="Kartu model")
    def model_card(svc: Loaded) -> ModelCard:
        manifest = svc.predictor.manifest
        splits = manifest["metrics"].get("splits", {})
        return {
            "name": manifest["name"],
            "sha256": manifest["model"]["sha256"],
            "created_at": manifest["created"],
            "target": "Peluang benar pada percobaan pertama tanpa bantuan",
            "n_skills": svc.predictor.n_skills,
            "n_items": len(manifest["items"]),
            "metrics": {name: values for name, values in splits.items() if name != "val"},
            "limitations": LIMITATIONS,
        }

    @app.get("/v1/students", summary="Daftar siswa dan jumlah skill yang perlu diulang")
    def students(svc: Loaded) -> Students:
        return {"items": [svc.student(student_id) for student_id in svc.students]}

    @app.get("/v1/students/{student_id}", summary="Satu siswa: semua skill dan riwayat terbaru")
    def student(svc: Loaded, student_id: str) -> StudentDetail:
        return svc.student(student_id)

    @app.get("/v1/class", summary="Ringkasan kelas: aktivitas harian dan peta penguasaan")
    def class_summary(svc: Loaded) -> ClassSummary:
        today = datetime.fromtimestamp(svc.clock()).date()
        first = today - timedelta(days=ACTIVITY_DAYS - 1)
        counts = {first + timedelta(days=i): [0, 0] for i in range(ACTIVITY_DAYS)}
        students, seen = [], set()
        for student_id, events in svc.students.items():
            for event in events:
                day = datetime.fromtimestamp(event["end_time"]).date()
                if day in counts:
                    counts[day][0 if event["correct"] else 1] += 1
            sums: dict[str, list[float]] = defaultdict(list)
            levels = Counter()
            for skill in svc.skills(student_id):
                if skill["basis"] == "practiced":
                    sums[skill["elemen"]].append(skill["mastery"])
                    levels[skill["level"]] += 1
            seen |= set(sums)
            students.append(
                {
                    "student_id": student_id,
                    "display_name": display_name(student_id),
                    "n_review": levels["review"],
                    "n_ok": levels["ok"],
                    "elemen": {name: sum(v) / len(v) for name, v in sums.items()},
                }
            )
        order = [e for e in ELEMEN_ORDER if e in seen] + sorted(seen - set(ELEMEN_ORDER))
        for student in students:
            student["elemen"] = {name: student["elemen"].get(name) for name in order}
        days = [{"date": day, "correct": c, "wrong": w} for day, (c, w) in counts.items()]
        return {"elemen": order, "days": days, "students": students}

    @app.get("/v1/review", summary="Siapa perlu mengulang apa")
    def review(
        svc: Loaded, below: Annotated[float, Query(gt=0, le=1)] = config.REVIEW_BELOW
    ) -> Review:
        items = [
            {"student_id": student_id, "display_name": display_name(student_id), "skill": skill}
            for student_id in svc.students
            for skill in svc.skills(student_id, below)
            if skill["level"] == "review"
        ]
        items.sort(key=lambda item: item["skill"]["mastery"])
        rule = {
            "below": below,
            "min_practice": config.MIN_PRACTICE,
            "escalate_share": config.ESCALATE_SHARE,
        }
        with svc.lock:
            decisions, on = list(svc.decisions.values()), svc.invitations_on
        return {"rule": rule, "items": items, "decisions": decisions, "invitations": on}

    @app.post("/v1/decisions", summary="Catat keputusan guru atas satu skill")
    def decide(svc: Local, body: DecisionIn) -> Decision:
        if body.skill_id not in svc.title:
            raise HTTPException(404, detail=f"Skill {body.skill_id} tidak ada.")
        svc.record("decision", None, body.model_dump())
        return svc.decisions[body.skill_id]

    @app.put("/v1/settings", summary="Tombol henti ajakan otomatis")
    def settings(svc: Local, body: Settings) -> Settings:
        svc.record("setting", None, body.model_dump())
        return body

    @app.post("/v1/students/{student_id}/invitation", summary="Tunda ajakan atau mulai lagi")
    def invitation(svc: Local, student_id: str, body: InvitationAction) -> StudentDetail:
        svc.events(student_id)
        with svc.lock:
            if body.action == "resume":
                if svc.guard[student_id] == "hold":
                    svc.record("resume", student_id, {})
            else:
                offer = svc.current_offer(student_id, svc.clock())
                if offer is None or offer["status"] != "offered":
                    raise HTTPException(409, detail="Tidak ada ajakan terbuka untuk ditunda.")
                svc.record("postpone", student_id, {"offer_id": offer["id"]})
        return svc.student(student_id)

    @app.get("/v1/students/{student_id}/practice", summary="Sajikan satu soal latihan sebuah skill")
    def practice_item(svc: Local, student_id: str, skill_id: int) -> PracticeItem:
        answered = {event["problem_id"] for event in svc.events(student_id)}
        pool = svc.pool.get(skill_id)
        if not pool:
            raise HTTPException(404, detail=f"Tidak ada soal latihan untuk skill {skill_id}.")
        fresh = [problem_id for problem_id in pool if problem_id not in answered]
        item = svc.practice[random.choice(fresh or pool)]
        with svc.lock:
            served = {"problem_id": item["problem_id"], "result": None, "served_at": svc.clock()}
            svc.active[student_id] = served
        return item | {"repeated": not fresh, "attribution": ATTRIBUTION}

    @app.post("/v1/students/{student_id}/practice", summary="Nilai jawaban atas soal aktif")
    def practice_answer(svc: Local, student_id: str, body: PracticeAnswer) -> PracticeResult:
        svc.events(student_id)
        with svc.lock:
            active = svc.active.get(student_id)
            if active is None or active["problem_id"] != body.problem_id:
                detail = "Soal ini bukan soal yang sedang disajikan; minta soal baru."
                raise HTTPException(409, detail=detail)
            if active["result"] is None:
                item = svc.practice[body.problem_id]
                if body.selected_option >= len(item["options"]):
                    detail = f"Soal ini punya {len(item['options'])} opsi."
                    raise HTTPException(422, detail=detail)
                correct = body.selected_option == item["answer"]
                seconds = svc.clock() - active["served_at"]
                rapid = rules.is_rapid(seconds)
                data = {
                    "problem_id": body.problem_id,
                    "skill_ids": item["skill_ids"],
                    "correct": correct,
                    "served_at": active["served_at"],
                    "seconds": seconds,
                    "rapid": rapid,
                    "model": svc.model_sha,
                }
                svc.record("answer", student_id, data)
                active["result"] = {
                    "correct": correct,
                    "selected_option": body.selected_option,
                    "correct_option": item["answer"],
                    "seconds": seconds,
                    "rapid": rapid,
                }
            return active["result"]

    @app.middleware("http")
    async def revalidate(request: Request, call_next):
        # Berkas build bernama-hash boleh disimpan lama; sisanya (index.html, API) selalu diperiksa
        # ulang, supaya demo yang diperbarui tidak tampil dengan berkas lama.
        response = await call_next(request)
        immutable = request.url.path.startswith("/assets/") and response.status_code == 200
        cache = "public, max-age=31536000, immutable" if immutable else "no-cache"
        response.headers.setdefault("Cache-Control", cache)
        return response

    # Demo web: hasil build frontend/; dipasang terakhir supaya tidak menutupi rute API.
    app.mount("/", SinglePage(directory=Path(__file__).parent / "web", html=True), name="web")
    return app


app = create_app()

if __name__ == "__main__":  # cetak kontrak: python -m neuroretain.api > docs/api/openapi.json
    import json

    print(json.dumps(app.openapi(), indent=1, ensure_ascii=False))
