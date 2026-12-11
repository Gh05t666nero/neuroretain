# neuroretain

Sistem *knowledge tracing* untuk matematika SMP: dari riwayat jawaban seorang siswa, model memperkirakan peluang ia menjawab benar pada tiap keterampilan (skill), supaya guru tahu siapa perlu mengulang apa.

Repo ini memuat satu notebook (dari data mentah sampai model), paket Python, API HTTP, dan demo web untuk guru dan siswa. Analisis sistem cerdas (lima elemen, tujuan berlapis, berpikir sistem) ada di deck kelompok, bukan di repo ini.

## Hasil

Data: FoundationalASSIST (Worden dkk., 2026, arXiv:2602.00070), 1,7 juta jawaban dari 5.000 siswa kelas 6–8 di Amerika Serikat, 224 skill. Seorang siswa hanya ada di satu bagian data.

| Model | AUC, siswa baru di masa yang sama | AUC, siswa baru di periode tak terlihat |
|---|---|---|
| Rata-rata per soal | 0,703 | 0,682 |
| Regresi logistik dua fitur (lantai) | 0,783 | 0,763 |
| Regresi logistik, informasi lengkap | 0,800 | 0,777 |
| Gradient boosting, informasi lengkap | 0,807 | 0,782 |
| **GRU, informasi lengkap (model akhir)** | **0,816** (selang 95%: 0,809–0,822) | **0,788** (0,783–0,793) |

- Akurasi model akhir 75,3% lawan 61,3% bila selalu menebak "benar"; macro-F1 0,730.
- Peluangnya meleset rata-rata 0,3 poin persentase pada masa yang sama dan 1,2 poin pada periode tak terlihat (ECE).
- Yang paling menentukan adalah kesulitan soal: regresi logistik naik dari 0,737 ke 0,799 AUC validasi begitu kesulitan soal ditambahkan. Fitur waktu dan riwayat bantuan menambah 0,003 sampai 0,004.
- Pada informasi yang sama, GRU (0,817 AUC validasi) dan LSTM (0,816) setara; selisihnya seukuran sebaran antarseed. SimpleRNN tertinggal (0,811).
- **Tentang retensi:** proporsi benar teramati 62,8% bila skill dilatih kurang dari sehari sebelumnya dan 58,0% setelah lebih dari seminggu. Ini data pengamatan dan bukan laju lupa; model ini memperkirakan skill yang belum dikuasai, bukan kapan siswa lupa (notebook bagian 4.2).
- Model diekspor ke ONNX dan terbukti menghasilkan angka yang sama dengan model yang dinilai.

Semua angka berasal dari `notebooks/neuroretain.ipynb`; metrik model akhir ikut tersimpan di `models/neuroretain-v1/manifest.json`.

## Isi repo

| Letak | Isi |
|---|---|
| `notebooks/neuroretain.ipynb` | Seluruh pekerjaan: (1) audit, pembersihan, pembagian data, fitur; (2) pembanding dan model klasik; (3) jaringan berulang; (4) evaluasi uji, kalibrasi, pembacaan retensi; (5) ekspor ONNX dan contoh inferensi |
| `src/neuroretain/` | Paket: `config`, `data`, `splits`, `features`, `models`, `train`, `evaluate`, `export`, `inference`, `plots`, `api` (API HTTP dan log kejadian), `rules` (aturan ajakan dan Fatigue Guard), `demo` (kelas sintetis), `practice` (bank soal latihan) |
| `frontend/` | Sumber demo web: React 19, TypeScript, Tailwind CSS v4, Vite, React Router |
| `src/neuroretain/web/` | Hasil build `frontend/` yang dilayani FastAPI; jangan disunting langsung |
| `src/neuroretain/resources/ccss_to_fase_d.csv` | Tabel asumsi pemetaan CCSS ke elemen Fase D, dengan alasan per baris |
| `docs/figures/` | Sembilan gambar keluaran notebook (hanya agregat) |
| `docs/api/openapi.json` | Kontrak API; diuji sama dengan aplikasinya |
| `tests/` | Pengujian fitur bebas bocor, pembagian data, model, kesetaraan ONNX, aturan orkestrasi, API, dan pemindai keluaran notebook |
| `data/`, `models/`, isi `docs/` selain dua folder di atas | **Tidak masuk git** (lihat aturan data) |

