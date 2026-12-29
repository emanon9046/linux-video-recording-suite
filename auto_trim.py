#!/usr/bin/env python3
import subprocess
import re
import sys
import time
import shutil
import random
import threading
import tkinter as tk
from tkinter import ttk, scrolledtext
from collections import Counter
from pathlib import Path

SOURCE_DIR = Path.home() / "Videos" / "Screengrabs"
OUTPUT_DIR = SOURCE_DIR / "Trimmed"
VIDEO_EXTS = {".mp4", ".mkv"}
PADDING_SEC = 0.5          # Safety buffer before start and after end
MIN_SILENCE_LEN = 2.0      # Ignore pauses shorter than 2 seconds inside the video
SILENCE_DB = "-45dB"       # Volume threshold considered "silent"
FREEZE_DURATION = 2.0      # Ignore frozen frames shorter than 2 seconds
CROP_MIN_DIFF = 40         # Minimum pixel reduction to trigger auto-crop
MIN_VALID_BYTES = 100_000  # Minimum output size (100 KB) before trashing original

# Theme Palette (Ubuntu Dark + Coolors Orange / Chartreuse / Royal Azure / Granite)
BG_MAIN = "#1e1e1e"
BG_CARD = "#282828"
BG_DARK = "#161616"
BORDER_GRANITE = "#4C5B5C"
ACCENT_ORANGE = "#FFB140"
ACCENT_YARU = "#E95420"
ACCENT_GREEN = "#BCED09"
ACCENT_BLUE = "#2F52E0"
TEXT_PRIMARY = "#F3F3F3"
TEXT_MUTED = "#9A9996"
TEXT_ERROR = "#FF6B6B"

QUIPS = [
    "Snipping the awkward pause before the action starts...",
    "Teaching FFmpeg how to hold scissors safely...",
    "Banishing dead air to the shadow realm...",
    "Convincing your GPU this counts as cardio...",
    "Measuring twice, cutting once (mostly)...",
    "Hunting down rogue black bars in their natural habitat...",
    "Trimming the fat—keeping only the good stuff...",
    "Consulting the pixel oracle for optimal crop coordinates...",
    "Polishing timestamps so your 3TB HDD stays happy...",
    "Asking silence politely to leave the building...",
    "Doing tiny digital haircuts at 60 frames per second...",
    "Checking if anyone left the camera rolling at the end..."
]


def format_duration(seconds: float) -> str:
    secs = max(0, int(round(seconds)))
    mins, rem = divmod(secs, 60)
    hrs, mins = divmod(mins, 60)
    if hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{rem:02d}"
    return f"{mins:02d}:{rem:02d}"


def format_bytes(num_bytes: int) -> str:
    sign = "-" if num_bytes < 0 else ""
    val = abs(float(num_bytes))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024.0:
            return f"{sign}{val:.1f} {unit}" if unit != "B" else f"{sign}{int(val)} B"
        val /= 1024.0
    return f"{sign}{val:.1f} PB"


def is_file_in_use(filepath: str) -> bool:
    try:
        res = subprocess.run(["fuser", "-v", filepath], capture_output=True, text=True, timeout=3)
        combined = (res.stdout + "\n" + res.stderr).lower()
        if "obs" in combined:
            return True
    except Exception:
        pass
    try:
        res = subprocess.run(["lsof", "-F", "ca", filepath], capture_output=True, text=True, timeout=3)
        lines = res.stdout.splitlines()
        cur_cmd = ""
        for line in lines:
            if line.startswith("c"):
                cur_cmd = line[1:].lower()
            elif line.startswith("a"):
                mode = line[1:].lower()
                if "obs" in cur_cmd or "w" in mode or "u" in mode:
                    return True
    except Exception:
        pass
    return False

