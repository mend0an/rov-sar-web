"""
Django settings untuk ROV SAR Detection Web.

Pengaturan ROV dibaca dari rov_sar.conf lewat rov_sar_web/appconf.py.
Environment variable dengan nama lama (ROV_MODEL_PATH dst.) tetap menang
atas conf, jadi jalan.bat dan test lama tetap berlaku.
"""
import os
from pathlib import Path

from rov_sar_web import appconf

BASE_DIR = Path(__file__).resolve().parent.parent

_C = appconf.values()

# ─── Django basics ─────────────────────────────────────────────────────────
SECRET_KEY = "rov-sar-dev-key-change-in-production"
DEBUG = True
ALLOWED_HOSTS = ["*"]   # LAN-only deployment, no public exposure

INSTALLED_APPS = [
    "daphne",               # ASGI server, harus di atas staticfiles
    "django.contrib.staticfiles",
    "channels",
    "detection",
]

MIDDLEWARE = [
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "rov_sar_web.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [],
        },
    },
]

WSGI_APPLICATION = "rov_sar_web.wsgi.application"
ASGI_APPLICATION = "rov_sar_web.asgi.application"

# Channels in-memory layer — cukup untuk single-process deployment di laptop
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels.layers.InMemoryChannelLayer",
    },
}

# Static files
STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]

# Database — sebenarnya nggak dipakai untuk feature utama, tapi Django butuh ini
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ─── ROV-specific settings ─────────────────────────────────────────────────
# Sumber nilai: env var → rov_sar.conf → default (lihat appconf.SCHEMA).
# Cek nilai efektif: python -m rov_sar_web.appconf show

ROV_MODE = _C[("umum", "mode")]
ROV_CONF_PATH = str(appconf.conf_path())

# Sumber video. Nilai yang dikenali:
#   "rtsp://192.168.8.9:8554/stream"  → RTSPReader (PyAV) — ROV Titan T1
#   "0", "1", …                        → webcam USB (DirectShow di Windows)
#   path file                          → file video (untuk uji offline)
# Endpoint RTSP di bawah TERKONFIRMASI dari PCAP aplikasi vendor:
# OPTIONS/DESCRIBE/PLAY semuanya memakai host 192.168.8.9 port 8554 path
# /stream. Alamat lama 192.168.8.8:554/live SALAH.
ROV_RTSP_URL = _C[("video", "sumber")]   # default aman: webcam "0"

ROV_MODEL_PATH = _C[("model", "path")]
ROV_DEVICE = _C[("model", "device")]

# Deteksi jarak jauh (mode edge / server)
ROV_SERVER_HOST = _C[("server", "host")]
ROV_SERVER_PORT = _C[("server", "port")]
ROV_SERVER_KEY = _C[("server", "kunci")]
ROV_SERVER_FALLBACK = _C[("server", "kalau_putus")]
ROV_SERVER_TIMEOUT_S = _C[("server", "batas_putus_detik")]
ROV_EDGE_PREPROCESS_AT = _C[("edge", "preprocessing_di")]
ROV_EDGE_SEND_FPS = _C[("edge", "kirim_fps")]
ROV_EDGE_SEND_WIDTH = _C[("edge", "kirim_lebar")]
ROV_EDGE_JPEG_QUALITY = _C[("edge", "kualitas_jpeg")]
ROV_EDGE_PARALLEL = _C[("edge", "paralel")]

ROV_GPS_PORT = _C[("gps", "port")]
ROV_GPS_BAUD = _C[("gps", "baud")]

# Default state untuk enhancement pipeline
ROV_DEFAULT_HOP_DEPTH = _C[("preprocessing", "hop_depth")]
ROV_DEFAULT_ENHANCE_ORDER = _C[("preprocessing", "urutan_awal")]

# Auto-waypoint settings
ROV_AUTO_WAYPOINT_MIN_DIST_M = _C[("waypoint", "jarak_min_m")]

# Jangan auto-start worker saat management command (migrate, makemigrations, dst)
# Cuma start saat runserver — di-handle di detection/apps.py
ROV_AUTOSTART_WORKERS = os.environ.get("ROV_AUTOSTART_WORKERS", "1") == "1"

# ─── Telemetri & kontrol ROV (TCP 6666) ───────────────────────────────────
ROV_HOST = _C[("rov", "ip")]
ROV_PORT = _C[("rov", "port")]

# Matikan kalau sedang uji tanpa ROV — tanpa ini RovTelemetry akan mencoba
# menyambung terus-menerus dan membanjiri log dengan connection refused.
ROV_TELEMETRY_ENABLED = _C[("rov", "telemetri")]

# Token untuk endpoint kontrol ROV. Kosong = tanpa token.
#
# Di versi desktop kontrol ROV aman karena hanya bisa disentuh orang yang
# duduk di depan laptop. Dashboard ini melayani seluruh LAN, jadi tanpa token
# siapa pun yang tersambung ke WiFi ROV bisa menyalakan lampu atau mengunci
# kedalaman. Kosongkan hanya untuk uji kolam tertutup.
ROV_CONTROL_TOKEN = _C[("rov", "token")]

# CATATAN: OPENCV_FFMPEG_CAPTURE_OPTIONS SENGAJA TIDAK DI-SET.
#
# Versi sebelumnya memaksa "rtsp_transport;tcp" karena OpenCV putus-putus di
# stream lain. Untuk ROV ini justru keliru dua kali: (a) server RTSP-nya tidak
# men-deliver via TCP sama sekali, dan (b) OpenCV/FFmpeg memang tidak bisa
# mendekode stream ini dengan benar apa pun transportnya. Jalur RTSP sekarang
# lewat PyAV di rov_camera.RTSPReader dengan transport UDP + probesize kecil,
# yang sudah teruji lapangan 29.6 fps stabil selama 88 detik. Variabel env di
# atas tidak berpengaruh ke PyAV, dan menyisakannya cuma membingungkan.

# ─── Pacing loop capture ──────────────────────────────────────────────────
# Versi PyQt5 memakai QTimer 30 ms (plafon ~33 fps). Loop di web tanpa pacing
# akan memproses secepat GPU sanggup — yang terdengar bagus, tapi justru
# membuat browser di laptop yang sama tersendat karena berebut CPU, dan
# mengaburkan perilaku debounce waypoint yang berbasis waktu.
# 0 = tanpa batas.
ROV_PROCESS_FPS = _C[("video", "fps_cap")]

# ─── Logging ──────────────────────────────────────────────────────────────
# Tanpa blok ini, Django hanya mengarahkan logger bernama `django.*` ke
# konsol. Logger `detection.*` jatuh ke root yang tidak punya handler,
# sehingga Python memakai `lastResort` yang HANYA meloloskan WARNING ke atas.
# Akibatnya semua logger.info hilang tanpa jejak — termasuk yang memberi tahu
# sumber video apa yang dibuka, apakah berhasil, dan model berjalan di device
# mana. Aplikasi desktop menampilkan itu di UI; versi web kehilangan jalur itu
# kalau logging tidak dikonfigurasi.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "ringkas": {
            "format": "{asctime} {levelname:7s} {message}",
            "datefmt": "%H:%M:%S",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "ringkas",
        },
    },
    "loggers": {
        "detection": {
            "handlers": ["console"],
            "level": _C[("log", "level")],
            "propagate": False,
        },
    },
}