## Memakai model

```python
from neuroretain.inference import Predictor

predictor = Predictor("models/neuroretain-v1")
hasil = predictor.predict_mastery(
    [
        {"problem_id": 123, "correct": 1, "end_time": "2026-03-10T08:00:00"},
        {"skill_ids": [45], "correct": 0, "end_time": "2026-03-10T08:05:00", "hint_count": 1},
    ],
    horizons_days=(0, 7),
)
```

Hasilnya satu entri per skill: pengenal skill, elemen Fase D, jumlah latihan, hari sejak latihan terakhir, dan peluang benar terkalibrasi untuk tiap horizon. Inferensi hanya membutuhkan NumPy dan ONNX Runtime; semua aturan pengisian input ada di `manifest.json`.

Tiga hal yang perlu diketahui perancang antarmuka (notebook bagian 4.3 dan 5):

1. Perkiraan per skill banyak dipengaruhi performa umum terakhir siswa. Tampilkan bersama jumlah latihan, jumlah benar, dan kapan terakhir dilatih.
2. Tidak ada kurva pudar per siswa: perkiraan untuk beberapa hari ke depan hampir sama dengan perkiraan saat ini, jadi demo web hanya menampilkan yang saat ini.
3. Skill tanpa soal yang dikenal data latih mengembalikan `None`; skill yang belum pernah dilatih hanya punya perkiraan awal.

## API dan demo web

```
uv sync --all-extras
uv run fastapi dev src/neuroretain/api.py
```

Demo ada di `http://127.0.0.1:8000/` dan dokumentasi interaktif di `/docs`. Server membaca model dari `models/neuroretain-v1` (atau `NEURORETAIN_MODEL_DIR`) dan berhenti dengan pesan jelas bila folder itu tidak ada.

| Endpoint | Guna |
|---|---|
| `GET /v1/model` | Kartu model: metrik uji, keterbatasan |
| `GET /v1/students` | Daftar siswa: skill yang perlu diulang, jawaban benar, terakhir aktif, status ajakan |
| `GET /v1/students/{student_id}` | Satu siswa: semua skill dengan perkiraan dan statusnya, 50 jawaban terbaru |
| `GET /v1/class` | Ringkasan kelas: jawaban benar/salah per hari (28 hari) dan rata-rata perkiraan tiap siswa per elemen |
| `GET /v1/review?below=` | Siapa perlu mengulang apa: pasangan siswa–skill berstatus perlu diulang |
| `GET /v1/students/{student_id}/practice?skill_id=` | Satu soal latihan pilihan ganda tanpa kuncinya |
| `POST /v1/students/{student_id}/practice` | Menilai jawaban di server dan mencatatnya beserta lama menjawab; kiriman ulang mengembalikan hasil pertama |
| `POST /v1/students/{student_id}/invitation` | Siswa menunda ajakan (`postpone`) atau mulai lagi setelah ajakan ditahan (`resume`) |
| `POST /v1/decisions` | Keputusan guru atas satu skill: diulang di kelas (`review`) atau tidak (`skip`), dengan alasan opsional |
| `PUT /v1/settings` | Tombol henti: `{"invitations": false}` menghentikan semua ajakan otomatis |

Tiap skill yang pernah dilatih punya satu status: **perlu diulang** (perkiraan di bawah 0,5), **cukup**, atau **data belum cukup** (kurang dari tiga jawaban, sehingga perkiraannya belum dipakai untuk saran). Ambang 0,5 adalah asumsi, bukan hasil validasi.

