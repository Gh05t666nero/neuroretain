"""API HTTP untuk demo web: perkiraan penguasaan dan satu kelas sintetis.

Jalankan dengan ``uv run fastapi dev src/neuroretain/api.py``; kontraknya ada di
``/docs``. Semua galat berbentuk RFC 9457 (``application/problem+json``).
"""

import os
import random
import secrets
import threading
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from functools import lru_cache
from http import HTTPStatus
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException

from neuroretain import config
from neuroretain.demo import build_class
from neuroretain.inference import Predictor
from neuroretain.practice import load_practice

CLASS_ID = "cls_7a"
LOCAL_HOSTS = ("127.0.0.1", "::1", "testclient")  # "testclient" = klien uji Starlette
ATTRIBUTION = (
    "Soal: kurikulum Illustrative Mathematics lewat ASSISTments (FoundationalASSIST, "
    "arXiv:2602.00070), lisensi CC BY-NC 4.0."
)
DESCRIPTION = """
Perkiraan penguasaan per skill matematika dari riwayat jawaban siswa.

**Cara membaca angkanya.** `mastery` adalah peluang (0–1) siswa menjawab benar pada
percobaan pertama tanpa bantuan, dirata-rata atas soal skill itu yang dikenal model.

- Perkiraan per skill banyak diwarnai performa umum terakhir siswa, jadi tampilkan
  bersama `n_practice`, `n_correct`, dan `last_practiced_at`.
- Horizon hanya 0–14 hari. Jangan digambar sebagai kurva pudar per siswa.
- `basis` menjelaskan asal angka: `practiced` (pernah dilatih), `prior_only` (belum
  pernah; hanya perkiraan awal), `unavailable` (`mastery` kosong karena model tidak
  mengenal satu pun soal skill itu).
- Soal latihan (`/practice-item`) berisi teks soal asli dari dataset dan hanya dilayani
  untuk peramban di mesin yang sama; jangan disalin ke luar demo.
- Kelas, siswa, dan interaksi di bawah `/v1/classes` dan `/v1/students` adalah data
  **sintetis** yang dibuat ulang tiap server dinyalakan.

**Galat** selalu `application/problem+json` (RFC 9457). Field `type` berisi salah satu
dari `/problems/validation-error`, `/problems/unsupported-horizon`,
`/problems/not-found`, `/problems/model-unavailable`, `/problems/no-practice-item`,
`/problems/practice-unavailable`, `/problems/local-only`, atau `about:blank`. Untuk galat
validasi, `errors[]` menunjuk tempatnya: `pointer` (JSON Pointer ke body) atau
`parameter` (nama parameter kueri).
"""
LIMITATIONS = [
    "Bukti konsep: model dilatih pada siswa Amerika Serikat kelas 6–8, belum diuji pada siswa "
    "Indonesia; pemetaan ke elemen Fase D adalah asumsi.",
    "Perkiraan per skill banyak diwarnai performa umum terakhir siswa; perbedaan antarskill "
    "seorang siswa termampatkan menjadi sekitar empat perlimanya.",
    "Retensi hanya terbaca kasar: rata-rata sekitar 2 poin persentase lebih rendah setelah satu "
    "sampai dua minggu tanpa berlatih. Tidak ada kurva pudar per siswa.",
    "Pada soal di luar bank soal model terlalu optimis sekitar 3 poin persentase.",
]


class ApiProblem(Exception):
    """An error that is answered as an RFC 9457 problem document."""

    def __init__(self, kind: str, status: int, title: str, detail: str, errors=None) -> None:
        self.status = status
        self.body = {"type": f"/problems/{kind}", "title": title, "status": status}
        self.body |= {"detail": detail} | ({"errors": errors} if errors else {})


def invalid(errors: list[dict]) -> ApiProblem:
    """Build the validation problem for a list of ``{pointer|parameter, detail}``."""
    detail = f"{len(errors)} field bermasalah."
    return ApiProblem("validation-error", 422, "Permintaan tidak valid", detail, errors)


def not_found(what: str, key: str) -> ApiProblem:
    """Build the 404 problem for a missing class, student or interaction."""
    return ApiProblem("not-found", 404, "Tidak ditemukan", f"{what} '{key}' tidak ada.")


class Strict(BaseModel):
    """Request bodies reject unknown fields, so a typo is an error instead of being ignored."""

    model_config = ConfigDict(extra="forbid")


