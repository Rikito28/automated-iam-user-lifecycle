# Automated IAM & Zero-Touch User Lifecycle Portal

Portal manajemen identitas dan hak akses (*Identity and Access Management* / IAM) ringan yang menjembatani alur kerja HR dan administrasi IT. Dibangun untuk mendemonstrasikan proses *onboarding* karyawan otomatis, kontrol akses berbasis peran (*Role-Based Access Control* / RBAC), penyediaan akun sistem operasi lintas platform, *offboarding* instan, serta tata kelola prinsip hak akses minimum (*least-privilege*) berbantuan kecerdasan buatan.

## Ringkasan Proyek

Pembuatan akun secara manual dan keterlambatan pencabutan hak akses saat karyawan mengundurkan diri merupakan salah satu hambatan operasional paling umum sekaligus temuan kritis dalam audit keamanan perusahaan modern.

Portal ini menyederhanakan tata kelola identitas melalui alur kerja HR–IT yang terintegrasi:

* **Zero-Touch Onboarding:** Pengisian formulir karyawan baru oleh HR secara otomatis menghasilkan kode karyawan (`EMP-0001`), nama pengguna standar (`nama.lengkap`), memetakan izin RBAC, mengeksekusi skrip pembuatan akun sistem operasi, dan menyusun panduan orientasi personal berbasis AI.
* **Kontrol Akses Lintas Divisi:** Setiap permintaan hak akses tambahan atau lintas departemen dievaluasi terlebih dahulu oleh penasihat keamanan AI untuk mendeteksi potensi pelanggaran prinsip hak akses minimum (*least privilege* dan *Segregation of Duties*) sebelum ditinjau oleh manajer/IT.
* **Offboarding Instan & Kesiapan Audit:** Perubahan status karyawan menjadi tidak aktif langsung memicu skrip pencabutan akses sistem operasi (grup utama maupun grup tambahan yang pernah disetujui) dan mengarsipkan catatan audit secara permanen untuk keperluan kepatuhan.

## Arsitektur Sistem

```mermaid
flowchart LR
    UI[Portal Web HR & IT<br/>HTML5 + Tailwind + Vanilla JS] --> API[Mesin Alur Kerja FastAPI]
    API --> RBAC[(Basis Data SQLite<br/>RBAC, Siklus Hidup & Audit)]
    API --> OS[Eksekutor Skrip OS<br/>PowerShell / Bash]
    API --> AI[Google Gemini AI + Fallback<br/>Least-Privilege & Onboarding]
    RBAC --> CSV[Ekspor Laporan Audit CSV]
```

## Pratinjau Antarmuka Aplikasi

Berikut alur visual pengoperasian portal kolaborasi HR & IT dari dasbor utama hingga jejak audit keamanan:

1. **Dasbor Ringkasan Utama**  
   Menampilkan 4 kartu indikator metrik (`Karyawan Aktif`, `Akun Nonaktif`, `Persetujuan Tertunda`, dan `Total Log Audit`), penanda mode `DRY_RUN=True`, serta ringkasan antrean dan aktivitas terbaru.  
   ![Dasbor Ringkasan Portal IAM](docs/01-dashboard.png)

2. **Modal Panduan Orientasi Personal AI**  
   Setelah karyawan baru di-*onboard*, HR maupun karyawan dapat membuka pratinjau panduan orientasi personal berbasis jabatan, divisi, grup OS, dan daftar aplikasi bawaan langsung dari Direktori Karyawan.  
   ![Modal Panduan Orientasi AI](docs/02-ai-onboarding-guide.png)

3. **Evaluasi Risiko Hak Akses Minimum Lintas Divisi (AI)**  
   Setiap permintaan peran lintas divisi otomatis dianalisis prinsip *least privilege* dan *Segregation of Duties* oleh AI Advisor untuk menghasilkan skor risiko (`0–100`), tingkat risiko, rekomendasi, dan peringatan keamanan sebelum disetujui.  
   ![Analisis Risiko AI Lintas Divisi](docs/03-ai-risk-analysis.png)

4. **Log Audit Keamanan & Ekspor CSV**  
   Seluruh peristiwa siklus hidup (`ONBOARD`, `ACCESS_REQUEST_CREATED`, `ACCESS_REQUEST_APPROVED`, `OFFBOARD`) tercatat secara kronologis beserta status simulasi/eksekusi OS dan siap diunduh sebagai laporan CSV.  
   ![Log Audit Keamanan](docs/04-audit-logs.png)

