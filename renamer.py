#!/usr/bin/env python3
import os
import re
import subprocess
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

VIDEO_EXTS = {".mp4", ".m4v", ".mkv", ".webm", ".mov", ".avi", ".wmv", ".flv"}
DEFAULT_DIR = os.path.expanduser("~/Videos/Screengrabs/Trimmed")

# Palette matching Auto Trim Videos (Ubuntu Dark + Orange + Chartreuse + Royal Azure + Granite)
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


class VideoRenamerApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Video Renamer")
        self.root.geometry("840x615")
        self.root.minsize(780, 560)
        self.root.configure(bg=BG_WINDOW)

        self.folder_path = ""
        self.rename_plan = []
        self.last_undo_map = []

        self._build_ui()

        # Automatically load Trimmed/ folder if it exists
        if os.path.isdir(DEFAULT_DIR):
            self.load_folder(DEFAULT_DIR)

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
        # Footer packed FIRST with side="bottom" so buttons NEVER get squished
        footer = tk.Frame(self.root, bg=BG_WINDOW)
        footer.pack(side="bottom", fill="x", padx=24, pady=(8, 20))

        self.open_folder_btn = tk.Button(
            footer,
            text="Open Folder",
            font=("Sans", 10, "bold"),
            padx=18,
            pady=10,
            command=self.open_current_folder,
            state="disabled",
        )
        self._style_button(self.open_folder_btn, BTN_SECONDARY, BTN_SECONDARY_HOVER, TEXT_PRIMARY)
        self.open_folder_btn.pack(side="left")

        self.undo_btn = tk.Button(
            footer,
            text="Undo Last Rename",
            font=("Sans", 10, "bold"),
            padx=16,
            pady=10,
            command=self.undo_last_rename,
            state="disabled",
        )
        self._style_button(self.undo_btn, BTN_SECONDARY, BTN_SECONDARY_HOVER, TEXT_MUTED)
        self.undo_btn.pack(side="left", padx=(10, 0))

        self.rename_btn = tk.Button(
            footer,
            text="Rename Files",
            font=("Sans", 10, "bold"),
            padx=24,
            pady=10,
            command=self.execute_rename,
        )
        self._style_button(self.rename_btn, ACCENT_ORANGE, ACCENT_ORANGE_HOVER, "#111111")
        self.rename_btn.pack(side="right")

        # Header Bar
        header = tk.Frame(self.root, bg=BG_WINDOW)
        header.pack(fill="x", padx=24, pady=(20, 12))

        tk.Label(
            header,
            text="Video Renamer",
            font=("Sans", 18, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_WINDOW,
        ).pack(side="left")

        self.count_badge = tk.Label(
            header,
            text="0 Ready",
            font=("Sans", 10, "bold"),
            fg="#111111",
            bg=ACCENT_ORANGE,
            padx=12,
            pady=4,
        )
        self.count_badge.pack(side="right")

        # Top Control Card (Folder + Base Name + Options)
        ctrl_card = tk.Frame(
            self.root,
            bg=BG_CARD,
            highlightbackground=BORDER_GRANITE,
            highlightthickness=1,
            padx=16,
            pady=14,
        )
        ctrl_card.pack(fill="x", padx=24, pady=(0, 12))

        # Row 1: Folder Selection
        row1 = tk.Frame(ctrl_card, bg=BG_CARD)
        row1.pack(fill="x", pady=(0, 12))

        self.select_btn = tk.Button(
            row1,
            text="Select Folder",
            font=("Sans", 10, "bold"),
            padx=16,
            pady=7,
            command=self.select_folder,
        )
        self._style_button(self.select_btn, ACCENT_AZURE, "#4364EB", TEXT_PRIMARY)
        self.select_btn.pack(side="left")

        self.folder_label = tk.Label(
            row1,
            text="No folder selected",
            anchor="w",
            font=("Sans", 10),
            fg=TEXT_MUTED,
            bg=BG_CARD,
        )
        self.folder_label.pack(side="left", padx=(12, 0), fill="x", expand=True)

        # Row 2: Base Name, Checkbox & Smartnaming
        row2 = tk.Frame(ctrl_card, bg=BG_CARD)
        row2.pack(fill="x")

        tk.Label(
            row2,
            text="BASE NAME",
            font=("Sans", 9, "bold"),
            fg=TEXT_MUTED,
            bg=BG_CARD,
        ).pack(side="left")

        self.base_name_var = tk.StringVar()
        self.base_name_var.trace_add("write", lambda *_: self.build_preview())

        self.name_entry = tk.Entry(
            row2,
            textvariable=self.base_name_var,
            width=28,
            font=("Sans", 10, "bold"),
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            insertbackground=ACCENT_ORANGE,
            relief="flat",
            highlightbackground=BORDER_GRANITE,
            highlightthickness=1,
        )
        self.name_entry.pack(side="left", padx=(10, 14), ipady=6)

        self.renumber_all_var = tk.BooleanVar(value=False)
        self.renumber_all_var.trace_add("write", lambda *_: self.build_preview())
        self.renumber_chk = tk.Checkbutton(
            row2,
            text="Renumber ALL from 00",
            variable=self.renumber_all_var,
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
        self.renumber_chk.pack(side="left")

        self.copy_btn = tk.Button(
            row2,
            text="Copy VDH Smartnaming",
            font=("Sans", 9, "bold"),
            padx=12,
            pady=7,
            command=self.copy_smartnaming,
        )
        self._style_button(self.copy_btn, BTN_SECONDARY, BTN_SECONDARY_HOVER, ACCENT_CHARTREUSE)
        self.copy_btn.pack(side="right")

        # Sub-header Status Line
        status_row = tk.Frame(self.root, bg=BG_WINDOW)
        status_row.pack(fill="x", padx=24, pady=(2, 6))

        tk.Label(
            status_row,
            text="PREVIEW (FILES TO BE RENAMED)",
            font=("Sans", 10, "bold"),
            fg=TEXT_MUTED,
            bg=BG_WINDOW,
        ).pack(side="left")

        self.status_label = tk.Label(
            status_row,
            text="Existing numbered: 0  •  Ready to rename: 0",
            font=("Sans", 10),
            fg=TEXT_MUTED,
            bg=BG_WINDOW,
        )
        self.status_label.pack(side="right")

        # Preview Card
        preview_card = tk.Frame(
            self.root,
            bg=BG_INPUT,
            highlightbackground=BORDER_GRANITE,
            highlightthickness=1,
        )
        preview_card.pack(fill="both", expand=True, padx=24, pady=(0, 8))

        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Dark.Vertical.TScrollbar",
            background=BTN_SECONDARY,
            troughcolor=BG_INPUT,
            bordercolor=BG_INPUT,
            arrowcolor=TEXT_MUTED,
        )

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

    def load_folder(self, chosen: str):
        self.folder_path = chosen
        self.folder_label.config(text=chosen, fg=TEXT_PRIMARY)
        self.open_folder_btn.config(state="normal")

        folder_name = os.path.basename(chosen.rstrip("/"))
        clean_name = folder_name.lstrip("@")
        if clean_name:
            clean_name = clean_name[0].upper() + clean_name[1:]
        self.base_name_var.set(clean_name)

    def select_folder(self):
        initial = self.folder_path if os.path.isdir(self.folder_path) else (
            DEFAULT_DIR if os.path.isdir(DEFAULT_DIR) else os.path.expanduser("~")
        )
        chosen = filedialog.askdirectory(initialdir=initial)
        if not chosen:
            return
        self.load_folder(chosen)

    def open_current_folder(self):
        if self.folder_path and os.path.isdir(self.folder_path):
            subprocess.Popen(["xdg-open", self.folder_path])

    def is_video(self, filename: str) -> bool:
        _, ext = os.path.splitext(filename)
        return ext.lower() in VIDEO_EXTS

    def unnumbered_sort_key(self, filename: str):
        full_path = os.path.join(self.folder_path, filename)
        mtime = os.path.getmtime(full_path)
        stem, _ = os.path.splitext(filename)
        bracket_match = re.search(r"\((\d+)\)$", stem)
        if bracket_match:
            return (1, int(bracket_match.group(1)), mtime)
        return (0, 0, mtime)

    def build_preview(self):
        self.preview_box.delete(0, tk.END)
        self.rename_plan = []

        if not self.folder_path or not os.path.isdir(self.folder_path):
            self.count_badge.config(text="0 Ready")
            return

        base_name = self.base_name_var.get().strip()
        if not base_name:
            self.count_badge.config(text="0 Ready")
            return

        video_files = [
            f for f in os.listdir(self.folder_path)
            if os.path.isfile(os.path.join(self.folder_path, f)) and self.is_video(f)
        ]

        numbered_pattern = re.compile(r" - (\d+)$")
        already_numbered = []
        unnumbered = []

        for f in video_files:
            stem, _ = os.path.splitext(f)
            match = numbered_pattern.search(stem)
            if match:
                already_numbered.append((int(match.group(1)), f))
            else:
                unnumbered.append(f)

        already_numbered.sort(key=lambda item: item[0])
        unnumbered.sort(key=self.unnumbered_sort_key)

        if self.renumber_all_var.get():
            ordered_files = [f for _, f in already_numbered] + unnumbered
            next_num = 0
        else:
            ordered_files = unnumbered
            next_num = (already_numbered[-1][0] + 1) if already_numbered else 0

        for old_name in ordered_files:
            _, ext = os.path.splitext(old_name)
            new_name = f"{base_name} - {next_num:02d}{ext.lower()}"
            next_num += 1
            if old_name != new_name:
                self.rename_plan.append((old_name, new_name))
                self.preview_box.insert(tk.END, f"  {old_name}   →   {new_name}")

        if not self.rename_plan:
            self.preview_box.insert(tk.END, "  All video files in this folder already match the naming pattern.")

        ready_count = len(self.rename_plan)
        self.count_badge.config(text=f"{ready_count} Ready")
        self.status_label.config(
            text=f"Existing numbered: {len(already_numbered)}  •  Ready to rename: {ready_count}"
        )

    def execute_rename(self):
        if not self.rename_plan:
            messagebox.showinfo("Nothing to Rename", "All video files are already properly named.")
            return

        temp_map = []
        completed_pairs = []
        try:
            for idx, (old_name, new_name) in enumerate(self.rename_plan):
                old_path = os.path.join(self.folder_path, old_name)
                _, ext = os.path.splitext(new_name)
                tmp_name = f"__tmp_renamer_{idx}_{os.getpid()}__{ext}"
                tmp_path = os.path.join(self.folder_path, tmp_name)
                if os.path.exists(old_path):
                    os.rename(old_path, tmp_path)
                    temp_map.append((tmp_path, old_name, new_name))

            renamed_count = 0
            for tmp_path, old_name, new_name in temp_map:
                final_path = os.path.join(self.folder_path, new_name)
                if os.path.exists(final_path):
                    messagebox.showwarning("Skipped", f"Target already exists, skipping: {new_name}")
                    continue
                os.rename(tmp_path, final_path)
                completed_pairs.append((self.folder_path, old_name, new_name))
                renamed_count += 1

            if completed_pairs:
                self.last_undo_map = completed_pairs
                self.undo_btn.config(state="normal", fg=TEXT_PRIMARY)

            messagebox.showinfo("Success", f"Successfully renamed {renamed_count} file(s)!")
        except Exception as err:
            messagebox.showerror("Error", f"Rename failed:\n{err}")
        finally:
            self.build_preview()

    def undo_last_rename(self):
        if not self.last_undo_map:
            return

        try:
            temp_undo = []
            for idx, (folder, old_name, new_name) in enumerate(self.last_undo_map):
                cur_path = os.path.join(folder, new_name)
                _, ext = os.path.splitext(old_name)
                tmp_path = os.path.join(folder, f"__tmp_undo_{idx}_{os.getpid()}__{ext}")
                if os.path.exists(cur_path):
                    os.rename(cur_path, tmp_path)
                    temp_undo.append((tmp_path, os.path.join(folder, old_name)))

            restored = 0
            for tmp_path, orig_path in temp_undo:
                if not os.path.exists(orig_path):
                    os.rename(tmp_path, orig_path)
                    restored += 1

            self.last_undo_map = []
            self.undo_btn.config(state="disabled", fg=TEXT_MUTED)
            messagebox.showinfo("Undone", f"Restored {restored} original filename(s).")
        except Exception as err:
            messagebox.showerror("Undo Error", f"Could not undo rename:\n{err}")
        finally:
            self.build_preview()

    def copy_smartnaming(self):
        base_name = self.base_name_var.get().strip() or "Creator"
        toml_text = (
            "# Default rule:\n"
            "max_length = 64\n"
            "template = '%title'\n\n"
            "[[rule]]\n"
            "url = 'onlyfans.com'\n"
            "max_length = 64\n"
            f"template = '{base_name} - '\n"
        )
        self.root.clipboard_clear()
        self.root.clipboard_append(toml_text)
        self.root.update()
        self.copy_btn.config(text="Copied!", fg="#111111", bg=ACCENT_CHARTREUSE)
        self.root.after(
            2000,
            lambda: self.copy_btn.config(text="Copy VDH Smartnaming", fg=ACCENT_CHARTREUSE, bg=BTN_SECONDARY),
        )


if __name__ == "__main__":
    root = tk.Tk()
    app = VideoRenamerApp(root)
    root.mainloop()
