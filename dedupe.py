#!/usr/bin/env python3
import hashlib
import os
import random
import re
import shutil
import subprocess
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

VIDEO_EXTS = {".mp4", ".m4v", ".mkv", ".webm", ".mov", ".avi", ".wmv", ".flv"}
SKIP_DIRS = {"_Duplicates", "$RECYCLE.BIN", "System Volume Information", ".Trash-1000"}
DEFAULT_DIR = os.path.expanduser("~/Videos")
CHUNK_SIZE = 1024 * 1024  # 1 MB

# Palette matching Auto Trim Videos & Video Renamer
BG_WINDOW = "#161616"
BG_CARD = "#242424"
BG_INPUT = "#111111"
BORDER_GRANITE = "#4C5B5C"
TEXT_PRIMARY = "#F3F3F3"
TEXT_MUTED = "#9A9996"
ACCENT_ORANGE = "#FFB140"
ACCENT_ORANGE_HOVER = "#FFC266"
ACCENT_CHARTREUSE = "#BCED09"
ACCENT_AZURE = "#2F52E0"
BTN_SECONDARY = "#303030"
BTN_SECONDARY_HOVER = "#3E3E3E"

FUNNY_QUIPS = [
    "Convincing the 3TB HDD to spin faster...",
    "Judging your folder naming conventions...",
    "Polishing the SHA-256 crystals...",
    "Interrogating suspiciously identical files...",
    "Bribing the filesystem cache...",
    "Searching behind the couch cushions for spare bytes...",
    "Asking files if they have an evil twin...",
    "Herding stray megabytes...",
    "Checking if two videos are wearing the exact same outfit...",
    "Squinting really hard at file headers...",
    "Consulting the ancient scroll of checksums...",
    "Waking up the sleeping disk sectors...",
]


def format_duration(seconds: float) -> str:
    if seconds is None or seconds < 0:
        return "00:00"
    seconds = int(seconds)
    mins, secs = divmod(seconds, 60)
    hours, mins = divmod(mins, 60)
    if hours > 0:
        return f"{hours}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def fast_hash(filepath: str) -> str:
    size = os.path.getsize(filepath)
    hasher = hashlib.sha256()
    hasher.update(str(size).encode())
    with open(filepath, "rb") as f:
        hasher.update(f.read(CHUNK_SIZE))
        if size > CHUNK_SIZE * 2:
            f.seek(-CHUNK_SIZE, os.SEEK_END)
            hasher.update(f.read(CHUNK_SIZE))
    return hasher.hexdigest()


def keep_priority(filepath: str):
    name = os.path.basename(filepath)
    stem, _ = os.path.splitext(name)
    match = re.search(r" - (\d+)$", stem)
    is_unnumbered = 0 if match else 1
    num = int(match.group(1)) if match else 999999
    mtime = os.path.getmtime(filepath)
    return (is_unnumbered, num, mtime, filepath)


class VideoDedupeApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Video Duplicate Finder")
        self.root.geometry("920x670")
        self.root.minsize(820, 600)
        self.root.configure(bg=BG_WINDOW)

        self.folder_path = ""
        self.duplicates_to_move = []
        self.last_ui_update = 0.0
        self.last_quip_update = 0.0
        self.current_quip = random.choice(FUNNY_QUIPS)

        self._build_ui()

    def _style_button(self, btn: tk.Button, bg: str, hover_bg: str, fg: str):
        btn.configure(
            bg=bg,
            fg=fg,
            activebackground=hover_bg,
            activeforeground=fg,
            relief="flat",
            bd=0,
            cursor="hand2",
        )
        btn.bind("<Enter>", lambda e: btn.configure(bg=hover_bg) if btn["state"] != "disabled" else None)
        btn.bind("<Leave>", lambda e: btn.configure(bg=bg) if btn["state"] != "disabled" else None)

    def _build_ui(self):
        # Footer packed FIRST with side="bottom" so buttons NEVER squish
        footer = tk.Frame(self.root, bg=BG_WINDOW)
        footer.pack(side="bottom", fill="x", padx=24, pady=(8, 20))

        self.open_dup_btn = tk.Button(
            footer,
            text="Open Duplicates Folder",
            font=("Sans", 10, "bold"),
            padx=18,
            pady=10,
            command=self.open_duplicates_folder,
            state="disabled",
        )
        self._style_button(self.open_dup_btn, BTN_SECONDARY, BTN_SECONDARY_HOVER, TEXT_PRIMARY)
        self.open_dup_btn.pack(side="left")

        self.move_btn = tk.Button(
            footer,
            text="Move Duplicates",
            font=("Sans", 10, "bold"),
            padx=24,
            pady=10,
            command=self.move_duplicates,
            state="disabled",
        )
        self._style_button(self.move_btn, BTN_SECONDARY, ACCENT_ORANGE_HOVER, TEXT_MUTED)
        self.move_btn.pack(side="right")

        # Header Bar
        header = tk.Frame(self.root, bg=BG_WINDOW)
        header.pack(fill="x", padx=24, pady=(20, 12))

        tk.Label(
            header,
            text="Video Duplicate Finder",
            font=("Sans", 18, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_WINDOW,
        ).pack(side="left")

        self.count_badge = tk.Label(
            header,
            text="0 Found",
            font=("Sans", 10, "bold"),
            fg="#111111",
            bg=ACCENT_ORANGE,
            padx=12,
            pady=4,
        )
        self.count_badge.pack(side="right")

        # Folder & Scan Options Card
        ctrl_card = tk.Frame(
            self.root,
            bg=BG_CARD,
            highlightbackground=BORDER_GRANITE,
            highlightthickness=1,
            padx=16,
            pady=12,
        )
        ctrl_card.pack(fill="x", padx=24, pady=(0, 12))

        self.select_btn = tk.Button(
            ctrl_card,
            text="Select Folder",
            font=("Sans", 10, "bold"),
            padx=16,
            pady=7,
            command=self.select_folder,
        )
        self._style_button(self.select_btn, ACCENT_AZURE, "#4364EB", TEXT_PRIMARY)
        self.select_btn.pack(side="left")

        self.folder_label = tk.Label(
            ctrl_card,
            text="No folder selected",
            anchor="w",
            font=("Sans", 10),
            fg=TEXT_MUTED,
            bg=BG_CARD,
        )
        self.folder_label.pack(side="left", padx=(12, 12), fill="x", expand=True)

        self.include_sub_var = tk.BooleanVar(value=True)
        self.sub_chk = tk.Checkbutton(
            ctrl_card,
            text="Include Subfolders",
            variable=self.include_sub_var,
            command=self.rescan_if_ready,
            font=("Sans", 10),
            fg=TEXT_PRIMARY,
            bg=BG_CARD,
            activebackground=BG_CARD,
            activeforeground=ACCENT_CHARTREUSE,
            selectcolor=BG_INPUT,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.sub_chk.pack(side="right")

        # Status & Progress Row (matching Auto Trim Videos: XX% • Total Time)
        status_row = tk.Frame(self.root, bg=BG_WINDOW)
        status_row.pack(fill="x", padx=24, pady=(0, 6))

        self.status_label = tk.Label(
            status_row,
            text="Ready when you are!",
            font=("Sans", 10, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_WINDOW,
            anchor="w",
        )
        self.status_label.pack(side="left")

        self.time_label = tk.Label(
            status_row,
            text="0%  •  Total Time: 00:00",
            font=("Sans", 10, "bold"),
            fg=TEXT_MUTED,
            bg=BG_WINDOW,
            anchor="e",
        )
        self.time_label.pack(side="right")

        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Suite.Horizontal.TProgressbar",
            troughcolor=BG_CARD,
            background=ACCENT_AZURE,
            bordercolor=BORDER_GRANITE,
            lightcolor=ACCENT_AZURE,
            darkcolor=ACCENT_AZURE,
            thickness=10,
        )
        style.configure(
            "Dark.Vertical.TScrollbar",
            background=BTN_SECONDARY,
            troughcolor=BG_INPUT,
            bordercolor=BG_INPUT,
            arrowcolor=TEXT_MUTED,
        )

        self.progress_bar = ttk.Progressbar(
            self.root,
            orient="horizontal",
            mode="determinate",
            maximum=100,
            style="Suite.Horizontal.TProgressbar",
        )
        self.progress_bar.pack(fill="x", padx=24, pady=(0, 8))

        # Rotating Quip Banner
        self.quip_label = tk.Label(
            self.root,
            text="Pick a folder to hunt down exact video twins.",
            font=("Sans", 9, "italic"),
            fg=ACCENT_CHARTREUSE,
            bg=BG_WINDOW,
        )
        self.quip_label.pack(fill="x", padx=24, pady=(0, 12))

        # 3-Card Scorecard
        cards_row = tk.Frame(self.root, bg=BG_WINDOW)
        cards_row.pack(fill="x", padx=24, pady=(0, 12))
        cards_row.columnconfigure((0, 1, 2), weight=1, uniform="cards")

        self.val_scanned, self.sub_scanned = self._make_stat_card(
            cards_row, 0, "VIDEOS SCANNED", "0 Files", "Waiting for folder", (0, 6)
        )
        self.val_dups, self.sub_dups = self._make_stat_card(
            cards_row, 1, "EXACT DUPLICATES", "0 Caught", "SHA-256 verified", (6, 6)
        )
        self.val_space, self.sub_space = self._make_stat_card(
            cards_row, 2, "SPACE RECLAIMABLE", "0 B", "Moved to _Duplicates", (6, 0)
        )

        # Preview Box Card
        preview_card = tk.Frame(
            self.root,
            bg=BG_INPUT,
            highlightbackground=BORDER_GRANITE,
            highlightthickness=1,
        )
        preview_card.pack(fill="both", expand=True, padx=24, pady=(0, 8))

        scrollbar = ttk.Scrollbar(preview_card, style="Dark.Vertical.TScrollbar")
        scrollbar.pack(side="right", fill="y")

        self.preview_box = tk.Listbox(
            preview_card,
            yscrollcommand=scrollbar.set,
            font=("Monospace", 10),
            bg=BG_INPUT,
            fg=ACCENT_CHARTREUSE,
            selectbackground=ACCENT_AZURE,
            selectforeground=TEXT_PRIMARY,
            highlightthickness=0,
            bd=0,
            activestyle="none",
        )
        self.preview_box.pack(side="left", fill="both", expand=True, padx=10, pady=8)
        scrollbar.config(command=self.preview_box.yview)

    def _make_stat_card(self, parent, col: int, title: str, initial_val: str, initial_sub: str, padx):
        card = tk.Frame(
            parent,
            bg=BG_CARD,
            highlightbackground=BORDER_GRANITE,
            highlightthickness=1,
            padx=14,
            pady=10,
        )
        card.grid(row=0, column=col, sticky="nsew", padx=padx)

        tk.Label(
            card,
            text=title,
            font=("Sans", 8, "bold"),
            fg=TEXT_MUTED,
            bg=BG_CARD,
            anchor="w",
        ).pack(fill="x")

        val_lbl = tk.Label(
            card,
            text=initial_val,
            font=("Sans", 15, "bold"),
            fg=ACCENT_ORANGE,
            bg=BG_CARD,
            anchor="w",
        )
        val_lbl.pack(fill="x", pady=(4, 2))

        sub_lbl = tk.Label(
            card,
            text=initial_sub,
            font=("Sans", 9),
            fg=TEXT_MUTED,
            bg=BG_CARD,
            anchor="w",
        )
        sub_lbl.pack(fill="x")

        return val_lbl, sub_lbl

    def format_bytes(self, num_bytes: int) -> str:
        if num_bytes >= 1024 ** 3:
            return f"{num_bytes / (1024 ** 3):.2f} GB"
        if num_bytes >= 1024 ** 2:
            return f"{num_bytes / (1024 ** 2):.1f} MB"
        if num_bytes >= 1024:
            return f"{num_bytes / 1024:.1f} KB"
        return f"{num_bytes} B"

    def update_progress_ui(self, status_text: str, pct=None, elapsed: float = 0.0, force: bool = False):
        now = time.monotonic()
        if (now - self.last_quip_update) >= 2.2:
            self.last_quip_update = now
            self.current_quip = random.choice(FUNNY_QUIPS)

        if force or (now - self.last_ui_update) >= 0.08:
            self.last_ui_update = now
            elapsed_str = format_duration(elapsed)
            pct_val = 0.0 if pct is None else max(0.0, min(100.0, pct))
            time_text = f"{int(pct_val)}%  •  Total Time: {elapsed_str}"
            quip_text = self.current_quip

            def apply():
                self.status_label.config(text=status_text)
                self.time_label.config(text=time_text)
                self.quip_label.config(text=quip_text)
                if pct is None:
                    if str(self.progress_bar["mode"]) != "indeterminate":
                        self.progress_bar.config(mode="indeterminate")
                        self.progress_bar.start(12)
                else:
                    if str(self.progress_bar["mode"]) != "determinate":
                        self.progress_bar.stop()
                        self.progress_bar.config(mode="determinate")
                    self.progress_bar["value"] = pct_val

            self.root.after(0, apply)

    def rescan_if_ready(self):
        if self.folder_path and os.path.isdir(self.folder_path):
            self.start_scan()

    def select_folder(self):
        initial = self.folder_path if os.path.isdir(self.folder_path) else (
            DEFAULT_DIR if os.path.isdir(DEFAULT_DIR) else os.path.expanduser("~")
        )
        chosen = filedialog.askdirectory(initialdir=initial)
        if not chosen:
            return
        self.folder_path = chosen
        self.folder_label.config(text=chosen, fg=TEXT_PRIMARY)

        dup_dir = os.path.join(self.folder_path, "_Duplicates")
        self.open_dup_btn.config(state="normal" if os.path.isdir(dup_dir) else "disabled")
        self.start_scan()

    def open_duplicates_folder(self):
        if not self.folder_path:
            return
        dup_dir = os.path.join(self.folder_path, "_Duplicates")
        target = dup_dir if os.path.isdir(dup_dir) else self.folder_path
        subprocess.Popen(["xdg-open", target])

    def start_scan(self):
        self.preview_box.delete(0, tk.END)
        self.duplicates_to_move = []
        self.move_btn.config(state="disabled", bg=BTN_SECONDARY, fg=TEXT_MUTED)
        self.select_btn.config(state="disabled")
        self.count_badge.config(text="Scanning...")
        self.val_scanned.config(text="...")
        self.sub_scanned.config(text="Discovering videos")
        self.val_dups.config(text="0 Caught")
        self.val_space.config(text="0 B")

        self.current_quip = random.choice(FUNNY_QUIPS)
        self.last_quip_update = time.monotonic()
        self.progress_bar.config(mode="indeterminate")
        self.progress_bar.start(12)
        self.status_label.config(text="Finding videos...")
        self.time_label.config(text="0%  •  Total Time: 00:00")
        self.quip_label.config(text=self.current_quip)

        include_subs = self.include_sub_var.get()
        threading.Thread(target=self.scan_folder, args=(include_subs,), daemon=True).start()

    def collect_videos(self, include_subs: bool, start_time: float):
        files = []
        if include_subs:
            for root_dir, dirs, filenames in os.walk(self.folder_path):
                dirs[:] = [
                    d for d in dirs
                    if d not in SKIP_DIRS and not d.startswith(".") and not d.endswith(".trickplay")
                ]
                for f in filenames:
                    if os.path.splitext(f)[1].lower() in VIDEO_EXTS:
                        files.append(os.path.join(root_dir, f))
                        self.update_progress_ui(
                            f"Finding videos: {len(files):,} found",
                            pct=None,
                            elapsed=time.monotonic() - start_time,
                        )
        else:
            for f in os.listdir(self.folder_path):
                full_p = os.path.join(self.folder_path, f)
                if os.path.isfile(full_p) and os.path.splitext(f)[1].lower() in VIDEO_EXTS:
                    files.append(full_p)
                    self.update_progress_ui(
                        f"Finding videos: {len(files):,} found",
                        pct=None,
                        elapsed=time.monotonic() - start_time,
                    )
        return files

    def scan_folder(self, include_subs: bool):
        try:
            start_time = time.monotonic()
            files = self.collect_videos(include_subs, start_time)
            total_files = len(files)

            if total_files == 0:
                self.root.after(0, lambda: self.finish_scan([], 0, time.monotonic() - start_time))
                return

            # Step 1: Group by exact file size (0% -> 15%)
            by_size = {}
            for idx, path in enumerate(files, 1):
                try:
                    size = os.path.getsize(path)
                    by_size.setdefault(size, []).append((path, size))
                except OSError:
                    continue
                elapsed = time.monotonic() - start_time
                pct = (idx / total_files) * 15.0
                self.update_progress_ui(f"Step 1/3 Sizes: {idx:,}/{total_files:,}", pct=pct, elapsed=elapsed)

            candidates = [item for group in by_size.values() if len(group) > 1 for item in group]
            total_candidates = len(candidates)

            # Step 2: Fast partial hash on size matches (15% -> 35%)
            by_fast_hash = {}
            for idx, (path, size) in enumerate(candidates, 1):
                try:
                    fh = fast_hash(path)
                    by_fast_hash.setdefault(fh, []).append((path, size))
                except OSError:
                    continue
                elapsed = time.monotonic() - start_time
                pct = 15.0 + (idx / max(1, total_candidates)) * 20.0
                self.update_progress_ui(
                    f"Step 2/3 Fast hash: {idx:,}/{total_candidates:,}", pct=pct, elapsed=elapsed
                )

            fast_matches = [item for group in by_fast_hash.values() if len(group) > 1 for item in group]
            total_fast = len(fast_matches)
            total_bytes_step3 = sum(size for _, size in fast_matches)

            # Step 3: Byte-accurate full SHA-256 verification (35% -> 100%)
            by_full_hash = {}
            bytes_processed = 0

            for idx, (path, size) in enumerate(fast_matches, 1):
                try:
                    hasher = hashlib.sha256()
                    with open(path, "rb") as f:
                        while True:
                            chunk = f.read(CHUNK_SIZE * 4)
                            if not chunk:
                                break
                            hasher.update(chunk)
                            bytes_processed += len(chunk)

                            elapsed = time.monotonic() - start_time
                            pct = 35.0 + (bytes_processed / max(1, total_bytes_step3)) * 65.0
                            self.update_progress_ui(
                                f"Step 3/3 Deep check: {idx:,}/{total_fast:,} files",
                                pct=pct,
                                elapsed=elapsed,
                            )
                    by_full_hash.setdefault(hasher.hexdigest(), []).append(path)
                except OSError:
                    continue

            found = []
            for group in by_full_hash.values():
                if len(group) > 1:
                    group.sort(key=keep_priority)
                    keeper = group[0]
                    for dup in group[1:]:
                        found.append((dup, keeper))

            elapsed = time.monotonic() - start_time
            self.root.after(0, lambda: self.finish_scan(found, total_files, elapsed))
        except Exception as err:
            self.root.after(0, lambda: self.scan_error(err))

    def finish_scan(self, found, total_scanned: int, elapsed: float):
        self.progress_bar.stop()
        self.progress_bar.config(mode="determinate", value=100)
        self.select_btn.config(state="normal")
        self.duplicates_to_move = found
        self.preview_box.delete(0, tk.END)

        total_bytes = 0
        for dup_path, keeper_path in found:
            dup_rel = os.path.relpath(dup_path, self.folder_path)
            keeper_rel = os.path.relpath(keeper_path, self.folder_path)
            fsize = os.path.getsize(dup_path)
            size_mb = fsize / (1024 * 1024)
            total_bytes += fsize
            self.preview_box.insert(tk.END, f"  {dup_rel} ({size_mb:.1f} MB)   →   dup of: {keeper_rel}")

        elapsed_str = format_duration(elapsed)
        self.time_label.config(text=f"100%  •  Total Time: {elapsed_str}")
        self.val_scanned.config(text=f"{total_scanned:,} Files")
        self.sub_scanned.config(text="Subfolders included" if self.include_sub_var.get() else "Top folder only")

        if found:
            space_str = self.format_bytes(total_bytes)
            self.count_badge.config(text=f"{len(found):,} Found")
            self.val_dups.config(text=f"{len(found):,} Caught")
            self.val_space.config(text=space_str)
            self.status_label.config(text=f"Scan complete! Caught {len(found):,} exact duplicate(s).")
            self.quip_label.config(text="Review the list below, then click Move Duplicates to quarantine them safely.")
            self.move_btn.config(state="normal", bg=ACCENT_ORANGE, fg="#111111")
        else:
            self.count_badge.config(text="0 Found")
            self.val_dups.config(text="0 Caught")
            self.val_space.config(text="0 B")
            self.preview_box.insert(tk.END, "  Squeaky clean — zero exact video duplicates found!")
            self.status_label.config(text="Scan complete! Zero duplicates found.")
            self.quip_label.config(text="Every video in this directory is one of a kind.")

    def scan_error(self, err):
        self.progress_bar.stop()
        self.select_btn.config(state="normal")
        self.status_label.config(text="Scan failed!")
        self.quip_label.config(text="Something interrupted the disk check.")
        messagebox.showerror("Error", f"Scan error:\n{err}")

    def move_duplicates(self):
        if not self.duplicates_to_move:
            return

        dest_dir = os.path.join(self.folder_path, "_Duplicates")
        os.makedirs(dest_dir, exist_ok=True)

        moved = 0
        try:
            for idx, (dup_path, _) in enumerate(self.duplicates_to_move, 1):
                if not os.path.exists(dup_path):
                    continue
                filename = os.path.basename(dup_path)
                target_path = os.path.join(dest_dir, filename)

                counter = 1
                stem, ext = os.path.splitext(filename)
                while os.path.exists(target_path):
                    target_path = os.path.join(dest_dir, f"{stem}_{counter}{ext}")
                    counter += 1

                shutil.move(dup_path, target_path)
                moved += 1
                pct = (idx / len(self.duplicates_to_move)) * 100
                self.progress_bar["value"] = pct
                self.status_label.config(
                    text=f"Moving duplicates: {idx:,}/{len(self.duplicates_to_move):,}..."
                )
                self.root.update_idletasks()

            self.open_dup_btn.config(state="normal")
            messagebox.showinfo("Done", f"Moved {moved:,} duplicate file(s) into:\n{dest_dir}")
            self.preview_box.delete(0, tk.END)
            self.preview_box.insert(tk.END, f"  Moved {moved:,} duplicate(s) safely into _Duplicates.")
            self.duplicates_to_move = []
            self.move_btn.config(state="disabled", bg=BTN_SECONDARY, fg=TEXT_MUTED)
            self.count_badge.config(text="0 Found")
            self.status_label.config(text=f"All done! Moved {moved:,} duplicate(s) to _Duplicates.")
            self.quip_label.config(text="Justice served. Click Open Duplicates Folder anytime to inspect or delete.")
        except Exception as err:
            messagebox.showerror("Error", f"Failed moving files:\n{err}")


if __name__ == "__main__":
    root = tk.Tk()
    app = VideoDedupeApp(root)
    root.mainloop()
