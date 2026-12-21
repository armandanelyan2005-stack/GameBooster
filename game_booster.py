"""Game Booster (Windows). Setup: pip install psutil   Run: python game_booster.py"""
import json, os, re, subprocess, sys, threading, time
import tkinter as tk
from tkinter import filedialog, messagebox
from pathlib import Path
import winreg
import psutil
import customtkinter as ctk

CONFIG = Path.home() / "game_booster.json"
# Sranq erbeq chenq paki
PROTECTED = {"explorer.exe", "python.exe", "pythonw.exe", "gamebooster.exe", "steam.exe",
             "steamwebhelper.exe", "steamservice.exe", "epicgameslauncher.exe", "dwm.exe",
             "taskmgr.exe", "audiodg.exe", "nvcontainer.exe", "nvdisplay.container.exe",
             "msmpeng.exe", "easyanticheat.exe", "beservice.exe", "vgc.exe", "vgtray.exe"}
NO_WINDOW = subprocess.CREATE_NO_WINDOW


def load_config():
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"manual": [], "kill": []}


def steam_games():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            root = Path(winreg.QueryValueEx(k, "SteamPath")[0])
        vdf = (root / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8")
    except OSError:
        return
    for lib in re.findall(r'"path"\s+"([^"]+)"', vdf):
        apps = Path(lib.replace("\\\\", "\\")) / "steamapps"
        for acf in apps.glob("appmanifest_*.acf"):
            text = acf.read_text(encoding="utf-8", errors="ignore")
            data = dict(re.findall(r'"(appid|name|installdir)"\s+"([^"]*)"', text))
            if len(data) == 3 and data["appid"] != "228980":
                yield {"name": data["name"], "dir": str(apps / "common" / data["installdir"]),
                       "launch": f"steam://rungameid/{data['appid']}"}


def epic_games():
    folder = Path(os.environ.get("PROGRAMDATA", "")) / "Epic/EpicGamesLauncher/Data/Manifests"
    for item in folder.glob("*.item"):
        try:
            d = json.loads(item.read_text(encoding="utf-8"))
            yield {"name": d["DisplayName"], "dir": d["InstallLocation"],
                   "launch": f"com.epicgames.launcher://apps/{d['AppName']}?action=launch&silent=true"}
        except (OSError, ValueError, KeyError):
            continue


def user_processes():
    """Dzer bacac cragrery, {anun: RAM MB}"""
    me = psutil.Process().username()
    windir = os.environ.get("WINDIR", r"C:\Windows").lower()
    result = {}
    for p in psutil.process_iter(["name", "username", "exe", "memory_info"]):
        i = p.info
        name = (i["name"] or "").lower()
        if (i["username"] != me or name in PROTECTED or not i["exe"]
                or i["exe"].lower().startswith(windir) or not i["memory_info"]):
            continue
        result[name] = result.get(name, 0) + i["memory_info"].rss / 1024 ** 2
    return result


def game_processes(folder):
    prefix = os.path.normcase(os.path.abspath(folder)) + os.sep
    return [p for p in psutil.process_iter(["exe"])
            if p.info["exe"] and os.path.normcase(p.info["exe"]).startswith(prefix)]


def run(*args):
    return subprocess.run(args, capture_output=True, text=True, errors="ignore",
                          creationflags=NO_WINDOW).stdout


class App:
    def __init__(self, root):
        self.root, self.cfg, self.old_plan, self.busy = root, load_config(), None, False
        root.title("Game Booster")
        root.geometry("860x580")
        root.minsize(760, 500)
        icon = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "logo.ico")
        if os.path.exists(icon):
            root.after(300, lambda: root.iconbitmap(icon))
        root.grid_columnconfigure((0, 1), weight=1, uniform="col")
        root.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(root, text="⚡ GAME BOOSTER", font=("Segoe UI", 28, "bold"),
                     text_color="#22d3ee").grid(row=0, column=0, columnspan=2, pady=14)
        self.games_box = ctk.CTkScrollableFrame(root, label_text="Xaxer")
        self.games_box.grid(row=1, column=0, sticky="nsew", padx=(16, 8))
        self.proc_box = ctk.CTkScrollableFrame(root, label_text="Inch paki xaxic araj")
        self.proc_box.grid(row=1, column=1, sticky="nsew", padx=(8, 16))
        ctk.CTkButton(root, text="+ Avelacnel xax (.exe)", fg_color="#334155",
                      command=self.add_game).grid(row=2, column=0, sticky="ew", padx=(16, 8), pady=8)
        ctk.CTkButton(root, text="Tarmacnel cucaky", fg_color="#334155",
                      command=self.refresh_procs).grid(row=2, column=1, sticky="ew", padx=(8, 16), pady=8)
        self.force = tk.BooleanVar()
        ctk.CTkSwitch(root, text="Stipoghabar pakel (chpahvac tvyalnery kkoren)",
                      variable=self.force).grid(row=3, column=0, columnspan=2)
        ctk.CTkButton(root, text="BOOST + START", height=52, font=("Segoe UI", 20, "bold"),
                      fg_color="#7c3aed", hover_color="#6d28d9",
                      command=self.start).grid(row=4, column=0, columnspan=2, sticky="ew", padx=16, pady=10)
        self.status = tk.StringVar(value="Patrast e")
        ctk.CTkLabel(root, textvariable=self.status).grid(row=5, column=0, columnspan=2, pady=(0, 8))
        self.selected = tk.IntVar(value=-1)
        self.checks = {}
        self.refresh_games()
        self.refresh_procs()
        root.protocol("WM_DELETE_WINDOW", self.close)

    def save(self):
        CONFIG.write_text(json.dumps(self.cfg), encoding="utf-8")

    def refresh_games(self):
        self.games = sorted([*steam_games(), *epic_games(), *self.cfg["manual"]],
                            key=lambda g: g["name"].lower())
        self.selected.set(-1)
        for w in self.games_box.winfo_children():
            w.destroy()
        for n, g in enumerate(self.games):
            ctk.CTkRadioButton(self.games_box, text=g["name"], variable=self.selected,
                               value=n).pack(anchor="w", pady=5)

    def remember(self):
        chosen = {name for name, var in self.checks.items() if var.get()}
        unseen = set(self.cfg["kill"]) - set(self.checks)
        self.cfg["kill"] = sorted(chosen | unseen)
        self.save()

    def refresh_procs(self):
        if self.checks:
            self.remember()
        for w in self.proc_box.winfo_children():
            w.destroy()
        self.checks = {}
        for name, mb in sorted(user_processes().items(), key=lambda x: -x[1]):
            var = self.checks[name] = tk.BooleanVar(value=name in self.cfg["kill"])
            ctk.CTkCheckBox(self.proc_box, text=f"{name}  ({mb:.0f} MB)",
                            variable=var).pack(anchor="w", pady=4)

    def add_game(self):
        path = filedialog.askopenfilename(filetypes=[("Game", "*.exe")])
        if path:
            self.cfg["manual"].append({"name": Path(path).stem, "dir": str(Path(path).parent),
                                       "launch": path})
            self.save()
            self.refresh_games()

    def start(self):
        index = self.selected.get()
        if index < 0 or self.busy:
            return
        self.busy = True
        self.remember()
        game = self.games[index]
        running = user_processes()
        targets = [n for n in self.cfg["kill"] if n in running]
        for name in targets:
            run("taskkill", "/IM", name, *(["/F", "/T"] if self.force.get() else []))
        # High performance power plan
        match = re.search(r"[0-9a-f-]{36}", run("powercfg", "/getactivescheme"))
        self.old_plan = match.group() if match else None
        run("powercfg", "/setactive", "SCHEME_MIN")
        try:
            if "://" in game["launch"]:
                os.startfile(game["launch"])
            else:
                os.startfile(game["launch"], cwd=game["dir"])
        except OSError as e:
            self.restore()
            messagebox.showerror("Sxal", str(e))
            return
        self.status.set(f"{game['name']} bacvum e... ({len(targets)} cragrin pakman hraman)")
        threading.Thread(target=self.watch, args=(game,), daemon=True).start()

    def watch(self, game):
        started, missing, deadline = False, 0, time.time() + 180
        while True:
            procs = game_processes(game["dir"])
            for p in procs:
                try:
                    p.nice(psutil.HIGH_PRIORITY_CLASS)
                except psutil.Error:
                    pass  # anti-cheat-y karox e chtoxnel
            if procs:
                started, missing = True, 0
            else:
                missing += 1
            if (started and missing >= 6) or (not started and time.time() > deadline):
                break
            time.sleep(5)
        self.root.after(0, self.restore)

    def restore(self):
        if self.old_plan:
            run("powercfg", "/setactive", self.old_plan)
            self.old_plan = None
        self.busy = False
        self.status.set("Patrast e (power plan-y veradardzvac e)")

    def close(self):
        self.remember()
        if self.busy:
            self.restore()
        self.root.destroy()


if __name__ == "__main__":
    ctk.set_appearance_mode("dark")
    window = ctk.CTk()
    App(window)
    window.mainloop()
