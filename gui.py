#!/usr/bin/env python3
"""Hauler desktop app (CustomTkinter)."""
import json
import os
import queue
import secrets
import shutil
import sys
import threading
import urllib.request
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk
import requests
from dotenv import load_dotenv

import bridge
import hauler

ctk.set_appearance_mode("dark")

BG, SIDE, PANEL, PANEL2, LINE = "#0a0c0b", "#0d100e", "#121615", "#1a1f1c", "#262c28"
FG, MUTED, GREEN, GREEN_D, RED, AMBER = "#eef2ef", "#8b968e", "#3ddc6f", "#2fb058", "#e5534b", "#e8b04a"
ON_GREEN = "#04140a"

SECTIONS = [
    ("images", "Images", "\U0001F5BC", "Decals, textures and UI images (PNG, JPEG)"),
    ("audio", "Audio", "\U0001F50A", "Sounds and music (MP3, OGG)"),
    ("models", "Models", "\U0001F9CA", "FBX and glTF models"),
    ("animations", "Animations", "\U0001F3C3", "Open Cloud can't upload these, so Hauler can't move them"),
]
KIND_SECTION = {"Image": "images", "Audio": "audio", "Mesh": "models", "Model": "models", "Animation": "animations"}
TYPE_SECTION = {"Decal": "images", "Audio": "audio", "Model": "models"}
SECTION_TYPE = {v: k for k, v in TYPE_SECTION.items()}
DONE_STATES = ("ok", "cached", "checked")

FONTS = {}


# ---------- helpers ----------
def data_dir() -> Path:
    base = os.getenv("APPDATA") or str(Path.home() / ".config")
    p = Path(base) / "Hauler"
    p.mkdir(parents=True, exist_ok=True)
    return p


def resource(rel: str) -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / rel


def plugins_dir() -> Path:
    return Path(os.getenv("LOCALAPPDATA") or Path.home()) / "Roblox" / "Plugins"


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def label(parent, text, font="n", color=FG, **kw):
    return ctk.CTkLabel(parent, text=text, font=FONTS[font], text_color=color, anchor="w", justify="left", **kw)


def button(parent, text, cmd, kind="ghost", width=0, **kw):
    if kind == "primary":
        colors = dict(fg_color=GREEN, hover_color=GREEN_D, text_color=ON_GREEN)
    elif kind == "danger":
        colors = dict(fg_color="#3a1d1b", hover_color="#512724", text_color=RED)
    else:
        colors = dict(fg_color=PANEL2, hover_color=LINE, text_color=FG)
    if width:
        kw["width"] = width
    return ctk.CTkButton(parent, text=text, command=cmd, font=FONTS["b"], corner_radius=10, height=36,
                         **colors, **kw)


def entry(parent, var, show=None, width=260, placeholder=""):
    kw = {"show": show} if show else {}
    return ctk.CTkEntry(parent, textvariable=var, width=width, height=38, corner_radius=10, border_width=1,
                        fg_color=PANEL2, border_color=LINE, text_color=FG, placeholder_text=placeholder,
                        font=FONTS["n"], **kw)


def switch(parent, text, var, command=None):
    return ctk.CTkSwitch(parent, text=text, variable=var, command=command, font=FONTS["n"], text_color=FG,
                         progress_color=GREEN, fg_color=LINE, button_color=FG, button_hover_color="#ffffff")


def pill(parent, text, color=MUTED, bg=PANEL2):
    return ctk.CTkLabel(parent, text=f"  {text}  ", font=FONTS["s"], text_color=color, fg_color=bg,
                        corner_radius=10, height=22)


