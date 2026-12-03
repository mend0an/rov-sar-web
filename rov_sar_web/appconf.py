"""
Pembaca rov_sar.conf: satu tempat untuk semua pengaturan aplikasi.

Prioritas nilai (yang pertama ada, menang):
  1. environment variable (dipakai jalan.bat per menu dan oleh test)
  2. rov_sar.conf
  3. default di SCHEMA di bawah

Lokasi file: env ROV_CONF kalau di-set, selain itu rov_sar.conf di folder
proyek (sebelah manage.py). Path relatif di dalam conf dihitung dari folder
conf itu, bukan dari folder tempat perintah dijalankan.

Modul ini sengaja tidak meng-import Django supaya bisa dipakai dari
settings.py dan dari jalan.bat:

    python -m rov_sar_web.appconf bat     → baris NAMA=nilai untuk jalan.bat
    python -m rov_sar_web.appconf show    → semua nilai efektif dan asalnya
"""
import configparser
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

MODES = ("local", "edge", "server")
ENHANCE_METHODS = ("hop", "clahe", "dehaze", "wb")

# (bagian, kunci, env var, default, tipe)
# env None = hanya dibaca dari conf (tidak ada env var lama yang setara).
SCHEMA = [
    ("umum", "mode", "ROV_MODE", "local", "mode"),

    ("video", "sumber", "ROV_RTSP_URL", "0", "str"),
    ("video", "video_uji", None, "", "path"),
    ("video", "kamera_index", None, "0", "str"),
    ("video", "fps_cap", "ROV_PROCESS_FPS", "30", "float"),

    ("rov", "rtsp", None, "rtsp://192.168.8.9:8554/stream", "str"),
    ("rov", "ip", "ROV_HOST", "192.168.8.9", "str"),
    ("rov", "port", "ROV_PORT", "6666", "int"),
    ("rov", "telemetri", "ROV_TELEMETRY_ENABLED", "tidak", "bool"),
    ("rov", "token", "ROV_CONTROL_TOKEN", "", "str"),

    ("model", "path", "ROV_MODEL_PATH",
     "runs/detect/rov_small_yolo11s_720_datatrain_hopv2/weights/best.pt", "path"),
    ("model", "device", "ROV_DEVICE", "auto", "device"),

    ("server", "host", "ROV_SERVER_HOST", "127.0.0.1", "str"),
    ("server", "port", "ROV_SERVER_PORT", "8001", "int"),
    ("server", "kunci", "ROV_SERVER_KEY", "", "str"),
    ("server", "kalau_putus", None, "local", "fallback"),
    ("server", "batas_putus_detik", None, "3", "float"),

    ("edge", "preprocessing_di", None, "edge", "where"),
    ("edge", "kirim_fps", None, "10", "float"),
    ("edge", "kirim_lebar", None, "640", "int"),
    ("edge", "kualitas_jpeg", None, "75", "int"),
    ("edge", "paralel", None, "2", "int"),

    ("preprocessing", "urutan_awal", None, "hop", "order"),
    ("preprocessing", "hop_depth", "ROV_DEFAULT_HOP_DEPTH", "1", "depth"),

    ("gps", "port", "ROV_GPS_PORT", "AUTO", "str"),
    ("gps", "baud", "ROV_GPS_BAUD", "4800", "int"),

    ("waypoint", "jarak_min_m", "ROV_AUTO_WAYPOINT_MIN_DIST_M", "5.0", "float"),

    ("web", "port", None, "8000", "int"),
    ("log", "level", "ROV_LOG_LEVEL", "INFO", "str"),
]

# Nama variabel yang diekspor ke jalan.bat (nama lama dari config.bat).
BAT_EXPORT = {
    "MODE": ("umum", "mode"),
    "MODEL_PATH": ("model", "path"),
    "DEVICE": ("model", "device"),
    "SERVER_HOST": ("server", "host"),
    "SERVER_PORT": ("server", "port"),
    "VIDEO_UJI": ("video", "video_uji"),
    "KAMERA_INDEX": ("video", "kamera_index"),
    "FPS_CAP": ("video", "fps_cap"),
    "ROV_RTSP": ("rov", "rtsp"),
    "ROV_IP": ("rov", "ip"),
    "ROV_TOKEN": ("rov", "token"),
    "GPS_PORT": ("gps", "port"),
    "GPS_BAUD": ("gps", "baud"),
    "PORT": ("web", "port"),
}


class ConfError(ValueError):
    pass


def conf_path() -> Path:
    p = os.environ.get("ROV_CONF")
    return Path(p) if p else BASE_DIR / "rov_sar.conf"


