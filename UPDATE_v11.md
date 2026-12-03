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