class Event(Strict):
    """Satu jawaban yang sudah selesai."""

    problem_id: int | None = Field(None, description="Soal dari bank soal model.")
    skill_ids: list[int] | None = Field(
        None,
        min_length=1,
        max_length=config.MAX_SKILLS_PER_ITEM,
        description="Skill soal di luar bank soal. Diabaikan bila `problem_id` dikenal.",
    )
    correct: bool = Field(description="Benar pada percobaan pertama tanpa bantuan.")
    end_time: AwareDatetime = Field(description="Waktu selesai, RFC 3339 dengan zona waktu.")
    hint_count: int = Field(0, ge=0)
    saw_answer: bool = False


class MasteryRequest(Strict):
    """Riwayat satu siswa dan apa yang ingin diperkirakan."""

    history: list[Event] = Field(max_length=config.API_MAX_HISTORY)
    as_of: AwareDatetime | None = Field(
        None, description="Waktu acuan; bawaan = waktu jawaban terakhir."
    )
    horizons_days: list[int] = Field(
        list(config.API_DEFAULT_HORIZONS_DAYS),
        min_length=1,
        max_length=4,
        description=f"Hari setelah `as_of`, 0 sampai {config.API_MAX_HORIZON_DAYS}.",
    )
    practiced_only: bool = False

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "history": [
                        {
                            "skill_ids": [1],
                            "correct": False,
                            "end_time": "2026-03-10T08:05:00+07:00",
                            "hint_count": 1,
                        }
                    ],
                    "as_of": "2026-03-12T15:00:00+07:00",
                    "horizons_days": [0, 7],
                }
            ]
        },
    )


class Skill(BaseModel):
    """Satu skill di katalog."""

    skill_id: int
    node_code: str = Field(description="Kode standar CCSS.")
    node_name: str
    elemen: str = Field(description="Elemen Fase D (pemetaan asumsi).")
    has_estimate: bool = Field(description="False bila model tidak mengenal soal skill ini.")
    practice_items: int = Field(description="Jumlah soal latihan yang tersedia di server ini.")


class Estimate(BaseModel):
    """Perkiraan pada satu horizon."""

    horizon_days: int
    mastery: float | None


class SkillEstimate(BaseModel):
    """Perkiraan satu skill beserta fakta mentah yang harus ditampilkan bersamanya."""

    skill_id: int
    node_code: str
    node_name: str
    elemen: str
    basis: Literal["practiced", "prior_only", "unavailable"]
    n_practice: int
    n_correct: int
    last_practiced_at: datetime | None
    days_since_practice: float | None
    estimates: list[Estimate]


class ModelRef(BaseModel):
    """Model yang menghasilkan angka, supaya tiap angka bisa dilacak."""

    name: str
    sha256: str


class HistorySummary(BaseModel):
    """Ringkasan riwayat yang dikirim."""

    n_interactions: int
    n_correct: int
    n_outside_bank: int = Field(description="Jawaban pada soal yang tidak dikenal model.")
    last_interaction_at: datetime | None


class MasteryResponse(BaseModel):
    """Perkiraan penguasaan satu siswa."""

    model: ModelRef
    as_of: datetime | None
    student: HistorySummary
    skills: list[SkillEstimate]


class ModelCard(ModelRef):
    """Kartu model dari manifest."""

    created_at: datetime
    target: str
    n_skills: int
    n_items: int
    default_horizons_days: list[int]
    max_horizon_days: int
    metrics: dict[str, dict[str, float]] = Field(description="Metrik per bagian data uji.")
    limitations: list[str]


class Health(BaseModel):
    """Tanda hidup."""

    status: Literal["ok"]
    model: str


class SchoolClass(BaseModel):
    """Satu kelas demo."""

    class_id: str
    name: str
    synthetic: bool
    n_students: int


class ElemenSummary(BaseModel):
    """Rata-rata perkiraan sekarang atas skill yang pernah dilatih di satu elemen."""

    elemen: str
    n_skills_practiced: int
    mean_mastery: float | None


class Student(BaseModel):
    """Ringkasan satu siswa demo."""

    student_id: str
    class_id: str
    display_name: str
    n_interactions: int
    n_correct: int
    last_interaction_at: datetime | None
    n_skills_practiced: int
    mean_mastery: float | None = Field(description="Atas skill yang pernah dilatih, sekarang.")
    n_review_skills: int = Field(description="Skill yang kena aturan ulang bawaan.")
    mastery_by_elemen: list[ElemenSummary]


