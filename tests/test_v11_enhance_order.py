"""
Uji v11: urutan preprocessing mengikuti urutan sakelar dinyalakan.

Yang dibuktikan di sini:
  1. state.enhance_order: nyala → tambah di ujung, mati → hapus dan sisanya
     naik urutan, nyala lagi → masuk di ujung.
  2. enhance_order tidak bisa di-set langsung (turunan dari *_enabled).
  3. CaptureWorker._process memanggil metode sesuai enhance_order, dan
     YOLO tetap paling akhir.
  4. /api/control mengembalikan enhance_order supaya UI bisa menampilkan nomor.

Jalankan: python tests/test_v11_enhance_order.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "rov_sar_web.settings")
os.environ.setdefault("ROV_AUTOSTART_WORKERS", "0")

import django  # noqa: E402
django.setup()

import numpy as np  # noqa: E402
from django.test import Client  # noqa: E402

from detection import capture as capture_mod  # noqa: E402
from detection.capture import CaptureWorker  # noqa: E402
from detection.state import state  # noqa: E402

results = []


def check(name, ok, detail=""):
    results.append((name, ok, detail))
    print(f"  {'✅' if ok else '❌'} {name}" + (f" — {detail}" if detail else ""))


def all_off():
    state.update_control(hop_enabled=False, clahe_enabled=False,
                         dehaze_enabled=False, wb_enabled=False)


def test_order_logic():
    print("── Logika enhance_order ──")
    check("Default: HOP menyala jadi nomor 1",
          state.get_control()["enhance_order"] == ["hop"]
          and state.get_control()["hop_enabled"])

    all_off()
    check("Semua mati → urutan kosong", state.get_control()["enhance_order"] == [])

    state.update_control(dehaze_enabled=True)
    state.update_control(hop_enabled=True)
    state.update_control(wb_enabled=True)
    order = state.get_control()["enhance_order"]
    check("Dehaze → HOP → WB tercatat sesuai urutan nyala",
          order == ["dehaze", "hop", "wb"], str(order))

    state.update_control(hop_enabled=False)
    order = state.get_control()["enhance_order"]
    check("HOP dimatikan → sisanya naik (dehaze 1, wb 2)",
          order == ["dehaze", "wb"], str(order))

    state.update_control(hop_enabled=True)
    order = state.get_control()["enhance_order"]
    check("HOP dinyalakan lagi → masuk di ujung",
          order == ["dehaze", "wb", "hop"], str(order))

    state.update_control(wb_enabled=True)
    order = state.get_control()["enhance_order"]
    check("Menyalakan yang sudah nyala tidak menggandakan",
          order == ["dehaze", "wb", "hop"], str(order))

    state.update_control(enhance_order=["clahe"])
    order = state.get_control()["enhance_order"]
    check("enhance_order tidak bisa di-set langsung",
          order == ["dehaze", "wb", "hop"], str(order))

    state.update_control(hop_depth=4)
    check("Ubah hop_depth tidak mengubah urutan",
          state.get_control()["enhance_order"] == ["dehaze", "wb", "hop"])


def test_pipeline_order():
    print("── Pipeline mengikuti urutan ──")
    calls = []
    eu = capture_mod.eu
    orig = (eu.apply_hop_enhancement, eu.apply_clahe,
            eu.dehaze_dcp, eu.apply_white_balance)

    eu.apply_hop_enhancement = lambda f, *a: (calls.append("hop"), f)[1]
    eu.apply_clahe = lambda f: (calls.append("clahe"), f)[1]
    eu.dehaze_dcp = lambda f: (calls.append("dehaze"), f)[1]
    eu.apply_white_balance = lambda f: (calls.append("wb"), f)[1]

    class FakeResult:
        def plot(self):
            calls.append("yolo")
            return np.zeros((8, 8, 3), np.uint8)

    try:
        w = CaptureWorker(source="dummy", model_path="tidak_ada.pt")
        w._hop_coeffs = (None, None, None)
        w._model = lambda frame, verbose=False: [FakeResult()]
        w._maybe_tag_waypoint = lambda r: None
        frame = np.zeros((8, 8, 3), np.uint8)

        all_off()
        state.update_control(yolo_enabled=True)
        for f in ("wb_enabled", "clahe_enabled", "hop_enabled", "dehaze_enabled"):
            state.update_control(**{f: True})
        w._process(frame)
        check("WB → CLAHE → HOP → Dehaze → YOLO",
              calls == ["wb", "clahe", "hop", "dehaze", "yolo"], str(calls))

        calls.clear()
        state.update_control(clahe_enabled=False)
        w._process(frame)
        check("CLAHE dimatikan → dilewati, urutan lain tetap",
              calls == ["wb", "hop", "dehaze", "yolo"], str(calls))

        calls.clear()
        all_off()
        w._process(frame)
        check("Semua preprocessing mati → hanya YOLO", calls == ["yolo"], str(calls))
    finally:
        (eu.apply_hop_enhancement, eu.apply_clahe,
         eu.dehaze_dcp, eu.apply_white_balance) = orig


def test_api():
    print("── /api/control ──")
    all_off()
    c = Client()
    c.post("/api/control", json.dumps({"clahe_enabled": True}),
           content_type="application/json")
    r = c.post("/api/control", json.dumps({"hop_enabled": True}),
               content_type="application/json")
    data = r.json()
    check("Respons memuat enhance_order sesuai urutan",
          r.status_code == 200
          and data["control"]["enhance_order"] == ["clahe", "hop"],
          str(data.get("control", {}).get("enhance_order")))

    r = c.get("/api/state")
    check("/api/state memuat enhance_order",
          r.json()["control"]["enhance_order"] == ["clahe", "hop"])


def main():
    test_order_logic()
    test_pipeline_order()
    test_api()

    # Kembalikan ke default supaya tidak bocor ke test lain
    all_off()
    state.update_control(hop_enabled=True, hop_depth=1, yolo_enabled=True)

    passed = sum(1 for _, ok, _ in results if ok)
    print(f"\n{'='*52}\n{passed}/{len(results)} PASS")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
