# Automated IAM & Zero-Touch User Lifecycle Portal

Portal simulasi manajemen identitas dan hak akses (*Identity and Access Management* / IAM) ringan yang menjembatani alur kerja HR dan administrasi IT. Dibangun untuk mendemonstrasikan proses *onboarding* karyawan otomatis, kontrol akses berbasis peran (*Role-Based Access Control* / RBAC), penyediaan akun sistem operasi lintas platform, *offboarding* instan, serta tata kelola prinsip hak akses minimum (*least-privilege*) berbantuan kecerdasan buatan.

## Ringkasan Proyek

Pembuatan akun secara manual dan keterlambatan pencabutan hak akses saat karyawan mengundurkan diri merupakan salah satu hambatan operasional paling umum sekaligus temuan kritis dalam audit keamanan perusahaan modern.

Portal ini menyederhanakan tata kelola identitas melalui alur kerja HR–IT yang terintegrasi:

* **Zero-Touch Onboarding:** Pengisian formulir karyawan baru oleh HR secara otomatis menghasilkan nama pengguna standar, memetakan izin RBAC, mengeksekusi skrip pembuatan akun sistem operasi, dan menyusun panduan orientasi personal berbasis AI.
* **Kontrol Akses Lintas Divisi:** Setiap permintaan hak akses tambahan atau lintas departemen dievaluasi terlebih dahulu oleh penasihat keamanan AI untuk mendeteksi potensi pelanggaran prinsip hak akses minimum sebelum disetujui oleh manajer.
* **Offboarding Instan & Kesiapan Audit:** Perubahan status karyawan menjadi tidak aktif langsung memicu skrip pencabutan akses sistem operasi dan mengarsipkan catatan terminal secara permanen untuk keperluan audit kepatuhan.

## Arsitektur Sistem

```mermaid
flowchart LR
    HR[Formulir Portal HR] --> API[Mesin Alur Kerja FastAPI]
    API --> RBAC[(Basis Data SQLite RBAC & Audit)]
    API --> OS[Eksekutor Skrip OS<br/>PowerShell / Bash]
    API --> AI[Google Gemini AI<br/>Least-Privilege & Onboarding]
    OS --> LOG[Log Audit Permanen & Ekspor CSV]
```

## Fitur Utama (Versi 1)

* **Manajemen Siklus Hidup Karyawan Menyeluruh:** Mendukung proses *onboarding* otomatis, mutasi divisi atau jabatan, serta *offboarding* instan dari satu dasbor web terpadu.
* **Otomatisasi OS Lintas Platform (Mode Aman `DRY_RUN`):** Menjalankan skrip PowerShell pada Windows dan skrip Bash pada Linux untuk mengelola akun pengguna lokal dan grup keamanan. Dilengkapi sakelar `DRY_RUN=True` untuk menyimulasikan eksekusi terminal dengan aman tanpa mengubah konfigurasi pengguna asli pada komputer tuan rumah.
* **Matriks Kontrol Akses Berbasis Peran (RBAC):** Menetapkan grup keamanan sistem operasi, paket aplikasi standar, dan klasifikasi tingkat risiko secara otomatis berdasarkan divisi dan jabatan.
* **Analisis Risiko Hak Akses Minimum Berbasis AI:** Mengintegrasikan Google Gemini API untuk membandingkan peran asli karyawan dengan peran lintas divisi yang diminta, lalu menghasilkan skor risiko terstruktur (`1–100`) beserta alasan keamanan.
* **Generator Panduan Onboarding Personal AI:** Menyusun instruksi penyambutan khusus sesuai peran, rincian akses awal, daftar perangkat lunak kerja, dan praktik keamanan informasi saat akun dibuat.
* **Jejak Audit Kronologis & Ekspor CSV:** Mencatat setiap aktivitas siklus hidup, identitas penyetuju, serta keluaran mentah eksekusi skrip di dalam SQLite, lengkap dengan fitur unduh laporan berformat CSV.

## Matriks RBAC Bawaan

| Divisi | Peran / Jabatan | Grup Keamanan OS | Paket Aplikasi Standar | Tingkat Risiko |
| :--- | :--- | :--- | :--- | :--- |
| **Teknologi Informasi** | Administrator Sistem | `IT-Admins, sudo` | Peramban Web, Editor Kode, Terminal SSH, Git | Tinggi |
| **Keuangan** | Staf Akuntansi | `Finance-Users` | Perangkat Lunak ERP, Pengolah Angka, Pembaca PDF | Menengah |
| **Sumber Daya Manusia** | Spesialis Rekrutmen | `HR-Staff` | Sistem Informasi HR, Aplikasi Perkantoran, Surel | Menengah |
| **Pemasaran** | Desainer Konten | `Marketing-Creative` | Perangkat Lunak Desain Grafis, Penyunting Video | Rendah |

## Teknologi & Struktur Proyek

* **Backend:** Python, FastAPI, Pydantic, Uvicorn
* **Basis Data:** SQLite3 (skema relasional ternormalisasi dengan penegakan *foreign key*)
* **Skrip Otomatisasi OS:** PowerShell (`.ps1`) dan Bash (`.sh`) melalui modul `subprocess` Python
* **Integrasi AI:** Google GenAI SDK (`gemini-2.5-flash` dengan keluaran JSON terstruktur)
* **Frontend:** HTML5, Tailwind CSS, Vanilla JavaScript

