"""
Deteksi jarak jauh: laptop (mode edge) melempar frame ke PC server (mode
server), server menjalankan preprocessing + YOLO, lalu mengembalikan kotak.

Kenapa HTTP POST, bukan WebSocket: tidak butuh paket tambahan (requests
sudah ada), bisa diuji dengan curl, dan beberapa request paralel cukup untuk
menyembunyikan latensi jaringan. Satu request = satu frame JPEG.

Protokol
  POST /api/infer
    header  X-ROV-Key      kunci bersama ([server] kunci), boleh kosong
            X-Frame-Id     nomor frame dari edge
            X-Enhance      JSON {"order": [...], "hop_depth": n}
                           order kosong = server tidak melakukan preprocessing
    body    JPEG
    jawab   {"id", "w", "h", "boxes": [[x1,y1,x2,y2,conf,cls], ...],
             "names": {cls: nama}, "pre_ms", "infer_ms", "device", "applied"}
  GET /api/infer/status  → {"ok", "device", "model", "model_loaded", "error"}

Isi modul
  apply_enhancements()  pipeline preprocessing bersama (lokal dan server)
  load_model()          memuat YOLO di device yang diminta
  InferenceEngine       sisi server
  RemoteDetector        sisi edge: kirim frame, simpan hasil terbaru
  draw_boxes()          menggambar kotak hasil server di frame lokal
"""
import json
import logging
import os
import queue
import threading
import time
from dataclasses import dataclass, field

import cv2
import numpy as np

from . import enhancement_utils as eu

logger = logging.getLogger(__name__)

API_VERSION = 1


# ─── Pipeline preprocessing bersama ───────────────────────────────────────
_HOP_COEFFS = None


def hop_coeffs():
    global _HOP_COEFFS
    if _HOP_COEFFS is None:
        _HOP_COEFFS = eu.calculate_hop_coefficients()
    return _HOP_COEFFS


def apply_enhancement(method: str, frame: np.ndarray, hop_depth: int,
                      coeffs=None) -> np.ndarray:
    if method == "hop":
        rx, gx, bx = coeffs if coeffs is not None else hop_coeffs()
        return eu.apply_hop_enhancement(frame, hop_depth, rx, gx, bx)
    if method == "clahe":
        return eu.apply_clahe(frame)
    if method == "dehaze":
        return eu.dehaze_dcp(frame)
    if method == "wb":
        return eu.apply_white_balance(frame)
    return frame


def apply_enhancements(frame: np.ndarray, order, hop_depth: int,
                       coeffs=None) -> tuple[np.ndarray, list]:
    """Jalankan metode sesuai urutan. Metode yang error dilewati.
    Return (frame, daftar metode yang benar-benar dijalankan)."""
    out, applied = frame, []
    for method in order:
        try:
            out = apply_enhancement(method, out, hop_depth, coeffs)
            applied.append(method)
        except Exception as e:
            logger.debug(f"{method.upper()} error: {e}")
    return out, applied


# ─── Model ────────────────────────────────────────────────────────────────
def resolve_device(device: str) -> str:
    """'auto' → cuda:0 kalau ada GPU, selain itu cpu."""
    device = (device or "auto").strip().lower()
    if device != "auto":
        return device
    try:
        import torch
        return "cuda:0" if torch.cuda.is_available() else "cpu"
    except Exception:
        return "cpu"


def describe_device(device: str) -> str:
    if device.startswith("cuda"):
        try:
            import torch
            idx = int(device.split(":")[1]) if ":" in device else 0
            return f"{device} ({torch.cuda.get_device_name(idx)})"
        except Exception:
            return device
    return device


def load_model(path: str, device: str = "auto"):
    """Return (model, device_label). Melempar exception kalau gagal."""
    from ultralytics import YOLO
    # File model DULU, baru cek GPU: cek GPU menginisialisasi CUDA (1-2
    # detik), dan kalau file model salah, error-nya harus segera kelihatan.
    model = YOLO(path)
    dev = resolve_device(device)
    # Ultralytics baru memindahkan bobot ke GPU saat inferensi pertama.
    # Dipindah eksplisit supaya device-nya pasti dan bisa dilaporkan.
    if dev != "cpu":
        model.to(dev)
    return model, describe_device(dev)


class _StubModel:
    """Model tiruan untuk uji tanpa torch (env ROV_INFER_STUB=1).
    Selalu 'melihat' satu orang di tengah gambar."""
    names = {0: "person"}

    def __call__(self, frame, verbose=False):
        h, w = frame.shape[:2]
        return [_StubResult(w, h)]