## Fitur Utama (Versi 1)

* **Manajemen Siklus Hidup Karyawan Menyeluruh:** Mendukung proses *onboarding* otomatis, mutasi divisi/jabatan (`transfer`), serta *offboarding* instan dari satu dasbor web terpadu maupun REST API.
* **Otomatisasi OS Lintas Platform (Mode Aman `DRY_RUN`):** Menjalankan skrip PowerShell (`.ps1`) pada Windows dan skrip Bash (`.sh`) pada Linux untuk mengelola akun pengguna lokal dan grup keamanan. Dilengkapi sakelar `DRY_RUN=True` untuk menyimulasikan eksekusi terminal dengan aman tanpa mengubah konfigurasi pengguna asli pada komputer pengembang.
* **Matriks Kontrol Akses Berbasis Peran (RBAC):** Menetapkan grup keamanan sistem operasi (`os_group`), paket aplikasi standar (`default_apps`), dan klasifikasi tingkat risiko (`LOW`, `MEDIUM`, `HIGH`, `CRITICAL`) secara otomatis berdasarkan divisi dan jabatan.
* **Analisis Risiko Hak Akses Minimum Berbasis AI:** Mengintegrasikan Google Gemini API (`google-genai`) dengan keluaran JSON terstruktur untuk membandingkan peran asli karyawan dengan peran lintas divisi yang diminta, lalu menghasilkan skor risiko (`0–100`), tingkat risiko, rekomendasi (`APPROVE` / `REVIEW_CAREFULLY` / `REJECT`), catatan *least privilege*, serta mekanisme *fallback* deterministik yang aman bila kunci API belum disetel atau jaringan terputus.
* **Generator Panduan Onboarding Personal AI:** Menyusun instruksi penyambutan khusus sesuai nama, jabatan, divisi, dan daftar perangkat lunak bawaan saat akun dibuat, lalu menyimpannya pada kolom `onboarding_guide` untuk dibaca melalui modal pratinjau.
* **Jejak Audit Kronologis, Penanganan Galat Terstruktur & Ekspor CSV:** Mencatat setiap aktivitas siklus hidup, aktor, target, dan keluaran eksekusi ke SQLite, dilengkapi ekspor laporan CSV siap buka di Excel (UTF-8 BOM) serta handler pengecualian API terstruktur agar tidak membocorkan *traceback* mentah.

## Matriks RBAC Bawaan

Saat aplikasi pertama kali dijalankan, `app/database.py` otomatis mengisi 4 divisi dan 12 peran standar berikut ke dalam basis data SQLite:

| Divisi (Kode) | Peran / Jabatan | Grup Keamanan OS | Paket Aplikasi Bawaan | Tingkat Risiko |
| :--- | :--- | :--- | :--- | :--- |
| **Teknologi Informasi (`IT`)** | IT Administrator | `iam-it-admins` | Active Directory, Microsoft 365 Admin, AWS Console, Jira, VPN | `CRITICAL` |
| **Teknologi Informasi (`IT`)** | Software Engineer | `iam-engineering` | GitHub, Jira, Docker Hub, VS Code, Slack | `MEDIUM` |
| **Teknologi Informasi (`IT`)** | IT Support Specialist | `iam-it-support` | ServiceNow, Microsoft 365, TeamViewer, Slack | `MEDIUM` |
| **Keuangan (`FIN`)** | Finance Manager | `iam-finance-admins` | SAP ERP, NetSuite, Corporate Banking Portal, Microsoft 365 | `HIGH` |
| **Keuangan (`FIN`)** | Financial Analyst | `iam-finance` | SAP ERP, Excel, Power BI, Microsoft 365 | `MEDIUM` |
| **Keuangan (`FIN`)** | Payroll Specialist | `iam-payroll` | Workday Payroll, SAP ERP, Microsoft 365 | `HIGH` |
| **Sumber Daya Manusia (`HR`)** | HR Manager | `iam-hr-admins` | Workday HRIS, BambooHR, LinkedIn Recruiter, Microsoft 365 | `HIGH` |
| **Sumber Daya Manusia (`HR`)** | Talent Acquisition Specialist | `iam-hr-recruiting` | Greenhouse ATS, LinkedIn Recruiter, Slack, Microsoft 365 | `LOW` |
| **Sumber Daya Manusia (`HR`)** | HR Generalist | `iam-hr-staff` | BambooHR, DocuSign, Slack, Microsoft 365 | `MEDIUM` |
| **Pemasaran (`MKT`)** | Marketing Manager | `iam-marketing-leads` | HubSpot, Google Analytics, Meta Business Suite, Canva, Slack | `MEDIUM` |
| **Pemasaran (`MKT`)** | Digital Marketing Specialist | `iam-marketing` | HubSpot, Google Ads, Google Analytics, Canva, Slack | `LOW` |
| **Pemasaran (`MKT`)** | Content Strategist | `iam-content` | Notion, Figma, Canva, WordPress, Slack | `LOW` |

