"""
Uji rov_sar_web/appconf.py (pembaca rov_sar.conf).

Yang dibuktikan di sini:
  1. Prioritas: env var > rov_sar.conf > default.
  2. Path relatif di conf dihitung dari folder conf; path dari env apa adanya.
  3. Nilai salah ditolak dengan pesan yang menyebut file, bagian, dan kunci.
  4. urutan_awal, bool, BOM Notepad, % di token, dan conf yang tidak ada.
  5. Sakelar awal di apps.py mengikuti urutan_awal.

Jalankan: python tests/test_appconf.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rov_sar_web import appconf  # noqa: E402

results = []


def check(name, ok, detail=""):
    results.append((name, ok, detail))
    print(f"  {'✅' if ok else '❌'} {name}" + (f" — {detail}" if detail else ""))


class Env:
    """Jalankan dengan conf sementara dan env ROV_* yang bersih."""

    def __init__(self, conf_text=None, env=None, bom=False):
        self.conf_text, self.env, self.bom = conf_text, env or {}, bom

    def __enter__(self):
        self.saved = dict(os.environ)
        for k in list(os.environ):
            if k.startswith("ROV_"):
                del os.environ[k]
        self.dir = tempfile.mkdtemp()
        path = os.path.join(self.dir, "rov_sar.conf")
        if self.conf_text is not None:
            with open(path, "w", encoding="utf-8-sig" if self.bom else "utf-8") as f:
                f.write(self.conf_text)
        os.environ["ROV_CONF"] = path
        os.environ.update(self.env)
        return self

    def __exit__(self, *exc):
        os.environ.clear()
        os.environ.update(self.saved)


def error_of(conf_text):
    with Env(conf_text):
        try:
            appconf.load()
        except appconf.ConfError as e:
            return str(e)
    return None


def test_priority():
    print("── Prioritas nilai ──")
    conf = "[gps]\nport = COM9\n[video]\nfps_cap = 12\n"
    with Env(conf):
        d = appconf.load()
        check("Nilai dari conf dipakai", d[("gps", "port")] == ("COM9", "conf"))
        check("Kunci yang tidak ditulis memakai default",
              d[("gps", "baud")] == (4800, "default"))
    with Env(conf, env={"ROV_GPS_PORT": "COM3"}):
        d = appconf.load()
        check("Env var menang atas conf", d[("gps", "port")] == ("COM3", "env"))
    with Env(None):
        v = appconf.values()
        check("Conf tidak ada → semua default (webcam, telemetri mati)",
              v[("video", "sumber")] == "0" and v[("rov", "telemetri")] is False)


def test_paths():
    print("── Path ──")
    with Env("[model]\npath = models\\best.pt\n") as e:
        p = appconf.values()[("model", "path")]
        check("Path relatif di conf dihitung dari folder conf",
              p == os.path.join(os.path.realpath(e.dir), "models\\best.pt")
              or p == os.path.join(e.dir, "models\\best.pt"), p)
    with Env("[model]\npath = C:\\model\\best.pt\n"):
        check("Path absolut di conf apa adanya",
              appconf.values()[("model", "path")] == "C:\\model\\best.pt")
    with Env("", env={"ROV_MODEL_PATH": "runs/x.pt"}):
        check("Path dari env apa adanya (perilaku lama)",
              appconf.values()[("model", "path")] == "runs/x.pt")


def test_values():
    print("── Jenis nilai ──")
    with Env("[preprocessing]\nurutan_awal = Dehaze, hop , dehaze wb\n"):
        check("urutan_awal: koma/spasi, huruf besar, duplikat dibuang",
              appconf.values()[("preprocessing", "urutan_awal")]
              == ["dehaze", "hop", "wb"])
    with Env("[preprocessing]\nurutan_awal =\n"):
        check("urutan_awal kosong → semua mati",
              appconf.values()[("preprocessing", "urutan_awal")] == [])
    for raw, want in (("ya", True), ("Tidak", False), ("1", True), ("off", False)):
        with Env(f"[rov]\ntelemetri = {raw}\n"):
            check(f"telemetri = {raw} → {want}",
                  appconf.values()[("rov", "telemetri")] is want)
    with Env("", env={"ROV_TELEMETRY_ENABLED": "1"}):
        check("Env lama ROV_TELEMETRY_ENABLED=1 tetap menyalakan",
              appconf.values()[("rov", "telemetri")] is True)
    with Env("[rov]\ntoken = a%b!c&d ; komentar\n"):
        check("Token dengan % ! & terbaca utuh, komentar ; dibuang",
              appconf.values()[("rov", "token")] == "a%b!c&d")
    with Env("[gps]\nport = COM5\n", bom=True):
        check("File ber-BOM (Notepad) terbaca",
              appconf.values()[("gps", "port")] == "COM5")
    with Env("[umum]\nmode = Server\n"):
        check("mode tidak peka huruf besar", appconf.values()[("umum", "mode")] == "server")


def test_errors():
    print("── Nilai salah ──")
    e = error_of("[preprocessing]\nhop_depth = 9\n")
    check("hop_depth 9 ditolak, pesan menyebut letaknya",
          e is not None and "[preprocessing] hop_depth" in e and "1-7" in e, e)
    e = error_of("[preprocessing]\nurutan_awal = hop, sharpen\n")
    check("Metode tidak dikenal ditolak", e is not None and "sharpen" in e, e)
    e = error_of("[umum]\nmode = cloud\n")
    check("mode tidak dikenal ditolak", e is not None and "local" in e, e)
    e = error_of("[gps]\nbaud = cepat\n")
    check("Angka tidak valid ditolak", e is not None and "[gps] baud" in e, e)
    e = error_of("ini bukan conf\n")
    check("Format rusak ditolak dengan pesan", e is not None and "format" in e, e)


def test_initial_control():
    print("── Sakelar awal di apps.py ──")
    with Env("[preprocessing]\nurutan_awal = wb, hop\nhop_depth = 4\n",
             env={"ROV_AUTOSTART_WORKERS": "0",
                  "DJANGO_SETTINGS_MODULE": "rov_sar_web.settings"}):
        import django
        django.setup()
        from django.conf import settings
        from detection.apps import DetectionConfig
        from detection.state import state

        settings.ROV_DEFAULT_ENHANCE_ORDER = appconf.values()[("preprocessing", "urutan_awal")]
        settings.ROV_DEFAULT_HOP_DEPTH = appconf.values()[("preprocessing", "hop_depth")]
        DetectionConfig._apply_initial_control(state)
        c = state.get_control()
        check("urutan_awal = wb, hop → enhance_order sama",
              c["enhance_order"] == ["wb", "hop"], str(c["enhance_order"]))
        check("Sakelar lain mati",
              c["wb_enabled"] and c["hop_enabled"]
              and not c["clahe_enabled"] and not c["dehaze_enabled"])
        check("hop_depth dari conf", c["hop_depth"] == 4)

        # Kembalikan ke default supaya tidak bocor ke test lain
        settings.ROV_DEFAULT_ENHANCE_ORDER = ["hop"]
        settings.ROV_DEFAULT_HOP_DEPTH = 1
        DetectionConfig._apply_initial_control(state)


def main():
    test_priority()
    test_paths()
    test_values()
    test_errors()
    test_initial_control()

    passed = sum(1 for _, ok, _ in results if ok)
    print(f"\n{'='*52}\n{passed}/{len(results)} PASS")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
