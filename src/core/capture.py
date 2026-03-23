"""Screen capture module using MSS (cross-platform, no external binaries)"""

import numpy as np
import mss
import mss.tools
from PIL import Image


class ScreenCapture:
    def __init__(self):
        self._sct = None
        self._mode = "MSS"

    def start(self):
        self._sct = mss.mss()

    def stop(self):
        if self._sct:
            self._sct.close()
            self._sct = None

    def grab_region(self, x: int, y: int, w: int, h: int) -> np.ndarray:
        if not self._sct:
            self.start()
        monitor = {"left": x, "top": y, "width": w, "height": h}
        shot = self._sct.grab(monitor)
        return np.array(shot)[:, :, :3]  # RGB only, drop alpha

    def grab_full(self) -> np.ndarray:
        if not self._sct:
            self.start()
        monitor = self._sct.monitors[1]  # Primary monitor
        shot = self._sct.grab(monitor)
        return np.array(shot)[:, :, :3]

    def grab_pil(self, x: int, y: int, w: int, h: int) -> Image.Image:
        arr = self.grab_region(x, y, w, h)
        return Image.fromarray(arr[:, :, ::-1])  # BGR to RGB

    def screenshot_bytes(self) -> bytes:
        import io
        img = self.grab_pil(0, 0, *self.screen_size)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    @property
    def screen_size(self):
        if not self._sct:
            self.start()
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