_TRUE = {"1", "ya", "y", "true", "on", "aktif"}
_FALSE = {"0", "tidak", "t", "false", "off", "mati", "no", "n", ""}


def _convert(raw: str, typ: str, where: str, conf_dir):
    raw = raw.strip()
    try:
        if typ == "str":
            return raw
        if typ in ("int", "float"):
            try:
                return int(raw) if typ == "int" else float(raw)
            except ValueError:
                raise ValueError(
                    "harus bilangan bulat" if typ == "int" else "harus angka"
                ) from None
        if typ == "bool":
            v = raw.lower()
            if v in _TRUE:
                return True
            if v in _FALSE:
                return False
            raise ValueError("isi dengan ya / tidak")
        if typ == "path":
            if not raw:
                return ""
            p = Path(raw)
            if conf_dir is None or p.is_absolute():
                return raw
            return str(conf_dir / p)
        if typ == "mode":
            v = raw.lower()
            if v not in MODES:
                raise ValueError(f"pilihan: {', '.join(MODES)}")
            return v
        if typ == "depth":
            try:
                d = int(raw)
            except ValueError:
                raise ValueError("harus 1-7") from None
            if not 1 <= d <= 7:
                raise ValueError("harus 1-7")
            return d
        if typ == "device":
            v = raw.lower()
            if v in ("auto", "cpu", "cuda") or (v.startswith("cuda:") and v[5:].isdigit()):
                return v
            raise ValueError("pilihan: auto, cpu, cuda:0, cuda:1, ...")
        if typ in ("fallback", "where"):
            v = raw.lower()
            ok = ("local", "none") if typ == "fallback" else ("edge", "server")
            if v not in ok:
                raise ValueError(f"pilihan: {', '.join(ok)}")
            return v
        if typ == "order":
            out = []
            for part in raw.replace(",", " ").split():
                m = part.strip().lower()
                if m not in ENHANCE_METHODS:
                    raise ValueError(
                        f"'{part}' tidak dikenal, pilihan: {', '.join(ENHANCE_METHODS)}")
                if m not in out:
                    out.append(m)
            return out
    except ValueError as e:
        raise ConfError(f"{where}: nilai '{raw}' tidak valid ({e})") from None
    raise ConfError(f"{where}: tipe '{typ}' tidak dikenal")


def load() -> dict:
    """
    Kembalikan {(bagian, kunci): (nilai, asal)}. asal = 'env', 'conf', atau
    'default'. Melempar ConfError dengan pesan yang menyebut letak kesalahan.
    """
    path = conf_path()
    cp = configparser.ConfigParser(
        interpolation=None,                 # supaya % di token/path aman
        inline_comment_prefixes=(";", "#"),
    )
    if path.exists():
        try:
            # utf-8-sig: Notepad kadang menyimpan dengan BOM
            cp.read(path, encoding="utf-8-sig")
        except configparser.Error as e:
            raise ConfError(f"{path.name}: format rusak ({e})") from None
    conf_dir = path.resolve().parent

    out = {}
    for section, key, env, default, typ in SCHEMA:
        if env and env in os.environ:
            raw, src = os.environ[env], "env"
            where = f"env {env}"
            # env var lama memakai "1" untuk menyala
            if typ == "bool":
                raw = "ya" if raw.strip() == "1" else raw
            base = None     # env: dipakai apa adanya, seperti versi lama
        elif cp.has_option(section, key):
            raw, src = cp.get(section, key), "conf"
            where = f"{path.name} [{section}] {key}"
            base = conf_dir
        else:
            raw, src = default, "default"
            where = f"default [{section}] {key}"
            base = None     # default: apa adanya, seperti versi lama
        out[(section, key)] = (_convert(raw, typ, where, base), src)
    return out


def values() -> dict:
    return {k: v for k, (v, _) in load().items()}


def _main(argv):
    cmd = argv[1] if len(argv) > 1 else "show"
    try:
        data = load()
    except ConfError as e:
        print(f"[X] {e}", file=sys.stderr)
        return 2
    if cmd == "bat":
        for name, k in BAT_EXPORT.items():
            v = data[k][0]
            print(f"{name}={v}")
        return 0
    if cmd == "show":
        print(f"File: {conf_path()} ({'ada' if conf_path().exists() else 'TIDAK ADA'})")
        for (section, key), (v, src) in data.items():
            if key == "token" and v:
                v = "(terisi)"
            print(f"  [{section}] {key:<13} = {v!s:<45} <- {src}")
        return 0
    print("pemakaian: python -m rov_sar_web.appconf [show|bat]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(_main(sys.argv))
