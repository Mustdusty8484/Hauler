#!/usr/bin/env python3
"""Hauler desktop app (tkinter, no extra dependencies)."""
import json
import os
import queue
import secrets
import shutil
import sys
import threading
import tkinter as tk
import urllib.request
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import requests
from dotenv import load_dotenv

import bridge
import hauler

BG, SIDE, PANEL, PANEL2, LINE = "#0b0d0c", "#0e1110", "#131715", "#1a1f1c", "#252b27"
FG, MUTED, GREEN, GREEN_D, RED = "#e8ece9", "#8a948d", "#3ddc6f", "#2fb058", "#e5534b"
FONT, FONT_B = ("Segoe UI", 10), ("Segoe UI", 10, "bold")
H1, H2 = ("Segoe UI", 20, "bold"), ("Segoe UI", 13, "bold")

TYPE_NAMES = {"Decal": "image", "Audio": "audio", "Model": "model"}
STAT_KEYS = {"Decal": "images", "Audio": "audio", "Model": "models"}


# ---------- small helpers ----------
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


def lbl(parent, text, fg=FG, font=FONT, **kw):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=fg, font=font, anchor="w", justify="left", **kw)


def btn(parent, text, cmd, primary=False):
    return tk.Button(
        parent, text=text, command=cmd, relief="flat", bd=0, padx=14, pady=6, cursor="hand2", font=FONT_B,
        bg=GREEN if primary else PANEL2, fg="#04140a" if primary else FG,
        activebackground=GREEN_D if primary else LINE, activeforeground="#04140a" if primary else FG,
    )


def entry(parent, var, show=None, width=30):
    return tk.Entry(
        parent, textvariable=var, show=show, width=width, relief="flat", font=FONT, bg=PANEL2, fg=FG,
        insertbackground=FG, highlightthickness=1, highlightbackground=LINE, highlightcolor=GREEN,
    )


def check(parent, text, var):
    return tk.Checkbutton(parent, text=text, variable=var, bg=parent["bg"], fg=FG, selectcolor=PANEL2,
                          activebackground=parent["bg"], activeforeground=FG, font=FONT, bd=0, highlightthickness=0)