```text
zero-touch-iam-portal/
├── app/
│   ├── services/
│   │   ├── ai_advisor.py       # Analisis risiko AI Gemini & generator panduan onboarding
│   │   └── os_executor.py      # Eksekutor skrip lintas platform dengan simulasi DRY_RUN
│   ├── database.py             # Inisialisasi skema SQLite & pengisian matriks RBAC awal
│   └── main.py                 # Rute FastAPI, alur siklus hidup & ekspor laporan CSV
├── data/
│   └── iam_portal.db           # Berkas basis data SQLite yang terbentuk otomatis
├── scripts/
│   ├── provision_user.ps1      # Pembuatan akun lokal & grup keamanan Windows
│   ├── deprovision_user.ps1    # Penonaktifan akun & pencabutan grup Windows
│   ├── provision_user.sh       # Pembuatan akun lokal & grup keamanan Linux
│   └── deprovision_user.sh     # Penguncian akun & pencabutan grup Linux
├── templates/
│   └── index.html              # Antarmuka web dasbor kolaborasi HR & IT
├── .env.example                # Templat konfigurasi variabel lingkungan
└── requirements.txt            # Daftar dependensi paket Python
```

## Referensi API

| Metode | Endpoint | Deskripsi |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Memeriksa status layanan, koneksi basis data, dan mode `DRY_RUN` |
| `GET` | `/api/departments` | Mengambil daftar master divisi perusahaan |
| `GET` | `/api/roles` | Mengambil definisi peran RBAC, grup OS, dan tingkat risiko |
| `GET` | `/api/employees` | Menampilkan daftar seluruh karyawan aktif dan nonaktif beserta perannya |
| `POST` | `/api/employees/onboard` | Membuat akun karyawan baru, menjalankan skrip OS, dan membuat panduan AI |
| `PATCH` | `/api/employees/{id}/transfer` | Memproses mutasi divisi/peran dan memperbarui grup keamanan OS |
| `POST` | `/api/employees/{id}/offboard` | Mencabut akses OS secara instan dan mengarsipkan log audit *offboarding* |
| `POST` | `/api/access-requests` | Mengajukan permintaan akses lintas divisi dengan evaluasi risiko AI |
| `POST` | `/api/access-requests/{id}/review` | Menyetujui atau menolak pengajuan akses serta menerapkan perubahan grup OS |
| `GET` | `/api/audit-logs/export` | Mengunduh seluruh riwayat log audit kronologis dalam format laporan CSV |

## Panduan Instalasi & Menjalankan Secara Lokal

1. **Kloning repositori**
   ```bash
   git clone https://github.com/Rikito28/zero-touch-iam-portal.git
   cd zero-touch-iam-portal
   ```

2. **Buat lingkungan virtual dan pasang dependensi**
   ```bash
   python -m venv venv
   # Windows:
   venv\Scripts\activate
   # Linux/macOS:
   source venv/bin/activate

   pip install -r requirements.txt
   ```

3. **Konfigurasi variabel lingkungan**
   ```bash
   cp .env.example .env
   ```
   Buka berkas `.env` dan masukkan kunci API Gemini Anda (biarkan `DRY_RUN=True` untuk pengujian lokal yang aman):
   ```env
   GEMINI_API_KEY=masukkan_kunci_api_gemini_anda_di_sini
   DRY_RUN=True
   DATABASE_PATH=data/iam_portal.db
   ```

4. **Jalankan aplikasi**
   ```bash
   uvicorn app.main:app --reload
   ```
   * **Portal Web:** `http://127.0.0.1:8000`
   * **Dokumentasi API Interaktif (Swagger UI):** `http://127.0.0.1:8000/docs`

## Peta Jalan Pengembangan (Versi 2)

Rencana pengembangan lanjutan untuk meningkatkan skala portal dari simulasi lokal menjadi platform tata kelola identitas siap pakai di lingkungan perusahaan:

| Fitur Pengembangan | Implementasi Teknis | Dampak Bisnis dan Keamanan |
| :--- | :--- | :--- |
| **Integrasi Direktori Perusahaan** | Menghubungkan mesin alur kerja langsung ke peladen Active Directory (AD) atau OpenLDAP menggunakan `ldap3` melalui protokol LDAPS. | Memungkinkan pengelolaan siklus hidup secara terpusat untuk ribuan akun dalam jaringan domain. |
| **Akses Istimewa Berbatas Waktu (JIT)** | Memberikan izin tingkat tinggi berdurasi terbatas dengan penjadwal latar belakang yang mencabut akses otomatis saat waktu habis. | Menghilangkan hak akses administratif permanen dan meminimalkan risiko ancaman internal. |
| **Peninjauan Akses Berkala** | Kampanye tinjauan otomatis setiap kuartal yang meminta kepala divisi memvalidasi ulang izin seluruh anggota timnya. | Mencegah penumpukan hak akses usang setelah karyawan menyelesaikan proyek lintas fungsi. |
| **Konektor Layanan SaaS Pihak Ketiga** | Integrasi *webhook* dan REST API untuk membuat serta menghapus akun otomatis di Google Workspace, Microsoft 365, Slack, dan GitHub. | Mewujudkan otomatisasi satu pintu di seluruh sistem operasi maupun aplikasi awan. |
| **Otentikasi Ganda Administrator (2FA)** | Penerapan verifikasi dua langkah berbasis TOTP bagi administrator HR dan IT saat menyetujui akses berisiko tinggi atau proses *offboarding*. | Melindungi tindakan sensitif pada portal IAM dari risiko pengambilalihan kredensial. |

## Penulis

**Riski Apriyanto**
* Portofolio: [riskiapriyanto.my.id](https://riskiapriyanto.my.id)
* GitHub: [@Rikito28](https://github.com/Rikito28)