Di atas perkiraan itu berjalan aturan orkestrasi dari deck NeuroRetain (`src/neuroretain/rules.py`, angka di `config.py`; semuanya nilai awal yang perlu dikalibrasi saat uji coba):

| Aturan | Isi |
|---|---|
| Ajakan harian | Penjadwal membuat paling banyak 1 ajakan per hari dan 3 per minggu, berisi 3 soal, untuk skill *perlu diulang* dengan perkiraan terendah; skill yang sama tidak diajak lagi dalam 2 hari |
| Kuis cek acak | 15% ajakan memilih acak skill berstatus *cukup*, supaya model juga melihat hasil pada skill yang dikira sudah aman |
| Fatigue Guard | Jawaban di bawah 3 detik dianggap tebakan: dicatat, tetapi tidak dihitung ke perkiraan maupun ke penyelesaian kuis. Ajakan ditahan bila keterlibatan E (rerata bergerak jawaban serius, bobot 0,3) di bawah 0,4 atau porsi ajakan kedaluwarsa (48 jam) A di atas 0,5; dilanjutkan bila E di atas 0,6 dan A di bawah 0,3, atau bila siswa menekan *Mulai lagi*. *Nanti saja* tidak dihitung mengabaikan |
| Eskalasi ke guru | Skill naik ke layar guru bila perlu diulang oleh sekurangnya 30% kelas; guru memutuskan diulang atau tidak, dan keputusannya dicatat |
| Tombol henti | Guru bisa menghentikan semua ajakan; latihan pilihan sendiri tetap jalan |

Demo berbentuk dasbor dengan bilah atas (laci di ponsel), tema terang dan gelap, dan alamat per halaman:

| Alamat | Layar |
|---|---|
| `/guru` | **Ringkasan kelas**: penguasaan kelas (gauge), jawaban benar/salah per hari selama 4 minggu, peta penguasaan siswa × elemen Fase D, skill yang menunggu keputusan guru, enam siswa yang perlu perhatian, dan status ajakan hari ini dengan tombol henti |
| `/guru/siswa` | Tabel siswa dengan pencarian, saringan, kolom yang bisa diurutkan, dan halaman |
| `/guru/siswa/{id}` | Satu siswa: perkiraan per elemen, skill yang perlu diulang, ajakan hari ini, keterlibatan (Fatigue Guard), dan jawaban terbaru |
| `/siswa`, `/siswa/{id}` | Pilih nama samaran, lalu ajakan hari ini beserta *Mengapa sekarang?* (*Mulai* atau *Nanti saja*), atau pilih skill sendiri |
| `/siswa/{id}/latihan/{skill}` | Kerjakan soal, lihat pembahasan dan perubahan perkiraan |
| `/model` | Kartu model: metrik uji (grafik atau tabel) dan keterbatasan |

Gaya visualnya meniru bahasa rancangan template dasbor komersial Unranked (bilah atas berbentuk pil, kartu bersudut besar, angka besar bertipografi tipis, gradasi hijau–limau), tetapi kodenya ditulis sendiri; tidak ada kode atau aset template yang disalin. Font Mona Sans (SIL OFL 1.1) dan ikon Hugeicons versi bebas (MIT) dipasang lewat npm.

Teks antarmuka memakai istilah yang sama di semua layar, mengikuti panduan penulisan Material (kalimat pendek, satu gagasan, tanpa jargon, istilah konsisten) dan KBBI:

| Istilah | Arti di layar |
|---|---|
| materi | satu skill CCSS dari dataset; judulnya tetap berbahasa Inggris |
| peluang benar | keluaran model: peluang menjawab benar pada percobaan pertama tanpa bantuan |
| dikuasai / perlu diulang | peluang benar minimal 50% / di bawah 50%, dari sekurangnya 3 jawaban |
| jawaban belum cukup | kurang dari 3 jawaban, jadi belum dinilai |
| perlu diulang di kelas | materi yang perlu diulang oleh sekurangnya 30% kelas |
| ajakan (latihan) | tawaran 3 soal harian; statusnya selalu tampil di bawah judul "Ajakan hari ini" |

