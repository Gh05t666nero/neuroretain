"""Satu tempat untuk path, seed, konstanta fitur, dan hyperparameter."""

from pathlib import Path


def _find_root() -> Path:
    """Return the repository root (the nearest parent that holds pyproject.toml)."""
    here = Path.cwd()
    for candidate in (here, *here.parents):
        if (candidate / "pyproject.toml").exists():
            return candidate
    return here


ROOT = _find_root()
RAW_DIR = ROOT / "data" / "raw" / "foundational_assist" / "Data"
PROCESSED_DIR = ROOT / "data" / "processed"
MODELS_DIR = ROOT / "models"
FIGURES_DIR = ROOT / "docs" / "figures"

SEED = 42

# Split: siswa yang mulai pada/atau setelah CUTOFF menjadi uji periode tak terlihat.
CUTOFF = "2022-08-01"
SPLIT_FRACTIONS = {"train": 0.75, "val": 0.10, "test": 0.15}
SPLITS = ("train", "val", "test", "test_future")

# Fitur waktu. Selisih end_time di bawah ambang sesi adalah lama pengerjaan soal
# (berkorelasi dengan label), jadi semuanya dilebur ke satu ember "sesi yang sama".
HOUR = 3600.0
SESSION_GAP_HOURS = 6.0
SESSION_GAP_EDGES_HOURS = (6, 24, 72, 168, 720)  # ember 1..6; 0 = belum ada riwayat
SKILL_GAP_EDGES_HOURS = (6, 24, 72, 168, 336, 720, 2160)  # ember 1..8; 0 = belum pernah
N_SESSION_GAP_BUCKETS = len(SESSION_GAP_EDGES_HOURS) + 2
N_SKILL_GAP_BUCKETS = len(SKILL_GAP_EDGES_HOURS) + 2
SKILL_GAP_LABELS = (
    "belum pernah",
    "< 6 jam",
    "6–24 jam",
    "1–3 hari",
    "3–7 hari",
    "7–14 hari",
    "14–30 hari",
    "30–90 hari",
    "> 90 hari",
)
MAX_COUNT_BUCKET = 7  # floor(log2(n + 1)) dipotong di sini
MAX_HINT_COUNT = 3
MAX_SKILLS_PER_ITEM = 3

# Kesulitan soal: rata-rata benar di data latih, disusutkan ke rata-rata skill-nya.
DIFFICULTY_PRIOR_COUNT = 10.0

# Tangga informasi fitur tabular; jaringan hanya memakai "item" dan "time".
FEATURE_LEVELS = ("skill", "item", "time")

TRAIN_DEFAULTS = {
    "level": "time",
    "cell": "gru",
    "head": "mlp",
    "hidden": 128,
    "embed_dim": 64,
    "dropout": 0.2,
    "batch_size": 64,
    "epochs": 150,  # batas atas saja; yang menghentikan pelatihan adalah EarlyStopping
    "learning_rate": 1e-3,
    "patience": 5,
    "min_delta": 1e-4,  # perbaikan AUC validasi yang lebih kecil dari ini tidak dihitung
    "seed": SEED,
}

# Run yang dilatih: nama folder di models/runs -> penyimpangan dari TRAIN_DEFAULTS.
RUNS = {
    "time_simple_rnn": {"cell": "simple_rnn"},
    "time_lstm": {"cell": "lstm"},
    "time_gru_s42": {},
    "time_gru_s43": {"seed": 43},
    "time_gru_s44": {"seed": 44},
    "item_gru": {"level": "item"},
    "time_gru_monotone": {"head": "monotone"},
}

BOOTSTRAP_SAMPLES = 1000
ECE_BINS = 15

# Horizon perkiraan bawaan antarmuka inferensi (hari sejak jawaban terakhir).
HORIZONS_DAYS = (0, 7)

# Demo web. Ambang ulang adalah asumsi, bukan hasil validasi. Perkiraan dari kurang dari
# MIN_PRACTICE jawaban belum dipakai untuk saran: terlalu sering bertentangan dengan hitungannya.
REVIEW_BELOW = 0.5
MIN_PRACTICE = 3
DEMO_STUDENTS = 30

# Orkestrasi demo: ajakan latihan, Fatigue Guard, dan eskalasi ke guru. Nilai awal dari deck
# NeuroRetain (slide cadangan "Parameter awal"); semuanya asumsi yang dikalibrasi saat uji coba.
DEMO_DB = ROOT / "data" / "demo.sqlite"  # log kejadian demo; bisa diganti NEURORETAIN_DB
QUIZ_ITEMS = 3  # soal per kuis mikro
QUIZ_PER_DAY = 1
QUIZ_PER_WEEK = 3
QUIZ_EXPIRY_HOURS = 48  # ajakan yang belum selesai selama ini dihitung kedaluwarsa
MIN_GAP_DAYS = 2  # jarak minimum dua ajakan untuk skill yang sama
PROBE_SHARE = 0.15  # porsi ajakan yang menjadi kuis cek acak atas skill berstatus cukup
RAPID_SECONDS = 3.0  # jawaban lebih cepat dari ini dianggap tebakan dan tidak dihitung
EWMA_ALPHA = 0.3  # bobot jawaban terbaru pada keterlibatan E
GUARD_WINDOW_DAYS = 14  # jendela ajakan untuk porsi kedaluwarsa A
HOLD_BELOW_E, HOLD_ABOVE_A = 0.4, 0.5  # LANJUT -> TAHAN bila E < 0,4 atau A > 0,5
RESUME_ABOVE_E, RESUME_BELOW_A = 0.6, 0.3  # TAHAN -> LANJUT bila E > 0,6 dan A < 0,3
ESCALATE_SHARE = 0.30  # skill naik ke guru bila perlu diulang oleh sekurangnya porsi kelas ini