class _StubResult:
    def __init__(self, w, h):
        self.boxes = _StubBoxes(np.array(
            [[w * 0.25, h * 0.25, w * 0.75, h * 0.75, 0.9, 0]], np.float32))
        self.names = _StubModel.names


class _StubBoxes:
    def __init__(self, data):
        self.data = data
        self.conf = data[:, 4]

    def __len__(self):
        return len(self.data)


def result_to_boxes(result) -> list:
    """Hasil Ultralytics → [[x1,y1,x2,y2,conf,cls], ...] (float, piksel)."""
    boxes = getattr(result, "boxes", None)
    if boxes is None or len(boxes) == 0:
        return []
    data = boxes.data
    if hasattr(data, "cpu"):
        data = data.cpu().numpy()
    return [[round(float(v), 2) for v in row[:6]] for row in np.asarray(data)]


# ─── Sisi server ──────────────────────────────────────────────────────────
SERVER_ENGINE = None    # diisi apps.py saat mode = server
class InferenceEngine:
    """Memegang model YOLO di PC server. Satu kunci karena satu GPU dipakai
    bergantian oleh request yang datang paralel."""

    def __init__(self, model_path: str, device: str = "auto"):
        self.model_path = model_path
        self.device_req = device
        self.device = "n/a"
        self.model = None
        self.names = {}
        self.error = None
        self._lock = threading.Lock()
        self.served = 0

    def load(self):
        try:
            if os.environ.get("ROV_INFER_STUB") == "1":
                self.model, self.device = _StubModel(), "stub"
            else:
                self.model, self.device = load_model(self.model_path, self.device_req)
            self.names = dict(getattr(self.model, "names", {}) or {})
            self.error = None
            self._warmup()
            logger.info(f"✅ Server deteksi siap: {self.model_path} di {self.device}")
        except Exception as e:
            self.model, self.error = None, str(e)
            logger.error(f"❌ Server deteksi gagal memuat model: {e}")

    def _warmup(self):
        """Inferensi pertama (inisialisasi CUDA, import torch untuk HOP)
        bisa makan beberapa detik. Dikerjakan saat start, bukan pada frame
        pertama dari edge."""
        t0 = time.perf_counter()
        dummy = np.zeros((480, 640, 3), np.uint8)
        try:
            frame, _ = apply_enhancements(dummy, ["hop", "clahe", "dehaze", "wb"], 1)
            self.model(frame, verbose=False)
        except Exception as e:
            logger.debug(f"warm-up: {e}")
        logger.info(f"Pemanasan model selesai ({(time.perf_counter() - t0):.1f} s)")

    def status(self) -> dict:
        return {
            "ok": self.model is not None,
            "api": API_VERSION,
            "device": self.device,
            "model": os.path.basename(self.model_path or ""),
            "model_loaded": self.model is not None,
            "error": self.error,
            "served": self.served,
        }

    def infer_jpeg(self, jpeg: bytes, order, hop_depth: int) -> dict:
        if self.model is None:
            raise RuntimeError(self.error or "model belum dimuat")
        arr = np.frombuffer(jpeg, np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frame is None:
            raise ValueError("JPEG tidak bisa di-decode")
        t0 = time.perf_counter()
        frame, applied = apply_enhancements(frame, order, hop_depth)
        t1 = time.perf_counter()
        with self._lock:
            results = self.model(np.ascontiguousarray(frame), verbose=False)
            self.served += 1
        t2 = time.perf_counter()
        h, w = frame.shape[:2]
        return {
            "w": w, "h": h,
            "boxes": result_to_boxes(results[0]),
            "names": {str(k): v for k, v in self.names.items()},
            "pre_ms": round((t1 - t0) * 1000, 1),
            "infer_ms": round((t2 - t1) * 1000, 1),
            "device": self.device,
            "applied": applied,
        }


# ─── Sisi edge ────────────────────────────────────────────────────────────
@dataclass
class RemoteResult:
    frame_id: int
    boxes: list            # dalam piksel gambar yang DIKIRIM (w × h)
    w: int
    h: int
    names: dict
    received_at: float
    rtt_ms: float
    infer_ms: float
    applied: list = field(default_factory=list)

    def max_conf(self) -> float:
        return max((b[4] for b in self.boxes), default=0.0)


class RemoteDetector:
    """
    Klien deteksi jarak jauh. submit() tidak pernah memblokir loop capture:
    frame di-encode lalu diantrekan; kalau semua slot sedang terpakai, frame
    itu dilewati (yang penting hasil terbaru, bukan semua frame).

    Sehat = ada jawaban sukses dalam `batas_putus_s` terakhir. Selama tidak
    sehat, frame tetap dikirim tapi jarang (1 per detik) sebagai probe supaya
    pulihnya server terdeteksi otomatis.
    """

    PROBE_INTERVAL_S = 1.0

    def __init__(self, host: str, port: int, key: str = "",
                 send_fps: float = 10.0, send_width: int = 640,
                 jpeg_quality: int = 75, parallel: int = 2,
                 batas_putus_s: float = 3.0, timeout_s: float = 5.0,
                 on_result=None):
        self.base = host if host.startswith("http") else f"http://{host}:{port}"
        self.base = self.base.rstrip("/")
        self.key = key or ""
        self.send_interval = 1.0 / send_fps if send_fps > 0 else 0.0
        self.send_width = int(send_width)
        self.jpeg_quality = int(jpeg_quality)
        self.parallel = max(1, int(parallel))
        self.batas_putus_s = float(batas_putus_s)
        self.timeout_s = float(timeout_s)
        self.on_result = on_result

        self._queue: queue.Queue = queue.Queue(maxsize=self.parallel)
        self._lock = threading.Lock()
        self._latest: RemoteResult | None = None
        self._last_ok = 0.0
        self._last_send = 0.0
        self._next_id = 0
        self._started_at = time.time()
        self._ever_ok = False
        self.last_error: str | None = None
        self.server_device = "?"
        self.rtt_ms = 0.0
        self.infer_ms = 0.0
        self._ok_times: list[float] = []
        self._stop = threading.Event()
        self._threads = [
            threading.Thread(target=self._worker, daemon=True,
                             name=f"RemoteDetector-{i}")
            for i in range(self.parallel)
        ]
        for t in self._threads:
            t.start()

    # ── status
    def is_healthy(self) -> bool:
        now = time.time()
        with self._lock:
            if (now - self._last_ok) < self.batas_putus_s:
                return True
            # Masa tenggang saat start: belum pernah ada jawaban, tapi belum
            # lewat batas_putus_s. Tanpa ini setiap sesi diawali kedipan ke
            # fallback lokal sebelum jawaban pertama tiba.
            return not self._ever_ok and (now - self._started_at) < self.batas_putus_s

    def latest(self, max_age_s: float | None = None) -> RemoteResult | None:
        max_age_s = self.batas_putus_s if max_age_s is None else max_age_s
        with self._lock:
            r = self._latest
        if r is None or (time.time() - r.received_at) > max_age_s:
            return None
        return r

    def stats(self) -> dict:
        now = time.time()
        with self._lock:
            self._ok_times = [t for t in self._ok_times if now - t < 2.0]
            return {
                "server": self.base,
                "healthy": ((now - self._last_ok) < self.batas_putus_s
                            or (not self._ever_ok
                                and (now - self._started_at) < self.batas_putus_s)),
                "ever_ok": self._ever_ok,
                "server_device": self.server_device,
                "rtt_ms": round(self.rtt_ms, 1),
                "infer_ms": round(self.infer_ms, 1),
                "fps": round(len(self._ok_times) / 2.0, 1),
                "error": self.last_error,
            }

    def stop(self):
        self._stop.set()

    # ── kirim
    def submit(self, frame: np.ndarray, order=(), hop_depth: int = 1,
               context=None) -> bool:
        """Antrekan frame kalau waktunya dan ada slot. Return True kalau
        frame diantrekan. `context` dikembalikan apa adanya ke on_result
        (dipakai untuk posisi GPS saat frame diambil)."""
        now = time.time()
        interval = self.send_interval if self.is_healthy() else self.PROBE_INTERVAL_S
        if now - self._last_send < interval or self._queue.full():
            return False
        jpeg = self._encode(frame)
        if jpeg is None:
            return False
        with self._lock:
            self._next_id += 1
            fid = self._next_id
        try:
            self._queue.put_nowait((fid, jpeg, list(order), int(hop_depth), context, now))
        except queue.Full:
            return False
        self._last_send = now
        return True

    def _encode(self, frame: np.ndarray) -> bytes | None:
        h, w = frame.shape[:2]
        if self.send_width and w > self.send_width:
            scale = self.send_width / w
            frame = cv2.resize(frame, (self.send_width, int(round(h * scale))),
                               interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", frame,
                               [cv2.IMWRITE_JPEG_QUALITY, self.jpeg_quality])
        return buf.tobytes() if ok else None

    def _worker(self):
        import requests
        session = requests.Session()
        while not self._stop.is_set():
            try:
                item = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            fid, jpeg, order, depth, context, t_sent = item
            try:
                r = session.post(
                    f"{self.base}/api/infer", data=jpeg, timeout=self.timeout_s,
                    headers={
                        "Content-Type": "image/jpeg",
                        "X-ROV-Key": self.key,
                        "X-Frame-Id": str(fid),
                        "X-Enhance": json.dumps({"order": order, "hop_depth": depth}),
                    })
                if r.status_code != 200:
                    raise RuntimeError(f"HTTP {r.status_code}: {r.text[:120]}")
                d = r.json()
            except Exception as e:
                msg = str(e)
                if "Max retries" in msg or "Connection" in msg:
                    msg = f"server tidak terjangkau ({self.base})"
                elif "timed out" in msg.lower():
                    msg = f"server tidak menjawab dalam {self.timeout_s:.0f} detik"
                with self._lock:
                    changed = msg != self.last_error
                    self.last_error = msg
                if changed:
                    logger.warning(f"Server deteksi: {msg}")
                continue

            now = time.time()
            res = RemoteResult(
                frame_id=fid, boxes=d.get("boxes", []),
                w=int(d.get("w", 0)), h=int(d.get("h", 0)),
                names=d.get("names", {}), received_at=now,
                rtt_ms=(now - t_sent) * 1000.0,
                infer_ms=float(d.get("infer_ms", 0.0)),
                applied=d.get("applied", []),
            )
            with self._lock:
                recovered = not ((now - self._last_ok) < self.batas_putus_s)
                # Jawaban yang datang terlambat (id lebih kecil) tidak boleh
                # menimpa hasil yang lebih baru.
                if self._latest is None or fid >= self._latest.frame_id:
                    self._latest = res
                self._last_ok = now
                self._ever_ok = True
                self.last_error = None
                self.server_device = d.get("device", "?")
                self.rtt_ms = (self.rtt_ms * 0.8 + res.rtt_ms * 0.2
                               if self.rtt_ms else res.rtt_ms)
                self.infer_ms = (self.infer_ms * 0.8 + res.infer_ms * 0.2
                                 if self.infer_ms else res.infer_ms)
                self._ok_times.append(now)
            if recovered:
                logger.info(f"✅ Server deteksi tersambung: {self.base} ({self.server_device})")
            if self.on_result is not None:
                try:
                    self.on_result(res, context)
                except Exception as e:
                    logger.debug(f"on_result error: {e}")


# ─── Gambar kotak ─────────────────────────────────────────────────────────
_BOX_COLOR = (0, 183, 245)      # kuning ROSAKU (BGR dari #f5b700)
_TEXT_COLOR = (78, 24, 4)       # navy ROSAKU (BGR dari #04184e)


def draw_boxes(frame: np.ndarray, res: RemoteResult) -> np.ndarray:
    """Gambar kotak hasil server di frame lokal (skala disesuaikan)."""
    if not res.boxes:
        return frame
    out = frame.copy()
    h, w = out.shape[:2]
    sx = w / res.w if res.w else 1.0
    sy = h / res.h if res.h else 1.0
    thick = max(2, int(round(min(w, h) / 360)))
    font_scale = max(0.5, min(w, h) / 900)
    for x1, y1, x2, y2, conf, cls in res.boxes:
        p1 = (int(x1 * sx), int(y1 * sy))
        p2 = (int(x2 * sx), int(y2 * sy))
        cv2.rectangle(out, p1, p2, _BOX_COLOR, thick)
        name = res.names.get(str(int(cls)), str(int(cls)))
        label = f"{name} {conf:.2f}"
        (tw, th), base = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX,
                                         font_scale, 1)
        ty = max(p1[1], th + base + 4)
        cv2.rectangle(out, (p1[0], ty - th - base - 4), (p1[0] + tw + 6, ty),
                      _BOX_COLOR, -1)
        cv2.putText(out, label, (p1[0] + 3, ty - base - 2),
                    cv2.FONT_HERSHEY_SIMPLEX, font_scale, _TEXT_COLOR, 1,
                    cv2.LINE_AA)
    return out