Guru disapa "Anda", siswa disapa "kamu"; keduanya tidak dicampur dalam satu layar.

- Tanpa pustaka grafik dan komponen: gauge, kolom harian, peta panas, dan batang adalah SVG/CSS kecil di `frontend/src/components/charts.tsx`; grafik punya kembaran teks atau tabel untuk pembaca layar. Laci ponsel memakai `<dialog>` asli, bagian yang bisa dibuka memakai `<details>`.
- Semua warna ada di satu tempat (`frontend/src/styles.css`), sekali untuk terang dan sekali untuk gelap; komponen hanya memakai nama peran (`canvas`, `card`, `ink`, `brand`, ...). Tema mengikuti perangkat sampai pengguna memilih sendiri; pilihannya diingat.
- Aksesibilitas: tautan lewati-ke-isi, fokus pindah ke judul tiap halaman, tabel asli dengan `aria-sort`, status selalu berupa kata dan ikon (warna penguat), wilayah `aria-live` untuk kabar hasil, dan gerak dimatikan bila sistem meminta *reduce motion*.
- Tiap halaman dimuat saat dibuka pertama kali (*code splitting*). Berkas build bernama-hash disimpan lama oleh peramban; `index.html` selalu diperiksa ulang. Alamat halaman yang tidak dikenal server mendapat `index.html` supaya router di peramban yang menanganinya.

- Kelas, siswa, dan riwayat awal adalah **data sintetis** yang dibuat ulang tiap server dinyalakan (`src/neuroretain/demo.py`). Tanpa login.
- Setiap kejadian demo (ajakan, penundaan, jawaban dengan waktu tampil dan waktu jawab, keputusan guru, tombol henti) dicatat sebagai satu baris di SQLite `data/demo.sqlite` (atau `NEURORETAIN_DB`) beserta sidik model, lalu diputar ulang saat server menyala. Log hanya memuat ID soal, tidak pernah teks soal. Hapus berkas itu untuk mengulang demo dari awal.
- **Soal latihan memakai teks soal asli dataset.** Teks itu dibaca dari `data/raw/` saat server menyala dan hanya dikirim ke peramban di mesin yang sama (403 untuk yang lain); tidak masuk git, kontrak API, log, atau pengujian. Menayangkan layar latihan kepada orang di luar kelompok berarti teks soal keluar dari lingkup itu dan perlu keputusan kelompok. Untuk demo tanpa teks asli, arahkan `NEURORETAIN_PROBLEMS_CSV` ke berkas soal buatan sendiri dengan kolom yang sama. Tanpa berkas soal, layar lain tetap jalan.
- API hanya untuk localhost dan tanpa autentikasi; semua tulisan ditolak (403) dari mesin lain.
- Hasil build ikut masuk git, jadi menjalankan demo cukup dengan `uv`. Node hanya perlu untuk mengubah tampilan:

  ```
  cd frontend
  npm ci --ignore-scripts
  npm run dev        # http://localhost:5173, permintaan /v1 diteruskan ke API di port 8000
  npm run typecheck && npm run lint && npm test
  npm run build      # menulis ulang src/neuroretain/web/
  ```
- Setelah mengubah endpoint, perbarui kontraknya: `uv run python -X utf8 -m neuroretain.api > docs/api/openapi.json`.

## Menjalankan ulang

