"""API HTTP untuk demo web: perkiraan penguasaan satu kelas sintetis dan soal latihannya.

Jalankan dengan ``uv run fastapi dev src/neuroretain/api.py``; kontraknya ada di ``/docs``.
"""

import os
import random
import threading
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from neuroretain import config
from neuroretain.demo import build_class
from neuroretain.inference import Predictor
from neuroretain.practice import load_practice

LOCAL_HOSTS = ("127.0.0.1", "::1", "testclient")  # "testclient" = klien uji Starlette
HISTORY_SHOWN = 50
ATTRIBUTION = (
    "Soal: kurikulum Illustrative Mathematics lewat ASSISTments (FoundationalASSIST, "
    "arXiv:2602.00070), lisensi CC BY-NC 4.0."
)
DESCRIPTION = f"""
Perkiraan penguasaan per skill matematika untuk satu kelas demo. Semua siswa dan riwayat
jawabannya **sintetis** dan dibuat ulang tiap server dinyalakan.

- `mastery` adalah peluang siswa menjawab benar pada percobaan pertama tanpa bantuan,
  dirata-rata atas soal skill itu yang dikenal model. Angka ini banyak diwarnai performa umum
  terakhir siswa, jadi tampilkan bersama `n_practice`, `n_correct`, dan `last_practiced_at`.
- `basis` menjelaskan asal angka: `practiced` (pernah dilatih), `prior_only` (belum pernah;
  hanya perkiraan awal), `unavailable` (`mastery` kosong: model tidak mengenal soal skill itu).
- Horizon di atas {config.MAX_HORIZON_DAYS} hari ditolak karena tidak didukung data evaluasi.
- Soal latihan berisi teks soal asli dari dataset dan hanya dilayani untuk peramban di mesin
  yang sama; jangan disalin ke luar demo.
- Galat berbentuk `{{"detail": ...}}`: kalimat, atau daftar letak kesalahan pada galat validasi.
"""
LIMITATIONS = [
    "Bukti konsep: model dilatih pada data siswa Amerika Serikat dan belum diuji pada siswa "
    "Indonesia; pemetaan ke elemen Fase D adalah asumsi.",
    "Perkiraan per skill banyak diwarnai performa umum terakhir siswa, jadi baca bersama jumlah "
    "latihan dan jumlah benar.",
    f"Horizon di atas {config.MAX_HORIZON_DAYS} hari tidak didukung, dan tidak ada kurva pudar "
    "per siswa.",
    "Perkiraan lemah untuk riwayat yang sangat pendek dan untuk soal baru.",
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
    max_horizon_days: int
    metrics: dict[str, dict[str, float]] = Field(description="Metrik per bagian data uji.")
    limitations: list[str]


class Estimate(BaseModel):
    """Perkiraan pada satu horizon."""

    horizon_days: int
    mastery: float | None


class Skill(BaseModel):
    """Perkiraan satu skill beserta fakta mentah yang harus ditampilkan bersamanya."""

    skill_id: int
    node_code: str = Field(description="Kode standar CCSS.")
    node_name: str
    elemen: str = Field(description="Elemen Fase D (pemetaan asumsi).")
    basis: Literal["practiced", "prior_only", "unavailable"]
    n_practice: int
    n_correct: int
    last_practiced_at: datetime | None
    estimates: list[Estimate]
    practice_items: int = Field(description="Jumlah soal latihan yang tersedia di server ini.")
    review: bool = Field(description="Pernah dilatih dan perkiraan terakhirnya di bawah ambang.")


class ElemenSummary(BaseModel):
    """Rata-rata perkiraan sekarang atas skill yang pernah dilatih di satu elemen."""

    elemen: str
    mean_mastery: float | None
    n_skills_practiced: int


class StudentSummary(BaseModel):
    """Ringkasan satu siswa demo."""

    student_id: str
    display_name: str
    mean_mastery: float | None = Field(description="Atas skill yang pernah dilatih, sekarang.")
    n_review_skills: int
    mastery_by_elemen: list[ElemenSummary]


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


class StudentDetail(StudentSummary):
    """Semua yang ditampilkan tentang satu siswa."""

    n_correct: int
    n_interactions: int
    last_interaction_at: datetime
    review_below: float = Field(description="Ambang `review`; asumsi, bukan hasil validasi.")
    skills: list[Skill]
    history: list[Answer] = Field(description=f"{HISTORY_SHOWN} jawaban terbaru, terbaru dulu.")


class ReviewRule(BaseModel):
    """Aturan daftar ulang, untuk ditampilkan ke guru. Ambang bawaan asumsi, bukan validasi."""

    horizon_days: int
    below: float


class ReviewItem(BaseModel):
    """Satu pasangan siswa–skill yang perlu diulang."""

    student_id: str
    display_name: str
    skill: Skill


class Review(BaseModel):
    """Skill yang pernah dilatih dengan perkiraan di bawah ambang, dari yang terendah."""

    rule: ReviewRule
    items: list[ReviewItem]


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


def mean(values: list[float]) -> float | None:
    """Return the average, or None for an empty list."""
    return sum(values) / len(values) if values else None


def display_name(student_id: str) -> str:
    """Return the pseudonym shown for a demo student."""
    return f"Siswa {int(student_id[4:]):02d}"


class Service:
    """The loaded model plus the in-memory demo class."""

    def __init__(self, model_dir: Path, problems_csv: Path) -> None:
        """Load the model and the practice bank, then simulate the class up to now."""
        if not model_dir.is_dir():
            raise RuntimeError(f"Folder model tidak ditemukan: {model_dir}")
        self.predictor = Predictor(model_dir)
        skill_id = {s["skill_index"]: s["skill_id"] for s in self.predictor.skills}
        known = {  # problem_id -> skill_id, untuk soal yang dikenal model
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
        self.now = time.time()
        prefer = frozenset(self.predictor.skill_index[skill] for skill in self.pool)
        self.students = {  # student_id -> jawaban berurut waktu; kelas hanya memakai soal dikenal
            student_id: [event | {"skill_ids": known[event["problem_id"]]} for event in events]
            for student_id, events in build_class(self.predictor, self.now, prefer).items()
        }
        self.lock = threading.Lock()
        self.active: dict[str, dict] = {}  # student_id -> soal yang sedang disajikan
        self.estimates = lru_cache(maxsize=512)(self._estimates)

    def events(self, student_id: str) -> list[dict]:
        """Return a demo student's answers in time order, or raise the 404."""
        if student_id not in self.students:
            raise HTTPException(404, detail=f"Siswa '{student_id}' tidak ada.")
        return self.students[student_id]

    def _estimates(self, student_id: str, n_events: int, horizons: tuple[int, ...]) -> list[dict]:
        """Estimate every skill from a student's first ``n_events`` answers (cached on them)."""
        events = self.students[student_id][:n_events]
        correct, practiced_at = defaultdict(int), {}
        for event in events:
            for skill in event["skill_ids"]:
                correct[skill] += event["correct"]
                practiced_at[skill] = event["end_time"]
        as_of = max(self.now, events[-1]["end_time"])
        skills = self.predictor.predict_mastery(events, horizons, as_of)
        for skill in skills:
            mastery = [skill["mastery"][str(h)] for h in horizons]
            practiced = "practiced" if skill["n_practice"] else "prior_only"
            skill["basis"] = "unavailable" if mastery[0] is None else practiced
            skill["n_correct"] = correct[skill["skill_id"]]
            skill["last_practiced_at"] = practiced_at.get(skill["skill_id"])
            skill["practice_items"] = len(self.pool.get(skill["skill_id"], ()))
            skill["estimates"] = [
                {"horizon_days": h, "mastery": m} for h, m in zip(horizons, mastery, strict=True)
            ]
        return skills

    def skills(
        self, student_id: str, horizons=config.HORIZONS_DAYS, below=config.REVIEW_BELOW
    ) -> list[dict]:
        """Estimate a student's skills and flag those the review rule catches.

        The estimate is as of start-up or the student's last answer, whichever is later. The
        rule: practiced, and the estimate at the last horizon is under ``below``.
        """
        skills = self.estimates(student_id, len(self.events(student_id)), horizons)
        return [
            k | {"review": k["basis"] == "practiced" and k["estimates"][-1]["mastery"] < below}
            for k in skills
        ]

    def student(self, student_id: str) -> dict:
        """Build everything shown about a demo student, using the default review rule."""
        events, skills = self.events(student_id), self.skills(student_id)
        now = defaultdict(list)  # elemen -> perkiraan sekarang tiap skill yang pernah dilatih
        for skill in skills:
            if skill["basis"] == "practiced":
                now[skill["elemen"]].append(skill["estimates"][0]["mastery"])
        return {
            "student_id": student_id,
            "display_name": display_name(student_id),
            "mean_mastery": mean(sum(now.values(), [])),
            "n_review_skills": sum(skill["review"] for skill in skills),
            "mastery_by_elemen": [
                {"elemen": e, "mean_mastery": mean(now[e]), "n_skills_practiced": len(now[e])}
                for e in sorted({skill["elemen"] for skill in skills})
            ],
            "n_correct": sum(event["correct"] for event in events),
            "n_interactions": len(events),
            "last_interaction_at": events[-1]["end_time"],
            "review_below": config.REVIEW_BELOW,
            "skills": skills,
            "history": events[: -HISTORY_SHOWN - 1 : -1],
        }


def create_app(
    model_dir: str | Path | None = None, problems_csv: str | Path | None = None
) -> FastAPI:
    """Build the app.

    The model directory defaults to ``NEURORETAIN_MODEL_DIR`` or v1; the practice bank to
    ``NEURORETAIN_PROBLEMS_CSV`` or the raw problems file.
    """
    default = os.environ.get("NEURORETAIN_MODEL_DIR", config.MODELS_DIR / "neuroretain-v1")
    model_dir = Path(model_dir or default)
    default = os.environ.get("NEURORETAIN_PROBLEMS_CSV", config.RAW_DIR / "Problems.csv")
    problems_csv = Path(problems_csv or default)
    state: dict = {}

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        state["service"] = Service(model_dir, problems_csv)
        yield

    app = FastAPI(title="neuroretain", version="1.0.0", description=DESCRIPTION, lifespan=lifespan)

    Loaded = Annotated[Service, Depends(lambda: state["service"])]

    def local_only(svc: Loaded, request: Request) -> Service:
        # Teks soal terikat perjanjian data: hanya untuk peramban di mesin yang sama.
        if request.client is None or request.client.host not in LOCAL_HOSTS:
            detail = "Soal latihan hanya dilayani untuk peramban di mesin yang sama."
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
            "max_horizon_days": config.MAX_HORIZON_DAYS,
            "metrics": {name: values for name, values in splits.items() if name != "val"},
            "limitations": LIMITATIONS,
        }

    @app.get("/v1/students", summary="Daftar siswa dengan ringkasan per elemen")
    def students(svc: Loaded) -> Students:
        return {"items": [svc.student(student_id) for student_id in svc.students]}

    @app.get("/v1/students/{student_id}", summary="Satu siswa: semua skill dan riwayat terbaru")
    def student(svc: Loaded, student_id: str) -> StudentDetail:
        return svc.student(student_id)

    @app.get("/v1/review", summary="Siapa perlu mengulang apa")
    def review(
        svc: Loaded,
        horizon_days: Annotated[int, Query(ge=0, le=config.MAX_HORIZON_DAYS)] = 7,
        below: Annotated[float, Query(gt=0, le=1)] = config.REVIEW_BELOW,
    ) -> Review:
        horizons = (0, horizon_days) if horizon_days else (0,)
        items = [
            {"student_id": student_id, "display_name": display_name(student_id), "skill": skill}
            for student_id in svc.students
            for skill in svc.skills(student_id, horizons, below)
            if skill["review"]
        ]
        items.sort(key=lambda item: item["skill"]["estimates"][-1]["mastery"])
        return {"rule": {"horizon_days": horizon_days, "below": below}, "items": items}

    @app.get("/v1/students/{student_id}/practice", summary="Sajikan satu soal latihan sebuah skill")
    def practice_item(svc: Local, student_id: str, skill_id: int) -> PracticeItem:
        answered = {event["problem_id"] for event in svc.events(student_id)}
        pool = svc.pool.get(skill_id)
        if not pool:
            raise HTTPException(404, detail=f"Tidak ada soal latihan untuk skill {skill_id}.")
        fresh = [problem_id for problem_id in pool if problem_id not in answered]
        item = svc.practice[random.choice(fresh or pool)]
        with svc.lock:
            svc.active[student_id] = {"problem_id": item["problem_id"], "result": None}
        return item | {"repeated": not fresh, "attribution": ATTRIBUTION}

    @app.post("/v1/students/{student_id}/practice", summary="Nilai jawaban atas soal aktif")
    def practice_answer(svc: Local, student_id: str, body: PracticeAnswer) -> PracticeResult:
        events = svc.events(student_id)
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
                events.append(
                    {
                        "problem_id": body.problem_id,
                        "skill_ids": item["skill_ids"],
                        "correct": correct,
                        "end_time": time.time(),
                        "hint_count": 0,
                        "saw_answer": False,
                    }
                )
                active["result"] = {
                    "correct": correct,
                    "selected_option": body.selected_option,
                    "correct_option": item["answer"],
                }
            return active["result"]

    # Demo web: berkas statis; dipasang terakhir supaya tidak menutupi rute API.
    app.mount("/", StaticFiles(directory=Path(__file__).parent / "web", html=True), name="web")
    return app


app = create_app()

if __name__ == "__main__":  # cetak kontrak: python -m neuroretain.api > docs/api/openapi.json
    import json

    print(json.dumps(app.openapi(), indent=1, ensure_ascii=False))
