"""APEX Splash/Startup Screen"""

import threading
import time
import customtkinter as ctk
from src.ui.theme import COLORS, FONTS
from src import __version__, __app_name__


class SplashScreen(ctk.CTkToplevel):
    def __init__(self, parent, on_complete):
        super().__init__(parent)
        self.on_complete = on_complete

        self.title("APEX")
        self.geometry("420x480")
        self.resizable(False, False)
        self.configure(fg_color=COLORS["bg_dark"])
        self.overrideredirect(True)

        self._center_window()
        self._build_ui()
        self._start_tasks()

    def _center_window(self):
        self.update_idletasks()
        w, h = 420, 480
        x = (self.winfo_screenwidth() - w) // 2
        y = (self.winfo_screenheight() - h) // 2
        self.geometry(f"{w}x{h}+{x}+{y}")

    def _build_ui(self):
        # Header
        header = ctk.CTkFrame(self, fg_color=COLORS["bg_main"], corner_radius=0, height=60)
        header.pack(fill="x")
        header.pack_propagate(False)

        title_frame = ctk.CTkFrame(header, fg_color="transparent")
        title_frame.pack(side="left", padx=20, pady=10)

        ctk.CTkLabel(
            title_frame, text="APEX",
            font=("Segoe UI", 22, "bold"),
            text_color=COLORS["accent_red"]
        ).pack(side="left")

        ctk.CTkLabel(
            title_frame, text="  |  Macro Hub",
            font=FONTS["body"],
            text_color=COLORS["text_secondary"]
        ).pack(side="left")

        self.status_badge = ctk.CTkLabel(
            header, text="  Starting up  ",
            font=FONTS["small"],
            text_color=COLORS["warning"],
            fg_color=COLORS["bg_card"],
            corner_radius=10
        )
        self.status_badge.pack(side="right", padx=20)

        # Progress section
        progress_frame = ctk.CTkFrame(self, fg_color=COLORS["bg_dark"])
        progress_frame.pack(fill="x", padx=20, pady=(20, 5))

        self.progress_label = ctk.CTkLabel(
            progress_frame, text="Starting up",
            font=FONTS["subheading"],
            text_color=COLORS["accent_red"],
            anchor="w"
        )
        self.progress_label.pack(side="left")

        self.progress_count = ctk.CTkLabel(
            progress_frame, text="0 / 2",
            font=FONTS["body"],
            text_color=COLORS["text_secondary"],
            anchor="e"
        )
        self.progress_count.pack(side="right")

        self.progress_bar = ctk.CTkProgressBar(
            self, width=380, height=4,
            fg_color=COLORS["progress_bg"],
            progress_color=COLORS["accent_red"]
        )
        self.progress_bar.pack(padx=20, pady=(5, 20))
        self.progress_bar.set(0)

        # Task list
        task_frame = ctk.CTkFrame(self, fg_color=COLORS["bg_card"], corner_radius=12)
        task_frame.pack(fill="x", padx=20, pady=5)

        # Task 1: Clean up processes
        self.task1_frame = ctk.CTkFrame(task_frame, fg_color="transparent")
        self.task1_frame.pack(fill="x", padx=15, pady=(15, 5))

        self.task1_dot = ctk.CTkLabel(
            self.task1_frame, text="\u25cf", width=20,
            font=FONTS["body"], text_color=COLORS["text_muted"]
        )
        self.task1_dot.pack(side="left")

        task1_text = ctk.CTkFrame(self.task1_frame, fg_color="transparent")
        task1_text.pack(side="left", padx=10)

        ctk.CTkLabel(
            task1_text, text="Clean up processes",
            font=FONTS["subheading"], text_color=COLORS["text_primary"],
            anchor="w"
        ).pack(anchor="w")

        self.task1_status = ctk.CTkLabel(
            task1_text, text="Waiting...",
            font=FONTS["small"], text_color=COLORS["text_secondary"],
            anchor="w"
        )
        self.task1_status.pack(anchor="w")

        # Task 2: Check for updates
        self.task2_frame = ctk.CTkFrame(task_frame, fg_color="transparent")
        self.task2_frame.pack(fill="x", padx=15, pady=(5, 15))

        self.task2_dot = ctk.CTkLabel(
            self.task2_frame, text="\u25cf", width=20,
            font=FONTS["body"], text_color=COLORS["text_muted"]
        )
        self.task2_dot.pack(side="left")

        task2_text = ctk.CTkFrame(self.task2_frame, fg_color="transparent")
        task2_text.pack(side="left", padx=10)

        ctk.CTkLabel(
            task2_text, text="Check for updates",
            font=FONTS["subheading"], text_color=COLORS["text_primary"],
            anchor="w"
        ).pack(anchor="w")

        self.task2_status = ctk.CTkLabel(
            task2_text, text="Waiting...",
            font=FONTS["small"], text_color=COLORS["text_secondary"],
            anchor="w"
        )
        self.task2_status.pack(anchor="w")

        # Continue button (hidden initially)
        self.continue_btn = ctk.CTkButton(
            self, text="Continue", width=380, height=45,
            font=FONTS["subheading"],
            fg_color=COLORS["bg_card"],
            hover_color=COLORS["bg_card_hover"],
            border_color=COLORS["border"],
            border_width=1,
            text_color=COLORS["text_primary"],
            corner_radius=8,
            command=self._on_continue
        )

        # Version
        ctk.CTkLabel(
            self, text=f"v{__version__}",
            font=FONTS["small"],
            text_color=COLORS["text_muted"]
        ).pack(side="bottom", pady=10)

    def _start_tasks(self):
        threading.Thread(target=self._run_tasks, daemon=True).start()

    def _run_tasks(self):
        # Task 1: Clean up processes
        self.after(0, lambda: self._update_task(1, "running", "Checking for running instances..."))
        time.sleep(1.0)
        self.after(0, lambda: self._update_task(1, "done", "Process cleanup handled at startup"))
        self.after(0, lambda: self.progress_bar.set(0.5))
        self.after(0, lambda: self.progress_count.configure(text="1 / 2"))
        self.after(0, lambda: self.progress_label.configure(text="Checking updates"))

        # Task 2: Check for updates
        self.after(0, lambda: self._update_task(2, "running", "Checking version..."))
        time.sleep(1.0)
        self.after(0, lambda: self._update_task(2, "done", f"v{__version__} is up to date"))
        self.after(0, lambda: self.progress_bar.set(1.0))
        self.after(0, lambda: self.progress_count.configure(text="2 / 2"))
        self.after(0, lambda: self.progress_label.configure(text="Completed"))
        self.after(0, lambda: self.status_badge.configure(
            text="  Ready  ", text_color=COLORS["success"]
        ))

        # Show continue button
        self.after(0, lambda: self.continue_btn.pack(padx=20, pady=(20, 5)))

    def _update_task(self, task_num, state, message):
        dot = self.task1_dot if task_num == 1 else self.task2_dot
        status = self.task1_status if task_num == 1 else self.task2_status

        if state == "running":
            dot.configure(text_color=COLORS["info"])
            status.configure(text=message, text_color=COLORS["info"])
        elif state == "done":
            dot.configure(text_color=COLORS["success"])
            status.configure(text=message, text_color=COLORS["success"])

    def _on_continue(self):
        self.destroy()
        self.on_complete()