class ReviewRule(BaseModel):
    """Aturan yang menghasilkan daftar ulang, supaya bisa ditampilkan ke guru."""

    horizon_days: int
    below: float
    basis: Literal["practiced"]


class Recommendation(BaseModel):
    """Satu pasangan siswa–skill yang perlu diulang."""

    student_id: str
    display_name: str
    skill: SkillEstimate


class Interaction(Event):
    """Jawaban yang tersimpan."""

    model_config = ConfigDict(extra="ignore")
    interaction_id: str
    skill_ids: list[int]


class PracticeItem(BaseModel):
    """Satu soal latihan; kunci jawabannya tidak ikut dikirim."""

    ticket: str = Field(description="Sekali pakai; kirim kembali bersama jawaban.")
    problem_id: int
    skill_id: int
    body_html: str = Field(description="HTML yang sudah dibersihkan: tanpa atribut dan skrip.")
    options: list[str]
    repeated: bool = Field(description="True bila semua soal skill ini sudah pernah dijawab.")
    attribution: str


class PracticeAnswer(Strict):
    """Jawaban atas soal yang disajikan."""

    ticket: str
    selected_option: int = Field(ge=0, description="Indeks opsi yang dipilih, mulai dari 0.")


class PracticeResult(BaseModel):
    """Hasil penilaian dan interaksi yang tercatat."""

    correct: bool
    selected_option: int
    correct_option: int
    interaction: Interaction


class Classes(BaseModel):
    """Daftar kelas."""

    items: list[SchoolClass]


class Skills(BaseModel):
    """Katalog skill."""

    items: list[Skill]


class Students(BaseModel):
    """Daftar siswa satu kelas."""

    items: list[Student]


class Recommendations(BaseModel):
    """Daftar ulang satu kelas."""

    rule: ReviewRule
    n_total: int = Field(description="Jumlah pasangan yang kena aturan, sebelum `limit`.")
    items: list[Recommendation]


class Interactions(BaseModel):
    """Satu halaman riwayat, terbaru dulu."""

    items: list[Interaction]
    next_cursor: str | None = Field(description="Kirim sebagai `cursor`; kosong di halaman akhir.")


class FieldError(BaseModel):
    """Letak dan penjelasan satu kesalahan masukan."""

    pointer: str | None = None
    parameter: str | None = None
    detail: str


class Problem(BaseModel):
    """Dokumen galat RFC 9457."""

    type: str
    title: str
    status: int
    detail: str | None = None
    errors: list[FieldError] | None = None


def utc(seconds: float | None) -> datetime | None:
    """Convert POSIX seconds to an aware UTC datetime (serialized with a trailing Z)."""
    return None if seconds is None else datetime.fromtimestamp(seconds, UTC)


