# UPDATE v11: Urutan Preprocessing Mengikuti Operator

Basis: v10. Backend ROV, protokol, deadman, STOP, dan pemetaan controller
tidak berubah.

## Yang berubah

- **Urutan preprocessing = urutan sakelar dinyalakan.** Sebelumnya urutan
  tetap HOP → CLAHE → Dehaze → WB. Sekarang, misalnya Dehaze dinyalakan dulu
  lalu HOP, frame diproses Dehaze dulu baru HOP. Mematikan satu metode
  menghapusnya dari urutan dan sisanya naik urutan. Menyalakannya lagi
  menaruhnya di ujung. YOLO selalu paling akhir.
- **Nomor urutan di bunderan sakelar.** Sakelar HOP, CLAHE, Dehaze, dan
  White balance yang menyala menampilkan angka 1, 2, 3, 4 sesuai urutan
  proses. Urutan disimpan di server, jadi semua browser melihat nomor yang
  sama.
- **Sakelar dirapikan.** Bunderan sebelumnya 18 px di ruang 19 px (aturan
  `box-sizing` tidak menjangkau `::after`), sehingga turun 1 px dan keluar
  1 px di kanan saat menyala. Sekarang track 42×24, bunderan 16 px dengan
  celah 2,5 px yang sama di semua sisi. Berlaku untuk semua sakelar.
- **Slider Kedalaman HOP terkunci (abu-abu)** kalau HOP mati, atau kalau
  "Kedalaman HOP ikut ROV" menyala. Untuk mengatur kedalaman manual,
  matikan "Kedalaman HOP ikut ROV".

## Kondisi awal

Saat server start: HOP menyala sebagai nomor 1, yang lain mati. Sama dengan
v10.

## File yang diubah

- `detection/state.py`: `enhance_order`, diperbarui di `update_control()`,
  ikut dikirim di `get_control()` (jadi ada di `/api/control`, `/api/state`,
  dan broadcast `control_updated`).
- `detection/capture.py`: `_process()` mengikuti `enhance_order`.
- `static/detection/css/dashboard.css`: geometri sakelar, nomor urutan,
  gaya slider terkunci.
- `static/detection/js/dashboard.js`: `applyEnhanceOrder()`,
  `updateHopDepthLock()`, respons `/api/control` diterapkan langsung.
- `tests/test_v11_enhance_order.py`: 13 uji baru, semua lolos.

## Catatan riset

Model `..._hopv2` dilatih di data yang hanya di-HOP. Urutan atau kombinasi
lain membuat input berbeda dari data training. Catat urutan yang dipakai
saat membandingkan hasil deteksi.

---

# v11 (lanjutan): Konfigurasi pindah ke `rov_sar.conf`

Perilaku dashboard tidak berubah. Yang berubah hanya tempat pengaturan.

- **`rov_sar.conf`** (format INI, edit dengan Notepad) memuat semua
  pengaturan: mode, model, preprocessing awal, video, ROV, GPS, waypoint,
  port web, dan level log. `config.bat` sekarang hanya berisi `CONDA_ENV`.
  `config.example.bat` dihapus.
- **Terbaca walau tanpa `jalan.bat`.** `settings.py` membaca conf langsung,
  jadi `python manage.py runserver` dari folder mana pun tetap memakai model
  yang benar. Sebelumnya fallback-nya path relatif yang tidak ketemu.
- **Prioritas:** env var → conf → default. Env var lama tetap berlaku.
- **`[preprocessing] urutan_awal`** menentukan sakelar yang menyala saat
  start, berurutan (mis. `dehaze, hop`).
- **`[umum] mode`** disiapkan untuk `edge`/`server` (deteksi di PC server).
  Untuk sekarang selain `local` hanya memunculkan peringatan.
- **Nilai salah** menghentikan aplikasi dengan pesan yang menyebut file,
  bagian, dan kunci.