## Teknologi & Struktur Proyek

* **Backend:** Python 3.11+, FastAPI, Pydantic, Uvicorn, `python-dotenv`
* **Basis Data:** SQLite3 (5 tabel ternormalisasi: `departments`, `roles`, `employees`, `access_requests`, `audit_logs` dengan `PRAGMA foreign_keys = ON` dan klausa `CHECK`)
* **Skrip Otomatisasi OS:** PowerShell (`.ps1`) dan Bash (`.sh`) melalui modul `subprocess` Python
* **Integrasi AI:** Google GenAI SDK (`google-genai`, model default `gemini-2.5-flash` dengan `response_schema` JSON + fallback deterministik)
* **Frontend:** HTML5, Tailwind CSS, Vanilla JavaScript (`templates/index.html`)
* **Pengujian:** `unittest` integrasi *end-to-end* terhadap peladen Uvicorn aktif (`tests/test_e2e_portal.py`)

```text
zero-touch-iam-portal/
├── app/
│   ├── services/
│   │   ├── __init__.py
│   │   ├── ai_advisor.py       # Analisis risiko AI Gemini, panduan onboarding & fallback
│   │   └── os_executor.py      # Eksekutor skrip lintas platform dengan simulasi DRY_RUN
│   ├── __init__.py
│   ├── database.py             # Inisialisasi skema SQLite, migrasi kolom & seeding RBAC
│   ├── main.py                 # Rute FastAPI, handler galat terstruktur & ekspor CSV
│   └── schemas.py              # Model validasi permintaan & respons Pydantic
├── data/
│   └── iam_portal.db           # Berkas basis data SQLite (terbentuk otomatis saat startup)
├── docs/
│   ├── 01-dashboard.png        # Tangkapan layar Dasbor Ringkasan
│   ├── 02-ai-onboarding-guide.png  # Tangkapan layar Modal Panduan Orientasi AI
│   ├── 03-ai-risk-analysis.png # Tangkapan layar Analisis Risiko AI Lintas Divisi
│   └── 04-audit-logs.png       # Tangkapan layar Log Audit Keamanan
├── scripts/
│   ├── provision_user.ps1      # Pembuatan akun lokal & penambahan grup Windows
│   ├── deprovision_user.ps1    # Pencabutan grup & penonaktifan akun Windows
│   ├── provision_user.sh       # Pembuatan akun lokal & penambahan grup Linux
│   └── deprovision_user.sh     # Pencabutan grup & penguncian akun Linux
├── templates/
│   └── index.html              # Antarmuka web portal kolaborasi HR & IT (5 tab + modal)
├── tests/
│   └── test_e2e_portal.py      # Pengujian E2E siklus hidup, akses lintas divisi & CSV
├── .env.example                # Templat konfigurasi variabel lingkungan
├── .gitignore                  # Daftar berkas lokal yang diabaikan Git
├── Readme.md                   # Dokumentasi sistem, panduan penggunaan & FAQ
└── requirements.txt            # Daftar dependensi paket Python
```

## Referensi API

