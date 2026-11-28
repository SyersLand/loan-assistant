# Assignment Text

## 1.1 Latar Belakang Industri Sasaran

- **Sektor Industri & Ekosistem SIA:** Industri sasaran adalah sektor Banking (Komersial/Digital), di mana lingkungan dan ekosistem bisnisnya memiliki keterkaitan langsung dengan Sistem Informasi Akuntansi (SIA) dalam memproses transaksi perusahaan.
- **Peralihan Pemrosesan Transaksi:** Pemrosesan transaksi dalam SIA terbagi menjadi pemrosesan berbasis manual dan berbasis teknologi, yang kini menuntut integrasi antara pemahaman konseptual akuntansi dengan teknologi Generative AI.
- **Peran Generative AI pada SIA:** Integrasi Generative AI berperan meningkatkan efisiensi SIA pada ekosistem bisnis industri sasaran.
- **Fokus Penyelesaian Masalah:** Pengembangan Generative AI Application (Gen AI-App) ditujukan untuk menyelesaikan permasalahan riil terkait pemrosesan transaksi, risiko operasional, pengendalian internal, serta tata kelola TI pada industri perbankan.

## 1.2 Gambaran Bisnis Perusahaan Kasus

- **Profil Entitas Bisnis:** Perusahaan kasus beroperasi pada sektor industri Banking (Komersial/Digital).
- **Siklus Transaksi Utama:** Aktivitas bisnis perusahaan kasus yang dianalisis berfokus pada Siklus Pengeluaran & Kredit.
- **Sub-Siklus Spesifik:** Fokus operasional pada siklus tersebut adalah sub-siklus Loan Disbursement & AML Verification (pencairan pinjaman dan verifikasi Anti-Money Laundering).
- **Cakupan Proses Bisnis:** Dokumentasi proses bisnis perusahaan mencakup alur pemrosesan transaksi sebelum integrasi AI (masih terdapat verifikasi manual dan masalah kontrol) hingga sesudah terintegrasi dengan AI.

## 1.3 Kendala Operasional

- **Proses Underwriting Lambat:** Tahapan penilaian dan evaluasi permohonan kredit (underwriting) berjalan lambat pada sub-siklus Loan Disbursement & AML Verification.
- **Risiko Pencucian Uang (AML):** Perusahaan menghadapi risiko pencucian uang (Anti-Money Laundering / AML) dalam pemrosesan transaksi kredit dan pengeluaran dana pinjaman.
- **Ketidakpatuhan Verifikasi Dokumen Jaminan:** Terdapat masalah kontrol internal berupa ketidakpatuhan dalam proses verifikasi dokumen jaminan nasabah.

## 1.4 Urgensi Otomatisasi Generative AI

- **Konsep Aplikasi yang Didesain:** Perusahaan membutuhkan pengembangan prototipe aplikasi bernama AI Loan Underwriting & Compliance Assistant.
- **Fungsi Utama Otomatisasi SIA:** Aplikasi ini dirancang untuk mengotomatisasi, memverifikasi, dan mengendalikan risiko transaksi pada siklus pengeluaran dan kredit.
- **Solusi Spesifik atas Kendala Bisnis:**
  - **Evaluasi Kelayakan Kredit:** Mengotomatisasi analisis kelayakan kredit guna mengatasi masalah proses underwriting yang lambat.
  - **Fraud Detection Dokumen:** Mendeteksi kecurangan (fraud) pada dokumen guna mengatasi masalah ketidakpatuhan verifikasi dokumen jaminan sekaligus memitigasi risiko pencucian uang (AML).
- **Kepatuhan Kerangka Pengendalian Internal COSO (SAS 78):** Berdasarkan standar Accounting Information Systems (James A. Hall), desain aplikasi Gen AI dan proses bisnis baru wajib mengintegrasikan 5 komponen COSO, khususnya 6 Aktivitas Pengendalian Fisik & TI berikut:
  1. Otorisasi Transaksi.
  2. Pemisahan Tugas (Segregation of Duties).
  3. Supervisi.
  4. Catatan Akuntansi & Audit Trail.
  5. Kontrol Akses (Direct/Indirect).
  6. Verifikasi Independen.
- **Kepatuhan Kerangka Tata Kelola TI COBIT & Guardrails AI:** Pengembangan sistem wajib mematuhi standar COBIT yang meliputi:
  - Keamanan sistem operasi, keamanan basis data, dan keandalan jaringan.
  - Kontrol aplikasi yang terdiri dari Input Controls (Input Validation), Processing Controls, dan Output Controls (Output Reconciliation).
  - Pembuatan guardrails/controls untuk mencegah risiko spesifik Generative AI berupa hallucinations, bias, dan pembocoran data sensitif perusahaan (data leak).
