# neuroretain

Sistem *knowledge tracing* untuk matematika SMP: dari riwayat jawaban seorang siswa, model memperkirakan peluang ia menjawab benar pada tiap keterampilan (skill), sekarang dan beberapa hari ke depan, supaya guru tahu siapa perlu mengulang apa.

Repo ini memuat tahap **model** (riset, pembersihan data, pelatihan, evaluasi, ekspor) **API HTTP**, dan **demo web** untuk guru dan siswa di atas API itu.

## Hasil

Data: FoundationalASSIST (Worden dkk., 2026, arXiv:2602.00070), 1,7 juta jawaban dari 5.000 siswa kelas 6–8 di Amerika Serikat, 224 skill, 3.368 soal. Siswa tidak pernah muncul di lebih dari satu bagian data.

| Model | AUC, siswa baru di masa yang sama | AUC, siswa baru di periode tak terlihat |
|---|---|---|
| Rata-rata per soal | 0,703 | 0,682 |
| Regresi logistik dua fitur (lantai) | 0,783 | 0,763 |
| Gradient boosting, informasi lengkap | 0,807 | 0,782 |
| **GRU, informasi lengkap (model akhir)** | **0,816** (selang 95%: 0,809–0,822) | **0,788** (0,783–0,793) |

- Akurasi model akhir 74,8% lawan 61,3% bila selalu menebak "benar"; macro-F1 0,735.
- Peluangnya meleset rata-rata 0,3 poin persentase pada masa yang sama dan 1,2 poin pada periode tak terlihat.
- Yang paling menentukan adalah kesulitan soal (+0,031 AUC). Fitur waktu dan riwayat bantuan menambah +0,004. GRU mengungguli LSTM dan SimpleRNN; atensi dan embedding ID soal tidak membantu.
- **Tentang retensi:** data hanya mendukung pernyataan rata-rata bahwa peluang benar sekitar 2 poin lebih rendah setelah satu sampai dua minggu tanpa berlatih. Kurva pudar per siswa dan pernyataan tentang jeda di atas dua minggu tidak didukung data (notebook 05 bagian 5).
- Model diekspor ke ONNX dan terbukti menghasilkan angka yang sama dengan model yang dinilai.

Semua angka di atas berasal dari `notebooks/05_evaluation_and_retention.ipynb` dan tersimpan di `models/evaluation.json`.

## Isi repo

| Letak | Isi |
|---|---|
| `notebooks/01_data_audit.ipynb` | Audit data mentah dan uji kebocoran lewat jeda waktu |
| `notebooks/02_cleaning_and_features.ipynb` | Pembersihan, pembagian data, fitur, pemetaan CCSS ke elemen Fase D |
| `notebooks/03_classical_baselines.ipynb` | Lantai naif, regresi logistik, random forest, gradient boosting |
| `notebooks/04_sequence_models.ipynb` | SimpleRNN, LSTM, GRU, atensi; pemilihan model dari data validasi |
| `notebooks/05_evaluation_and_retention.ipynb` | Evaluasi uji, bootstrap, kalibrasi, irisan, pembacaan retensi |
| `notebooks/06_export_and_inference.ipynb` | Ekspor ONNX, uji kesetaraan, contoh pemakaian antarmuka inferensi |
| `notebooks/07_intelligent_system_analysis.ipynb` | Analisis sistem cerdas: lima elemen, tujuan berlapis, stok–aliran |
| `src/neuroretain/` | Paket: `config` (path, seed, hyperparameter), `data`, `splits`, `features`, `models`, `train`, `evaluate`, `export`, `inference`, `plots`, `api` (API HTTP), `demo` (kelas sintetis), `practice` (bank soal latihan) |
| `src/neuroretain/web/` | Demo web: `index.html`, `app.js`, `app.css`, dan `vendor/` (Material Web, tema warna, fon) |
| `tools/web-vendor/` | Skrip pembuat ulang isi `web/vendor/`; hanya perlu saat versi Material diganti |
| `reports/api/openapi.json` | Kontrak API untuk tim frontend; diuji sama dengan aplikasinya |
| `src/neuroretain/resources/ccss_to_fase_d.csv` | Tabel asumsi pemetaan CCSS ke elemen Fase D, dengan alasan per baris |
| `scripts/` | `make_runs.py` (daftar run pelatihan) dan `colab_train.py` (dijalankan di VM Colab) |
| `tests/` | Pengujian encoding urutan, pembagian data, jendela fitur, jeda, kebocoran, kesetaraan ONNX, dan pemindai keluaran notebook |
| `reports/figures/` | Gambar untuk laporan dan presentasi (hanya agregat) |
| `data/`, `models/`, `docs/` | **Tidak masuk git** (lihat aturan data) |