| Metode | Endpoint | Deskripsi |
| :--- | :--- | :--- |
| `GET` | `/` | Menyajikan antarmuka web Portal Kolaborasi HR & IT |
| `GET` | `/api/health` | Memeriksa status layanan, koneksi basis data, dan mode `DRY_RUN` |
| `GET` | `/api/departments` | Mengambil daftar master divisi perusahaan |
| `GET` | `/api/roles` | Mengambil definisi peran RBAC, grup OS, dan tingkat risiko (opsional `?department_id=`) |
| `GET` | `/api/employees` | Menampilkan daftar karyawan (opsional `?status=ACTIVE\|INACTIVE` dan `?department_id=`) |
| `GET` | `/api/employees/{employee_id}` | Mengambil detail profil satu karyawan termasuk `onboarding_guide` |
| `POST` | `/api/employees/onboard` | Mendaftarkan karyawan baru, memicu skrip OS, dan membuat panduan orientasi AI |
| `PATCH` | `/api/employees/{employee_id}/transfer` | Memproses mutasi divisi/peran serta mencabut grup lama dan menetapkan grup baru |
| `POST` | `/api/employees/{employee_id}/offboard` | Menonaktifkan karyawan, mencabut seluruh grup akses OS, dan mencatat `offboarded_at` |
| `GET` | `/api/access-requests` | Menampilkan antrean dan riwayat pengajuan akses (opsional `?status=` dan `?employee_id=`) |
| `POST` | `/api/access-requests` | Mengajukan peran tambahan lintas divisi dengan evaluasi risiko AI otomatis |
| `POST` | `/api/access-requests/{request_id}/review` | Menyetujui (`APPROVED`) atau menolak (`REJECTED`) pengajuan serta mengeksekusi grup OS |
| `GET` | `/api/audit-logs` | Mengambil riwayat log audit kronologis (opsional `?employee_id=`, `?action=`, `?limit=`) |
| `GET` | `/api/audit-logs/export` | Mengunduh seluruh (atau terfilter) riwayat log audit dalam format CSV UTF-8 BOM |

## Panduan Instalasi & Menjalankan Secara Lokal

1. **Kloning repositori**
   ```bash
   git clone https://github.com/Rikito28/zero-touch-iam-portal.git
   cd zero-touch-iam-portal
   ```

2. **Buat virtual environment dan pasang dependensi**
   ```bash
   python -m venv .venv
   # Windows (PowerShell):
   .\.venv\Scripts\Activate.ps1
   # Linux/macOS:
   source .venv/bin/activate

   pip install -r requirements.txt
   ```

3. **Konfigurasi variabel lingkungan**
   ```bash
   # Windows (PowerShell):
   Copy-Item .env.example .env
   # Linux/macOS:
   cp .env.example .env
   ```
   Sesuaikan berkas `.env` (biarkan `DRY_RUN=True` untuk simulasi aman pada perangkat pengembang):
   ```env
   GEMINI_API_KEY=your_gemini_api_key_here
   DRY_RUN=True
   # Opsional:
   # GEMINI_MODEL=gemini-2.5-flash
   # DATABASE_PATH=data/iam_portal.db
   # COMPANY_EMAIL_DOMAIN=corp.local
   ```

4. **Jalankan peladen aplikasi**
   ```bash
   uvicorn app.main:app --reload
   ```
   * **Portal Web:** `http://127.0.0.1:8000`
   * **Dokumentasi API Interaktif (Swagger UI):** `http://127.0.0.1:8000/docs`

5. **Menjalankan Pengujian End-to-End**
   ```bash
   python -m unittest discover -s tests -v
   ```

## Panduan Penggunaan Portal Web

Setelah peladen Uvicorn berjalan dan Anda membuka `http://127.0.0.1:8000`, seluruh fitur operasional dapat dijalankan melalui 5 tab navigasi berikut:

1. **Dasbor Ringkasan**
   * Pantau indikator mode operasi di pojok kanan atas (`Mode Simulasi (DRY_RUN=True)` atau `Mode Eksekusi Nyata`).
   * Lihat 4 kartu metrik utama: jumlah **Karyawan Aktif**, **Akun Nonaktif**, **Persetujuan Tertunda**, dan **Total Log Audit**.
   * Gunakan pintasan cepat untuk melihat pengajuan akses lintas divisi yang sedang menunggu tinjauan maupun 5 aktivitas audit terbaru.