class Service:
    """The loaded model plus the in-memory demo class."""

    def __init__(self, model_dir: Path, problems_csv: Path) -> None:
        """Load the model and the practice bank, then simulate the class up to now."""
        self.predictor = Predictor(model_dir)
        manifest = self.predictor.manifest
        self.model = {"name": manifest["name"], "sha256": manifest["model"]["sha256"]}
        self.skill_id = {s["skill_index"]: s["skill_id"] for s in self.predictor.skills}
        known = {
            index
            for item in manifest["items"]
            if not item["unseen"]
            for index in item["skill_indices"]
        }
        # Bank soal bersifat opsional: tanpa data mentah di mesin ini, latihan dimatikan saja.
        bank = {
            item["problem_id"]: [self.skill_id[index] for index in item["skill_indices"]]
            for item in manifest["items"]
            if not item["unseen"]
        }
        self.practice = load_practice(problems_csv, bank) if problems_csv.exists() else {}
        self.practice_by_skill: dict[int, list[int]] = defaultdict(list)
        for item in self.practice.values():
            for skill in item["skill_ids"]:
                self.practice_by_skill[skill].append(item["problem_id"])
        self.tickets: dict[str, dict] = {}
        self.catalog = [
            {
                **skill,
                "has_estimate": skill["skill_index"] in known,
                "practice_items": len(self.practice_by_skill[skill["skill_id"]]),
            }
            for skill in self.predictor.skills
        ]
        self.elemen = sorted({skill["elemen"] for skill in self.catalog})
        self.lock = threading.Lock()
        self.next_id = 0
        self.students: dict[str, list[dict]] = {}
        skills = [skill for skill, ids in self.practice_by_skill.items() if ids]
        prefer = frozenset(self.predictor.skill_index[skill] for skill in skills)
        for student_id, events in build_class(self.predictor, time.time(), prefer).items():
            self.students[student_id] = [self.stored(event) for event in events]
        self.cached = lru_cache(maxsize=512)(self._cached)

    def stored(self, event: dict) -> dict:
        """Give an event its interaction id (call with resolved ``skill_ids``)."""
        self.next_id += 1
        skill_ids = event.get("skill_ids") or self.resolve(event, "")
        return {**event, "skill_ids": skill_ids, "interaction_id": f"int_{self.next_id:06d}"}

    def resolve(self, event: dict, pointer: str) -> list[int]:
        """Return the skill ids an event trains, or raise where it names an unknown one."""
        known = self.predictor.items.get(event.get("problem_id"))
        if known:
            return [self.skill_id[index] for index in known["skill_indices"]]
        if not event.get("skill_ids"):
            unknown = f"Soal {event.get('problem_id')} tidak dikenal dan skill_ids tidak diisi."
            raise invalid([{"pointer": f"{pointer}/problem_id", "detail": unknown}])
        errors = [
            {"pointer": f"{pointer}/skill_ids/{i}", "detail": f"Skill {skill} tidak dikenal."}
            for i, skill in enumerate(event["skill_ids"])
            if skill not in self.predictor.skill_index
        ]
        if errors:
            raise invalid(errors)
        return event["skill_ids"]

    def estimate(self, events: list[dict], as_of: float | None, horizons: tuple[int, ...]) -> dict:
        """Estimate every skill for events that already carry resolved ``skill_ids``."""
        last = max((e["end_time"] for e in events), default=None)
        as_of = last if as_of is None else as_of
        correct, practiced_at = defaultdict(int), {}
        for event in events:
            for skill in event["skill_ids"]:
                correct[skill] += event["correct"]
                practiced_at[skill] = max(practiced_at.get(skill, 0.0), event["end_time"])
        skills = []
        for row in self.predictor.predict_mastery(events, horizons, as_of):
            mastery = [row["mastery"][str(h)] for h in horizons]
            practiced = "practiced" if row["n_practice"] else "prior_only"
            skills.append(
                {
                    **row,
                    "basis": "unavailable" if mastery[0] is None else practiced,
                    "n_correct": correct[row["skill_id"]],
                    "last_practiced_at": utc(practiced_at.get(row["skill_id"])),
                    "estimates": [
                        {"horizon_days": h, "mastery": m}
                        for h, m in zip(horizons, mastery, strict=True)
                    ],
                }
            )
        return {
            "model": self.model,
            "as_of": utc(as_of),
            "student": {
                "n_interactions": len(events),
                "n_correct": sum(e["correct"] for e in events),
                "n_outside_bank": sum(
                    e.get("problem_id") not in self.predictor.items for e in events
                ),
                "last_interaction_at": utc(last),
            },
            "skills": skills,
        }

    def _cached(self, student_id: str, n_events: int, hour: float, horizons: tuple) -> dict:
        """Estimate a demo student; the key changes when they answer or the hour turns."""
        events = self.students[student_id][:n_events]
        last = events[-1]["end_time"] if events else hour
        return self.estimate(events, max(hour, last), horizons)

    def student_mastery(self, student_id: str, horizons: tuple[int, ...]) -> dict:
        """Estimate a demo student as of the current hour."""
        events = self.events(student_id)
        hour = time.time() // 3600 * 3600  # ember jeda paling halus 6 jam, jadi per jam cukup
        return self.cached(student_id, len(events), hour, horizons)

    def events(self, student_id: str) -> list[dict]:
        """Return a demo student's events in time order, or raise the 404 problem."""
        if student_id not in self.students:
            raise not_found("Siswa", student_id)
        return self.students[student_id]

    def summary(self, student_id: str) -> dict:
        """Summarize a demo student for the roster, using the default review rule."""
        result = self.student_mastery(student_id, config.API_DEFAULT_HORIZONS_DAYS)
        practiced = [s for s in result["skills"] if s["basis"] == "practiced"]
        by_elemen = defaultdict(list)
        for skill in practiced:
            by_elemen[skill["elemen"]].append(skill["estimates"][0]["mastery"])
        now = [skill["estimates"][0]["mastery"] for skill in practiced]
        return {
            **result["student"],
            "student_id": student_id,
            "class_id": CLASS_ID,
            "display_name": display_name(student_id),
            "n_skills_practiced": len(practiced),
            "mean_mastery": sum(now) / len(now) if now else None,
            "n_review_skills": sum(
                skill["estimates"][-1]["mastery"] < config.REVIEW_BELOW for skill in practiced
            ),
            "mastery_by_elemen": [
                {
                    "elemen": elemen,
                    "n_skills_practiced": len(by_elemen[elemen]),
                    "mean_mastery": sum(by_elemen[elemen]) / len(by_elemen[elemen])
                    if by_elemen[elemen]
                    else None,
                }
                for elemen in self.elemen
            ],
        }