def move_to_trash(file_path: Path) -> tuple[bool, str]:
    """Safely move original video to Trash using gio trash with fallbacks."""
    if not file_path.exists():
        return True, "already gone"

    res = subprocess.run(
        ["gio", "trash", str(file_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True
    )
    if res.returncode == 0 and not file_path.exists():
        return True, "gio trash"

    err_msg = res.stderr.strip() or "gio trash failed"

    # Fallback 1: Drive-root .Trash-1000
    try:
        mount_root = Path(os.path.abspath(src_path)).anchor and Path(src_path).parents[-2] if len(Path(src_path).parents) >= 2 else Path.home()
        if mount_root in file_path.parents:
            drive_trash = mount_root / ".Trash-1000" / "files"
            drive_trash.mkdir(parents=True, exist_ok=True)
            dest = drive_trash / file_path.name
            if dest.exists():
                dest = drive_trash / f"{file_path.stem}_{int(time.time())}{file_path.suffix}"
            shutil.move(str(file_path), str(dest))
            return True, "drive .Trash-1000"
    except Exception as exc:
        err_msg = f"{err_msg} | drive trash: {exc}"

    # Fallback 2: Standard user Home Trash
    try:
        home_trash = Path.home() / ".local" / "share" / "Trash" / "files"
        home_trash.mkdir(parents=True, exist_ok=True)
        dest = home_trash / file_path.name
        if dest.exists():
            dest = home_trash / f"{file_path.stem}_{int(time.time())}{file_path.suffix}"
        shutil.move(str(file_path), str(dest))
        return True, "home Trash"
    except Exception as exc:
        return False, f"{err_msg} | home trash: {exc}"


def get_video_info(file_path: Path):
    cmd = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "format=duration:stream=width,height",
        "-of", "default=noprint_wrappers=1:nokey=1", str(file_path)
    ]
    lines = subprocess.check_output(cmd).decode().strip().splitlines()
    width, height, duration = int(lines[0]), int(lines[1]), float(lines[2])
    return width, height, duration


def detect_active_bounds(file_path: Path, duration: float):
    cmd = [
        "ffmpeg", "-i", str(file_path),
        "-af", f"silencedetect=noise={SILENCE_DB}:d={MIN_SILENCE_LEN}",
        "-vf", f"freezedetect=n=-60dB:d={FREEZE_DURATION}",
        "-f", "null", "-"
    ]
    res = subprocess.run(cmd, stderr=subprocess.PIPE, text=True)
    log = res.stderr

    s_starts = [float(x) for x in re.findall(r"silence_start:\s*([0-9.]+)", log)]
    s_ends = [float(x) for x in re.findall(r"silence_end:\s*([0-9.]+)", log)]
    f_starts = [float(x) for x in re.findall(r"freeze_start:\s*([0-9.]+)", log)]
    f_ends = [float(x) for x in re.findall(r"freeze_end:\s*([0-9.]+)", log)]

    start_candidates = []
    if s_starts and s_starts[0] < 1.0 and s_ends:
        start_candidates.append(s_ends[0])
    if f_starts and f_starts[0] < 1.0 and f_ends:
        start_candidates.append(f_ends[0])

    end_candidates = []
    if s_starts and (len(s_starts) > len(s_ends) or (s_ends and duration - s_ends[-1] < 1.0)):
        end_candidates.append(s_starts[-1])
    if f_starts and (len(f_starts) > len(f_ends) or (f_ends and duration - f_ends[-1] < 1.0)):
        end_candidates.append(f_starts[-1])

    trim_start = max(0.0, min(start_candidates) - PADDING_SEC) if start_candidates else 0.0
    trim_end = min(duration, max(end_candidates) + PADDING_SEC) if end_candidates else duration

    if trim_end <= trim_start + 1.0:
        return 0.0, duration
    return trim_start, trim_end


def detect_crop(file_path: Path, orig_w: int, orig_h: int, start: float, end: float):
    mid_point = start + (end - start) * 0.25
    sample_len = min(10.0, max(1.0, (end - start) * 0.5))
    cmd = [
        "ffmpeg", "-ss", f"{mid_point:.2f}", "-t", f"{sample_len:.2f}",
        "-i", str(file_path),
        "-vf", "crop=iw:ih*0.70:0:ih*0.15,cropdetect=limit=24:round=2:reset=0",
        "-f", "null", "-"
    ]
    res = subprocess.run(cmd, stderr=subprocess.PIPE, text=True)
    crops = re.findall(r"crop=(\d+:\d+:\d+:\d+)", res.stderr)
    if not crops:
        return None

    best_crop = Counter(crops).most_common(1)[0][0]
    cw, _, cx, _ = map(int, best_crop.split(":"))

    if (orig_w - cw) >= CROP_MIN_DIFF:
        return f"{cw}:{orig_h}:{cx}:0"
    return None


class AutoTrimApp:
    def __init__(self, root: tk.Tk, targets: list[Path]):
        self.root = root
        self.targets = targets
        self.running = True
        self.start_time = time.monotonic()
        self.current_pct = 0.0

        # Scorecard counters
        self.count_trimmed = 0
        self.count_cropped = 0
        self.count_clean = 0
        self.count_skipped = 0
        self.dead_air_cut_sec = 0.0
        self.bytes_saved = 0

        self.root.title("Auto Trim Videos")
        self.root.geometry("840x615")
        self.root.configure(bg=BG_MAIN)
        self.root.minsize(780, 560)

        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Royal.Horizontal.TProgressbar",
            troughcolor=BG_DARK,
            background=ACCENT_BLUE,
            bordercolor=BORDER_GRANITE,
            lightcolor=ACCENT_BLUE,
            darkcolor=ACCENT_BLUE,
            thickness=22
        )

        # 1. Footer (packed FIRST with side="bottom" so buttons are never squished)
        footer = tk.Frame(root, bg=BG_MAIN)
        footer.pack(side="bottom", fill="x", padx=22, pady=(10, 18))

        self.open_btn = tk.Button(
            footer,
            text="Open Trimmed Folder",
            command=self.open_trimmed_folder,
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            activebackground="#363636",
            activeforeground=ACCENT_ORANGE,
            font=("Sans", 10, "bold"),
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER_GRANITE,
            padx=18,
            pady=10,
            cursor="hand2"
        )
        self.open_btn.pack(side="left")

        self.done_btn = tk.Button(
            footer,
            text="Running...",
            command=self.root.destroy,
            bg=BG_CARD,
            fg=TEXT_MUTED,
            activebackground=ACCENT_YARU,
            activeforeground=BG_DARK,
            font=("Sans", 10, "bold"),
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER_GRANITE,
            padx=26,
            pady=10,
            state="disabled"
        )
        self.done_btn.pack(side="right")

        # 2. Header Bar
        header = tk.Frame(root, bg=BG_MAIN)
        header.pack(fill="x", padx=22, pady=(18, 8))

        tk.Label(
            header, text="Auto Trim Videos", font=("Sans", 17, "bold"),
            fg=TEXT_PRIMARY, bg=BG_MAIN
        ).pack(side="left")

        self.clip_pill = tk.Label(
            header,
            text=f"0 / {len(self.targets)} Clips",
            font=("Sans", 10, "bold"),
            fg=BG_DARK,
            bg=ACCENT_ORANGE,
            padx=12,
            pady=4
        )
        self.clip_pill.pack(side="right")

        # 3. Status + Inline Percentage & Total Time
        status_row = tk.Frame(root, bg=BG_MAIN)
        status_row.pack(fill="x", padx=22, pady=(2, 6))

        self.status_label = tk.Label(
            status_row, text="Initializing...", font=("Sans", 10, "bold"),
            fg=TEXT_PRIMARY, bg=BG_MAIN, anchor="w"
        )
        self.status_label.pack(side="left", fill="x", expand=True)

        self.telemetry_label = tk.Label(
            status_row, text="0%  •  Total Time: 00:00",
            font=("Sans", 10, "bold"), fg=TEXT_MUTED, bg=BG_MAIN, anchor="e"
        )
        self.telemetry_label.pack(side="right", padx=(10, 0))

        # 4. Royal Azure Progress Bar
        self.progress = ttk.Progressbar(
            root, style="Royal.Horizontal.TProgressbar",
            orient="horizontal", mode="determinate", maximum=100
        )
        self.progress.pack(fill="x", padx=22, pady=(0, 8))

        # 5. Centered Chartreuse Quip
        self.quip_label = tk.Label(
            root, text=random.choice(QUIPS), font=("Sans", 10, "italic"),
            fg=ACCENT_GREEN, bg=BG_MAIN, anchor="center", justify="center"
        )
        self.quip_label.pack(fill="x", padx=22, pady=(0, 12))

        # 6. 3-Card Batch Scorecard
        score_frame = tk.Frame(root, bg=BG_MAIN)
        score_frame.pack(fill="x", padx=22, pady=(0, 12))

        self.card_vals = {}
        self.card_subs = {}
        cards = [
            ("clips", "CLIPS PROCESSED", "0 Clips", "Waiting to scan..."),
            ("deadair", "DEAD AIR CUT", "0.0s", "Silence & freeze removed"),
            ("space", "SPACE SAVED", "0.0 MB", "Original vs. Trimmed")
        ]
        for idx, (key, title, init_val, init_sub) in enumerate(cards):
            card = tk.Frame(
                score_frame, bg=BG_CARD,
                highlightthickness=1, highlightbackground=BORDER_GRANITE,
                padx=14, pady=12
            )
            pad_l = 0 if idx == 0 else 6
            pad_r = 0 if idx == 2 else 6
            card.grid(row=0, column=idx, sticky="nsew", padx=(pad_l, pad_r))
            score_frame.columnconfigure(idx, weight=1)

            tk.Label(
                card, text=title, font=("Sans", 10, "bold"),
                fg=TEXT_MUTED, bg=BG_CARD, anchor="w"
            ).pack(fill="x")

            val_lbl = tk.Label(
                card, text=init_val, font=("Sans", 15, "bold"),
                fg=ACCENT_ORANGE if idx == 0 else TEXT_PRIMARY,
                bg=BG_CARD, anchor="w"
            )
            val_lbl.pack(fill="x", pady=(4, 2))

            sub_lbl = tk.Label(
                card, text=init_sub, font=("Sans", 9),
                fg=TEXT_PRIMARY, bg=BG_CARD, anchor="w"
            )
            sub_lbl.pack(fill="x")

            self.card_vals[key] = val_lbl
            self.card_subs[key] = sub_lbl

        # 7. Activity Log Feed
        log_outer = tk.Frame(
            root, bg=BG_DARK,
            highlightthickness=1, highlightbackground=BORDER_GRANITE
        )
        log_outer.pack(fill="both", expand=True, padx=22, pady=(0, 4))

        self.log_box = scrolledtext.ScrolledText(
            log_outer, bg=BG_DARK, fg=ACCENT_GREEN,
            font=("Monospace", 9), relief="flat", padx=10, pady=8, state="disabled"
        )
        self.log_box.pack(fill="both", expand=True)
        self.log_box.tag_config("normal", foreground=ACCENT_GREEN)
        self.log_box.tag_config("muted", foreground=TEXT_MUTED)
        self.log_box.tag_config("warn", foreground=ACCENT_ORANGE)
        self.log_box.tag_config("error", foreground=TEXT_ERROR)

        self.rotate_quips()
        self.update_timers()
        threading.Thread(target=self.run_batch, daemon=True).start()

    def open_trimmed_folder(self):
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(["xdg-open", str(OUTPUT_DIR)])

    def rotate_quips(self):
        if self.running:
            self.quip_label.config(text=random.choice(QUIPS))
            self.root.after(4000, self.rotate_quips)

    def update_timers(self):
        if self.running:
            elapsed = time.monotonic() - self.start_time
            pct_int = int(round(self.current_pct))
            self.telemetry_label.config(
                text=f"{pct_int}%  •  Total Time: {format_duration(elapsed)}"
            )
            self.root.after(500, self.update_timers)

    def log(self, msg: str, tag: str = "normal"):
        def _append():
            self.log_box.config(state="normal")
            self.log_box.insert("end", msg + "\n", tag)
            self.log_box.see("end")
            self.log_box.configure(state="disabled")
        self.root.after(0, _append)

    def set_progress(self, pct: float, status: str, clip_idx: int | None = None):
        def _upd():
            self.current_pct = max(0.0, min(100.0, pct))
            self.progress["value"] = self.current_pct
            self.status_label.config(text=status)
            elapsed = time.monotonic() - self.start_time
            self.telemetry_label.config(
                text=f"{int(round(self.current_pct))}%  •  Total Time: {format_duration(elapsed)}"
            )
            if clip_idx is not None:
                self.clip_pill.config(text=f"{clip_idx} / {len(self.targets)} Clips")
        self.root.after(0, _upd)

    def refresh_scorecard(self):
        def _upd():
            processed_total = self.count_trimmed + self.count_cropped + self.count_clean
            self.card_vals["clips"].config(text=f"{processed_total} Ready")
            parts = []
            if self.count_trimmed:
                parts.append(f"{self.count_trimmed} Trimmed")
            if self.count_cropped:
                parts.append(f"{self.count_cropped} Cropped")
            if self.count_clean:
                parts.append(f"{self.count_clean} Clean")
            if self.count_skipped:
                parts.append(f"{self.count_skipped} Skipped")
            self.card_subs["clips"].config(text=" • ".join(parts) if parts else "No files processed")

            self.card_vals["deadair"].config(text=f"{self.dead_air_cut_sec:.1f}s")
            self.card_subs["deadair"].config(
                text="Dead air snipped" if self.dead_air_cut_sec > 0 else "No silence/freeze found"
            )

            self.card_vals["space"].config(text=format_bytes(self.bytes_saved))
            self.card_subs["space"].config(text="Saved vs. raw captures")
        self.root.after(0, _upd)

    def run_batch(self):
        total = len(self.targets)
        if total == 0:
            self.set_progress(100.0, "No .mp4 or .mkv files found in Screengrabs.", 0)
            self.log(f"Checked {SOURCE_DIR} — no .mp4 or .mkv files found.", "muted")
            self.refresh_scorecard()
            self.finish("All caught up! Nothing waiting in Screengrabs.")
            return

        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

        for idx, file_path in enumerate(self.targets):
            base_pct = (idx / total) * 100.0
            step_span = 100.0 / total
            name = file_path.name
            out_path = OUTPUT_DIR / f"{file_path.stem}.mp4"

            self.set_progress(base_pct, f"[{idx + 1}/{total}] Checking {name}...", idx + 1)

            # Active OBS Recording Guard
            if is_file_in_use(file_path):
                self.count_skipped += 1
                self.log(f"Skipping (currently recording in OBS): {name}", "warn")
                self.refresh_scorecard()
                self.set_progress(base_pct + step_span, f"[{idx + 1}/{total}] Skipped active recording: {name}", idx + 1)
                continue

            # Already processed check
            if out_path.exists() and out_path.stat().st_size >= MIN_VALID_BYTES:
                self.count_skipped += 1
                self.log(f"Skipping (already in Trimmed): {name}", "muted")
                ok, reason = move_to_trash(file_path)
                if ok:
                    self.log(f"  ↳ Moved leftover original to Trash ({reason}): {name}", "muted")
                else:
                    self.log(f"  ↳ Could not trash original ({reason}): {name}", "error")
                self.refresh_scorecard()
                self.set_progress(base_pct + step_span, f"[{idx + 1}/{total}] Skipped {name}", idx + 1)
                continue

            try:
                orig_size = file_path.stat().st_size
                orig_w, orig_h, duration = get_video_info(file_path)

                self.set_progress(base_pct + step_span * 0.25, f"[{idx + 1}/{total}] Scanning silence & freeze frames: {name}", idx + 1)
                start, end = detect_active_bounds(file_path, duration)

                self.set_progress(base_pct + step_span * 0.50, f"[{idx + 1}/{total}] Checking vertical crop bars: {name}", idx + 1)
                crop_filter = detect_crop(file_path, orig_w, orig_h, start, end)

                needs_trim = (start > 0.0 or end < duration)
                cut_amount = max(0.0, duration - (end - start)) if needs_trim else 0.0

                if crop_filter:
                    cw, ch, _, _ = crop_filter.split(":")
                    self.log(f"Trimming & Cropping {name}: {start:.2f}s -> {end:.2f}s | {orig_w}x{orig_h} -> {cw}x{ch} (NVENC)")
                    self.set_progress(base_pct + step_span * 0.72, f"[{idx + 1}/{total}] Encoding cropped video (NVENC): {name}", idx + 1)
                    cmd = [
                        "ffmpeg", "-y", "-ss", f"{start:.3f}", "-to", f"{end:.3f}",
                        "-i", str(file_path),
                        "-vf", f"crop={crop_filter}",
                        *(["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "18"] if "h264_nvenc" in subprocess.run(["ffmpeg", "-encoders"], capture_output=True, text=True).stdout else ["-c:v", "libx264", "-preset", "fast", "-crf", "18"]),
                        "-c:a", "copy", "-movflags", "+faststart",
                        str(out_path)
                    ]
                    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
                    self.count_cropped += 1
                    self.dead_air_cut_sec += cut_amount
                elif needs_trim:
                    self.log(f"Trimming {name} -> {out_path.name}: {start:.2f}s -> {end:.2f}s (lossless copy)")
                    self.set_progress(base_pct + step_span * 0.72, f"[{idx + 1}/{total}] Saving lossless cut: {name}", idx + 1)
                    cmd = [
                        "ffmpeg", "-y", "-ss", f"{start:.3f}", "-to", f"{end:.3f}",
                        "-i", str(file_path), "-c", "copy", "-avoid_negative_ts", "make_zero",
                        "-movflags", "+faststart",
                        str(out_path)
                    ]
                    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
                    self.count_trimmed += 1
                    self.dead_air_cut_sec += cut_amount
                else:
                    if file_path.suffix.lower() == ".mkv":
                        self.log(f"Clean as-is ({orig_w}x{orig_h}, {duration:.1f}s) — remuxing .mkv -> {out_path.name}")
                        self.set_progress(base_pct + step_span * 0.72, f"[{idx + 1}/{total}] Remuxing clean .mkv -> .mp4: {name}", idx + 1)
                        cmd = [
                            "ffmpeg", "-y", "-i", str(file_path),
                            "-c", "copy", "-movflags", "+faststart",
                            str(out_path)
                        ]
                        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
                    else:
                        self.log(f"Clean as-is ({orig_w}x{orig_h}, {duration:.1f}s) — moving to Trimmed/")
                        shutil.copy2(str(file_path), str(out_path))
                    self.count_clean += 1

                # Verify output before moving original to Trash
                if out_path.exists() and out_path.stat().st_size >= MIN_VALID_BYTES:
                    new_size = out_path.stat().st_size
                    self.bytes_saved += (orig_size - new_size)
                    ok, reason = move_to_trash(file_path)
                    if ok:
                        self.log(f"  ↳ Moved original to Trash ({reason}): {name}", "muted")
                    else:
                        self.log(f"  ↳ Could not trash original ({reason}): {name}", "error")
                else:
                    self.log(f"  ↳ Kept original (output verification failed): {name}", "error")

                self.refresh_scorecard()
                self.set_progress(base_pct + step_span, f"[{idx + 1}/{total}] Finished {name}", idx + 1)

            except Exception as exc:
                self.log(f"ERROR on {name}: {exc}", "error")

        self.set_progress(100.0, f"All done! Checked {total} file(s).", total)
        self.log("Batch complete.")
        self.finish("All snipped, cropped, and safely tidied up!")

    def finish(self, final_quip: str):
        self.running = False
        def _done():
            elapsed = time.monotonic() - self.start_time
            self.telemetry_label.config(text=f"100%  •  Total Time: {format_duration(elapsed)}")
            self.quip_label.config(text=final_quip)
            self.done_btn.config(
                text="Done",
                state="normal",
                bg=ACCENT_ORANGE,
                fg=BG_DARK,
                highlightbackground=ACCENT_ORANGE,
                cursor="hand2"
            )
        self.root.after(0, _done)


def discover_targets() -> list[Path]:
    if len(sys.argv) > 1:
        return [Path(p) for p in sys.argv[1:] if Path(p).is_file()]
    if not SOURCE_DIR.exists():
        return []
    return sorted(
        p for p in SOURCE_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in VIDEO_EXTS
    )


if __name__ == "__main__":
    targets = discover_targets()
    root = tk.Tk()
    app = AutoTrimApp(root, targets)
    root.mainloop()