def card(parent, title=None, sub=None, pad=(0, 16)):
    outer = ctk.CTkFrame(parent, fg_color=PANEL, corner_radius=16, border_width=1, border_color=LINE)
    outer.pack(fill="x", padx=28, pady=pad)
    inner = ctk.CTkFrame(outer, fg_color="transparent")
    inner.pack(fill="x", padx=20, pady=18)
    if title:
        label(inner, title, "h2").pack(anchor="w")
    if sub:
        label(inner, sub, "s", MUTED, wraplength=700).pack(anchor="w", pady=(2, 10))
    return inner


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        FONTS.update(
            n=ctk.CTkFont(family="Segoe UI", size=13), b=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            s=ctk.CTkFont(family="Segoe UI", size=12), h1=ctk.CTkFont(family="Segoe UI", size=28, weight="bold"),
            h2=ctk.CTkFont(family="Segoe UI", size=17, weight="bold"),
            big=ctk.CTkFont(family="Segoe UI", size=24, weight="bold"),
            icon=ctk.CTkFont(family="Segoe UI Emoji", size=24),
        )
        load_dotenv()
        self.title(f"Hauler v{hauler.__version__}")
        self.geometry("1180x820")
        self.minsize(1000, 720)
        self.configure(fg_color=BG)

        self.q = queue.Queue()
        self.stop_flag = threading.Event()
        self.worker = None
        self.rows = {}  # asset id -> {"iid", "section", "status"}
        self.order = []
        self._dirty = False
        self.run_stats = {"images": 0, "audio": 0, "models": 0}
        self.stats = {"images": 0, "audio": 0, "models": 0, **load_json(data_dir() / "stats.json", {})}

        self.key = ctk.StringVar(value=os.getenv("ROBLOX_API_KEY", ""))
        self.target = ctk.StringVar(value="group" if os.getenv("ROBLOX_GROUP_ID") else "user")
        self.target_id = ctk.StringVar(value=os.getenv("ROBLOX_GROUP_ID") or os.getenv("ROBLOX_USER_ID") or "")
        self.auto = ctk.BooleanVar(value=True)
        self.dry = ctk.BooleanVar(value=False)
        self.delay = ctk.StringVar(value="1.0")
        self.mapping_path = ctk.StringVar(value=str(data_dir() / "mapping.json"))
        self.sec_on = {k: ctk.BooleanVar(value=True) for k, *_ in SECTIONS if k != "animations"}

        self._style_tree()
        self._layout()
        self._start_bridge()
        self.show("dashboard")
        self.after(100, self._poll)
        threading.Thread(target=self._check_update, daemon=True).start()

    # ---------- layout ----------
    def _style_tree(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure("Treeview", background=PANEL2, fieldbackground=PANEL2, foreground=FG, borderwidth=0,
                     rowheight=28, font=("Segoe UI", 10))
        st.configure("Treeview.Heading", background=PANEL, foreground=MUTED, borderwidth=0,
                     font=("Segoe UI", 10, "bold"), relief="flat")
        st.map("Treeview", background=[("selected", GREEN_D)], foreground=[("selected", ON_GREEN)])

    def _layout(self):
        side = ctk.CTkFrame(self, fg_color=SIDE, corner_radius=0, width=230)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        label(side, "hauler", "h1", GREEN).pack(anchor="w", padx=24, pady=(26, 0))
        self.bridge_pill = pill(side, "studio bridge starting")
        self.bridge_pill.pack(anchor="w", padx=22, pady=(8, 24))

        self.nav = {}
        for name, icon in (("dashboard", "\u25A6"), ("setup", "\u2726"), ("activity", "\u2630"),
                           ("batch", "\u2795"), ("settings", "\u2699"), ("about", "\u24D8")):
            b = ctk.CTkButton(side, text=f"   {icon}   {name}", anchor="w", height=42, corner_radius=10,
                              fg_color="transparent", hover_color=PANEL, text_color=MUTED, font=FONTS["b"],
                              command=lambda n=name: self.show(n))
            b.pack(fill="x", padx=14, pady=2)
            self.nav[name] = b

        self.update_btn = button(side, "", None, "primary")
        self.update_pad = {"side": "bottom", "fill": "x", "padx": 16, "pady": 18}

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(side="right", fill="both", expand=True)
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=1)
        self.pages = {}
        for name in self.nav:
            if name == "activity":
                f = ctk.CTkFrame(body, fg_color="transparent")
            else:
                f = ctk.CTkScrollableFrame(body, fg_color="transparent", scrollbar_button_color=LINE,
                                           scrollbar_button_hover_color=MUTED)
            f.grid(row=0, column=0, sticky="nsew")
            self.pages[name] = f
            getattr(self, f"_page_{name}")(f)

    def show(self, name):
        for n, b in self.nav.items():
            b.configure(fg_color=PANEL2 if n == name else "transparent", text_color=GREEN if n == name else MUTED)
        self.pages[name].tkraise()

    def _header(self, p, title, sub=""):
        label(p, title, "h1").pack(anchor="w", padx=28, pady=(28, 2))
        label(p, sub, "n", MUTED, wraplength=760).pack(anchor="w", padx=28, pady=(0, 18))

    # ---------- dashboard ----------
    def _page_dashboard(self, p):
        self._header(p, "Dashboard", "Move everything at once, or one section at a time.")

        c = card(p)
        row = ctk.CTkFrame(c, fg_color="transparent")
        row.pack(fill="x")
        self.run_btn = button(row, "Run enabled sections", self._run_enabled, "primary")
        self.run_btn.pack(side="left")
        self.stop_btn = button(row, "Stop", self.stop_flag.set, "danger")
        self.stop_btn.pack(side="left", padx=10)
        self.stop_btn.configure(state="disabled")
        switch(row, "dry run (download + check only)", self.dry).pack(side="left", padx=14)
        self.job_pill = pill(row, "idle")
        self.job_pill.pack(side="right")
        self.bar = ctk.CTkProgressBar(c, height=8, progress_color=GREEN, fg_color=LINE)
        self.bar.set(0)
        self.bar.pack(fill="x", pady=(14, 8))
        self.queue_lbl = label(c, "Nothing queued. Scan a place in Studio, or add IDs on the batch page.", "s", MUTED)
        self.queue_lbl.pack(anchor="w")

        grid = ctk.CTkFrame(p, fg_color="transparent")
        grid.pack(fill="x", padx=22)
        grid.grid_columnconfigure((0, 1), weight=1, uniform="sec")
        self.sec = {}
        for i, (key, name, icon, desc) in enumerate(SECTIONS):
            supported = key != "animations"
            box = ctk.CTkFrame(grid, fg_color=PANEL, corner_radius=16, border_width=1, border_color=LINE)
            box.grid(row=i // 2, column=i % 2, sticky="nsew", padx=6, pady=6)
            inner = ctk.CTkFrame(box, fg_color="transparent")
            inner.pack(fill="both", expand=True, padx=18, pady=16)

            top = ctk.CTkFrame(inner, fg_color="transparent")
            top.pack(fill="x")
            ctk.CTkLabel(top, text=icon, font=FONTS["icon"], text_color=FG if supported else MUTED).pack(side="left")
            label(top, name, "h2", FG if supported else MUTED).pack(side="left", padx=10)
            tag = pill(top, "on" if supported else "not supported", GREEN if supported else AMBER)
            tag.pack(side="right")
            label(inner, desc, "s", MUTED, wraplength=330).pack(anchor="w", pady=(8, 10))
            counts = label(inner, "", "n", FG if supported else MUTED)
            counts.pack(anchor="w")
            life = label(inner, "", "s", MUTED)
            life.pack(anchor="w", pady=(2, 12))

            entry_ = {"tag": tag, "counts": counts, "life": life}
            if supported:
                bottom = ctk.CTkFrame(inner, fg_color="transparent")
                bottom.pack(fill="x")
                switch(bottom, "include", self.sec_on[key], command=self._refresh_cards).pack(side="left")
                button(bottom, "run only this", lambda k=key: self._run_only(k), width=120).pack(side="right")
            self.sec[key] = entry_
        self._refresh_cards()

    # ---------- setup ----------
    def _page_setup(self, p):
        self._header(p, "Setup", "Hauler only uses Open Cloud API keys. It never asks for your .ROBLOSECURITY cookie.")

        c = card(p, "API key & destination",
                 "Create a key at create.roblox.com/dashboard/credentials with Assets (read + write) and "
                 "Asset Delivery (read). Your key is never saved to disk.")
        row = ctk.CTkFrame(c, fg_color="transparent")
        row.pack(fill="x")
        self.key_entry = entry(row, self.key, show="\u2022", width=380, placeholder="paste API key")
        self.key_entry.pack(side="left")
        button(row, "show", self._toggle_key, width=70).pack(side="left", padx=(8, 0))
        button(row, "get key", lambda: webbrowser.open("https://create.roblox.com/dashboard/credentials"),
               width=80).pack(side="left", padx=(8, 0))
        button(row, "check key", self._check_key, width=90).pack(side="left", padx=(8, 0))
        self.key_status = label(c, "", "s", MUTED)
        self.key_status.pack(anchor="w", pady=(6, 12))

        row = ctk.CTkFrame(c, fg_color="transparent")
        row.pack(fill="x")
        label(row, "move assets to").pack(side="left", padx=(0, 12))
        ctk.CTkSegmentedButton(row, values=["user", "group"], variable=self.target, font=FONTS["b"],
                               selected_color=GREEN, selected_hover_color=GREEN_D, text_color=FG,
                               unselected_color=PANEL2, unselected_hover_color=LINE, fg_color=PANEL2).pack(side="left")
        entry(row, self.target_id, width=200, placeholder="user or group id").pack(side="left", padx=12)

        c = card(p, "Studio plugin", "Copies the Hauler plugin into your Roblox plugins folder. Restart Studio afterwards.")
        row = ctk.CTkFrame(c, fg_color="transparent")
        row.pack(fill="x")
        button(row, "install plugin", self._install_plugin, "primary").pack(side="left")
        button(row, "open folder", self._open_plugins).pack(side="left", padx=10)
        self.plugin_status = label(c, "", "s", MUTED, wraplength=700)
        self.plugin_status.pack(anchor="w", pady=(10, 0))

        c = card(p, "Studio connection",
                 "Paste this token into the Hauler panel in Studio once. It lets the plugin talk to this app "
                 "(local only, 127.0.0.1).")
        row = ctk.CTkFrame(c, fg_color="transparent")
        row.pack(fill="x")
        self.token_var = ctk.StringVar()
        self.token_entry = entry(row, self.token_var, show="\u2022", width=380)
        self.token_entry.pack(side="left")
        button(row, "show", self._toggle_token, width=70).pack(side="left", padx=(8, 0))
        button(row, "copy", self._copy_token, "primary", width=70).pack(side="left", padx=(8, 0))
        self.token_var.trace_add("write", lambda *_: self.token_var.set(self.token)
                                 if getattr(self, "token", None) and self.token_var.get() != self.token else None)
        switch(c, "Start uploading as soon as Studio sends assets", self.auto).pack(anchor="w", pady=(14, 0))

    # ---------- activity ----------
    def _page_activity(self, p):
        self._header(p, "Activity", "Every asset in the queue, live.")
        c = ctk.CTkFrame(p, fg_color=PANEL, corner_radius=16, border_width=1, border_color=LINE)
        c.pack(fill="both", expand=True, padx=28, pady=(0, 14))
        wrap = ctk.CTkFrame(c, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=14, pady=14)
        self.tree = ttk.Treeview(wrap, columns=("id", "section", "status", "result"), show="headings")
        for col, w in (("id", 150), ("section", 100), ("status", 100), ("result", 420)):
            self.tree.heading(col, text=col)
            self.tree.column(col, width=w, anchor="w")
        sb = ctk.CTkScrollbar(wrap, command=self.tree.yview, button_color=LINE, button_hover_color=MUTED)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        self.log_box = ctk.CTkTextbox(p, height=170, fg_color=PANEL, text_color=FG, corner_radius=16,
                                      border_width=1, border_color=LINE, font=ctk.CTkFont(family="Consolas", size=12))
        self.log_box.pack(fill="x", padx=28, pady=(0, 20))
        self.log_box.configure(state="disabled")

    # ---------- batch ----------
    def _page_batch(self, p):
        self._header(p, "Batch", "Paste asset IDs: plain numbers, a JSON list, or the plugin's export.")
        c = card(p)
        self.ids_box = ctk.CTkTextbox(c, height=260, fg_color=PANEL2, text_color=FG, corner_radius=12,
                                      border_width=1, border_color=LINE, font=ctk.CTkFont(family="Consolas", size=13))
        self.ids_box.pack(fill="x")
        row = ctk.CTkFrame(c, fg_color="transparent")
        row.pack(fill="x", pady=(14, 0))
        button(row, "load from file", self._load_file).pack(side="left")
        button(row, "add to queue", lambda: self._queue_from_box(False)).pack(side="left", padx=10)
        button(row, "add & run enabled", lambda: self._queue_from_box(True), "primary").pack(side="left")

    # ---------- settings ----------
    def _page_settings(self, p):
        self._header(p, "Settings")
        c = card(p, "Uploads")
        row = ctk.CTkFrame(c, fg_color="transparent")
        row.pack(fill="x", pady=(0, 12))
        label(row, "delay between assets (seconds)").pack(side="left")
        entry(row, self.delay, width=80).pack(side="left", padx=12)
        row = ctk.CTkFrame(c, fg_color="transparent")
        row.pack(fill="x")
        label(row, "mapping file").pack(side="left")
        entry(row, self.mapping_path, width=420).pack(side="left", padx=12)
        button(row, "browse", self._pick_mapping, width=80).pack(side="left")
        label(c, "Re-runs skip assets already in the mapping file, so you can resume or run other sections later.",
              "s", MUTED).pack(anchor="w", pady=(12, 0))

    # ---------- about ----------
    def _page_about(self, p):
        self._header(p, "About", f"Hauler v{hauler.__version__}")
        c = card(p)
        for line in (
            "Moves Roblox assets you own to a new user or group using Open Cloud.",
            "Only use it on assets you own or have permission to move.",
            "Supported: images, audio, and FBX/glTF models. Animations and Roblox-format meshes aren't supported by Open Cloud.",
            "No cookies, ever. Revoke your API key any time at create.roblox.com.",
        ):
            label(c, line, "n", MUTED, wraplength=720).pack(anchor="w", pady=3)
        row = ctk.CTkFrame(c, fg_color="transparent")
        row.pack(anchor="w", pady=(14, 0))
        button(row, "github", lambda: webbrowser.open(f"https://github.com/{hauler.REPO}")).pack(side="left")
        button(row, "open data folder",
               lambda: os.startfile(data_dir()) if hasattr(os, "startfile") else None).pack(side="left", padx=10)

    # ---------- bridge ----------
    def _start_bridge(self):
        cfg_path = data_dir() / "config.json"
        cfg = load_json(cfg_path, {})
        if not cfg.get("token"):
            cfg["token"] = secrets.token_urlsafe(24)
            cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
        self.token = cfg["token"]
        self.token_var.set(self.token)
        self.bridge = bridge.Bridge(self.token, lambda assets: self.q.put(("scan", assets)), hauler.__version__)
        if self.bridge.start():
            self.bridge_pill.configure(text="  studio bridge online  ", text_color=GREEN)
        else:
            self.bridge_pill.configure(text="  bridge offline (port busy)  ", text_color=RED)

    def _toggle_key(self):
        self.key_entry.configure(show="" if self.key_entry.cget("show") else "\u2022")

    def _toggle_token(self):
        self.token_entry.configure(show="" if self.token_entry.cget("show") else "\u2022")

    def _copy_token(self):
        self.clipboard_clear()
        self.clipboard_append(self.token)
        self.plugin_status.configure(text="Token copied. Paste it into the Hauler panel in Studio.", text_color=GREEN)

    # ---------- setup actions ----------
    def _check_key(self):
        key = self.key.get().strip()
        if not key:
            self.key_status.configure(text="Enter a key first.", text_color=RED)
            return
        self.key_status.configure(text="Checking...", text_color=MUTED)

        def work():
            try:
                r = requests.get(f"{hauler.BASE}/assets/v1/operations/check", headers={"x-api-key": key}, timeout=15)
                if r.status_code == 401:
                    self.q.put(("key", ("Roblox rejected this key (invalid or expired).", False)))
                elif r.status_code == 403:
                    self.q.put(("key", ("Key recognized, but it lacks Assets permission or your IP isn't allowed.", False)))
                else:
                    self.q.put(("key", ("Key accepted by Roblox.", True)))
            except requests.RequestException as e:
                self.q.put(("key", (f"Couldn't reach Roblox: {e}", False)))

        threading.Thread(target=work, daemon=True).start()

    def _install_plugin(self):
        try:
            dest = plugins_dir()
            dest.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(resource("plugin/Hauler.plugin.lua"), dest / "Hauler.lua")
            self.plugin_status.configure(text=f"Installed to {dest}. Restart Roblox Studio to load it.", text_color=GREEN)
        except Exception as e:
            self.plugin_status.configure(text=f"Couldn't install: {e}", text_color=RED)

    def _open_plugins(self):
        d = plugins_dir()
        d.mkdir(parents=True, exist_ok=True)
        if hasattr(os, "startfile"):
            os.startfile(d)

    def _load_file(self):
        path = filedialog.askopenfilename(filetypes=[("JSON / text", "*.json *.txt"), ("All files", "*.*")])
        if path:
            self.ids_box.delete("1.0", "end")
            self.ids_box.insert("1.0", Path(path).read_text(encoding="utf-8"))

    def _pick_mapping(self):
        path = filedialog.asksaveasfilename(defaultextension=".json", initialfile="mapping.json", confirmoverwrite=False)
        if path:
            self.mapping_path.set(path)

    # ---------- queue ----------
    def _queue_from_box(self, run):
        assets = hauler.parse_assets(self.ids_box.get("1.0", "end"))
        if not assets:
            return messagebox.showerror("Hauler", "Add at least one asset ID.")
        self._set_queue(assets)
        self.show("dashboard")
        if run:
            self._run_enabled()

    def _set_queue(self, assets):
        self.tree.delete(*self.tree.get_children())
        self.rows, self.order = {}, []
        for aid, kind in assets:
            sec = KIND_SECTION.get(kind, "unknown")
            status = "unsupported" if sec == "animations" else "queued"
            detail = "animations can't be moved with Open Cloud" if sec == "animations" else ""
            iid = self.tree.insert("", "end", values=(aid, sec, status, detail))
            self.rows[aid] = {"iid": iid, "section": sec, "status": status}
            self.order.append(aid)
        self.bar.set(0)
        self.bridge.update(mapping={})
        self._dirty = True

    def _refresh_cards(self):
        total = {k: {"queued": 0, "done": 0, "failed": 0} for k in self.sec}
        unsorted = 0
        for meta in self.rows.values():
            sec, st = meta["section"], meta["status"]
            if sec == "unknown":
                unsorted += 1
                continue
            bucket = "done" if st in DONE_STATES else "failed" if st == "failed" else "queued"
            total[sec][bucket] += 1
        for key, widgets in self.sec.items():
            t = total[key]
            if key == "animations":
                n = sum(t.values())
                widgets["counts"].configure(text=f"{n} found in queue" if n else "none found")
                continue
            widgets["counts"].configure(text=f"{t['queued']} queued   \u00b7   {t['done']} done   \u00b7   {t['failed']} failed")
            widgets["life"].configure(text=f"{self.stats.get(key, 0)} moved so far")
            on = self.sec_on[key].get()
            widgets["tag"].configure(text="  on  " if on else "  off  ", text_color=GREEN if on else MUTED)
        n = len(self.rows)
        if n:
            extra = f" ({unsorted} unsorted until downloaded)" if unsorted else ""
            self.queue_lbl.configure(text=f"{n} assets in the queue{extra}.")
        else:
            self.queue_lbl.configure(text="Nothing queued. Scan a place in Studio, or add IDs on the batch page.")

    # ---------- running ----------
    def _run_enabled(self):
        self._start_job({k for k, v in self.sec_on.items() if v.get()})

    def _run_only(self, key):
        self._start_job({key})

    def _start_job(self, sections):
        if self.worker and self.worker.is_alive():
            return self._log("A job is already running.")
        if not sections:
            return messagebox.showinfo("Hauler", "Turn on at least one section first.")
        ids = [i for i in self.order if self.rows[i]["section"] in sections or self.rows[i]["section"] == "unknown"]
        if not ids:
            return messagebox.showinfo("Hauler", "Nothing queued for those sections. Send assets from Studio or use the batch page.")
        key, tid = self.key.get().strip(), self.target_id.get().strip()
        if not key:
            self.show("setup")
            return messagebox.showerror("Hauler", "Enter your Open Cloud API key on the setup page.")
        if not self.dry.get() and not tid.isdigit():
            self.show("setup")
            return messagebox.showerror("Hauler", "Enter the numeric user or group ID to move assets to.")
        try:
            delay = max(0.0, float(self.delay.get()))
        except ValueError:
            delay = 1.0

        creator = {"groupId": tid} if self.target.get() == "group" else {"userId": tid}
        allowed = {SECTION_TYPE[s] for s in sections if s in SECTION_TYPE}
        dry, mpath = self.dry.get(), self.mapping_path.get() or "mapping.json"
        self.stop_flag.clear()
        self.run_stats = {"images": 0, "audio": 0, "models": 0}
        self.bridge.update(status="running", done=0, total=len(ids), failed=0)
        self.run_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.bar.set(0)
        self.job_pill.configure(text="  running  ", text_color=GREEN)

        def work():
            status = "done"
            try:
                hauler.haul(
                    ids, key, creator, mapping_path=mpath, failed_path=str(Path(mpath).with_name("failed.json")),
                    delay=delay, dry_run=dry, allowed_types=allowed,
                    log=lambda m: self.q.put(("log", m)),
                    should_stop=self.stop_flag.is_set,
                    progress=lambda d, t: self.q.put(("prog", (d, t))),
                    on_result=lambda *a: self.q.put(("row", a)),
                )
                if self.stop_flag.is_set():
                    status = "stopped"
            except Exception as e:
                status = "error"
                self.q.put(("log", f"Error: {e}"))
            self.q.put(("done", status))

        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    # ---------- events ----------
    def _log(self, msg):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", msg + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _poll(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                getattr(self, f"_ev_{kind}")(val)
        except queue.Empty:
            pass
        if self._dirty:
            self._dirty = False
            self._refresh_cards()
        self.after(100, self._poll)

    def _ev_log(self, msg):
        self._log(msg)

    def _ev_key(self, val):
        self.key_status.configure(text=val[0], text_color=GREEN if val[1] else RED)

    def _ev_prog(self, val):
        done, total = val
        self.bar.set(done / max(total, 1))
        self.bridge.update(done=done, total=total)

    def _ev_row(self, val):
        old, status, detail, atype = val
        meta = self.rows.get(old)
        if status in ("ok", "cached"):
            self.bridge.add_mapping(old, detail)
        elif status == "failed":
            self.bridge.add_failed()
        if atype in TYPE_SECTION and meta:
            meta["section"] = TYPE_SECTION[atype]
        if status == "ok" and atype in TYPE_SECTION:
            self.run_stats[TYPE_SECTION[atype]] += 1
        if meta:
            meta["status"] = status
            shown = f"-> {detail}" if status in ("ok", "cached") else detail
            self.tree.item(meta["iid"], values=(old, meta["section"], status, shown))
        self._dirty = True

    def _ev_done(self, status):
        self.run_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self.bridge.update(status=status)
        self.job_pill.configure(text=f"  {status}  ", text_color=GREEN if status == "done" else RED)
        for k, v in self.run_stats.items():
            self.stats[k] = self.stats.get(k, 0) + v
        try:
            (data_dir() / "stats.json").write_text(json.dumps(self.stats), encoding="utf-8")
        except OSError:
            pass
        self._dirty = True

    def _ev_scan(self, assets):
        if not assets:
            return self._log("Plugin sent an empty list.")
        self._log(f"Studio sent {len(assets)} assets.")
        self._set_queue(assets)
        self.show("dashboard")
        self.bridge.update(status="queued", done=0, total=len(assets), failed=0)
        if self.auto.get():
            self._run_enabled()
        else:
            self._log("Press a run button when you're ready.")

    def _ev_update(self, val):
        tag, url = val
        self.update_btn.configure(text=f"update to v{tag}", command=lambda: webbrowser.open(url))
        self.update_btn.pack(**self.update_pad)

    def _check_update(self):
        """Quietly look for a newer GitHub release. Fails silently when offline."""
        try:
            req = urllib.request.Request(f"https://api.github.com/repos/{hauler.REPO}/releases/latest",
                                         headers={"User-Agent": "Hauler"})
            with urllib.request.urlopen(req, timeout=8) as r:
                data = json.load(r)
            tag = data["tag_name"].lstrip("v")
            as_tuple = lambda v: tuple(int(x) for x in v.split("."))
            if as_tuple(tag) > as_tuple(hauler.__version__):
                self.q.put(("update", (tag, data["html_url"])))
        except Exception:
            pass


if __name__ == "__main__":
    App().mainloop()
