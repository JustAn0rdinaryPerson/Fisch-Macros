"""Screen capture module supporting MSS (cross-platform) and DXCAM (Windows GPU-accelerated)"""

import io
import numpy as np
import mss
import mss.tools
from PIL import Image

# DXCAM is optional — Windows-only, GPU-accelerated capture
try:
    import dxcam
    DXCAM_AVAILABLE = True
except ImportError:
    DXCAM_AVAILABLE = False


class ScreenCapture:
    def __init__(self):
        self._sct = None        # MSS instance
        self._dxcam = None      # DXCam instance
        self._mode = "MSS"

    def set_mode(self, mode: str):
        if mode == "DXCAM" and not DXCAM_AVAILABLE:
            print("DXCAM not available on this platform, falling back to MSS")
            self._mode = "MSS"
        else:
            # Stop current backend before switching
            self.stop()
            self._mode = mode

    @property
    def mode(self):
        return self._mode

    @property
    def dxcam_available(self):
        return DXCAM_AVAILABLE

    def start(self):
        if self._mode == "DXCAM" and DXCAM_AVAILABLE:
            self._start_dxcam()
        else:
            self._start_mss()

    def _start_mss(self):
        if not self._sct:
            self._sct = mss.mss()

    def _start_dxcam(self):
        if not self._dxcam:
            self._dxcam = dxcam.create(output_color="BGR")

    def stop(self):
        if self._sct:
            self._sct.close()
            self._sct = None
        if self._dxcam:
            try:
                self._dxcam.stop()
            except Exception:
                pass
            self._dxcam = None

    def grab_region(self, x: int, y: int, w: int, h: int) -> np.ndarray:
        if self._mode == "DXCAM" and DXCAM_AVAILABLE:
            return self._grab_region_dxcam(x, y, w, h)
        return self._grab_region_mss(x, y, w, h)

    def _grab_region_mss(self, x, y, w, h):
        if not self._sct:
            self._start_mss()
        monitor = {"left": x, "top": y, "width": w, "height": h}
        shot = self._sct.grab(monitor)
        return np.array(shot)[:, :, :3]  # Drop alpha

    def _grab_region_dxcam(self, x, y, w, h):
        if not self._dxcam:
            self._start_dxcam()
        frame = self._dxcam.grab(region=(x, y, x + w, y + h))
        if frame is None:
            # DXCAM can return None if no new frame; fall back to MSS
            return self._grab_region_mss(x, y, w, h)
        return frame

    def grab_full(self) -> np.ndarray:
        if self._mode == "DXCAM" and DXCAM_AVAILABLE:
            return self._grab_full_dxcam()
        return self._grab_full_mss()

    def _grab_full_mss(self):
        if not self._sct:
            self._start_mss()
        monitor = self._sct.monitors[1]
        shot = self._sct.grab(monitor)
        return np.array(shot)[:, :, :3]

    def _grab_full_dxcam(self):
        if not self._dxcam:
            self._start_dxcam()
        frame = self._dxcam.grab()
        if frame is None:
            return self._grab_full_mss()
        return frame

    def grab_pil(self, x: int, y: int, w: int, h: int) -> Image.Image:
        arr = self.grab_region(x, y, w, h)
        return Image.fromarray(arr[:, :, ::-1])  # BGR to RGB

    def screenshot_bytes(self) -> bytes:
        img = self.grab_pil(0, 0, *self.screen_size)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    @property
    def screen_size(self):
        if not self._sct:
            self._start_mss()
        mon = self._sct.monitors[1]
        return mon["width"], mon["height"]

    def find_color_in_region(self, x, y, w, h, target_rgb, tolerance=15):
        frame = self.grab_region(x, y, w, h)
        target = np.array(target_rgb[::-1], dtype=np.int16)  # BGR
        diff = np.abs(frame.astype(np.int16) - target)
        mask = np.all(diff <= tolerance, axis=2)
        points = np.argwhere(mask)
        if len(points) == 0:
            return None
        cy, cx = points.mean(axis=0).astype(int)
        return (x + cx, y + cy)

    def pixel_color_at(self, x: int, y: int):
        frame = self.grab_region(x, y, 1, 1)
        return tuple(frame[0, 0, ::-1])  # Return RGB