- **`python -m rov_sar_web.appconf show`** menampilkan nilai yang terpakai
  dan asalnya (env/conf/default). Juga tampil di menu [5] `jalan.bat`.
- **`jalan.bat`**: membaca conf lewat Python setelah conda aktif, tanpa
  delayed expansion, dan semua `set` diberi kutip, sehingga token berisi
  `! % & ^` tidak rusak. Conda sekarang diaktifkan sekali di awal; kalau gagal,
  launcher berhenti dengan petunjuk (jalankan dari Anaconda Prompt).

## File

- Baru: `rov_sar.conf`, `rov_sar_web/appconf.py`, `tests/test_appconf.py`
  (25 uji).
- Diubah: `rov_sar_web/settings.py`, `detection/apps.py`, `jalan.bat`,
  `config.bat`, `tests/test_batch_env.py` (21 uji), `.gitattributes`
  (`*.conf` CRLF), README.

---

# v11 (lanjutan): Mode uji coba edge / server

Opsional. **Default tetap `mode = local`**, perilakunya tidak berubah dan
tidak ada koneksi keluar. Kalau fitur ini tidak dipakai, biarkan saja.

- **`mode = server`** (PC server): hanya memuat YOLO di GPU (`[model]
  device`) dan melayani `POST /api/infer` + `GET /api/infer/status`, dengan
  kunci `[server] kunci`. Kamera, GPS, ROV tidak dinyalakan. Model dipanaskan
  saat start supaya frame pertama tidak tertahan.
- **`mode = edge`** (laptop): video, kontrol ROV, GPS tetap lokal. Frame
  dikirim ke server (`[edge] kirim_fps`, `kirim_lebar`, `kualitas_jpeg`,
  `paralel`), kotak yang kembali digambar di video lokal. Dashboard tidak
  berubah; baris performa menyebut `@server` / `lokal, server putus` /
  `tanpa deteksi`.
- **Server putus** lebih dari `batas_putus_detik`: deteksi pindah ke model
  laptop (`kalau_putus = local`) atau berhenti (`none`), dan kembali ke
  server otomatis.
- **`[edge] preprocessing_di`**: `edge` (video tetap menampilkan hasil
  preprocessing) atau `server` (video mentah, laptop lebih ringan).
- Waypoint deteksi memakai posisi GPS saat frame diambil.
- `jalan.bat`: di `mode = server` muncul menu khusus server (jalankan, cek
  environment, firewall).
- Kanal memakai HTTP POST (paket `requests` yang sudah ada), bukan relay
  video H.264 seperti rencana awal: berlaku untuk semua sumber (ROV, webcam,
  file), tidak butuh software tambahan, dan bandwidth bisa diatur. Terukur
  pada foto berisi orang, 640 px / kualitas 75: 44 KB per frame, yaitu
  2,9 Mbps di 8 fps dan 3,6 Mbps di 10 fps.

## Hasil uji di satu laptop (RTX 5070 Laptop, model rov_sar_dataset_v3)

- Edge 24,6 fps, server mendeteksi 8 frame/s, bolak-balik ~50 ms
  (inferensi server ~41 ms, kedua proses berbagi satu GPU).
- Server dimatikan → fallback lokal dalam ~3 s, video tetap ~23 fps.
  Server dinyalakan lagi → kembali ke server sendiri.
- Mode local dengan conf asli: tanpa koneksi ke server, deteksi lokal
  seperti sebelumnya.
- `tests/test_v11_remote.py`: 24 uji (server tiruan sungguhan di proses
  terpisah).

## File

- Baru: `detection/inference.py`, `tests/test_v11_remote.py`.
- Diubah: `detection/capture.py`, `detection/apps.py`, `detection/views.py`,
  `detection/urls.py`, `rov_sar_web/appconf.py`, `rov_sar_web/settings.py`,
  `rov_sar.conf`, `jalan.bat`, `tests/test_batch_env.py`, README.
