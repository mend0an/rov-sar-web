"""
Uji tahap 2: deteksi jarak jauh (mode edge ↔ mode server) di satu mesin.

Server dijalankan SUNGGUHAN sebagai proses terpisah (manage.py runserver,
mode = server) dengan model tiruan (ROV_INFER_STUB=1) supaya tidak butuh
GPU. Sisi edge diuji di proses ini.

Yang dibuktikan:
  1. Endpoint server: kunci salah ditolak, status dan /api/infer menjawab,
     preprocessing di server mengikuti urutan yang dikirim.
  2. Mesin yang bukan server menolak /api/infer (404).
  3. RemoteDetector: hasil kembali, kotak diskalakan, konteks diteruskan.
  4. CaptureWorker mode edge: kotak dari server digambar di frame lokal,
     baris performa menyebut server.
  5. Server dimatikan → fallback ke model lokal (local) atau tanpa deteksi
     (none); video tetap jalan. Server hidup lagi → pulih otomatis.
  6. preprocessing_di = server: laptop tidak mem-preprocess, server yang
     mengerjakan.
  7. Waypoint deteksi memakai posisi GPS SAAT frame diambil.

Jalankan: python tests/test_v11_remote.py
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "rov_sar_web.settings")
os.environ.setdefault("ROV_AUTOSTART_WORKERS", "0")

import django  # noqa: E402
django.setup()

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import requests  # noqa: E402

from detection import capture as capture_mod  # noqa: E402
from detection.capture import CaptureWorker  # noqa: E402
from detection.inference import RemoteDetector  # noqa: E402
from detection.state import state  # noqa: E402

KEY = "kunci-uji-123"
results = []


def check(name, ok, detail=""):
    results.append((name, ok, detail))
    print(f"  {'✅' if ok else '❌'} {name}" + (f" — {detail}" if detail else ""))


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Server:
    """manage.py runserver dengan mode = server dan model tiruan."""

    def __init__(self, port):
        self.port = port
        self.proc = None
        d = tempfile.mkdtemp()
        self.conf = os.path.join(d, "server.conf")
        with open(self.conf, "w", encoding="utf-8") as f:
            f.write(f"[umum]\nmode = server\n[server]\nkunci = {KEY}\n"
                    f"[model]\npath = tidak_dipakai.pt\n[web]\nport = {port}\n")

    def start(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("ROV_")}
        env.update({"ROV_CONF": self.conf, "ROV_INFER_STUB": "1",
                    "PYTHONIOENCODING": "utf-8"})
        self.proc = subprocess.Popen(
            [sys.executable, "manage.py", "runserver",
             f"127.0.0.1:{self.port}", "--noreload"],
            cwd=BASE, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        url = f"http://127.0.0.1:{self.port}/api/infer/status"
        for _ in range(120):
            try:
                if requests.get(url, headers={"X-ROV-Key": KEY},
                                timeout=1).status_code == 200:
                    return True
            except requests.RequestException:
                pass
            time.sleep(0.25)
        return False

    def stop(self):
        if self.proc:
            self.proc.kill()
            self.proc.wait(timeout=10)
            self.proc = None


def jpeg(frame):
    return cv2.imencode(".jpg", frame)[1].tobytes()


def wait_for(cond, timeout=6.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if cond():
            return True
        time.sleep(0.05)
    return False


class LocalStub:
    """Model lokal tiruan untuk fallback: menggambar bingkai merah penuh."""
    def __call__(self, frame, verbose=False):
        return [LocalStubResult(frame)]


class LocalStubResult:
    boxes = None

    def __init__(self, frame):
        self.frame = frame

    def plot(self):
        out = self.frame.copy()
        cv2.rectangle(out, (0, 0), (out.shape[1] - 1, out.shape[0] - 1), (0, 0, 255), 6)
        return out


def make_worker(rd, fallback="local", preprocess_at="edge", local_model=True):
    w = CaptureWorker(source="dummy", model_path="tidak_ada.pt", remote=rd,
                      fallback=fallback, preprocess_at=preprocess_at)
    w._hop_coeffs = None
    w._model = LocalStub() if local_model else None
    w.device = "cuda:0 (uji)"
    return w


def pump(w, frame, seconds=1.5):
    out = frame
    t0 = time.time()
    while time.time() - t0 < seconds:
        out = w._process(frame)
        time.sleep(0.03)
    return out


def test_endpoints(port):
    print("── Endpoint server ──")
    base = f"http://127.0.0.1:{port}"
    r = requests.get(f"{base}/api/infer/status", headers={"X-ROV-Key": "salah"})
    check("Kunci salah ditolak (403)", r.status_code == 403, str(r.status_code))
    r = requests.get(f"{base}/api/infer/status", headers={"X-ROV-Key": KEY})
    d = r.json()
    check("Status: model siap", r.status_code == 200 and d["ok"] and d["device"] == "stub", str(d))

    frame = np.full((240, 320, 3), 120, np.uint8)
    r = requests.post(f"{base}/api/infer", data=jpeg(frame), headers={
        "X-ROV-Key": KEY, "X-Frame-Id": "7",
        "X-Enhance": json.dumps({"order": ["wb", "hop"], "hop_depth": 3})})
    d = r.json()
    check("Infer: kotak kembali dengan ukuran gambar",
          r.status_code == 200 and len(d["boxes"]) == 1 and d["w"] == 320
          and d["h"] == 240 and d["id"] == "7", str(d)[:120])
    check("Preprocessing di server mengikuti urutan (wb → hop)",
          d.get("applied") == ["wb", "hop"], str(d.get("applied")))

    r = requests.post(f"{base}/api/infer", data=b"bukan jpeg", headers={"X-ROV-Key": KEY})
    check("Body bukan JPEG ditolak (400)", r.status_code == 400, str(r.status_code))
    r = requests.post(f"{base}/api/infer", data=jpeg(frame), headers={
        "X-ROV-Key": KEY, "X-Enhance": json.dumps({"hop_depth": 9})})
    check("hop_depth di luar 1-7 ditolak (400)", r.status_code == 400, str(r.status_code))


def test_not_server():
    print("── Mesin bukan server ──")
    from django.test import Client
    r = Client().post("/api/infer", data=b"x", content_type="image/jpeg")
    check("mode local menolak /api/infer (404)", r.status_code == 404, str(r.status_code))


def test_remote_detector(port):
    print("── RemoteDetector ──")
    got = []
    rd = RemoteDetector("127.0.0.1", port, key=KEY, send_fps=20, send_width=320,
                        batas_putus_s=1.0, on_result=lambda r, c: got.append(c))
    frame = np.full((480, 640, 3), 90, np.uint8)
    wait_for(lambda: (rd.submit(frame, context={"tag": 1}) or True) and rd.latest() is not None)
    res = rd.latest()
    check("Hasil server diterima", res is not None and len(res.boxes) == 1)
    check("Frame dikecilkan ke kirim_lebar sebelum dikirim",
          res is not None and (res.w, res.h) == (320, 240), f"{res and (res.w, res.h)}")
    check("Konteks (posisi GPS) diteruskan ke on_result", {"tag": 1} in got)
    check("Status sehat", rd.is_healthy() and rd.stats()["server_device"] == "stub")
    rd.stop()

    bad = RemoteDetector("127.0.0.1", port, key="salah", batas_putus_s=1.0)
    t0 = time.time()
    while time.time() - t0 < 2.5:
        bad.submit(frame)
        time.sleep(0.05)
    check("Kunci salah → tidak sehat, error menyebut 403",
          not bad.is_healthy() and "403" in (bad.stats()["error"] or ""),
          bad.stats()["error"])
    bad.stop()


def test_edge_worker(server):
    print("── CaptureWorker mode edge ──")
    state.update_control(hop_enabled=False, clahe_enabled=False,
                         dehaze_enabled=False, wb_enabled=False, yolo_enabled=True)
    frame = np.full((480, 640, 3), 100, np.uint8)

    rd = RemoteDetector("127.0.0.1", server.port, key=KEY, send_fps=20,
                        batas_putus_s=1.0)
    w = make_worker(rd)
    out = pump(w, frame)
    st = w.get_stats()
    check("Deteksi oleh server", w.detector == "server", w.detector)
    check("Kotak server digambar di frame lokal", not np.array_equal(out, frame))
    check("Baris performa menyebut server", st["device"].endswith("@server"), st["device"])

    server.stop()
    out = pump(w, frame, seconds=2.0)
    st = w.get_stats()
    check("Server mati → fallback model lokal", w.detector == "fallback", w.detector)
    check("Fallback menggambar hasil model lokal (bingkai merah)",
          tuple(out[2, 320]) == (0, 0, 255), str(tuple(out[2, 320])))
    check("Baris performa menyebut lokal + server putus",
          "lokal, server putus" in st["device"], st["device"])

    ok = server.start()
    pump(w, frame, seconds=2.5)
    check("Server hidup lagi → kembali ke server", ok and w.detector == "server", w.detector)
    rd.stop()

    rd2 = RemoteDetector("127.0.0.1", free_port(), key=KEY, batas_putus_s=0.5)
    w2 = make_worker(rd2, fallback="none", local_model=False)
    out = pump(w2, frame, seconds=1.0)
    check("kalau_putus = none → tanpa deteksi, video tetap jalan",
          w2.detector == "none" and np.array_equal(out, frame)
          and w2.get_stats()["device"].startswith("tanpa deteksi"), w2.detector)
    rd2.stop()


def test_preprocess_at_server(port):
    print("── preprocessing_di = server ──")
    calls = []
    eu = capture_mod.eu
    orig = eu.apply_white_balance
    eu.apply_white_balance = lambda f: (calls.append("wb"), f)[1]
    try:
        state.update_control(wb_enabled=True, yolo_enabled=True)
        frame = np.full((480, 640, 3), 100, np.uint8)
        rd = RemoteDetector("127.0.0.1", port, key=KEY, send_fps=20, batas_putus_s=1.0)
        w = make_worker(rd, preprocess_at="server")
        pump(w, frame)
        res = rd.latest()
        check("Laptop tidak mem-preprocess", calls == [], str(calls))
        check("Server yang mengerjakan wb",
              res is not None and res.applied == ["wb"], str(res and res.applied))
        rd.stop()
    finally:
        eu.apply_white_balance = orig
        state.update_control(wb_enabled=False)


def test_waypoint_gps(port):
    print("── Waypoint deteksi ──")
    state.mark_on_detect_enabled = True
    state.update_control(yolo_enabled=True)
    n0 = len(state.waypoints)
    rd = RemoteDetector("127.0.0.1", port, key=KEY, send_fps=20, batas_putus_s=1.0)
    w = make_worker(rd)
    frame = np.full((480, 640, 3), 100, np.uint8)

    state.set_gps(-6.9821, 110.4093, 0.0)       # posisi saat frame diambil
    w._process(frame)                            # frame terkirim di sini
    state.set_gps(-6.9900, 110.4200, 0.0)       # ROV sudah bergerak
    wait_for(lambda: len(state.waypoints) > n0, timeout=5)
    wp = state.waypoints[-1] if len(state.waypoints) > n0 else None
    check("Waypoint deteksi tercatat", wp is not None and wp.is_detect)
    check("Posisinya posisi saat frame diambil, bukan saat jawaban tiba",
          wp is not None and abs(wp.lat - (-6.9821)) < 1e-6,
          f"{wp and (wp.lat, wp.lon)}")
    rd.stop()


def main():
    port = free_port()
    server = Server(port)
    print(f"Menyalakan server deteksi tiruan di port {port}…")
    if not server.start():
        check("Server deteksi menyala", False)
    else:
        try:
            test_endpoints(port)
            test_not_server()
            test_remote_detector(port)
            test_edge_worker(server)
            test_preprocess_at_server(port)
            test_waypoint_gps(port)
        finally:
            server.stop()

    state.update_control(hop_enabled=True, yolo_enabled=True)
    passed = sum(1 for _, ok, _ in results if ok)
    print(f"\n{'='*52}\n{passed}/{len(results)} PASS")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