## Memakai model

```python
from neuroretain.inference import Predictor

predictor = Predictor("models/neuroretain-v1")
hasil = predictor.predict_mastery(
    [
        {"problem_id": 123, "correct": 1, "end_time": "2026-03-10T08:00:00"},
        {"skill_ids": [45], "correct": 0, "end_time": "2026-03-10T08:05:00", "hint_count": 1},
    ],
    horizons_days=(0, 1, 7),
)
```

Hasilnya satu entri per skill: pengenal skill, elemen Fase D, jumlah latihan, hari sejak latihan terakhir, dan peluang benar terkalibrasi untuk tiap horizon. Inferensi hanya membutuhkan NumPy dan ONNX Runtime. Lapisan web yang tidak memakai Python bisa menjalankan `model.onnx` langsung; semua aturan pengisian input ada di `manifest.json`.

Tiga hal yang perlu diketahui perancang antarmuka (rinciannya di notebook 05 dan 06):

1. Perkiraan per skill banyak dipengaruhi performa umum terakhir siswa. Tampilkan bersama jumlah latihan, jumlah benar, dan kapan terakhir dilatih.
2. Horizon di atas tujuh hari jangan ditampilkan sebagai kurva pudar.
3. Skill tanpa soal yang dikenal data latih mengembalikan `None`.

## API untuk demo web

```
uv sync --all-extras
uv run fastapi dev src/neuroretain/api.py
```

Dokumentasi interaktif ada di `http://127.0.0.1:8000/docs`. API membaca model dari `models/neuroretain-v1` (atau dari variabel lingkungan `NEURORETAIN_MODEL_DIR`); tanpa model, semua endpoint menjawab 503 dengan penjelasan.

| Endpoint | Guna |
|---|---|
| `GET /v1/health`, `GET /v1/model`, `GET /v1/skills` | Tanda hidup, kartu model, katalog skill |
| `POST /v1/mastery-estimates` | Riwayat satu siswa → perkiraan per skill; tidak menyimpan apa pun |
| `GET /v1/classes`, `GET /v1/classes/{class_id}/students` | Kelas demo dan daftar siswa dengan ringkasan per elemen |
| `GET /v1/classes/{class_id}/review-recommendations` | Siapa perlu mengulang apa |
| `GET /v1/students/{student_id}`, `.../mastery`, `.../interactions`, `.../interactions/{interaction_id}` | Ringkasan, perkiraan, riwayat, dan satu jawaban dari riwayat seorang siswa |
| `POST /v1/students/{student_id}/interactions` | Menambah satu jawaban |
| `GET /v1/students/{student_id}/review-recommendations` | Skill yang disarankan diulang satu siswa |
| `GET /v1/students/{student_id}/practice-item?skill_id=` | Satu soal latihan pilihan ganda tanpa kuncinya, dengan tiket sekali pakai |
| `POST /v1/students/{student_id}/practice-answers` | Menilai jawaban di server dan mencatatnya sebagai interaksi |

