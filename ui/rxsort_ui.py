import random
import threading
import time
import sys
import os
from pathlib import Path
from tkinter import messagebox

import customtkinter as ctk
from PIL import Image

# Allow this file to be launched directly with:
#     python ui/rxsort_ui.py
# while system_controller.py remains in the project root.
_PROJECT_ROOT_FOR_IMPORTS = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT_FOR_IMPORTS) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT_FOR_IMPORTS))


# ==========================================================
# RXSORT TOUCHSCREEN CONFIGURATION
# ==========================================================

# Waveshare 7" HDMI LCD (C) native resolution
WINDOW_WIDTH = 1024
WINDOW_HEIGHT = 600

# Scale the original 800x480 UI proportions for 1024x600.
UI_SCALE = 1.20

# True = kiosk-style fullscreen on the touchscreen.
FULLSCREEN = True

from ui.system_controller import RxSortController, RxSortHardwareError
from config import REJECT_BIN, LABEL_TO_PILL_ID, EMPTY
from ui.pill_catalog import DEMO_PILLS
from ui.bin_assignment import next_available_bin

# Keep True while testing the UI without the real AI/hardware workflow.
DEMO_MODE = False


# ==========================================================
# PROJECT PATHS
# ==========================================================

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PILL_IMAGE_FOLDER = PROJECT_ROOT / "assets" / "pill_images"
LOGO_PATH = PROJECT_ROOT / "assets" / "rxsort_logo.png"


# ==========================================================
# COLORS
# ==========================================================

BACKGROUND = "#EDF4F8"
NAVY = "#12324A"
DARK_NAVY = "#0B2235"
BLUE = "#169BD5"
LIGHT_BLUE = "#DDF3FC"
TEAL = "#16B3A3"
LIGHT_TEAL = "#DCF7F3"
GREEN = "#22A55A"
LIGHT_GREEN = "#E2F7EA"
RED = "#D94A4A"
LIGHT_RED = "#FCE7E7"
WHITE = "#FFFFFF"
TEXT = "#182B3A"
MUTED = "#687A88"
CARD_BORDER = "#D8E3EA"


# ==========================================================
# DEMO PILL INFORMATION
# ==========================================================

# Catalog lives in ui/pill_catalog.py for easy photo/metadata updates.

# ==========================================================
# BIN TRACKING
# ==========================================================

pill_bin_assignments = {}
bin_contents = {}


def add_pill_to_bin(bin_number, pill_id, pill):
    if bin_number in bin_contents:
        bin_contents[bin_number]["count"] += 1
    else:
        bin_contents[bin_number] = {
            "pill_id": pill_id,
            "pill": pill,
            "count": 1,
        }


def get_bin_for_pill(pill_id):
    bin_number = next_available_bin(pill_id, pill_bin_assignments)
    if bin_number is not None:
        pill_bin_assignments[pill_id] = bin_number
    return bin_number


# ==========================================================
# MAIN APPLICATION
# ==========================================================