def card(parent, tag, title, note=None):
    outer = tk.Frame(parent, bg=PANEL, highlightthickness=1, highlightbackground=LINE)
    outer.pack(fill="x", padx=24, pady=(0, 14))
    inner = tk.Frame(outer, bg=PANEL)
    inner.pack(fill="x", padx=18, pady=16)
    lbl(inner, tag, fg=GREEN, font=("Segoe UI", 8, "bold")).pack(anchor="w")
    lbl(inner, title, font=H2).pack(anchor="w", pady=(2, 4))
    if note:
        lbl(inner, note, fg=MUTED, wraplength=640).pack(anchor="w", pady=(0, 8))
    return inner


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        load_dotenv()
        self.title(f"Hauler v{hauler.__version__}")
        self.geometry("1020x800")
        self.minsize(900, 700)
        self.configure(bg=BG)

        self.q = queue.Queue()
        self.stop_flag = threading.Event()
        self.worker = None
        self.queue_ids = []
        self.rows = {}
        self.run_stats = {"images": 0, "audio": 0, "models": 0}
        self.stats = {"images": 0, "audio": 0, "models": 0, **load_json(data_dir() / "stats.json", {})}

        self.key = tk.StringVar(value=os.getenv("ROBLOX_API_KEY", ""))
        self.target = tk.StringVar(value="group" if os.getenv("ROBLOX_GROUP_ID") else "user")
        self.target_id = tk.StringVar(value=os.getenv("ROBLOX_GROUP_ID") or os.getenv("ROBLOX_USER_ID") or "")
        self.auto = tk.BooleanVar(value=True)
        self.dry = tk.BooleanVar(value=False)
        self.delay = tk.DoubleVar(value=1.0)
        self.mapping_path = tk.StringVar(value=str(data_dir() / "mapping.json"))

        self._style()
        self._layout()
        self._start_bridge()
        self.show("setup")
        self.after(100, self._poll)
        threading.Thread(target=self._check_update, daemon=True).start()

    # ---------- layout ----------
    def _style(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure("Treeview", background=PANEL2, fieldbackground=PANEL2, foreground=FG, borderwidth=0,
                     rowheight=24, font=FONT)
        st.configure("Treeview.Heading", background=PANEL, foreground=MUTED, borderwidth=0, font=FONT_B)
        st.map("Treeview", background=[("selected", GREEN_D)], foreground=[("selected", "#04140a")])
        st.configure("Horizontal.TProgressbar", troughcolor=LINE, background=GREEN, borderwidth=0, thickness=8)

    def _layout(self):
        side = tk.Frame(self, bg=SIDE, width=210)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        lbl(side, "hauler", fg=GREEN, font=("Segoe UI", 22, "bold")).pack(anchor="w", padx=20, pady=(20, 2))
        self.bridge_lbl = lbl(side, "\u25cf bridge starting", fg=MUTED, font=("Segoe UI", 9))
        self.bridge_lbl.pack(anchor="w", padx=20, pady=(0, 18))

        self.nav = {}
        for name in ("setup", "monitor", "batch", "stats", "settings", "info"):
            b = tk.Button(side, text=name, anchor="w", relief="flat", bd=0, padx=20, pady=9, cursor="hand2",
                          font=FONT_B, bg=SIDE, fg=MUTED, activebackground=PANEL, activeforeground=FG,
                          command=lambda n=name: self.show(n))
            b.pack(fill="x")
            self.nav[name] = b

        self.update_btn = btn(side, "", None, primary=True)  # shown only when a new release exists
        self.update_btn_pad = {"side": "bottom", "fill": "x", "padx": 14, "pady": 14}

        body = tk.Frame(self, bg=BG)
        body.pack(side="right", fill="both", expand=True)
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=1)
        self.pages = {}
        for name in self.nav:
            f = tk.Frame(body, bg=BG)
            f.grid(row=0, column=0, sticky="nsew")
            self.pages[name] = f
            getattr(self, f"_page_{name}")(f)

    def show(self, name):
        for n, b in self.nav.items():
            b.configure(fg=GREEN if n == name else MUTED, bg=PANEL if n == name else SIDE)
        self.pages[name].tkraise()
        if name == "stats":
            self._refresh_stats()

    def _header(self, p, title, sub):
        lbl(p, title, font=H1).pack(anchor="w", padx=24, pady=(22, 2))
        lbl(p, sub, fg=MUTED, wraplength=700).pack(anchor="w", padx=24, pady=(0, 16))

    # ---------- pages ----------
    def _page_setup(self, p):
        self._header(p, "setup", "Hauler only uses Open Cloud API keys. It never asks for your .ROBLOSECURITY cookie.")

        c = card(p, "01 / CREDENTIALS", "api key & destination",
                 "Create a key at create.roblox.com/dashboard/credentials with Assets (read + write) and "
                 "Asset Delivery (read). Your key is never saved to disk.")
        row = tk.Frame(c, bg=PANEL)
        row.pack(fill="x")
        self.key_entry = entry(row, self.key, show="\u2022")
        self.key_entry.pack(side="left", fill="x", expand=True, ipady=5)
        btn(row, "show", self._toggle_key).pack(side="left", padx=(8, 0))
        btn(row, "get key", lambda: webbrowser.open("https://create.roblox.com/dashboard/credentials")).pack(side="left", padx=(8, 0))
        btn(row, "check key", self._check_key).pack(side="left", padx=(8, 0))
        self.key_status = lbl(c, "", fg=MUTED)
        self.key_status.pack(anchor="w", pady=(6, 10))

        row = tk.Frame(c, bg=PANEL)
        row.pack(fill="x")
        lbl(row, "move assets to").pack(side="left")
        for text, val in (("user", "user"), ("group", "group")):
            tk.Radiobutton(row, text=text, variable=self.target, value=val, bg=PANEL, fg=FG, selectcolor=PANEL2,
                           activebackground=PANEL, activeforeground=FG, font=FONT, bd=0,
                           highlightthickness=0).pack(side="left", padx=(12, 0))
        entry(row, self.target_id, width=20).pack(side="left", padx=(14, 0), ipady=4)

        c = card(p, "02 / PLUGIN", "install studio plugin",
                 "Copies the Hauler plugin into your Roblox plugins folder. Restart Studio afterwards.")
        row = tk.Frame(c, bg=PANEL)
        row.pack(fill="x")
        btn(row, "install plugin", self._install_plugin, primary=True).pack(side="left")
        btn(row, "open folder", self._open_plugins).pack(side="left", padx=(8, 0))
        self.plugin_status = lbl(c, "", fg=MUTED, wraplength=640)
        self.plugin_status.pack(anchor="w", pady=(8, 0))

        c = card(p, "03 / CONNECTION", "studio connection",
                 "In the Hauler panel inside Studio, paste this token once. It lets the plugin talk to this app "
                 "(local only, 127.0.0.1).")
        row = tk.Frame(c, bg=PANEL)
        row.pack(fill="x")
        self.token_var = tk.StringVar()
        self.token_entry = entry(row, self.token_var, show="\u2022", width=44)
        self.token_entry.pack(side="left", ipady=5)
        self.token_entry.configure(state="readonly", readonlybackground=PANEL2)
        btn(row, "show", self._toggle_token).pack(side="left", padx=(8, 0))
        btn(row, "copy", self._copy_token, primary=True).pack(side="left", padx=(8, 0))
        check(c, "Start uploading as soon as the plugin sends assets", self.auto).pack(anchor="w", pady=(10, 0))

    def _page_monitor(self, p):
        self._header(p, "monitor", "Progress for the current job. It updates live whether you started it here or from Studio.")
        c = card(p, "JOB", "upload queue")
        self.job_lbl = lbl(c, "idle", fg=MUTED)
        self.job_lbl.pack(anchor="w")
        self.bar = ttk.Progressbar(c, mode="determinate")
        self.bar.pack(fill="x", pady=8)
        row = tk.Frame(c, bg=PANEL)
        row.pack(fill="x", pady=(0, 8))
        self.start_btn = btn(row, "start", self._start_clicked, primary=True)
        self.start_btn.pack(side="left")
        self.stop_btn = btn(row, "stop", self.stop_flag.set)
        self.stop_btn.pack(side="left", padx=8)
        self.stop_btn.configure(state="disabled")
        check(row, "dry run (download + check only)", self.dry).pack(side="left", padx=8)

        wrap = tk.Frame(c, bg=PANEL)
        wrap.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(wrap, columns=("id", "type", "status", "result"), show="headings", height=9)
        for col, w in (("id", 140), ("type", 80), ("status", 90), ("result", 380)):
            self.tree.heading(col, text=col)
            self.tree.column(col, width=w, anchor="w")
        sb = ttk.Scrollbar(wrap, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        c = card(p, "LOG", "log")
        self.log_box = tk.Text(c, height=8, bg=PANEL2, fg=FG, relief="flat", font=("Consolas", 9),
                               state="disabled", wrap="word", highlightthickness=0)
        self.log_box.pack(fill="x")

    def _page_batch(self, p):
        self._header(p, "batch", "Got a list of asset IDs instead of a place? Paste them here: plain numbers, a JSON list, or the plugin's export.")
        c = card(p, "BATCH", "asset ids")
        self.ids_box = tk.Text(c, height=14, bg=PANEL2, fg=FG, insertbackground=FG, relief="flat",
                               font=("Consolas", 10), highlightthickness=1, highlightbackground=LINE)
        self.ids_box.pack(fill="x")
        row = tk.Frame(c, bg=PANEL)
        row.pack(fill="x", pady=(10, 0))
        btn(row, "load from file...", self._load_file).pack(side="left")
        btn(row, "add to queue", lambda: self._queue_from_box(False), primary=True).pack(side="left", padx=8)
        btn(row, "add & start", lambda: self._queue_from_box(True)).pack(side="left")

    def _page_stats(self, p):
        self._header(p, "stats", "Counts of assets you've successfully moved with this install. Stored only on this PC.")
        c = card(p, "YOUR STATS", "uploads")
        self.stat_lbls = {}
        grid = tk.Frame(c, bg=PANEL)
        grid.pack(anchor="w")
        for i, k in enumerate(("images", "audio", "models", "total")):
            box = tk.Frame(grid, bg=PANEL2, padx=22, pady=14)
            box.grid(row=0, column=i, padx=(0, 10))
            v = lbl(box, "0", font=("Segoe UI", 22, "bold"))
            v.pack(anchor="w")
            lbl(box, k, fg=MUTED).pack(anchor="w")
            self.stat_lbls[k] = v

    def _page_settings(self, p):
        self._header(p, "settings", "")
        c = card(p, "UPLOADS", "pacing & files")
        row = tk.Frame(c, bg=PANEL)
        row.pack(fill="x", pady=(0, 10))
        lbl(row, "delay between assets (seconds)").pack(side="left")
        tk.Spinbox(row, from_=0, to=10, increment=0.5, width=5, textvariable=self.delay, bg=PANEL2, fg=FG,
                   relief="flat", insertbackground=FG, buttonbackground=PANEL2).pack(side="left", padx=10)
        row = tk.Frame(c, bg=PANEL)
        row.pack(fill="x")
        lbl(row, "mapping file").pack(side="left")
        entry(row, self.mapping_path, width=48).pack(side="left", padx=10, ipady=4)
        btn(row, "browse", self._pick_mapping).pack(side="left")
        lbl(c, "Re-runs skip assets already in the mapping file, so you can resume safely.", fg=MUTED).pack(anchor="w", pady=(10, 0))

    def _page_info(self, p):
        self._header(p, "info", "")
        c = card(p, "ABOUT", f"hauler v{hauler.__version__}")
        for line in (
            "Moves Roblox assets you own to a new user or group using Open Cloud.",
            "Only use it on assets you own or have permission to move.",
            "Supported: images, audio, and FBX/glTF models. Animations and Roblox-format meshes aren't supported by Open Cloud.",
            "No cookies, ever. Revoke your API key any time at create.roblox.com.",
        ):
            lbl(c, line, fg=MUTED, wraplength=640).pack(anchor="w", pady=2)
        row = tk.Frame(c, bg=PANEL)
        row.pack(anchor="w", pady=(12, 0))
        btn(row, "github", lambda: webbrowser.open(f"https://github.com/{hauler.REPO}")).pack(side="left")
        btn(row, "open data folder", lambda: os.startfile(data_dir()) if hasattr(os, "startfile") else None).pack(side="left", padx=8)

    # ---------- bridge ----------
    def _start_bridge(self):
        cfg_path = data_dir() / "config.json"
        cfg = load_json(cfg_path, {})
        if not cfg.get("token"):
            cfg["token"] = secrets.token_urlsafe(24)
            cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
        self.token = cfg["token"]
        self.token_var.set(self.token)
        self.bridge = bridge.Bridge(self.token, lambda ids: self.q.put(("scan", ids)), hauler.__version__)
        if self.bridge.start():
            self.bridge_lbl.configure(text="\u25cf studio bridge online", fg=GREEN)
        else:
            self.bridge_lbl.configure(text="\u25cf bridge offline (port busy)", fg=RED)

    def _toggle_key(self):
        self.key_entry.configure(show="" if self.key_entry.cget("show") else "\u2022")

    def _toggle_token(self):
        self.token_entry.configure(show="" if self.token_entry.cget("show") else "\u2022")

    def _copy_token(self):
        self.clipboard_clear()
        self.clipboard_append(self.token)
        self.plugin_status.configure(text="Token copied. Paste it into the Hauler panel in Studio.", fg=GREEN)

    # ---------- actions ----------
    def _check_key(self):
        key = self.key.get().strip()
        if not key:
            self.key_status.configure(text="Enter a key first.", fg=RED)
            return
        self.key_status.configure(text="Checking...", fg=MUTED)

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
            self.plugin_status.configure(text=f"Installed to {dest}. Restart Roblox Studio to load it.", fg=GREEN)
        except Exception as e:
            self.plugin_status.configure(text=f"Couldn't install: {e}", fg=RED)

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

    def _queue_from_box(self, start):
        ids = hauler.parse_ids(self.ids_box.get("1.0", "end"))
        if not ids:
            return messagebox.showerror("Hauler", "Add at least one asset ID.")
        self._set_queue(ids)
        self.show("monitor")
        if start:
            self._start_clicked()

    def _set_queue(self, ids):
        self.queue_ids = ids
        self.tree.delete(*self.tree.get_children())
        self.rows = {i: self.tree.insert("", "end", values=(i, "", "queued", "")) for i in ids}
        self.job_lbl.configure(text=f"{len(ids)} assets queued", fg=FG)
        self.bar["value"] = 0

    # ---------- job ----------
    def _start_clicked(self):
        if not self.queue_ids:
            return messagebox.showinfo("Hauler", "Nothing queued. Send assets from Studio or use the batch page.")
        self._start_job(self.queue_ids)

    def _start_job(self, ids):
        if self.worker and self.worker.is_alive():
            return self._log("A job is already running.")
        key, tid = self.key.get().strip(), self.target_id.get().strip()
        if not key:
            self.show("setup")
            return messagebox.showerror("Hauler", "Enter your Open Cloud API key on the setup page.")
        if not self.dry.get() and not tid.isdigit():
            self.show("setup")
            return messagebox.showerror("Hauler", "Enter the numeric user or group ID to move assets to.")

        creator = {"groupId": tid} if self.target.get() == "group" else {"userId": tid}
        if set(self.rows) != set(ids):
            self._set_queue(ids)
        self.stop_flag.clear()
        self.run_stats = {"images": 0, "audio": 0, "models": 0}
        self.bridge.update(status="running", done=0, total=len(ids), failed=0, mapping={})
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.job_lbl.configure(text="running...", fg=GREEN)
        dry, delay, mpath = self.dry.get(), float(self.delay.get()), self.mapping_path.get() or "mapping.json"

        def work():
            status = "done"
            try:
                hauler.haul(
                    ids, key, creator, mapping_path=mpath, failed_path=str(Path(mpath).with_name("failed.json")),
                    delay=delay, dry_run=dry,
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
        self.after(100, self._poll)

    def _ev_log(self, msg):
        self._log(msg)

    def _ev_key(self, val):
        self.key_status.configure(text=val[0], fg=GREEN if val[1] else RED)

    def _ev_prog(self, val):
        done, total = val
        self.bar["maximum"] = max(total, 1)
        self.bar["value"] = done
        self.job_lbl.configure(text=f"running... {done}/{total}", fg=GREEN)
        self.bridge.update(done=done, total=total)

    def _ev_row(self, val):
        old, status, detail, atype = val
        if status in ("ok", "cached"):
            self.bridge.add_mapping(old, detail)
        elif status == "failed":
            self.bridge.add_failed()
        if status == "ok" and atype in STAT_KEYS:
            self.run_stats[STAT_KEYS[atype]] += 1
        iid = self.rows.get(old)
        if iid:
            shown = f"-> {detail}" if status in ("ok", "cached") else detail
            self.tree.item(iid, values=(old, TYPE_NAMES.get(atype, ""), status, shown))

    def _ev_done(self, status):
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self.bridge.update(status=status)
        self.job_lbl.configure(text=status, fg=GREEN if status == "done" else RED)
        for k, v in self.run_stats.items():
            self.stats[k] = self.stats.get(k, 0) + v
        try:
            (data_dir() / "stats.json").write_text(json.dumps(self.stats), encoding="utf-8")
        except OSError:
            pass
        self.queue_ids = []

    def _ev_scan(self, ids):
        if not ids:
            return self._log("Plugin sent an empty list.")
        self._log(f"Studio sent {len(ids)} assets.")
        self._set_queue(ids)
        self.show("monitor")
        self.bridge.update(status="queued", done=0, total=len(ids), failed=0, mapping={})
        if self.auto.get():
            self._start_job(ids)
        else:
            self._log("Press start when you're ready.")

    def _ev_update(self, val):
        tag, url = val
        self.update_btn.configure(text=f"update v{tag}", command=lambda: webbrowser.open(url))
        self.update_btn.pack(**self.update_btn_pad)

    def _refresh_stats(self):
        total = sum(self.stats.get(k, 0) for k in ("images", "audio", "models"))
        for k, lab in self.stat_lbls.items():
            lab.configure(text=str(total if k == "total" else self.stats.get(k, 0)))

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