Prasyarat: [uv](https://docs.astral.sh/uv/) dan akses ke dataset di Hugging Face.

```
uv sync --all-extras
hf download ASSISTments/FoundationalASSIST --repo-type dataset --local-dir data/raw/foundational_assist
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run jupyter nbconvert --to notebook --execute --inplace notebooks/neuroretain.ipynb
```

Notebook berjalan dari awal sampai akhir dalam beberapa menit **bila hasil pelatihan sudah ada** di `models/runs/`. Sel pelatihan melatih run yang belum ada dan memuat yang sudah selesai; run yang dilatih dengan data atau konfigurasi lain ditolak, bukan dipakai diam-diam. Di CPU satu run GRU memakan sekitar setengah jam (tujuh run sekitar empat jam), jadi pelatihan dijalankan di VM ber-GPU (Colab T4: sekitar 10 menit untuk semuanya):

```
uv build --wheel
# Jalankan notebook sampai akhir bagian 1 supaya data/processed/sequences.npz ada.
# Unggah wheel dari dist/ dan sequences.npz ke /content/in di VM, lalu di VM:
pip install --no-deps /content/in/neuroretain-*.whl
python -c "import numpy as np; from pathlib import Path; from neuroretain import config, train; a = dict(np.load('/content/in/sequences.npz')); [train.train_run(run, a, Path('/content/out') / name) for name, run in config.RUNS.items()]"
# Salin isi /content/out ke models/runs/, matikan VM, lalu jalankan notebook.
```

Versi Python dan pustaka dikunci sama dengan runtime Colab (`pyproject.toml`, `uv.lock`) supaya bobot yang dilatih di sana bisa dimuat di sini; notebook bagian 5 memeriksa bahwa bobot yang dimuat ulang mereproduksi prediksi yang dinilai.

## Aturan data

Dataset berlisensi CC BY-NC 4.0 dan terikat perjanjian penggunaan data.

- `data/` dan `models/` tinggal di mesin masing-masing dan tidak masuk git. Materi kuliah di `docs/` juga tidak, karena memuat data pribadi; hanya `docs/figures/` dan `docs/api/` yang terlacak.
- Isi `data/raw/` tidak diubah setelah diunduh. Kode pihak ketiga di dalamnya tidak dijalankan.
- Notebook dan pelatihan tidak pernah memuat kolom teks (jawaban siswa, isi soal). Teks soal hanya dimuat oleh server demo untuk layar latihan. Keluaran notebook dan gambar hanya memuat agregat dan ID samaran; `tests/test_notebook_outputs.py` memindai keluaran notebook terhadap teks mentah.
- Ke Colab hanya dikirim wheel paket dan `sequences.npz`, yaitu array angka tanpa teks.
- Hanya untuk keperluan non-komersial; data dihapus setelah penelitian selesai; tidak dipakai untuk mengenali ulang siswa.

## Keterbatasan

- **Bukti konsep.** Data berasal dari siswa Amerika dengan standar CCSS. Pemetaan ke elemen Fase D adalah asumsi tertulis, dan belum ada bukti kinerja untuk siswa Indonesia.
- **Kinerja turun seiring waktu**: 0,027 AUC pada siswa di periode baru.
- **Titik lemah**: sepuluh jawaban pertama seorang siswa (AUC 0,780), soal baru (model terlalu optimis sekitar 3 poin), dan pembedaan antarskill di dalam satu siswa (jarak teramati 14,6 poin dimampatkan menjadi 11,7).
- **Retensi tidak terukur**, karena dataset hanya mencatat waktu selesai dan siswa yang kembali setelah jeda panjang tidak terpilih acak.
- **Target model** adalah "benar pada percobaan pertama tanpa bantuan", wakil dari penguasaan.
- Model yang diekspor adalah model yang dinilai; belum dilatih ulang dengan seluruh data.

## Pekerjaan berikutnya

1. Mengujikan demo web kepada guru dan siswa, lalu memutuskan apakah teks soal boleh tampil di luar kelompok.
2. Mengkalibrasi aturan orkestrasi (ambang 0,5, batas tebakan 3 detik, E dan A, porsi cek acak, 30% kelas) dari log uji coba, dan mengganti batas tebakan tetap dengan rumus deck berbasis rerata waktu per soal.
3. Mengumpulkan data siswa Indonesia dengan waktu mulai dan waktu selesai tercatat terpisah, lalu melatih dan menilai ulang.
4. Menyiapkan pemantauan kinerja dan pelatihan ulang berkala.