2. **Formulir Onboarding HR**
   * Masukkan **Nama Lengkap** karyawan baru (kolom **Email** bersifat opsional; bila kosong akan dibuat otomatis menjadi `nama.lengkap@corp.local`).
   * Pilih **Divisi** dan **Jabatan / Peran**. Panel kanan (*Pratinjau Matriks Peran*) langsung menampilkan grup OS, tingkat risiko, serta aplikasi bawaan peran tersebut.
   * Klik **Proses Onboarding Zero-Touch**. Sistem akan menghasilkan kode karyawan (`EMP-0001`), membuat/menyimulasikan akun OS, menyusun panduan orientasi AI, dan menampilkan log terminal beserta tombol **Baca Panduan AI**.

3. **Direktori Karyawan Aktif**
   * Gunakan kotak pencarian serta filter status (`Hanya ACTIVE`, `Hanya INACTIVE`, `Semua Status`) dan divisi.
   * Pada setiap baris karyawan tersedia tombol aksi cepat:
     * **Panduan AI:** Membuka modal pratinjau panduan orientasi personal hasil generasi AI.
     * **Mutasi:** Memindahkan divisi dan/atau peran karyawan; backend otomatis mencabut grup OS lama dan menetapkan grup OS baru.
     * **Offboard:** Membuka konfirmasi penonaktifan akun; langsung menonaktifkan akun, mencabut seluruh grup akses utama maupun tambahan yang pernah disetujui, dan mengisi waktu berhenti (`offboarded_at`).

4. **Antrean Persetujuan Lintas Divisi**
   * Pada panel kiri (*Ajukan Akses Tambahan / Lintas Divisi*), pilih karyawan aktif, peran tambahan yang diminta, dan isi alasan bisnis lalu klik **Kirim & Analisis Risiko AI**.
   * Pengajuan masuk ke panel kanan lengkap dengan lencana **Lintas Divisi**, skor risiko (`0–100`), tingkat risiko, saran AI (`APPROVE` / `REVIEW_CAREFULLY` / `REJECT`), serta peringatan *least privilege*.
   * Manajer atau Admin IT dapat mengklik **Setujui & Berikan Akses OS** (langsung menjalankan skrip penambahan grup OS) atau **Tolak Pengajuan** dengan catatan keputusan.

5. **Log Audit Keamanan & Ekspor CSV**
   * Telusuri kronologi seluruh aksi (`ONBOARD`, `TRANSFER`, `OFFBOARD`, `ACCESS_REQUEST_CREATED`, `ACCESS_REQUEST_APPROVED`, `ACCESS_REQUEST_REJECTED`).
   * Gunakan filter jenis aksi bila diperlukan, lalu klik **Unduh Laporan CSV** untuk mengunduh berkas laporan kepatuhan berformat `.csv` melalui endpoint `GET /api/audit-logs/export`.

## FAQ (Pertanyaan yang Sering Diajukan)

**1. Apakah menjalankan portal ini akan mengubah atau membuat akun pengguna asli di komputer Windows/Linux saya?**
Tidak selama `DRY_RUN=True` di berkas `.env` (pengaturan bawaan). Pada mode ini, `app/services/os_executor.py` menyimulasikan perintah PowerShell/Bash secara aman dan mengembalikan status `SIMULATED` di log audit tanpa menyentuh akun sistem operasi Anda.

**2. Apa yang terjadi jika saya mengubah `DRY_RUN=False`?**
Layanan akan menjalankan skrip asli (`scripts/provision_user.ps1` / `.sh` dan `scripts/deprovision_user.ps1` / `.sh`) melalui `subprocess`. Pada Windows, proses Uvicorn perlu dijalankan dengan hak Administrator agar perintah `New-LocalUser`, `Add-LocalGroupMember`, dan `Disable-LocalUser` memiliki izin; pada Linux, diperlukan hak `root`/`sudo`.

**3. Bagaimana jika saya belum memiliki `GEMINI_API_KEY` atau komputer sedang offline?**
Sistem tetap berjalan normal tanpa galat. Jika `GEMINI_API_KEY` masih berupa *placeholder*, kosong, atau terjadi gangguan jaringan/API, `app/services/ai_advisor.py` otomatis beralih ke mekanisme *fallback* deterministik (`source="fallback"`) untuk menghasilkan panduan orientasi personal maupun skor risiko berbasis aturan RBAC & lintas divisi.

