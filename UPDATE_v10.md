# UPDATE v10: Tampilan Konsol Operasi Lapangan

v10 hanya mengubah tampilan dashboard. Backend, endpoint API, protokol ROV,
deadman 1,5 detik, STOP atomik, dan pemetaan controller sama dengan v9.

## Yang berubah

- **Identitas ROSAKU.** Header selalu putih, sama dengan latar logo, di tema
  terang maupun gelap. Navy `#04184e` diambil dari huruf logo, kuning
  `#f5b700` dari panah "A" dan dipakai untuk satu arti saja: sedang aktif atau
  menyala (sakelar, tombol pad, Lampu, vektor gerak). Merah hanya untuk STOP
  dan aksi berbahaya.
- **Mode terang dan gelap.** Tombol di kanan header. Pilihan disimpan di
  browser; tanpa pilihan, mengikuti pengaturan sistem.
- **Font Barlow**, disimpan lokal di `static/detection/fonts/` sehingga tetap
  berjalan tanpa internet di jaringan router ROV.
- **Desktop muat satu layar** (lebar 1280 px ke atas). Video dan peta mengisi
  sisa tinggi. Di layar yang lebih pendek, kolom menggulir sendiri dan
  halaman tetap diam.
- **Tata letak per perangkat:**
  - HP tegak: panel menumpuk.
  - HP mendatar: gaya gamepad. Video satu layar penuh, stick di pojok bawah,
    STOP di kanan atas, tombol aksi berbaris di bawah.
  - Tablet tegak: video dan kendali di atas, pengaturan dan peta dua kolom.
  - Tablet mendatar: video dan kendali menempel di kiri, pengaturan dan peta
    digulir di kanan.
- **Penataan ulang kecil:**
  - "Ambil screenshot" pindah ke pojok video.
  - Tombol Tandai lokasi, GPX, dan Hapus pindah ke panel Waypoint.
  - Status kamera, GPS, dan ROV tampil di kanan judul panelnya.
  - Tabel waypoint punya pesan saat kosong.
- **Bilah status** diberi titik warna (hijau ok, kuning peringatan, merah
  error) dan tidak lagi memakai emoji.
- **Ikon** digambar sebagai SVG, menggantikan emoji.
- **Banner `ROV_BANNER.jpg` dihapus dari header.** Berkasnya memang tidak ada
  di folder aplikasi (di v9 menghasilkan 404 lalu disembunyikan).

## Berkas yang berubah

- `templates/detection/dashboard.html`: semua `id` lama dipertahankan.
- `static/detection/css/dashboard.css`, `controls.css`: token warna dua tema.
- `static/detection/css/layout.css` (baru): tata letak desktop, tablet, HP.
- `static/detection/fonts/` (baru): Barlow 400/500/600/700.
- `static/detection/js/dashboard.js`: bilah status, tombol tema, penanda peta.
- `static/detection/js/controls.js`: ikon SVG tombol pad.

## Cara memperbarui

1. Hentikan server lama.
2. Pakai folder `rov_sar_web_v10`. Salin `config.bat` lokal Anda ke sini.
3. Jalankan `jalan.bat` seperti biasa.
4. Lakukan hard refresh (`Ctrl+F5`). Di HP, tutup tab lama lalu buka lagi.

## Hasil uji (2026-11-27)

- Uji klik di Chrome terhadap server v10 mode FAKE (`ROV_FAKE_WORKERS=1`):
  **56 dari 56 cek lolos**. Cakupannya: semua sakelar, slider, tombol peta,
  waypoint (tandai, ekspor GPX, hapus), screenshot, mode simulasi, buka/kunci
  kontrol ROV, Lampu/Depth lock/Heading lock, stick, STOP, pemetaan
  controller, navigasi Tab dan Enter, tema terang/gelap, serta 7 ukuran layar
  dari HP 390 px sampai desktop 1920 px.
- Perintah ROV diuji dalam mode simulasi. Tanpa simulasi, server FAKE menolak
  dengan 409 "Telemetri ROV tidak aktif" dan UI menampilkannya sebagai error.
- `tests/test_beta81_controller.py`: 58 OK.
  `tests/test_beta81d_hold_heartbeat.py`: 10 OK.
- `tests/test_controls.py`: 2 kegagalan di `TestSendMoveDedupe`. Kegagalan
  yang sama persis terjadi di v9, jadi bukan dari perubahan tampilan v10.
- Kontras warna: semua pasangan teks lolos WCAG AA di kedua tema.
- Belum diuji: HP dan tablet fisik, serta trial dengan ROV sungguhan.