- Kelas, siswa, dan riwayat di API adalah **data sintetis** yang dibuat ulang tiap server dinyalakan (`src/neuroretain/demo.py`). Data siswa asli tidak pernah masuk.
- Horizon dibatasi 0–14 hari; di atas itu API menolak karena evaluasi tidak mendukungnya.
- Semua galat berbentuk RFC 9457 (`application/problem+json`) dan menunjuk field yang salah.
- API hanya untuk localhost dan tanpa autentikasi. Menaruhnya di hosting publik berarti artefak model keluar dari mesin, jadi perlu keputusan kelompok dan tinjauan lisensi lebih dulu.
- Setelah mengubah endpoint, perbarui kontraknya: `uv run python -m neuroretain.api > reports/api/openapi.json`.
- Dua endpoint latihan hanya melayani peramban di mesin yang sama (403 untuk yang lain) dan menjawab 503 bila `data/raw/` tidak ada; layar lain tetap jalan.

## Demo web

Server yang sama menyajikan demo di `http://127.0.0.1:8000/`. Tidak ada langkah build dan tidak perlu internet: semua berkas ada di `src/neuroretain/web/`.

| Peran | Alur |
|---|---|
| Guru | **Kelas**: perkiraan rata-rata kelas, lima skill yang paling banyak perlu diulang, dan peta siswa × elemen Fase D; cari, urutkan, lalu pilih siswa untuk rincian per skill dan riwayatnya. **Perlu diulang**: pasangan siswa–skill di bawah ambang, dengan pilihan horizon dan ambang |
| Siswa | Pilih nama samaran, lihat skill yang disarankan diulang beserta saran mulai dari mana, berlatih soal pilihan ganda, lalu lihat perkiraan sebelum dan sesudahnya |
| Dosen | **Model**: metrik uji, cara membaca angka, keterbatasan, sumber data |