def display_name(student_id: str) -> str:
    """Return the pseudonym shown for a demo student."""
    return f"Siswa {int(student_id[4:]):02d}"


def horizons_of(values: list[int], where: dict) -> tuple[int, ...]:
    """Validate horizons and return them sorted without repeats."""
    if any(not 0 <= h <= config.API_MAX_HORIZON_DAYS for h in values):
        detail = (
            f"Horizon harus 0 sampai {config.API_MAX_HORIZON_DAYS} hari; di atas itu "
            "perkiraan tidak didukung data evaluasi."
        )
        errors = [where | {"detail": detail}]
        raise ApiProblem("unsupported-horizon", 422, "Horizon tidak didukung", detail, errors)
    return tuple(sorted(set(values)))


def problem_response(status: int, body: dict) -> JSONResponse:
    """Serialize a problem document with its media type."""
    return JSONResponse(body, status, media_type="application/problem+json")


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
        try:
            state["service"] = Service(model_dir, problems_csv)
        except Exception as error:  # server tetap hidup supaya penyebabnya terbaca lewat API
            state["error"] = f"Model di '{model_dir.name}' gagal dimuat: {type(error).__name__}."
        yield

    errors = {
        code: {"model": Problem, "description": text}
        for code, text in ((404, "Tidak ditemukan"), (422, "Tidak valid"), (503, "Model belum ada"))
    }
    app = FastAPI(
        title="neuroretain",
        version="1.0.0",
        description=DESCRIPTION,
        lifespan=lifespan,
        responses=errors,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    def service() -> Service:
        if "service" not in state:
            raise ApiProblem("model-unavailable", 503, "Model belum tersedia", state["error"])
        return state["service"]

    Loaded = Annotated[Service, Depends(service)]

    @app.exception_handler(ApiProblem)
    def on_problem(_: Request, error: ApiProblem) -> JSONResponse:
        return problem_response(error.status, error.body)

    @app.exception_handler(RequestValidationError)
    def on_invalid(_: Request, error: RequestValidationError) -> JSONResponse:
        errors = []
        for item in error.errors():
            place, *path = item["loc"]
            where = (
                {"pointer": "#" + "".join(f"/{part}" for part in path)}
                if place == "body"
                else {"parameter": str(path[0]) if path else place}
            )
            errors.append(where | {"detail": item["msg"]})
        return on_problem(_, invalid(errors))

    @app.exception_handler(HTTPException)
    def on_http(_: Request, error: HTTPException) -> JSONResponse:
        body = {"type": "about:blank", "title": HTTPStatus(error.status_code).phrase}
        return problem_response(error.status_code, body | {"status": error.status_code})

    @app.exception_handler(Exception)
    def on_crash(_: Request, error: Exception) -> JSONResponse:
        body = {"type": "about:blank", "title": HTTPStatus(500).phrase, "status": 500}
        return problem_response(500, body)

    def check_elemen(svc: Service, elemen: str | None) -> None:
        if elemen is not None and elemen not in svc.elemen:
            detail = f"Elemen harus salah satu dari: {', '.join(svc.elemen)}."
            raise invalid([{"parameter": "elemen", "detail": detail}])

    def check_class(class_id: str) -> None:
        if class_id != CLASS_ID:
            raise not_found("Kelas", class_id)

    def shape(result: dict, practiced_only: bool, elemen: str | None = None) -> dict:
        keep = [
            skill
            for skill in result["skills"]
            if (not practiced_only or skill["n_practice"] > 0)
            and (elemen is None or skill["elemen"] == elemen)
        ]
        return result | {"skills": keep}

    @app.get("/v1/health", tags=["model"], summary="Tanda hidup dan model termuat")
    def health(svc: Loaded) -> Health:
        return {"status": "ok", "model": svc.model["name"]}

    @app.get("/v1/model", tags=["model"], summary="Kartu model")
    def model_card(svc: Loaded) -> ModelCard:
        manifest = svc.predictor.manifest
        return {
            **svc.model,
            "created_at": manifest["created"],
            "target": "Peluang benar pada percobaan pertama tanpa bantuan",
            "n_skills": svc.predictor.n_skills,
            "n_items": len(manifest["items"]),
            "default_horizons_days": config.API_DEFAULT_HORIZONS_DAYS,
            "max_horizon_days": config.API_MAX_HORIZON_DAYS,
            "metrics": {
                name: values
                for name, values in manifest["metrics"].get("splits", {}).items()
                if name != "val"
            },
            "limitations": LIMITATIONS,
        }

    @app.get("/v1/skills", tags=["model"], summary="Katalog skill")
    def skills(svc: Loaded, elemen: str | None = None) -> Skills:
        check_elemen(svc, elemen)
        return {"items": [s for s in svc.catalog if elemen in (None, s["elemen"])]}

    @app.post(
        "/v1/mastery-estimates",
        tags=["model"],
        summary="Perkiraan penguasaan dari sebuah riwayat",
        description="Kueri baca dengan body: tidak ada yang disimpan atau dibuat. "
        "Riwayat diurutkan server menurut `end_time`.",
    )
    def estimate_mastery(svc: Loaded, body: MasteryRequest) -> MasteryResponse:
        horizons = horizons_of(body.horizons_days, {"pointer": "#/horizons_days"})
        events, errors = [], []
        for i, event in enumerate(body.history):
            raw = event.model_dump() | {"end_time": event.end_time.timestamp()}
            try:
                events.append(raw | {"skill_ids": svc.resolve(raw, f"#/history/{i}")})
            except ApiProblem as problem:
                errors += problem.body["errors"]
        as_of = body.as_of.timestamp() if body.as_of else None
        if as_of is not None and events and as_of < max(e["end_time"] for e in events):
            detail = "as_of tidak boleh lebih awal dari jawaban terakhir di history."
            errors.append({"pointer": "#/as_of", "detail": detail})
        if errors:
            raise invalid(errors[:20])
        return shape(svc.estimate(events, as_of, horizons), body.practiced_only)

    @app.get("/v1/classes", tags=["kelas demo"], summary="Daftar kelas (sintetis)")
    def classes(svc: Loaded) -> Classes:
        name = "Kelas 7A (data sintetis)"
        item = {"class_id": CLASS_ID, "name": name, "synthetic": True}
        return {"items": [item | {"n_students": len(svc.students)}]}

    @app.get(
        "/v1/classes/{class_id}/students",
        tags=["kelas demo"],
        summary="Daftar siswa dengan ringkasan per elemen",
    )
    def students(
        svc: Loaded,
        class_id: str,
        sort: Literal["mean_mastery", "-n_review_skills", "display_name"] = "mean_mastery",
    ) -> Students:
        check_class(class_id)
        keys = {
            "mean_mastery": lambda s: s["mean_mastery"] or 0.0,
            "-n_review_skills": lambda s: -s["n_review_skills"],
            "display_name": lambda s: s["display_name"],
        }
        return {"items": sorted(map(svc.summary, svc.students), key=keys[sort])}

    @app.get(
        "/v1/classes/{class_id}/review-recommendations",
        tags=["kelas demo"],
        summary="Siapa perlu mengulang apa",
        description="Skill yang pernah dilatih dan perkiraannya pada `horizon_days` di bawah "
        "`below`, dari yang terendah. Ambang bawaan adalah asumsi, bukan hasil validasi.",
    )
    def review_recommendations(
        svc: Loaded,
        class_id: str,
        horizon_days: int = config.API_DEFAULT_HORIZONS_DAYS[-1],
        below: Annotated[float, Query(gt=0, le=1)] = config.REVIEW_BELOW,
        limit: Annotated[int, Query(ge=1, le=1000)] = 50,
    ) -> Recommendations:
        check_class(class_id)
        return recommend(svc, list(svc.students), horizon_days, below, limit)

    def recommend(svc: Service, student_ids: list[str], horizon_days, below, limit) -> dict:
        horizons = horizons_of([0, horizon_days], {"parameter": "horizon_days"})
        found = []
        for student_id in student_ids:
            who = {"student_id": student_id, "display_name": display_name(student_id)}
            for skill in svc.student_mastery(student_id, horizons)["skills"]:
                if skill["basis"] == "practiced" and skill["estimates"][-1]["mastery"] < below:
                    found.append(who | {"skill": skill})
        found.sort(key=lambda r: r["skill"]["estimates"][-1]["mastery"])
        rule = {"horizon_days": horizon_days, "below": below, "basis": "practiced"}
        return {"rule": rule, "n_total": len(found), "items": found[:limit]}

    @app.get("/v1/students/{student_id}", tags=["kelas demo"], summary="Ringkasan satu siswa")
    def student(svc: Loaded, student_id: str) -> Student:
        svc.events(student_id)
        return svc.summary(student_id)

    @app.get(
        "/v1/students/{student_id}/mastery",
        tags=["kelas demo"],
        summary="Perkiraan penguasaan satu siswa, per jam terkini",
    )
    def student_mastery(
        svc: Loaded,
        student_id: str,
        horizons_days: Annotated[
            str, Query(pattern=r"^\d+(,\d+){0,3}$", description="Dipisah koma, misalnya `0,7`.")
        ] = ",".join(map(str, config.API_DEFAULT_HORIZONS_DAYS)),
        elemen: str | None = None,
        practiced_only: bool = False,
    ) -> MasteryResponse:
        svc.events(student_id)
        check_elemen(svc, elemen)
        values = [int(h) for h in horizons_days.split(",")]
        horizons = horizons_of(values, {"parameter": "horizons_days"})
        return shape(svc.student_mastery(student_id, horizons), practiced_only, elemen)

    @app.get(
        "/v1/students/{student_id}/interactions",
        tags=["kelas demo"],
        summary="Riwayat jawaban, terbaru dulu",
    )
    def interactions(
        svc: Loaded,
        student_id: str,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        cursor: str | None = None,
    ) -> Interactions:
        newest_first = svc.events(student_id)[::-1]
        ids = [event["interaction_id"] for event in newest_first]
        if cursor and cursor not in ids:  # `cursor=` kosong berarti halaman pertama
            raise invalid([{"parameter": "cursor", "detail": "Kursor tidak dikenal."}])
        start = ids.index(cursor) + 1 if cursor else 0
        page = newest_first[start : start + limit]
        more = start + limit < len(newest_first)
        return {
            "items": [event | {"end_time": utc(event["end_time"])} for event in page],
            "next_cursor": page[-1]["interaction_id"] if more else None,
        }

    @app.get(
        "/v1/students/{student_id}/review-recommendations",
        tags=["kelas demo"],
        summary="Skill yang disarankan diulang seorang siswa",
    )
    def student_recommendations(
        svc: Loaded,
        student_id: str,
        horizon_days: int = config.API_DEFAULT_HORIZONS_DAYS[-1],
        below: Annotated[float, Query(gt=0, le=1)] = config.REVIEW_BELOW,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> Recommendations:
        svc.events(student_id)
        return recommend(svc, [student_id], horizon_days, below, limit)

    def practice_bank(svc: Loaded, request: Request) -> Service:
        # Teks soal terikat perjanjian data: hanya untuk peramban di mesin yang sama.
        if request.client is None or request.client.host not in LOCAL_HOSTS:
            detail = "Soal latihan hanya dilayani untuk peramban di mesin yang sama."
            raise ApiProblem("local-only", 403, "Hanya untuk mesin ini", detail)
        if not svc.practice:
            detail = "Berkas soal tidak ada di mesin ini, jadi latihan dimatikan."
            raise ApiProblem("practice-unavailable", 503, "Bank soal belum tersedia", detail)
        return svc

    Bank = Annotated[Service, Depends(practice_bank)]
    forbidden = {403: {"model": Problem, "description": "Hanya untuk mesin ini"}}

    @app.get(
        "/v1/students/{student_id}/practice-item",
        tags=["latihan"],
        summary="Sajikan satu soal latihan untuk sebuah skill",
        description="Soal yang belum pernah dijawab siswa didahulukan. Tiket soal sebelumnya "
        "yang belum dijawab hangus.",
        responses=forbidden,
    )
    def practice_item(svc: Bank, student_id: str, skill_id: int) -> PracticeItem:
        answered = {event.get("problem_id") for event in svc.events(student_id)}
        if skill_id not in svc.predictor.skill_index:
            raise invalid([{"parameter": "skill_id", "detail": f"Skill {skill_id} tidak dikenal."}])
        pool = svc.practice_by_skill[skill_id]
        if not pool:
            detail = f"Tidak ada soal latihan untuk skill {skill_id}."
            raise ApiProblem("no-practice-item", 404, "Soal tidak tersedia", detail)
        fresh = [problem_id for problem_id in pool if problem_id not in answered]
        item = svc.practice[random.choice(fresh or pool)]
        ticket = secrets.token_urlsafe(9)
        with svc.lock:
            for old, issued in list(svc.tickets.items()):
                if issued["student_id"] == student_id and issued["result"] is None:
                    del svc.tickets[old]
            issued = {"student_id": student_id, "problem_id": item["problem_id"], "result": None}
            svc.tickets[ticket] = issued
        return {
            **item,
            "ticket": ticket,
            "skill_id": skill_id,
            "repeated": not fresh,
            "attribution": ATTRIBUTION,
        }

    @app.post(
        "/v1/students/{student_id}/practice-answers",
        tags=["latihan"],
        summary="Nilai jawaban dan catat sebagai interaksi",
        description="Aman dikirim ulang: tiket yang sudah dijawab mengembalikan hasil pertama "
        "tanpa mencatat interaksi baru.",
        responses=forbidden,
    )
    def practice_answer(svc: Bank, student_id: str, body: PracticeAnswer) -> PracticeResult:
        events = svc.events(student_id)
        with svc.lock:
            issued = svc.tickets.get(body.ticket)
            if issued is None or issued["student_id"] != student_id:
                raise not_found("Tiket soal", body.ticket)
            if issued["result"] is None:
                item = svc.practice[issued["problem_id"]]
                if body.selected_option >= len(item["options"]):
                    detail = f"Soal ini punya {len(item['options'])} opsi."
                    raise invalid([{"pointer": "#/selected_option", "detail": detail}])
                correct = body.selected_option == item["answer"]
                saved = svc.stored(
                    {
                        "problem_id": item["problem_id"],
                        "skill_ids": item["skill_ids"],
                        "correct": correct,
                        "end_time": time.time(),
                        "hint_count": 0,
                        "saw_answer": False,
                    }
                )
                events.append(saved)
                events.sort(key=lambda e: e["end_time"])
                issued["result"] = {
                    "correct": correct,
                    "selected_option": body.selected_option,
                    "correct_option": item["answer"],
                    "interaction": saved | {"end_time": utc(saved["end_time"])},
                }
        return issued["result"]

    @app.post(
        "/v1/students/{student_id}/interactions",
        tags=["kelas demo"],
        summary="Tambah satu jawaban",
        status_code=201,
    )
    def add_interaction(
        svc: Loaded, student_id: str, body: Event, response: Response
    ) -> Interaction:
        events = svc.events(student_id)
        raw = body.model_dump() | {"end_time": body.end_time.timestamp()}
        raw["skill_ids"] = svc.resolve(raw, "#")
        with svc.lock:
            saved = svc.stored(raw)
            events.append(saved)
            events.sort(key=lambda e: e["end_time"])
        location = f"/v1/students/{student_id}/interactions/{saved['interaction_id']}"
        response.headers["Location"] = location
        return saved | {"end_time": utc(saved["end_time"])}

    @app.get(
        "/v1/students/{student_id}/interactions/{interaction_id}",
        tags=["kelas demo"],
        summary="Satu jawaban",
    )
    def interaction(svc: Loaded, student_id: str, interaction_id: str) -> Interaction:
        for event in svc.events(student_id):
            if event["interaction_id"] == interaction_id:
                return event | {"end_time": utc(event["end_time"])}
        raise not_found("Interaksi", interaction_id)

    def openapi() -> dict:
        if not app.openapi_schema:
            schema = get_openapi(
                title=app.title, version=app.version, description=DESCRIPTION, routes=app.routes
            )
            for path in schema["paths"].values():
                for operation in path.values():
                    for status, answer in operation["responses"].items():
                        if status[0] in "45":  # galat dikirim sebagai problem+json
                            content = answer["content"]
                            content["application/problem+json"] = content.pop("application/json")
            app.openapi_schema = schema
        return app.openapi_schema

    app.openapi = openapi
    # Demo web: berkas statis; dipasang terakhir supaya tidak menutupi rute API.
    app.mount("/", StaticFiles(directory=Path(__file__).parent / "web", html=True), name="web")
    return app


app = create_app()

if __name__ == "__main__":  # cetak kontrak: python -m neuroretain.api > reports/api/openapi.json
    import json

    print(json.dumps(app.openapi(), indent=1, ensure_ascii=False))