class RxSortUI(ctk.CTk):
    def __init__(self, supervised_demo=False, unsupervised_demo=False):
        super().__init__()
        self.supervised_demo = supervised_demo
        self.unsupervised_demo = unsupervised_demo
        self._demo_stop = threading.Event()
        self._closing = False
        self._restart_requested = False
        self._startup_confirmed = not (supervised_demo or unsupervised_demo)

        self.title("RxSort")
        self.geometry(f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}+0+0")
        self.configure(fg_color=BACKGROUND)
        self.resizable(False, False)

        if FULLSCREEN:
            self.attributes("-fullscreen", True)

        # Development / kiosk controls
        self.bind("<Escape>", self.exit_fullscreen)
        self.bind("<F11>", self.toggle_fullscreen)
        self.bind("<Control-q>", self.on_close)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

        self.current_pill = None
        self.current_pill_id = None
        self.current_bin = None
        self.current_pill_image = None

        self.scan_animation_running = False
        self.scan_dot_count = 0
        self.bin_detail_panel = None
        self._unloading_bins = False
        self.sort_destination_label = None

        # The controller is only initialized in REAL mode. Demo mode remains
        # fully usable without Raspberry Pi hardware connected.
        self.controller = None

        # Load the RxSort logo once and reuse it throughout the UI.
        self.load_brand_assets()

        if DEMO_MODE:
            self.show_home_screen()
        elif not self._startup_confirmed:
            self.show_startup_ready_screen()
        else:
            self.show_initializing_screen()
            self._after_active(100, self.start_real_system_initialization)

    # ======================================================
    # FULLSCREEN CONTROLS
    # ======================================================

    def exit_fullscreen(self, event=None):
        self.attributes("-fullscreen", False)
        self.geometry(f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}+0+0")

    def toggle_fullscreen(self, event=None):
        current = bool(self.attributes("-fullscreen"))
        self.attributes("-fullscreen", not current)

    # ======================================================
    # REAL SYSTEM INITIALIZATION / SHUTDOWN
    # ======================================================

    def _after_active(self, delay, callback):
        """Ignore stale UI callbacks once shutdown/restart has begun."""
        if not self._closing:
            self.after(delay, lambda: None if self._closing else callback())

    def show_startup_ready_screen(self):
        """Touchscreen replacement for the former terminal READY prompt."""
        self.clear_screen()
        self.create_header("System Startup", "PHYSICAL CHECK REQUIRED")
        card = ctk.CTkFrame(
            self, width=700, height=350, corner_radius=24, fg_color=WHITE,
            border_width=1, border_color=CARD_BORDER,
        )
        card.pack(expand=True, pady=(12, 16))
        card.pack_propagate(False)
        ctk.CTkLabel(
            card, text="Prepare RxSort", font=("Arial", 25, "bold"),
            text_color=TEXT,
        ).pack(pady=(20, 12))
        ctk.CTkLabel(
            card,
            text=("With motor power isolated:\n"
                  "Empty all bins and the imaging chamber.\n"
                  "Physically align bin 1 and verify the pusher is retracted.\n"
                  "Check guards and keep the motor power disconnect accessible.\n\n"
                  "Dedicated demonstration specimens only.\n"
                  "Restore motor power only when everything is clear."),
            font=("Arial", 15), text_color=MUTED, justify="center",
            wraplength=640,
        ).pack(pady=(0, 12))
        ctk.CTkButton(
            card, text="READY", width=230, height=48, corner_radius=10,
            font=("Arial", 17, "bold"), fg_color=BLUE,
            hover_color="#1189BC", command=self.confirm_startup_ready,
        ).pack(pady=6)
        ctk.CTkLabel(
            card, text="Tap READY only after completing the physical checks.",
            font=("Arial", 12), text_color=MUTED,
        ).pack(pady=(2, 6))

    def confirm_startup_ready(self):
        if self._closing or self._startup_confirmed:
            return
        self._startup_confirmed = True
        self.show_initializing_screen()
        self._after_active(100, self.start_real_system_initialization)

    def show_initializing_screen(self):
        self.clear_screen()
        self.create_header(
            "System Startup",
            "INITIALIZING",
        )

        card = ctk.CTkFrame(
            self,
            width=700,
            height=325,
            corner_radius=24,
            fg_color=WHITE,
            border_width=1,
            border_color=CARD_BORDER,
        )
        card.pack(expand=True, pady=(15, 20))
        card.pack_propagate(False)

        title = ctk.CTkLabel(
            card,
            text="Preparing RxSort",
            font=("Arial", 26, "bold"),
            text_color=TEXT,
        )
        title.pack(pady=(72, 12))

        self.system_status_label = ctk.CTkLabel(
            card,
            text="Loading hardware...",
            font=("Arial", 14),
            text_color=MUTED,
        )
        self.system_status_label.pack(pady=(0, 18))

        self.system_progress = ctk.CTkProgressBar(
            card,
            width=400,
            height=12,
            corner_radius=6,
            progress_color=TEAL,
            fg_color="#DCE7ED",
        )
        self.system_progress.pack()
        self.system_progress.set(0)

    def start_real_system_initialization(self):
        if self._closing or not self._startup_confirmed:
            return
        worker = threading.Thread(
            target=self.initialize_real_system,
            daemon=True,
        )
        self._hardware_worker = worker
        worker.start()

    def initialize_real_system(self):
        try:
            self.controller = RxSortController(supervised_demo=self.supervised_demo, unsupervised_demo=self.unsupervised_demo)
            self.controller.initialize(self.controller_startup_progress)
            self._after_active(0, self.show_home_screen)

        except Exception as error:
            self._after_active(
                0,
                lambda e=error: self.show_system_error_screen(
                    "RxSort could not initialize.",
                    str(e),
                ),
            )

    def controller_startup_progress(self, value, message):
        self._after_active(
            0,
            lambda v=value, m=message: self.update_startup_progress(v, m),
        )

    def update_startup_progress(self, value, message):
        try:
            self.system_progress.set(value)
            self.system_status_label.configure(text=message)
        except Exception:
            pass

    def show_system_error_screen(self, title_text, message_text):
        self.scan_animation_running = False
        self.clear_screen()
        self.create_header(
            "System Error",
            "ATTENTION",
        )

        card = ctk.CTkFrame(
            self,
            width=700,
            height=325,
            corner_radius=24,
            fg_color=WHITE,
            border_width=1,
            border_color=CARD_BORDER,
        )
        card.pack(expand=True, pady=(15, 20))
        card.pack_propagate(False)

        title = ctk.CTkLabel(
            card,
            text=title_text,
            font=("Arial", 24, "bold"),
            text_color=RED,
        )
        title.pack(pady=(55, 12))

        message = ctk.CTkLabel(
            card,
            text=message_text,
            font=("Arial", 13),
            text_color=MUTED,
            wraplength=580,
            justify="center",
        )
        message.pack(pady=(0, 20))

        retry = ctk.CTkButton(
            card,
            text="EXIT AND INSPECT" if (self.supervised_demo or self.unsupervised_demo) else "RETRY STARTUP",
            width=170,
            height=42,
            corner_radius=10,
            fg_color=BLUE,
            hover_color="#1189BC",
            command=self.retry_real_system,
        )
        retry.pack()

    def retry_real_system(self):
        if self.supervised_demo or self.unsupervised_demo:
            self.on_close()
            return
        if self.controller is not None:
            try:
                self.controller.shutdown(suppress_errors=True)
            except Exception:
                pass

        self.controller = None
        self.show_initializing_screen()
        self._after_active(100, self.start_real_system_initialization)

    def request_restart(self):
        """Restart the application, not the Raspberry Pi."""
        if self._closing or self._restart_requested:
            return
        if not messagebox.askyesno(
            "Restart RxSort?",
            "Restart the app in its current mode?\n\n"
            "The current scan will stop at a safe command boundary. "
            "Recorded bin assignments will be cleared.\n"
            "For motor demonstrations, empty and realign the hardware "
            "before confirming READY again.",
            parent=self, default="no",
        ):
            return
        if self._closing:
            return
        self._restart_requested = True
        self._closing = True
        self._demo_stop.set()
        self.clear_screen()
        self.create_header("Restarting RxSort", "STOPPING WORK")
        ctk.CTkLabel(
            self, text="Restarting application...", font=("Arial", 25, "bold"),
            text_color=TEXT,
        ).pack(pady=(65, 12))
        ctk.CTkLabel(
            self, text=("Waiting for active hardware commands to finish.\n"
                        "Keep clear of the mechanism.\n"
                        "Use the motor power disconnect if immediate intervention is needed."),
            font=("Arial", 15), text_color=MUTED, wraplength=670,
            justify="center",
        ).pack(pady=10)
        self.after(100, self._finish_restart)

    def _finish_restart(self):
        if not self._restart_requested:
            return
        worker = getattr(self, "_hardware_worker", None)
        if ((worker is not None and worker.is_alive())
                or (self.controller is not None and self.controller.busy)):
            self.after(200, self._finish_restart)
            return
        try:
            if self.controller is not None:
                self.controller.shutdown()
            # A new process image releases any remaining library state and
            # re-enters the touchscreen READY gate before motor initialization.
            argv = [sys.executable, "-m", "main"]
            if self.unsupervised_demo:
                argv.append("--unsupervised-demo")
            elif self.supervised_demo:
                argv.append("--supervised-demo")
            os.chdir(PROJECT_ROOT)
            os.execv(sys.executable, argv)
        except Exception as exc:
            self._restart_requested = False
            self._closing = False
            if self.controller is not None:
                self.controller.stop_demo()
            self.show_system_error_screen(
                "RxSort restart failed",
                str(exc) + "\nIsolate motor power and inspect before retrying.",
            )

    def on_close(self, event=None):
        if self._restart_requested:
            return
        self._closing = True
        self._demo_stop.set()
        if getattr(self, '_hardware_worker', None) is not None and self._hardware_worker.is_alive():
            self.after(200, self.on_close)
            return
        try:
            if self.controller is not None:
                self.controller.shutdown(suppress_errors=True)
        finally:
            self.destroy()

    # ======================================================
    # BRAND ASSETS
    # ======================================================

    def load_brand_assets(self):
        self.header_logo_image = None
        self.home_logo_image = None

        if not LOGO_PATH.exists():
            print(f"RxSort logo not found: {LOGO_PATH}")
            return

        try:
            logo_image = Image.open(LOGO_PATH).convert("RGBA")

            # Small logo displayed in the header on every screen.
            self.header_logo_image = ctk.CTkImage(
                light_image=logo_image,
                dark_image=logo_image,
                size=(38, 38),
            )

            # Larger transparent logo displayed on the home screen.
            self.home_logo_image = ctk.CTkImage(
                light_image=logo_image,
                dark_image=logo_image,
                size=(120, 120),
            )

            print("RxSort logo loaded successfully.")

        except Exception as error:
            print(f"Could not load RxSort logo: {error}")

    # ======================================================
    # HELPERS
    # ======================================================

    def clear_screen(self):
        self.scan_animation_running = False
        self.current_pill_image = None
        self.bin_detail_panel = None
        self.sort_destination_label = None

        for widget in self.winfo_children():
            widget.destroy()

    def create_header(self, title, subtitle=""):
        header = ctk.CTkFrame(
            self,
            height=78,
            corner_radius=0,
            fg_color=NAVY,
        )
        header.pack(fill="x")
        header.pack_propagate(False)

        # Small RxSort logo stays visible on every screen.
        if self.header_logo_image is not None:
            logo_icon = ctk.CTkLabel(
                header,
                image=self.header_logo_image,
                text="",
                fg_color="transparent",
            )
            logo_icon.place(x=20, y=19)
            brand_x = 64
        else:
            brand_x = 28

        logo = ctk.CTkLabel(
            header,
            text="RxSort",
            font=("Arial", 27, "bold"),
            text_color=WHITE,
        )
        logo.place(x=brand_x, y=13)

        page_title = ctk.CTkLabel(
            header,
            text=title,
            font=("Arial", 15, "bold"),
            text_color="#CDEAF7",
        )
        page_title.place(x=brand_x + 1, y=47)

        if subtitle:
            subtitle_label = ctk.CTkLabel(
                header,
                text=subtitle,
                font=("Arial", 12, "bold"),
                text_color="#A9C2D2",
            )
            subtitle_label.place(relx=0.81, rely=0.50, anchor="e")

        # Every screen shares this header, including startup, errors, scanning,
        # motion, and unloading. Small but still comfortable for touch input.
        restart_button = ctk.CTkButton(
            header, text="RESTART", width=108, height=34, corner_radius=8,
            font=("Arial", 12, "bold"), fg_color=NAVY,
            border_width=1, border_color="#7897AA", text_color="#CDEAF7",
            hover_color="#254B63", command=self.request_restart,
            state="disabled" if self._restart_requested else "normal",
        )
        restart_button.place(relx=0.98, rely=0.50, anchor="e")

    # ======================================================
    # HOME SCREEN
    # ======================================================

    def show_home_screen(self):
        self.clear_screen()
        self.create_header(
            "Medication Identification & Sorting",
            "UNSUPERVISED DEMO" if self.unsupervised_demo else ("SUPERVISED DEMO" if self.supervised_demo else "MOTOR-FREE VALIDATION"),
        )

        hero = ctk.CTkFrame(
            self,
            width=710,
            height=325,
            corner_radius=24,
            fg_color=WHITE,
            border_width=1,
            border_color=CARD_BORDER,
        )
        hero.pack(expand=True, pady=(15, 20))
        hero.pack_propagate(False)

        # Main RxSort logo. The source PNG has transparency, so place it
        # directly on the white hero card with no colored frame behind it.
        if self.home_logo_image is not None:
            home_logo = ctk.CTkLabel(
                hero,
                image=self.home_logo_image,
                text="",
                fg_color="transparent",
            )
            home_logo.pack(pady=(18, 4))
        else:
            home_logo = ctk.CTkLabel(
                hero,
                text="RxSort",
                font=("Arial", 34, "bold"),
                text_color=BLUE,
                fg_color="transparent",
            )
            home_logo.pack(pady=(30, 12))

        title = ctk.CTkLabel(
            hero,
            text="Smart Medication Sorting",
            font=("Arial", 25, "bold"),
            text_color=TEXT,
        )
        title.pack(pady=(4, 4))

        message = ctk.CTkLabel(
            hero,
            text=(
                "Identify and sort medications using "
                "dual-camera AI recognition."
            ),
            font=("Arial", 15),
            text_color=MUTED,
        )
        message.pack(pady=(0, 22))

        start_button = ctk.CTkButton(
            hero,
            text="START SORTING" if (self.unsupervised_demo or self.supervised_demo) else "START SCAN",
            width=260,
            height=53,
            corner_radius=12,
            font=("Arial", 17, "bold"),
            fg_color=BLUE,
            hover_color="#1189BC",
            command=self.show_insert_screen,
        )
        start_button.pack()

    # ======================================================
    # INSERT SCREEN
    # ======================================================


    def show_insert_screen(self):
        self.clear_screen()
        self.create_header(
            "Ready for Medication",
            "WAITING FOR PILL",
        )

        card = ctk.CTkFrame(
            self,
            width=700,
            height=325,
            corner_radius=24,
            fg_color=WHITE,
            border_width=1,
            border_color=CARD_BORDER,
        )
        card.pack(expand=True, pady=(15, 20))
        card.pack_propagate(False)

        status = ctk.CTkLabel(
            card,
            text="●  CHAMBER READY",
            font=("Arial", 13, "bold"),
            text_color=TEAL,
            fg_color=LIGHT_TEAL,
            corner_radius=12,
            width=160,
            height=30,
        )
        status.pack(pady=(30, 20))

        title = ctk.CTkLabel(
            card,
            text="Insert One Pill",
            font=("Arial", 27, "bold"),
            text_color=TEXT,
        )
        title.pack()

        instructions = ctk.CTkLabel(
            card,
            text=(
                "Place a single pill inside the imaging chamber.\n"
                "Make sure the pill is fully visible before scanning."
            ),
            font=("Arial", 15),
            text_color=MUTED,
            justify="center",
        )
        instructions.pack(pady=(8, 25))

        scan_button = ctk.CTkButton(
            card,
            text="SCAN PILL",
            width=230,
            height=50,
            corner_radius=12,
            font=("Arial", 17, "bold"),
            fg_color=BLUE,
            hover_color="#1189BC",
            command=self.start_scan,
        )
        scan_button.pack()

        done_button = ctk.CTkButton(
            card,
            text="Return Home",
            width=120,
            height=32,
            fg_color="transparent",
            text_color=MUTED,
            hover_color="#E7EFF4",
            command=self.show_home_screen,
        )
        done_button.pack(pady=(12, 0))

    # ======================================================
    # SCANNING
    # ======================================================

    def start_scan(self):
        if self._closing or (getattr(self, '_hardware_worker', None) is not None and self._hardware_worker.is_alive()):
            return
        self._demo_stop.clear()
        self.show_scanning_screen()
        worker = threading.Thread(
            target=self.run_scan_process,
            daemon=True,
        )
        self._hardware_worker = worker
        worker.start()

    def show_scanning_screen(self):
        self.clear_screen()
        self.create_header(
            "Analyzing Medication",
            "AI ACTIVE",
        )

        card = ctk.CTkFrame(
            self,
            width=700,
            height=325,
            corner_radius=24,
            fg_color=WHITE,
            border_width=1,
            border_color=CARD_BORDER,
        )
        card.pack(expand=True, pady=(15, 20))
        card.pack_propagate(False)

        scan_circle = ctk.CTkFrame(
            card,
            width=92,
            height=92,
            corner_radius=46,
            fg_color=LIGHT_BLUE,
        )
        scan_circle.pack(pady=(30, 15))
        scan_circle.pack_propagate(False)

        scan_icon = ctk.CTkLabel(
            scan_circle,
            text="◎",
            font=("Arial", 46, "bold"),
            text_color=BLUE,
        )
        scan_icon.place(relx=0.5, rely=0.5, anchor="center")

        self.scan_status_label = ctk.CTkLabel(
            card,
            text="Scanning pill",
            font=("Arial", 24, "bold"),
            text_color=TEXT,
        )
        self.scan_status_label.pack()

        self.scan_subtitle_label = ctk.CTkLabel(
            card,
            text="Activating imaging system...",
            font=("Arial", 14),
            text_color=MUTED,
        )
        self.scan_subtitle_label.pack(pady=(5, 17))

        self.scan_progress = ctk.CTkProgressBar(
            card,
            width=400,
            height=12,
            corner_radius=6,
            progress_color=TEAL,
            fg_color="#DCE7ED",
        )
        self.scan_progress.pack()
        self.scan_progress.set(0)

        self.scan_animation_running = True
        self.scan_dot_count = 0
        self.animate_scanning_dots()

        # Demo mode uses the original smooth timed animation. In real mode
        # the controller moves this bar only when each physical stage finishes.
        if DEMO_MODE:
            self.animate_progress()

    def animate_scanning_dots(self):
        if not self.scan_animation_running:
            return

        self.scan_dot_count = (self.scan_dot_count + 1) % 4
        dots = "." * self.scan_dot_count

        try:
            self.scan_status_label.configure(text=f"Scanning pill{dots}")
        except Exception:
            return

        self._after_active(400, self.animate_scanning_dots)

    def animate_progress(self):
        if not self.scan_animation_running:
            return

        try:
            current = self.scan_progress.get()
        except Exception:
            return

        if current < 0.25:
            status_text = "Activating imaging lights..."
        elif current < 0.50:
            status_text = "Capturing top and bottom images..."
        elif current < 0.75:
            status_text = "Running AI identification..."
        else:
            status_text = "Comparing medication results..."

        try:
            self.scan_subtitle_label.configure(text=status_text)
            self.scan_progress.set(min(current + 0.025, 0.95))
        except Exception:
            return

        self._after_active(100, self.animate_progress)

    # ======================================================
    # DEMO / REAL SCAN PROCESS
    # ======================================================

    def run_scan_process(self):
        if DEMO_MODE:
            time.sleep(4)

            successful = random.random() < 0.90

            if successful:
                pill_id = random.choice(list(DEMO_PILLS.keys()))
                pill = DEMO_PILLS[pill_id]
                bin_number = get_bin_for_pill(pill_id)

                if bin_number is None:
                    self._after_active(0, self.show_carousel_full_screen)
                    return

                self.current_pill_id = pill_id
                self.current_pill = pill
                self.current_bin = bin_number

                add_pill_to_bin(
                    bin_number,
                    pill_id,
                    pill,
                )

                self._after_active(
                    0,
                    lambda: self.show_sorting_screen(
                        pill,
                        bin_number,
                    ),
                )
            else:
                self._after_active(0, self.show_reject_sorting_screen)

            return

        # ==================================================
        # REAL RXSORT WORKFLOW
        # ==================================================
        if self.controller is None or not self.controller.initialized:
            self._after_active(
                0,
                lambda: self.show_system_error_screen(
                    "RxSort is not ready.",
                    "The hardware controller has not finished initializing.",
                ),
            )
            return

        if self.unsupervised_demo:
            self.run_unsupervised_scan()
            return

        try:
            result = self.controller.scan_and_identify(
                self.real_scan_progress,
            )

            decision = result.get("decision")

            if decision == "EMPTY":
                self._after_active(0, self.show_no_pill_screen)
                return

            if decision == "REVIEW":
                self._after_active(0, lambda r=result: self.show_validation_result(
                    "Manual review required", r["reason"]))
                return
            if decision != "IDENTIFIED":
                raise RxSortHardwareError(f"Unexpected decision: {decision}")
            pill_id = result["pill_id"]
            pill = self.controller.get_pill_info(pill_id, result.get("label", ""))
            if self.supervised_demo:
                self._after_active(0, lambda p=pill, r=result: self.show_demo_confirmation(p, r))
            else:
                self._after_active(0, lambda p=pill, r=result: self.show_motor_free_candidate(p, r))

        except Exception as error:
            self._after_active(
                0,
                lambda e=error: self.show_system_error_screen(
                    "Sorting cycle stopped.",
                    str(e),
                ),
            )


    def run_unsupervised_scan(self):
        # Exactly one cycle per SCAN PILL press. No polling or auto-restart.
        try:
            result = self.controller.unsupervised_cycle(
                self._demo_stop.is_set,
                self.unsupervised_progress,
                self.unsupervised_route,
            )
            self._after_active(0, lambda r=result: self.finish_unsupervised_scan(r))
        except Exception as exc:
            self.controller.stop_demo()
            self._after_active(0, lambda e=exc: self.finish_unsupervised_scan(
                {"status": "FAULT", "message": str(e)}))

    def unsupervised_progress(self, value, message):
        self._after_active(0, lambda m=message: self.update_unsupervised_progress(m))

    def update_unsupervised_progress(self, message):
        if self._closing:
            return
        if self.sort_destination_label is not None:
            self.update_real_sort_status(message)
        else:
            # Preserve the scanning screen and its animation during the second capture.
            progress = 0.7 if "second capture" in message else 0.25
            self.update_real_scan_progress(progress, message)

    def unsupervised_route(self, route):
        self._after_active(0, lambda r=route: self.show_unsupervised_routing(r))

    def show_unsupervised_routing(self, route):
        if self._closing:
            return
        pill = self.controller.get_pill_info(route["pill_id"], route["label"])
        self.show_sorting_screen(pill, route["bin"], auto_complete=False)

    def finish_unsupervised_scan(self, result):
        if self._closing:
            return
        status = result["status"]
        if status == "COMPLETE":
            pill_id, bin_number = result["pill_id"], result["bin"]
            pill = self.controller.get_pill_info(pill_id, result["label"])
            pill_bin_assignments[pill_id] = bin_number
            add_pill_to_bin(bin_number, pill_id, pill)
            self.current_pill_id = pill_id
            self.show_success_screen(pill, bin_number)
        elif status == "WAITING" and result.get("empty_confirmed_by_ai"):
            self.show_no_pill_screen()
        elif status in ("WAITING", "REVIEW", "STOPPED"):
            self.show_validation_result(
                "No sorting performed", result["message"],
                allow_eject=self.controller.reject_pending and not self.controller.motion_fault,
            )
        else:
            self.controller.stop_demo()
            self.show_system_error_screen(
                "Sorting cycle stopped",
                result["message"] + "\nIsolate motor power and inspect before restarting.",
            )


    def show_validation_result(self, title, message, allow_eject=False):
        self.scan_animation_running = False
        self.clear_screen()
        self.create_header("Validation", "NO MOVEMENT")
        ctk.CTkLabel(self, text=title, font=("Arial", 24, "bold")).pack(pady=(22, 8))
        ctk.CTkLabel(self, text=message, wraplength=650, font=("Arial", 16)).pack(pady=10)
        if allow_eject and self.unsupervised_demo:
            ctk.CTkLabel(
                self, text="If one specimen is visibly present, keep clear and tap EJECT PILL.",
                wraplength=650, text_color=MUTED,
            ).pack(pady=5)
            ctk.CTkButton(
                self, text="EJECT PILL  -  BIN 10", width=240, height=48,
                fg_color=RED, hover_color="#A83232", command=self.start_reject_ejection,
            ).pack(pady=8)
        ctk.CTkButton(self, text="RESCAN", width=200, height=38,
                      command=self.show_insert_screen).pack(pady=5)
        ctk.CTkButton(self, text="RETURN HOME", width=200, height=38,
                      command=self.show_home_screen).pack(pady=5)

    def start_reject_ejection(self):
        worker = getattr(self, "_hardware_worker", None)
        if (self._closing or not self.unsupervised_demo or self.controller is None
                or self.controller.busy or self.controller.motion_fault
                or not self.controller.reject_pending
                or (worker is not None and worker.is_alive())):
            return
        self.show_reject_sorting_screen(auto_complete=False)
        self._demo_worker(
            lambda: self.controller.eject_uncertain_specimen(
                self._demo_stop.is_set, self.unsupervised_progress),
            self.finish_reject_ejection,
        )

    def finish_reject_ejection(self, result):
        if self._closing:
            return
        if result["status"] == "REJECTED":
            add_pill_to_bin(REJECT_BIN, None, {"name": "Unidentified specimen"})
            self.current_pill = None
            self.current_pill_id = None
            self.current_bin = None
            self.show_reject_screen()
        elif result["status"] == "STOPPED":
            self.show_validation_result("Ejection stopped", result["message"])
        else:
            self.controller.stop_demo()
            self.show_system_error_screen(
                "Ejection stopped", result["message"] +
                "\nIsolate motor power and inspect before restarting.",
            )


    def show_motor_free_candidate(self, pill, result):
        self.scan_animation_running = False
        self.current_pill = pill
        self.current_pill_id = result["pill_id"]
        self.current_bin = None
        self.clear_screen()
        self.create_header("Identification candidate", "MOTOR-FREE VALIDATION")
        ctk.CTkLabel(self, text=pill["name"], wraplength=760, font=("Arial", 23, "bold")).pack(pady=(20, 6))
        ctk.CTkLabel(self, text=f"{pill['strength']}  |  Top: {result['top']['confidence']:.1%}  |  Bottom: {result['bottom']['confidence']:.1%}").pack(pady=5)
        ctk.CTkLabel(self, text="Reference catalog information only. Remove specimen manually.").pack(pady=8)
        ctk.CTkButton(self, text="MORE INFO", command=lambda: self.show_more_info_screen(
            back=lambda: self.show_motor_free_candidate(pill, result))).pack(pady=8)
        ctk.CTkButton(self, text="SCAN NEXT", command=self.show_insert_screen).pack(pady=8)
        ctk.CTkButton(self, text="DONE", command=self.show_home_screen).pack(pady=8)

    def show_demo_confirmation(self, pill, result):
        self.scan_animation_running = False
        self.clear_screen()
        self.create_header("Identification candidate", "SUPERVISED DEMO")
        label = result["label"]
        bin_number = self.controller.preview_demo_bin(result["pill_id"])
        if bin_number is None:
            self.controller.cancel_candidate()
            self.show_carousel_full_screen()
            return
        ctk.CTkLabel(self, text=label, wraplength=760, font=("Arial", 23, "bold")).pack(pady=(15, 5))
        ctk.CTkLabel(self, text=f"Top: {result['top']['confidence']:.1%}  |  Bottom: {result['bottom']['confidence']:.1%}  |  Bin {bin_number}").pack(pady=5)
        ctk.CTkLabel(self, text="Select the known specimen from its labeled source. Keep hands clear.\nDedicated test specimens only; never consume sorted pills.", wraplength=760).pack(pady=5)
        choices = [x for x in LABEL_TO_PILL_ID if x != EMPTY]
        selection = ctk.StringVar(value="Select known specimen")
        ctk.CTkOptionMenu(self, values=choices, variable=selection, width=460).pack(pady=8)
        def confirm():
            if selection.get() != label:
                self.controller.cancel_candidate()
                self.show_validation_result("Manual review required", "Known specimen and AI candidate do not match. Remove or reposition and rescan.")
                return
            self.clear_screen()
            self.create_header("Positioning carousel", "SUPERVISED DEMO")
            ctk.CTkLabel(self, text=f"Moving to bin {bin_number}. Keep clear.").pack(pady=30)
            self._demo_worker(lambda: self.controller.position_demo_bin(label),
                              lambda actual_bin: self.show_demo_alignment(pill, result, actual_bin))
        ctk.CTkButton(self, text="CONFIRM & POSITION", command=confirm).pack(pady=7)
        def details():
            self.current_pill = pill
            self.current_pill_id = result["pill_id"]
            self.current_bin = None
            self.show_more_info_screen(back=lambda: self.show_demo_confirmation(pill, result))
        ctk.CTkButton(self, text="MORE INFO", command=details).pack(pady=5)
        def cancel():
            self.controller.cancel_candidate()
            self.show_insert_screen()
        ctk.CTkButton(self, text="CANCEL / RESCAN", command=cancel).pack(pady=7)

    def _demo_worker(self, action, success):
        def work():
            try:
                value = action()
                self._after_active(0, lambda v=value: success(v))
            except Exception as exc:
                self.controller.stop_demo()
                self._after_active(0, lambda e=exc: self.show_system_error_screen(
                    "Demonstration stopped", str(e) + "\nIsolate motor power and inspect before restarting."))
        self._hardware_worker = threading.Thread(target=work, daemon=True)
        self._hardware_worker.start()

    def show_demo_alignment(self, pill, result, bin_number):
        self.clear_screen()
        self.create_header("Verify carousel alignment", "SUPERVISED DEMO")
        ctk.CTkLabel(self, text=f"Destination: bin {bin_number}", font=("Arial", 25, "bold")).pack(pady=20)
        ctk.CTkLabel(self, text="Visually verify the correct bin is aligned, the specimen is still in the chamber,\nand the mechanism is clear. Do not reach into powered machinery.", wraplength=760).pack(pady=12)
        def push():
            self.show_sorting_screen(pill, bin_number, auto_complete=False)
            self._demo_worker(self.controller.push_demo_specimen,
                              lambda _: self.show_demo_drop(pill, result, bin_number))
        ctk.CTkButton(self, text="ALIGNED — PUSH SPECIMEN", command=push).pack(pady=12)
        ctk.CTkButton(self, text="NOT ALIGNED — STOP", command=self.stop_supervised_demo).pack(pady=6)

    def stop_supervised_demo(self):
        self.controller.stop_demo()
        self.show_system_error_screen("Demonstration stopped", "Isolate motor power. Inspect the mechanism, empty bins and align bin 1 before restarting.")

    def show_demo_drop(self, pill, result, bin_number):
        self.clear_screen()
        self.create_header("Verify specimen delivery", "SUPERVISED DEMO")
        ctk.CTkLabel(self, text=f"Did the specimen reach bin {bin_number}?", font=("Arial", 24, "bold")).pack(pady=25)
        ctk.CTkLabel(self, text="Confirm actual delivery and full pusher retraction visually.").pack(pady=15)
        def finish():
            confirmed_bin = self.controller.confirm_demo_drop()
            if confirmed_bin != bin_number:
                self.stop_supervised_demo()
                return
            pill_id = result["pill_id"]
            pill_bin_assignments[pill_id] = bin_number
            self.current_pill_id = pill_id
            add_pill_to_bin(bin_number, pill_id, pill)
            self.show_success_screen(pill, bin_number)
        ctk.CTkButton(self, text="CONFIRM DROP & RETRACTION", command=finish).pack(pady=12)
        ctk.CTkButton(self, text="NOT VERIFIED — STOP", command=self.stop_supervised_demo).pack(pady=7)

    def real_scan_progress(self, value, message):
        self._after_active(
            0,
            lambda v=value, m=message: self.update_real_scan_progress(v, m),
        )

    def update_real_scan_progress(self, value, message):
        try:
            self.scan_progress.set(value)
            self.scan_subtitle_label.configure(text=message)
        except Exception:
            pass

    def real_sort_progress(self, value, message):
        self._after_active(
            0,
            lambda m=message: self.update_real_sort_status(m),
        )

    def update_real_sort_status(self, message):
        try:
            if self.sort_destination_label is not None:
                self.sort_destination_label.configure(text=message)
        except Exception:
            pass

    def show_no_pill_screen(self):
        self.scan_animation_running = False
        self.clear_screen()
        self.create_header(
            "No Pill Detected",
            "WAITING",
        )

        card = ctk.CTkFrame(
            self,
            width=700,
            height=325,
            corner_radius=24,
            fg_color=WHITE,
            border_width=1,
            border_color=CARD_BORDER,
        )
        card.pack(expand=True, pady=(15, 20))
        card.pack_propagate(False)

        title = ctk.CTkLabel(
            card,
            text="No Pill Detected",
            font=("Arial", 25, "bold"),
            text_color=TEXT,
        )
        title.pack(pady=(65, 10))

        message = ctk.CTkLabel(
            card,
            text=(
                "Place one pill in the imaging chamber, then try the scan again."
            ),
            font=("Arial", 15),
            text_color=MUTED,
            wraplength=560,
            justify="center",
        )
        message.pack(pady=(0, 22))

        retry = ctk.CTkButton(
            card,
            text="TRY AGAIN",
            width=160,
            height=44,
            corner_radius=10,
            fg_color=BLUE,
            hover_color="#1189BC",
            command=self.show_insert_screen,
        )
        retry.pack()

    # ======================================================
    # SORTING SCREEN
    # ======================================================

    def show_sorting_screen(self, pill, bin_number, auto_complete=True):
        self.scan_animation_running = False
        self.clear_screen()
        self.create_header(
            "Medication Identified",
            "SORTING",
        )

        card = ctk.CTkFrame(
            self,
            width=700,
            height=325,
            corner_radius=24,
            fg_color=WHITE,
            border_width=1,
            border_color=CARD_BORDER,
        )
        card.pack(expand=True, pady=(15, 20))
        card.pack_propagate(False)

        badge = ctk.CTkLabel(
            card,
            text="✓  IDENTIFIED",
            width=130,
            height=30,
            corner_radius=12,
            fg_color=LIGHT_GREEN,
            text_color=GREEN,
            font=("Arial", 13, "bold"),
        )
        badge.pack(pady=(22, 9))

        name = ctk.CTkLabel(
            card,
            text=pill["name"],
            font=("Arial", 24, "bold"),
            text_color=TEXT,
            wraplength=600,
        )
        name.pack()

        if pill.get("strength"):
            strength = ctk.CTkLabel(
                card,
                text=pill["strength"],
                font=("Arial", 14),
                text_color=MUTED,
            )
            strength.pack(pady=(2, 4))

        # Quick pill preview shown immediately after identification.
        # The image keeps its original proportions and is never stretched.
        image_value = pill.get("image")

        if image_value:
            image_path = Path(image_value)

            if image_path.exists():
                try:
                    pil_image = Image.open(image_path).convert("RGBA")

                    original_width = pil_image.width
                    original_height = pil_image.height

                    max_width = 92
                    max_height = 82

                    scale = min(
                        max_width / original_width,
                        max_height / original_height,
                        1.0,
                    )

                    display_width = max(1, int(original_width * scale))
                    display_height = max(1, int(original_height * scale))

                    pil_image = pil_image.resize(
                        (display_width, display_height),
                        Image.Resampling.LANCZOS,
                    )

                    self.current_pill_image = ctk.CTkImage(
                        light_image=pil_image,
                        dark_image=pil_image,
                        size=(display_width, display_height),
                    )

                    pill_preview = ctk.CTkLabel(
                        card,
                        image=self.current_pill_image,
                        text="",
                        fg_color="transparent",
                    )
                    pill_preview.pack(pady=(1, 4))

                except Exception as error:
                    print("Quick pill image load error:", error)

        self.sort_destination_label = ctk.CTkLabel(
            card,
            text=f"Routing medication to Carousel Bin {bin_number}",
            font=("Arial", 15),
            text_color=MUTED,
        )
        self.sort_destination_label.pack(pady=(3, 0))

        # Demo mode keeps the original timed transition. Real mode waits for
        # the actual carousel + pusher cycle before showing Sort Complete.
        if auto_complete:
            self._after_active(
                1600,
                lambda: self.show_success_screen(pill, bin_number),
            )

    # ======================================================
    # SUCCESS SCREEN
    # ======================================================

    def show_success_screen(self, pill, bin_number):
        self.current_pill = pill
        self.current_bin = bin_number

        self.clear_screen()
        self.create_header(
            "Sorting Cycle Complete" if self.unsupervised_demo else "Sort Complete",
            "DEMO — DELIVERY UNVERIFIED" if self.unsupervised_demo else ("OPERATOR VERIFIED" if self.supervised_demo else "READY"),
        )

        card = ctk.CTkFrame(
            self,
            width=700,
            height=325,
            corner_radius=24,
            fg_color=WHITE,
            border_width=1,
            border_color=CARD_BORDER,
        )
        card.pack(expand=True, pady=(15, 20))
        card.pack_propagate(False)

        badge = ctk.CTkLabel(
            card,
            text="✓  CYCLE COMPLETE" if self.unsupervised_demo else "✓  SORT COMPLETE",
            width=170 if self.unsupervised_demo else 155,
            height=30,
            corner_radius=13,
            fg_color=LIGHT_GREEN,
            text_color=GREEN,
            font=("Arial", 13, "bold"),
        )
        badge.pack(pady=(24, 13))

        name = ctk.CTkLabel(
            card,
            text=pill["name"],
            font=("Arial", 22, "bold"),
            text_color=TEXT,
            wraplength=600,
        )
        name.pack()

        detail_parts = []
        if pill.get("strength"):
            detail_parts.append(pill["strength"])
        detail_parts.append(pill["color"])
        detail_parts.append(pill["shape"])

        details = ctk.CTkLabel(
            card,
            text="  •  ".join(detail_parts),
            font=("Arial", 14),
            text_color=MUTED,
        )
        details.pack(pady=(7, 7))

        bin_label = ctk.CTkLabel(
            card,
            text=f"COMMANDED BIN {bin_number}" if self.unsupervised_demo else f"CAROUSEL BIN {bin_number}",
            width=150,
            height=34,
            corner_radius=10,
            fg_color=LIGHT_BLUE,
            text_color=BLUE,
            font=("Arial", 14, "bold"),
        )
        bin_label.pack(pady=(0, 15))

        buttons = ctk.CTkFrame(card, fg_color="transparent")
        buttons.pack()

        more_info = ctk.CTkButton(
            buttons,
            text="MORE INFO",
            width=120,
            height=42,
            corner_radius=10,
            fg_color=DARK_NAVY,
            hover_color=NAVY,
            command=self.show_more_info_screen,
        )
        more_info.grid(row=0, column=0, padx=4)

        view_bins = ctk.CTkButton(
            buttons,
            text="VIEW BINS",
            width=120,
            height=42,
            corner_radius=10,
            fg_color=TEAL,
            hover_color="#119D90",
            command=self.show_bin_map_screen,
        )
        view_bins.grid(row=0, column=1, padx=4)

        next_button = ctk.CTkButton(
            buttons,
            text="SCAN NEXT",
            width=120,
            height=42,
            corner_radius=10,
            fg_color=BLUE,
            hover_color="#1189BC",
            command=self.show_insert_screen,
        )
        next_button.grid(row=0, column=2, padx=4)

        done = ctk.CTkButton(
            buttons,
            text="DONE",
            width=90,
            height=42,
            corner_radius=10,
            fg_color="transparent",
            border_width=1,
            border_color="#B8C7D1",
            text_color=TEXT,
            hover_color="#EDF3F6",
            command=self.show_unloading_screen if self.unsupervised_demo else self.show_home_screen,
        )
        done.grid(row=0, column=3, padx=4)

    # ======================================================
    # MORE INFO SCREEN
    # ======================================================

    def show_more_info_screen(self, back=None):
        if self.current_pill is None:
            self.show_home_screen()
            return

        pill = self.current_pill

        self.clear_screen()
        self.create_header(
            "Medication Information",
            (f"COMMANDED BIN {self.current_bin}" if self.unsupervised_demo else f"BIN {self.current_bin}") if self.current_bin is not None else "REFERENCE CATALOG",
        )

        card = ctk.CTkFrame(
            self,
            width=750,
            height=360,
            corner_radius=22,
            fg_color=WHITE,
            border_width=1,
            border_color=CARD_BORDER,
        )
        card.pack(expand=True, pady=(10, 14))
        card.pack_propagate(False)

        # ---------------- LEFT IMAGE PANEL ----------------
        image_card = ctk.CTkFrame(
            card,
            width=285,
            height=315,
            corner_radius=18,
            fg_color="#F4F8FA",
        )
        image_card.place(x=20, y=22)
        image_card.pack_propagate(False)

        image_value = pill.get("image")

        if image_value:
            image_path = Path(image_value)
            print("\nTrying pill image:")
            print(image_path)

            if image_path.exists():
                try:
                    pil_image = Image.open(image_path).convert("RGBA")

                    original_width = pil_image.width
                    original_height = pil_image.height

                    max_width = 255
                    max_height = 285

                    # Preserve aspect ratio and never enlarge low-res images.
                    scale = min(
                        max_width / original_width,
                        max_height / original_height,
                        1.0,
                    )

                    display_width = max(
                        1,
                        int(original_width * scale),
                    )
                    display_height = max(
                        1,
                        int(original_height * scale),
                    )

                    # High-quality image resize.
                    pil_image = pil_image.resize(
                        (display_width, display_height),
                        Image.Resampling.LANCZOS,
                    )

                    self.current_pill_image = ctk.CTkImage(
                        light_image=pil_image,
                        dark_image=pil_image,
                        size=(display_width, display_height),
                    )

                    image_label = ctk.CTkLabel(
                        image_card,
                        image=self.current_pill_image,
                        text="",
                    )
                    image_label.place(
                        relx=0.5,
                        rely=0.5,
                        anchor="center",
                    )

                    print("IMAGE LOADED SUCCESSFULLY")

                except Exception as error:
                    print("IMAGE LOAD ERROR:", error)
                    self.show_image_placeholder(image_card)
            else:
                print("IMAGE FILE NOT FOUND")
                self.show_image_placeholder(image_card)
        else:
            self.show_image_placeholder(image_card)

        # ---------------- RIGHT INFO PANEL ----------------
        info_panel = ctk.CTkFrame(
            card,
            width=410,
            height=315,
            corner_radius=0,
            fg_color="transparent",
        )
        info_panel.place(x=325, y=16)
        info_panel.pack_propagate(False)

        name_label = ctk.CTkLabel(
            info_panel,
            text=pill["name"],
            font=("Arial", 19, "bold"),
            text_color=TEXT,
            wraplength=395,
            justify="left",
            anchor="w",
        )
        name_label.pack(fill="x", pady=(0, 8))

        details_frame = ctk.CTkFrame(
            info_panel,
            fg_color="transparent",
        )
        details_frame.pack(fill="x")
        details_frame.grid_columnconfigure(0, minsize=92)
        details_frame.grid_columnconfigure(1, weight=1)

        detail_rows = []

        if pill.get("strength"):
            detail_rows.append(("Strength", pill["strength"]))

        detail_rows.extend(
            [
                ("Imprint", pill["imprint"]),
                ("Color", pill["color"]),
                ("Shape", pill["shape"]),
                ("Form", pill["dosage_form"]),
                ("Bin", str(self.current_bin) if self.current_bin is not None else "Not assigned"),
            ]
        )

        for row_number, (label_text, value_text) in enumerate(detail_rows):
            label = ctk.CTkLabel(
                details_frame,
                text=label_text,
                font=("Arial", 12, "bold"),
                text_color=MUTED,
                anchor="w",
                justify="left",
            )
            label.grid(
                row=row_number,
                column=0,
                sticky="w",
                padx=(0, 12),
                pady=1,
            )

            value = ctk.CTkLabel(
                details_frame,
                text=value_text,
                font=("Arial", 12),
                text_color=TEXT,
                anchor="w",
                justify="left",
                wraplength=285,
            )
            value.grid(
                row=row_number,
                column=1,
                sticky="w",
                pady=1,
            )

        description_title = ctk.CTkLabel(
            info_panel,
            text="What this medication does",
            font=("Arial", 14, "bold"),
            text_color=TEXT,
            anchor="w",
        )
        description_title.pack(fill="x", pady=(10, 2))

        description_label = ctk.CTkLabel(
            info_panel,
            text=pill["description"],
            font=("Arial", 11),
            text_color=MUTED,
            wraplength=390,
            justify="left",
            anchor="w",
        )
        description_label.pack(fill="x", pady=(0, 6))

        back_button = ctk.CTkButton(
            info_panel,
            text="←  BACK",
            width=105,
            height=30,
            corner_radius=8,
            fg_color=BLUE,
            hover_color="#1189BC",
            font=("Arial", 11, "bold"),
            command=back or (lambda: self.show_success_screen(
                self.current_pill,
                self.current_bin,
            )),
        )
        back_button.pack(anchor="e", pady=(0, 0))

    def show_image_placeholder(self, parent):
        label = ctk.CTkLabel(
            parent,
            text="Medication image\nnot available",
            font=("Arial", 14),
            text_color=MUTED,
            justify="center",
        )
        label.place(relx=0.5, rely=0.5, anchor="center")

    # ======================================================
    # INTERACTIVE BIN MAP
    # ======================================================

    def show_unloading_screen(self):
        self.show_bin_map_screen(unloading=True)

    def finish_unloading(self):
        # FINISH acknowledges the operator has emptied the carousel.
        # No movement or physical homing is commanded here.
        if not self._unloading_bins:
            return
        if self.controller is not None and self.controller.busy:
            return
        if self.controller is not None:
            self.controller.bin_assignments.clear()
        pill_bin_assignments.clear()
        bin_contents.clear()
        self.current_pill = None
        self.current_pill_id = None
        self.current_bin = None
        self._unloading_bins = False
        self.show_home_screen()

    def show_bin_map_screen(self, unloading=False):
        self._unloading_bins = unloading
        self.clear_screen()
        self.create_header(
            "Retrieve Sorted Specimens" if unloading else "Carousel Bin Map",
            "UNLOAD WITH MOTOR POWER OFF" if unloading else ("COMMANDED BINS" if self.unsupervised_demo else "TAP A BIN"),
        )

        card = ctk.CTkFrame(
            self,
            width=750,
            height=360,
            corner_radius=22,
            fg_color=WHITE,
            border_width=1,
            border_color=CARD_BORDER,
        )
        card.pack(expand=True, pady=(10, 14))
        card.pack_propagate(False)

        # ---------------- LEFT: CAROUSEL ----------------
        carousel_frame = ctk.CTkFrame(
            card,
            width=370,
            height=315,
            corner_radius=18,
            fg_color="#F4F8FA",
        )
        carousel_frame.place(x=18, y=20)
        carousel_frame.pack_propagate(False)

        carousel_title = ctk.CTkLabel(
            carousel_frame,
            text="CAROUSEL",
            font=("Arial", 12, "bold"),
            text_color=MUTED,
        )
        carousel_title.place(relx=0.5, y=20, anchor="center")

        center = ctk.CTkFrame(
            carousel_frame,
            width=120,
            height=120,
            corner_radius=60,
            fg_color=NAVY,
        )
        center.place(x=125, y=100)
        center.pack_propagate(False)

        center_text = ctk.CTkLabel(
            center,
            text="RxSort\nBins",
            font=("Arial", 18, "bold"),
            text_color=WHITE,
            justify="center",
        )
        center_text.place(relx=0.5, rely=0.5, anchor="center")

        bin_positions = {
            1: (163, 42),
            2: (236, 65),
            3: (278, 125),
            4: (275, 195),
            5: (230, 245),
            6: (163, 260),
            7: (95, 245),
            8: (50, 195),
            9: (47, 125),
            10: (90, 65),
        }

        for bin_number in range(1, 11):
            if bin_number == REJECT_BIN:
                bin_color = LIGHT_RED
                text_color = RED
            elif bin_number in bin_contents:
                bin_color = LIGHT_GREEN
                text_color = GREEN
            else:
                bin_color = "#E5EDF2"
                text_color = MUTED

            x, y = bin_positions[bin_number]

            button = ctk.CTkButton(
                carousel_frame,
                text=str(bin_number),
                width=52,
                height=52,
                corner_radius=26,
                fg_color=bin_color,
                hover_color=LIGHT_BLUE,
                text_color=text_color,
                font=("Arial", 16, "bold"),
                command=lambda b=bin_number: self.show_bin_details(b),
            )
            button.place(x=x, y=y)

        # ---------------- RIGHT: DETAILS ----------------
        self.bin_detail_panel = ctk.CTkFrame(
            card,
            width=325,
            height=315,
            corner_radius=18,
            fg_color="#F8FAFB",
        )
        self.bin_detail_panel.place(x=405, y=20)
        self.bin_detail_panel.pack_propagate(False)

        title = ctk.CTkLabel(
            self.bin_detail_panel,
            text="Select a Bin",
            font=("Arial", 22, "bold"),
            text_color=TEXT,
        )
        title.pack(pady=(70, 8))

        instructions = ctk.CTkLabel(
            self.bin_detail_panel,
            text=(
                "Tap a bin to review its recorded contents.\nIsolate motor power before unloading.\nKeep the carousel in its current position.\nPress FINISH when all bins are empty." if unloading else
                ("Tap a numbered bin to see its\nrecorded command cycles." if self.unsupervised_demo else
                "Tap any numbered bin on the\ncarousel to see its contents.")
            ),
            font=("Arial", 13),
            text_color=MUTED,
            justify="center",
        )
        instructions.pack()

        self.add_bin_map_navigation()

    def show_bin_details(self, bin_number):
        if self.bin_detail_panel is None:
            return

        for widget in self.bin_detail_panel.winfo_children():
            widget.destroy()

        bin_label = ctk.CTkLabel(
            self.bin_detail_panel,
            text=f"BIN {bin_number}",
            font=("Arial", 13, "bold"),
            text_color=BLUE,
        )
        bin_label.pack(pady=(25, 5))

        if bin_number == REJECT_BIN:
            title = ctk.CTkLabel(
                self.bin_detail_panel,
                text="Reject Bin",
                font=("Arial", 22, "bold"),
                text_color=RED,
            )
            title.pack(pady=(5, 8))

            description = ctk.CTkLabel(
                self.bin_detail_panel,
                text=(
                    "Bin 10 is permanently reserved\n"
                    "for unidentified medications."
                ),
                font=("Arial", 13),
                text_color=MUTED,
                justify="center",
            )
            description.pack()
            if self.unsupervised_demo:
                count = bin_contents.get(REJECT_BIN, {}).get("count", 0)
                ctk.CTkLabel(
                    self.bin_detail_panel, text=f"{count} recorded eject cycle(s)",
                    font=("Arial", 13, "bold"), text_color=RED,
                ).pack(pady=12)

        elif bin_number in bin_contents:
            content = bin_contents[bin_number]
            pill = content["pill"]
            count = content["count"]

            medication_name = ctk.CTkLabel(
                self.bin_detail_panel,
                text=pill["name"],
                font=("Arial", 19, "bold"),
                text_color=TEXT,
                wraplength=275,
                justify="center",
            )
            medication_name.pack(pady=(5, 6))

            if pill.get("strength"):
                strength = ctk.CTkLabel(
                    self.bin_detail_panel,
                    text=pill["strength"],
                    font=("Arial", 13),
                    text_color=MUTED,
                )
                strength.pack()

            count_text = (f"{count} cycle" if count == 1 else f"{count} cycles") if self.unsupervised_demo else (f"{count} pill" if count == 1 else f"{count} pills")

            quantity = ctk.CTkLabel(
                self.bin_detail_panel,
                text=count_text,
                width=100,
                height=30,
                corner_radius=10,
                fg_color=LIGHT_GREEN,
                text_color=GREEN,
                font=("Arial", 13, "bold"),
            )
            quantity.pack(pady=(12, 5))

            imprint = ctk.CTkLabel(
                self.bin_detail_panel,
                text=f"Imprint: {pill['imprint']}",
                font=("Arial", 12),
                text_color=MUTED,
            )
            imprint.pack(pady=(4, 0))

        else:
            empty_title = ctk.CTkLabel(
                self.bin_detail_panel,
                text="Empty Bin",
                font=("Arial", 22, "bold"),
                text_color=TEXT,
            )
            empty_title.pack(pady=(15, 8))

            empty_text = ctk.CTkLabel(
                self.bin_detail_panel,
                text=(
                    "No medication has been\n"
                    "assigned to this bin yet."
                ),
                font=("Arial", 13),
                text_color=MUTED,
                justify="center",
            )
            empty_text.pack()

        self.add_bin_map_navigation()

    def add_bin_map_navigation(self):
        button = ctk.CTkButton(
            self.bin_detail_panel,
            text="FINISH" if self._unloading_bins else "←  BACK",
            width=110,
            height=34,
            corner_radius=9,
            fg_color=BLUE,
            hover_color="#1189BC",
            command=self.finish_unloading if self._unloading_bins else self.return_from_bin_map,
        )
        button.pack(side="bottom", pady=18)
        if self._unloading_bins:
            ctk.CTkLabel(
                self.bin_detail_panel,
                text="Finish after all bins are empty.",
                font=("Arial", 12),
                text_color=MUTED,
            ).pack(side="bottom")

    def return_from_bin_map(self):
        if self.current_pill is not None and self.current_bin is not None:
            self.show_success_screen(
                self.current_pill,
                self.current_bin,
            )
        else:
            self.show_home_screen()

    # ======================================================
    # REJECT FLOW
    # ======================================================

    def show_reject_sorting_screen(self, auto_complete=True):
        self.scan_animation_running = False
        self.clear_screen()
        self.create_header(
            "Medication Not Identified",
            "REJECT",
        )

        card = ctk.CTkFrame(
            self,
            width=700,
            height=325,
            corner_radius=24,
            fg_color=WHITE,
            border_width=1,
            border_color=CARD_BORDER,
        )
        card.pack(expand=True, pady=(15, 20))
        card.pack_propagate(False)

        badge = ctk.CTkLabel(
            card,
            text="!  UNRECOGNIZED",
            width=150,
            height=30,
            corner_radius=12,
            fg_color=LIGHT_RED,
            text_color=RED,
            font=("Arial", 13, "bold"),
        )
        badge.pack(pady=(50, 18))

        title = ctk.CTkLabel(
            card,
            text="Moving Pill to Reject Bin",
            font=("Arial", 24, "bold"),
            text_color=TEXT,
        )
        title.pack()

        self.sort_destination_label = ctk.CTkLabel(
            card,
            text=f"The medication will be routed to Bin {REJECT_BIN}.",
            font=("Arial", 15),
            text_color=MUTED,
        )
        self.sort_destination_label.pack(pady=(8, 0))

        if auto_complete:
            self._after_active(1600, self.show_reject_screen)

    def show_reject_screen(self):
        self.clear_screen()
        self.create_header(
            "Medication Rejected",
            "BIN 10",
        )

        card = ctk.CTkFrame(
            self,
            width=700,
            height=325,
            corner_radius=24,
            fg_color=WHITE,
            border_width=1,
            border_color=CARD_BORDER,
        )
        card.pack(expand=True, pady=(15, 20))
        card.pack_propagate(False)

        badge = ctk.CTkLabel(
            card,
            text="✕  NOT IDENTIFIED",
            width=160,
            height=30,
            corner_radius=12,
            fg_color=LIGHT_RED,
            text_color=RED,
            font=("Arial", 13, "bold"),
        )
        badge.pack(pady=(38, 15))

        message = ctk.CTkLabel(
            card,
            text=(
                (f"Ejection commands completed for Bin {REJECT_BIN}.\n"
                 "Physical delivery is unverified. Retrieve during unloading."
                 if self.unsupervised_demo else
                 f"The pill has been moved to Reject Bin {REJECT_BIN}.\n"
                 "Retrieve the medication and try scanning it again.")
            ),
            font=("Arial", 16),
            text_color=TEXT,
            justify="center",
        )
        message.pack(pady=(0, 24))

        button_frame = ctk.CTkFrame(
            card,
            fg_color="transparent",
        )
        button_frame.pack()

        retry = ctk.CTkButton(
            button_frame,
            text="SCAN NEXT" if self.unsupervised_demo else "TRY AGAIN",
            width=150,
            height=42,
            fg_color=BLUE,
            hover_color="#1189BC",
            command=self.show_insert_screen,
        )
        retry.grid(row=0, column=0, padx=7)

        done = ctk.CTkButton(
            button_frame,
            text="DONE",
            width=110,
            height=42,
            fg_color="transparent",
            border_width=1,
            border_color="#B8C7D1",
            text_color=TEXT,
            hover_color="#EDF3F6",
            command=self.show_unloading_screen if self.unsupervised_demo else self.show_home_screen,
        )
        done.grid(row=0, column=1, padx=7)

    # ======================================================
    # CAROUSEL FULL
    # ======================================================

    def show_carousel_full_screen(self):
        self.clear_screen()
        self.create_header(
            "Carousel Full",
            "ATTENTION",
        )

        card = ctk.CTkFrame(
            self,
            width=700,
            height=325,
            corner_radius=24,
            fg_color=WHITE,
            border_width=1,
            border_color=CARD_BORDER,
        )
        card.pack(expand=True, pady=(15, 20))
        card.pack_propagate(False)

        warning = ctk.CTkLabel(
            card,
            text="No Medication Bins Available",
            font=("Arial", 24, "bold"),
            text_color=RED,
        )
        warning.pack(pady=(65, 10))

        message = ctk.CTkLabel(
            card,
            text=(
                "Bins 1 through 9 are currently assigned.\n"
                "Bin 10 remains reserved for rejected pills."
            ),
            font=("Arial", 15),
            text_color=MUTED,
            justify="center",
        )
        message.pack(pady=(0, 20))

        done = ctk.CTkButton(
            card,
            text="RETURN HOME",
            width=160,
            height=42,
            fg_color=BLUE,
            hover_color="#1189BC",
            command=self.show_home_screen,
        )
        done.pack()


# ==========================================================
# RUN
# ==========================================================

if __name__ == "__main__":
    ctk.set_appearance_mode("light")
    ctk.set_default_color_theme("blue")

    # Scale widgets for the 1024x600 Waveshare screen while keeping
    # the actual application window at the panel's native resolution.
    ctk.set_widget_scaling(UI_SCALE)
    ctk.set_window_scaling(1.0)

    app = RxSortUI()
    app.mainloop()