- Tampilan memakai Material Design 3 lewat [Material Web](https://github.com/material-components/material-web) 2.5.0 (komponen resmi Google) dengan templat Lit. Tata letaknya mengikuti pedoman Material dan situs Material buatan Google yang dijadikan patokan (situs pedoman M3, Google Fonts, Google Trends): rel navigasi yang menjadi bilah bawah di layar sempit, isi di wadah bersudut besar di atas latar bertinta, saringan berupa chip, dan dua panel (daftar dan rincian) yang menjadi satu panel di layar sedang.
- Semua perkiraan memakai satu skala warna lima tingkat, satu rona, makin gelap makin tinggi; angkanya selalu tertulis di dalam selnya, jadi warna tidak pernah menjadi satu-satunya pembawa informasi.
- `web/vendor/` adalah hasil bangun, jangan disunting: `material.js` (Material Web dan Lit, Apache-2.0 dan BSD-3-Clause; ikon Material Symbols, Apache-2.0), `theme.css` (peran warna terang dan gelap yang diturunkan dari satu warna sumber, hijau papan tulis), serta fon Roboto dan Google Sans Flex (keduanya OFL-1.1). Membuat ulang: `cd tools/web-vendor && npm install --ignore-scripts && npm run build`.
- **Soal latihan memakai teks soal asli dataset.** Teks itu dibaca dari `data/raw/` saat server menyala dan hanya dikirim ke peramban di mesin yang sama; tidak masuk git, kontrak API, log, atau pengujian. Menayangkan layar latihan kepada orang di luar kelompok, atau merekamnya, berarti teks soal keluar dari lingkup itu dan perlu keputusan kelompok. Untuk demo tanpa teks asli, arahkan `NEURORETAIN_PROBLEMS_CSV` ke berkas soal buatan sendiri dengan kolom yang sama.
- Yang dipakai hanya soal pilihan ganda satu jawaban, bagian pertama, tanpa gambar, tabel, rumus, atau tautan (204 soal untuk 82 skill). Skill lain tetap tampil, tetapi tombol latihannya nonaktif.
- Tanpa login dan tanpa penyimpanan: jawaban latihan hilang saat server dimatikan.

## Menjalankan ulang

Prasyarat: [uv](https://docs.astral.sh/uv/), akses ke dataset di Hugging Face, dan (untuk melatih jaringan) Google Colab.

```
uv sync --all-extras
hf download ASSISTments/FoundationalASSIST --repo-type dataset --local-dir data/raw/foundational_assist
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

Notebook dijalankan berurutan dari 01 sampai 07, misalnya:

```
uv run jupyter nbconvert --to notebook --execute --inplace notebooks/01_data_audit.ipynb
```

Notebook 01–03 menghitung semuanya di mesin lokal. Notebook 04–07 membaca hasil pelatihan dari `models/runs/`; pelatihannya sendiri dilakukan di Colab (GPU T4, sekitar 40 menit untuk 27 run):

```
uv build --wheel
uv run python scripts/make_runs.py 1 > runs.json
# Unggah wheel dari dist/, data/processed/sequences.npz, dan runs.json ke /content/in di VM, lalu di VM:
python colab_train.py <versi-kode>
# Ambil /content/out ke models/runs/, jalankan notebook 04 sampai bagian 4 untuk memilih konfigurasi, lalu:
uv run python scripts/make_runs.py 2 --cell gru --hidden 128 --dropout 0.2 > runs.json
# Unggah runs.json yang baru, jalankan lagi colab_train.py, ambil hasilnya, matikan VM.
```

Pelatihan bisa dilanjutkan bila terputus: run yang sudah punya `run.json` dilewati dan run yang terpotong melanjutkan dari *checkpoint*. Tiap run meninggalkan `run.json` (konfigurasi, versi kode, hash data, metrik, riwayat pelatihan). Versi Python dan pustaka dikunci sama dengan runtime Colab (`pyproject.toml`, `uv.lock`), dan `colab_train.py` berhenti bila versinya berbeda.

## Aturan data

Dataset berlisensi CC BY-NC 4.0 dan terikat perjanjian penggunaan data.

- `data/` dan `models/` tinggal di mesin masing-masing dan tidak masuk git. `docs/` (materi kuliah) juga tidak, karena memuat data pribadi.
- Isi `data/raw/` tidak diubah setelah diunduh. Kode pihak ketiga di dalamnya tidak dijalankan.
- Kolom teks jawaban tidak pernah dimuat. Teks soal hanya dimuat oleh server demo untuk layar latihan (lihat Demo web), tidak oleh notebook atau pelatihan. Keluaran notebook, gambar, dan log hanya memuat agregat dan ID samaran; `tests/test_notebook_outputs.py` memindai keluaran notebook terhadap teks mentah.
- Ke Colab hanya dikirim `sequences.npz`, yaitu array angka tanpa teks. Tidak ada token Hugging Face di VM dan tidak ada salinan ke Google Drive.
- Hanya untuk keperluan non-komersial; data dihapus setelah penelitian selesai; tidak dipakai untuk mengenali ulang siswa.

## Keterbatasan

- **Bukti konsep.** Data berasal dari siswa Amerika dengan standar CCSS. Pemetaan ke elemen Fase D adalah asumsi tertulis, dan belum ada bukti kinerja untuk siswa Indonesia.
- **Kinerja turun seiring waktu**: 0,03 AUC pada siswa di periode baru, lalu sekitar 0,01 per tahun tanpa pelatihan ulang.
- **Titik lemah**: siswa dengan riwayat sangat pendek, soal baru (model terlalu optimis sekitar 3 poin), dan pembedaan antarskill di dalam satu siswa.
- **Retensi hanya terbaca kasar**, karena dataset hanya mencatat waktu selesai dan siswa yang kembali setelah jeda panjang tidak terpilih acak.
- **Target model** adalah "benar pada percobaan pertama tanpa bantuan", wakil dari penguasaan.
- **Dua angka konteks** di notebook 07 (rata-rata TKA 2026 dan numerasi 70,81%) baru bersumber dari pemberitaan media.
- Model yang diekspor adalah model yang dinilai; belum dilatih ulang dengan seluruh data.

## Pekerjaan berikutnya

1. Mengujikan demo web kepada guru dan siswa, lalu memutuskan apakah teks soal boleh tampil di luar kelompok.
2. Mencocokkan dua angka konteks dan teks Capaian Pembelajaran dengan dokumen resmi sebelum dikutip di laporan.
3. Mengumpulkan data siswa Indonesia dengan waktu mulai dan waktu selesai tercatat terpisah, lalu melatih dan menilai ulang.
4. Menyiapkan pemantauan kinerja dan kalibrasi ulang berkala.
