"""Core fishing automation engine"""

import time
import threading
import logging
from enum import Enum

from pynput.mouse import Button, Controller as MouseController
from pynput.keyboard import Key, Controller as KeyboardController

logger = logging.getLogger("apex.fishing")


class FishingState(Enum):
    IDLE = "Idle"
    CASTING = "Casting"
    WAITING = "Waiting for Bite"
    SHAKING = "Shaking"
    REELING = "Reeling"
    CAUGHT = "Fish Caught"
    FAILED = "Failed"


class FishingEngine:
    def __init__(self, config, capture, webhook=None):
        self.config = config
        self.capture = capture
        self.webhook = webhook
        self.mouse = MouseController()
        self.kb = KeyboardController()

        self.state = FishingState.IDLE
        self.running = False
        self.loop_count = 0
        self._thread = None

        self._state_callbacks = []

    def on_state_change(self, callback):
        self._state_callbacks.append(callback)

    def _set_state(self, state: FishingState):
        self.state = state
        for cb in self._state_callbacks:
            try:
                cb(state)
            except Exception:
                pass

    def start(self):
        if self.running:
            return
        self.running = True
        self.loop_count = 0
        self._set_state(FishingState.IDLE)
        self._thread = threading.Thread(target=self._main_loop, daemon=True)
        self._thread.start()
        logger.info("Fishing engine started")

    def stop(self):
        self.running = False
        self._set_state(FishingState.IDLE)
        logger.info("Fishing engine stopped")

    def _main_loop(self):
        while self.running:
            try:
                self._cast()
                if not self.running:
                    break

                self._wait_for_bite()
                if not self.running:
                    break

                self._handle_shake()
                if not self.running:
                    break

                self._reel_fish()
                if not self.running:
                    break

                self.loop_count += 1
                self._post_catch()

            except Exception as e:
                logger.error(f"Fishing loop error: {e}")
                self._set_state(FishingState.FAILED)
                time.sleep(2)

    def _cast(self):
        self._set_state(FishingState.CASTING)
        cast_style = self.config.get("cast.style", "Normal")

        if cast_style == "Normal":
            self._normal_cast()
        elif cast_style == "Perfect":
            self._perfect_cast()
        else:
            self._normal_cast()

    def _normal_cast(self):
        seq = self.config.get("cast.normal_sequence", {})
        delay = seq.get("initial_delay", 1.25)
        hold = seq.get("hold_delay", 0.5)
        release = seq.get("release_delay", 1)

        time.sleep(delay)
        self.mouse.press(Button.left)
        time.sleep(hold)
        self.mouse.release(Button.left)
        time.sleep(release)

    def _perfect_cast(self):
        seq = self.config.get("cast.perfect_sequence", {})

        time.sleep(seq.get("delay_1", 0))
        self._scroll(-seq.get("zoom_out", 13))
        time.sleep(seq.get("delay_2", 0))
        self._scroll(seq.get("zoom_in", 6))
        time.sleep(max(seq.get("delay_3", 8) / 100, 0.01))
        self.mouse.move(0, seq.get("look_down", 2000))
        time.sleep(seq.get("delay_4", 0.2))
        self.mouse.move(0, -seq.get("look_up", 900))
        time.sleep(seq.get("delay_5", 0.2))

        self.mouse.press(Button.left)
        time.sleep(seq.get("hold_delay", 0))

        if seq.get("perfect_release", True):
            self._detect_perfect_release()

        self.mouse.release(Button.left)
        time.sleep(seq.get("delay_6", 0))
        self._scroll(seq.get("zoom_in_2", 5))
        time.sleep(seq.get("delay_7", 0))
        self.mouse.move(0, -seq.get("look_up_2", 2000))
        time.sleep(seq.get("delay_8", 0.2))

    def _detect_perfect_release(self):
        style = self.config.get("cast.perfect_cast.release_style", "Idiotproof")
        tolerance = self.config.get("cast.perfect_cast.green_color_tolerance", 15)
        timeout = self.config.get("cast.perfect_cast.fail_scan_timeout", 3)
        scan_fps = self.config.get("cast.perfect_cast.scan_fps", 150)

        scan_delay = 1.0 / max(scan_fps, 1)
        start_time = time.time()
        screen_w, screen_h = self.capture.screen_size

        bar_x = screen_w // 2 - 150
        bar_y = int(screen_h * 0.85)
        bar_w = 300
        bar_h = 30

        while self.running and (time.time() - start_time) < timeout:
            region = self.capture.grab_region(bar_x, bar_y, bar_w, bar_h)
            green_mask = (region[:, :, 1] > 100) & \
                         (region[:, :, 1] > region[:, :, 0] + tolerance) & \
                         (region[:, :, 1] > region[:, :, 2] + tolerance)

            if green_mask.any():
                white_tol = self.config.get("cast.perfect_cast.white_color_tolerance", 15)
                white_mask = (region[:, :, 0] > 240 - white_tol) & \
                             (region[:, :, 1] > 240 - white_tol) & \
                             (region[:, :, 2] > 240 - white_tol)

                if white_mask.any():
                    timing_offset = self.config.get("cast.perfect_cast.release_timing", 0)
                    if timing_offset != 0:
                        time.sleep(abs(timing_offset) / 1000)
                    return

            time.sleep(scan_delay)

    def _wait_for_bite(self):
        self._set_state(FishingState.WAITING)
        screen_w, screen_h = self.capture.screen_size

        excl_x = screen_w // 2 - 50
        excl_y = int(screen_h * 0.3)
        excl_w = 100
        excl_h = 100

        timeout = 30
        start = time.time()

        while self.running and (time.time() - start) < timeout:
            result = self.capture.find_color_in_region(
                excl_x, excl_y, excl_w, excl_h,
                (255, 50, 50), tolerance=40
            )
            if result:
                time.sleep(0.1)
                self.mouse.click(Button.left)
                return
            time.sleep(0.05)

        if self.running:
            logger.warning("Bite timeout - recasting")
            self._set_state(FishingState.FAILED)

    def _handle_shake(self):
        self._set_state(FishingState.SHAKING)
        style = self.config.get("shake.style", "Pixel")

        if style == "Disabled":
            return

        screen_w, screen_h = self.capture.screen_size
        shake_x = screen_w // 4
        shake_y = int(screen_h * 0.2)
        shake_w = screen_w // 2
        shake_h = int(screen_h * 0.5)

        opts = self.config.get("shake.pixel_options", {})
        click_count = opts.get("click_count", 1)
        color_tol = opts.get("color_tolerance", 0)
        scan_fps = opts.get("scan_fps", 150)
        fail_timeout = opts.get("fail_cast_timeout", 3)
        dup_timeout = opts.get("duplicate_circle_timeout", 0)

        scan_delay = 1.0 / max(scan_fps, 1)
        last_click_pos = None
        last_click_time = 0
        start = time.time()

        while self.running and (time.time() - start) < fail_timeout:
            result = self.capture.find_color_in_region(
                shake_x, shake_y, shake_w, shake_h,
                (255, 100, 100), tolerance=30 + color_tol
            )

            if result:
                cx, cy = result
                if last_click_pos and dup_timeout > 0:
                    dx = abs(cx - last_click_pos[0])
                    dy = abs(cy - last_click_pos[1])
                    if dx < 10 and dy < 10 and (time.time() - last_click_time) < dup_timeout:
                        time.sleep(scan_delay)
                        continue

                self.mouse.position = (cx, cy)
                for _ in range(click_count):
                    self.mouse.click(Button.left)
                    time.sleep(0.02)

                last_click_pos = (cx, cy)
                last_click_time = time.time()
                start = time.time()

            time.sleep(scan_delay)

    def _reel_fish(self):
        self._set_state(FishingState.REELING)
        track_style = self.config.get("fish.track_style", "Line")

        if track_style == "Disabled":
            time.sleep(3)
            return

        fish_settings = self.config.get("fish.fish_settings", {})
        kp = fish_settings.get("kp", 0.45)
        kd = fish_settings.get("kd", 0.05)
        control_mode = fish_settings.get("control_mode", "Steady")

        line_opts = self.config.get("fish.line_options", {})
        scan_fps = line_opts.get("scan_fps", 150)
        lost_timeout = line_opts.get("fish_lost_timeout", 3)
        bar_ratio = line_opts.get("bar_ratio_from_side", 0.6)

        scan_delay = 1.0 / max(scan_fps, 1)
        screen_w, screen_h = self.capture.screen_size

        bar_y = int(screen_h * 0.9)
        bar_x = int(screen_w * 0.3)
        bar_w = int(screen_w * 0.4)
        bar_h = 20

        prev_error = 0
        start = time.time()
        holding = False

        while self.running and (time.time() - start) < 60:
            region = self.capture.grab_region(bar_x, bar_y, bar_w, bar_h)

            fish_pos = self._find_fish_indicator(region, track_style)
            bar_center = bar_w / 2

            if fish_pos is None:
                check_done = self._check_catch_complete()
                if check_done:
                    break
                if (time.time() - start) > lost_timeout:
                    break
                time.sleep(scan_delay)
                continue

            start = time.time()
            error = fish_pos - bar_center
            derivative = error - prev_error
            output = kp * error + kd * derivative
            prev_error = error

            if control_mode == "Steady":
                if output > 0 and not holding:
                    self.mouse.press(Button.left)
                    holding = True
                elif output <= 0 and holding:
                    self.mouse.release(Button.left)
                    holding = False
            else:
                if output > 5:
                    self.mouse.click(Button.left)

            time.sleep(scan_delay)

        if holding:
            self.mouse.release(Button.left)

        self._set_state(FishingState.CAUGHT)

    def _find_fish_indicator(self, region, style):
        if style == "Line":
            col_means = region.mean(axis=0)
            bright = col_means.max(axis=1)
            candidates = (bright > 150).nonzero()[0]
            if len(candidates) > 0:
                return float(candidates.mean())
        elif style == "Color":
            colors = self.config.get("fish.color_options", {})
            arrow_color = colors.get("arrow", {}).get("color", "#840f47")
            r = int(arrow_color[1:3], 16)
            g = int(arrow_color[3:5], 16)
            b = int(arrow_color[5:7], 16)
            target = [b, g, r]
            diff = abs(region.astype(int) - target)
            mask = diff.sum(axis=2) < 60
            pts = mask.nonzero()
            if len(pts[1]) > 0:
                return float(pts[1].mean())
        return None

    def _check_catch_complete(self):
        screen_w, screen_h = self.capture.screen_size
        cx, cy = screen_w // 2, screen_h // 2
        region = self.capture.grab_region(cx - 100, cy - 50, 200, 100)
        bright = region.mean()
        return bright > 200

    def _post_catch(self):
        if self.webhook and self.config.get("discord.enabled"):
            loops_per = self.config.get("discord.loops_per_screenshot", 10)
            if self.loop_count % loops_per == 0:
                style = self.config.get("discord.message_style", "Screenshot")
                if style == "Screenshot":
                    img_bytes = self.capture.screenshot_bytes()
                    self.webhook.send_screenshot(
                        img_bytes, f"Loop #{self.loop_count} completed"
                    )
                else:
                    self.webhook.send_embed(
                        "Fishing Update",
                        f"Completed loop #{self.loop_count}",
                        fields=[
                            {"name": "Status", "value": "Running", "inline": True},
                            {"name": "Total Loops", "value": str(self.loop_count), "inline": True},
                        ],
                    )

        if self.config.get("auto_select_rod"):
            self._reequip_rod()

    def _reequip_rod(self):
        seq = self.config.get("auto_select_rod_sequence", {})
        rod_delay = seq.get("rod_delay", 1.25)
        bag_delay = seq.get("bag_delay", 0.5)

        rod_key = self.config.get("hotkeys.fishing_rod", "1")
        bag_key = self.config.get("hotkeys.equipment_bag", "2")

        self.kb.press(bag_key)
        self.kb.release(bag_key)
        time.sleep(bag_delay)
        self.kb.press(rod_key)
        self.kb.release(rod_key)
        time.sleep(rod_delay)

    def _scroll(self, amount):
        self.mouse.scroll(0, amount)

    @property
    def status_text(self):
        return f"{self.state.value} | Loop #{self.loop_count}"