**4. Bagaimana aturan penamaan `username` dan `employee_code` jika ada dua karyawan bernama sama?**
Kode karyawan dibuat berurutan (`EMP-0001`, `EMP-0002`, dst.), sedangkan `username` dibentuk dari nama lengkap huruf kecil dipisahkan titik (misalnya `budi.santoso`). Jika `budi.santoso` sudah terdaftar, sistem otomatis menambahkan akhiran angka (`budi.santoso2`, `budi.santoso3`, dan seterusnya) sehingga tidak terjadi bentrokan akun.

**5. Apa perbedaan antara fitur Mutasi (`PATCH /api/employees/{id}/transfer`) dan Pengajuan Akses Lintas Divisi (`POST /api/access-requests`)?**
* **Mutasi** mengubah divisi dan peran utama karyawan secara permanen, lalu mencabut grup OS lama dan menggantinya dengan grup OS baru.
* **Pengajuan Akses Lintas Divisi** mempertahankan peran utama karyawan sambil meminta hak akses tambahan dari peran lain (umumnya untuk kebutuhan proyek atau audit sementara), sehingga wajib melewati analisis risiko AI dan persetujuan manajer/IT.

**6. Bagaimana nasib hak akses tambahan jika karyawan yang bersangkutan di-*offboard*?**
Saat `POST /api/employees/{id}/offboard` dipanggil, sistem mengumpulkan grup OS utama karyawan **beserta seluruh grup OS dari pengajuan akses yang pernah berstatus `APPROVED`**, lalu mencabut semuanya sekaligus dan menonaktifkan akun dalam satu proses *offboarding* instan.

**7. Mengapa berkas CSV hasil ekspor tetap rapi saat dibuka di Microsoft Excel?**
Endpoint `GET /api/audit-logs/export` menyertakan penanda UTF-8 BOM (`\ufeff`) agar karakter terbaca benar di Excel serta menormalisasi awalan karakter berbahaya (`=`, `+`, `-`, `@`) untuk mencegah *CSV formula injection*.

**8. Bagaimana cara mereset basis data ke kondisi awal untuk demo ulang?**
Hentikan peladen Uvicorn, hapus berkas `data/iam_portal.db`, lalu jalankan kembali `uvicorn app.main:app --reload`. Basis data baru beserta 4 divisi dan 12 peran bawaan akan terbentuk ulang secara otomatis.

## Peta Jalan Pengembangan (Versi 2)

Rencana pengembangan lanjutan untuk meningkatkan skala portal dari simulasi lokal menjadi platform tata kelola identitas siap pakai di lingkungan perusahaan:

| Fitur Pengembangan | Implementasi Teknis | Dampak Bisnis dan Keamanan |
| :--- | :--- | :--- |
| **Integrasi Direktori Perusahaan** | Menghubungkan mesin alur kerja langsung ke peladen Active Directory (AD) atau OpenLDAP menggunakan `ldap3` melalui protokol LDAPS. | Memungkinkan pengelolaan siklus hidup secara terpusat untuk ribuan akun dalam jaringan domain. |
| **Akses Istimewa Berbatas Waktu (JIT)** | Memberikan izin tingkat tinggi berdurasi terbatas dengan penjadwal latar belakang yang mencabut akses otomatis saat waktu habis. | Menghilangkan hak akses administratif permanen dan meminimalkan risiko ancaman internal. |
| **Peninjauan Akses Berkala** | Kampanye tinjauan otomatis setiap kuartal yang meminta kepala divisi memvalidasi ulang izin seluruh anggota timnya. | Mencegah penumpukan hak akses usang setelah karyawan menyelesaikan proyek lintas fungsi. |
| **Konektor Layanan SaaS Pihak Ketiga** | Integrasi *webhook* dan REST API untuk membuat serta menghapus akun otomatis di Google Workspace, Microsoft 365, Slack, dan GitHub. | Mewujudkan otomatisasi satu pintu di seluruh sistem operasi maupun aplikasi awan. |
| **Otentikasi Ganda Administrator (2FA)** | Penerapan verifikasi dua langkah berbasis TOTP bagi administrator HR dan IT saat menyetujui akses berisiko tinggi atau proses *offboarding*. | Melindungi tindakan sensitif pada portal IAM dari risiko pengambilalihan kredensial. |
