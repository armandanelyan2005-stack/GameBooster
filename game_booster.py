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
# GPU drivers, overlays, mod tools
KEEP = ("amd", "ati", "radeon", "cncmd", "cpumetrics", "nvidia", "nvcontainer", "rtss", "msiafterburner",
        "vortex", "modorganizer", "overwolf", "curseforge", "r2modman")
RECOMMENDED = {"chrome.exe", "msedge.exe", "firefox.exe", "opera.exe", "brave.exe", "browser.exe",
               "onedrive.exe", "teams.exe", "ms-teams.exe", "skype.exe", "spotify.exe", "dropbox.exe",
               "zoom.exe", "telegram.exe", "viber.exe", "whatsapp.exe", "winword.exe", "excel.exe",
               "powerpnt.exe", "outlook.exe", "phoneexperiencehost.exe", "adobearm.exe",
               "ccxprocess.exe", "creative cloud.exe", "wallpaper32.exe", "wallpaper64.exe"}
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
        if (i["username"] != me or name in PROTECTED or name.startswith(KEEP) or not i["exe"]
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


LANGS = {"Հայերեն": 0, "English": 1, "Русский": 2}
T = {
 "games": ("Խաղեր", "Games", "Игры"),
 "procs": ("Ծրագրեր", "Programs", "Программы"),
 "settings": ("Կարգավորումներ", "Settings", "Настройки"),
 "add": ("+ Ավելացնել խաղ կամ մոդ (.exe)", "+ Add game or mod loader (.exe)", "+ Добавить игру или мод (.exe)"),
 "refresh": ("Թարմացնել", "Refresh", "Обновить"),
 "rec": ("Նշել խորհուրդ տրվողները", "Select recommended", "Отметить рекомендуемые"),
 "force": ("Ստիպողաբար փակել (չպահված տվյալները կկորեն)", "Force close (unsaved data is lost)", "Закрывать принудительно (данные пропадут)"),
 "priority": ("Խաղին տալ բարձր առաջնահերթություն", "High priority for the game", "Высокий приоритет игре"),
 "power": ("High performance ռեժիմ", "High performance power plan", "Высокая производительность"),
 "desktop": ("Խաղի ժամանակ անջատել Desktop-ը", "Turn off the desktop while playing", "Отключать рабочий стол в игре"),
 "mini": ("Թաքցնել այս պատուհանը", "Minimize this window", "Сворачивать это окно"),
 "short": ("Դնել դյուրանցում Desktop-ում", "Create desktop shortcut", "Создать ярлык на рабочем столе"),
 "ready": ("Պատրաստ է", "Ready", "Готово"),
 "playing": ("Խաղը բացվում է...", "Starting the game...", "Игра запускается..."),
 "done": ("Արված է", "Done", "Сделано"),
}


class App:
    def __init__(self, root):
        self.root, self.cfg = root, load_config()
        self.old_plan, self.busy, self.no_desktop, self.checks = None, False, False, {}
        root.title("Game Booster")
        root.geometry("700x640")
        icon = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "logo.ico")
        if os.path.exists(icon):
            root.after(300, lambda: root.iconbitmap(icon))
        self.selected = tk.IntVar(value=-1)
        self.build()
        root.protocol("WM_DELETE_WINDOW", self.close)

    def t(self, key):
        return T[key][LANGS.get(self.cfg.get("lang"), 0)]

    def opt(self, key):
        return self.cfg.get(key, key in ("priority", "power"))

    def button(self, parent, key, command, **kw):
        ctk.CTkButton(parent, text=self.t(key), command=command, **kw).pack(fill="x", padx=12, pady=4)

    def build(self):
        for w in self.root.winfo_children():
            w.destroy()
        self.checks = {}
        ctk.CTkLabel(self.root, text="⚡ GAME BOOSTER", font=("Segoe UI", 28, "bold"),
                     text_color="#22d3ee").pack(pady=8)
        self.status = tk.StringVar(value=self.t("ready"))
        ctk.CTkLabel(self.root, textvariable=self.status).pack(side="bottom", pady=4)
        ctk.CTkButton(self.root, text="BOOST + START", height=52, font=("Segoe UI", 20, "bold"),
                      fg_color="#7c3aed", hover_color="#6d28d9",
                      command=self.start).pack(side="bottom", fill="x", padx=16)
        tabs = ctk.CTkTabview(self.root)
        tabs.pack(fill="both", expand=True, padx=16, pady=4)
        games, procs, opts = (tabs.add(self.t(k)) for k in ("games", "procs", "settings"))

        self.button(games, "add", self.add_game)
        self.games_box = ctk.CTkScrollableFrame(games)
        self.games_box.pack(fill="both", expand=True)
        self.button(procs, "rec", self.recommend)
        self.button(procs, "refresh", self.refresh_procs)
        self.proc_box = ctk.CTkScrollableFrame(procs)
        self.proc_box.pack(fill="both", expand=True)

        ctk.CTkSegmentedButton(opts, values=list(LANGS), command=self.set_lang,
                               variable=tk.StringVar(value=self.cfg.get("lang", "Հայերեն"))).pack(pady=10)
        for key in ("priority", "power", "desktop", "mini", "force"):
            var = tk.BooleanVar(value=self.opt(key))
            ctk.CTkSwitch(opts, text=self.t(key), variable=var,
                          command=lambda k=key, v=var: self.set_opt(k, v.get())).pack(anchor="w", padx=16, pady=8)
        self.button(opts, "short", self.shortcut)
        self.refresh_games()
        self.refresh_procs()

    def save(self):
        CONFIG.write_text(json.dumps(self.cfg), encoding="utf-8")

    def set_opt(self, key, value):
        self.cfg[key] = value
        self.save()

    def set_lang(self, name):
        if self.busy:
            return
        self.remember()
        self.set_opt("lang", name)
        self.root.after(50, self.build)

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
        self.set_opt("kill", sorted(chosen | unseen))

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

    def recommend(self):
        for name, var in self.checks.items():
            if name in RECOMMENDED:
                var.set(True)
        self.remember()

    def add_game(self):
        path = filedialog.askopenfilename(filetypes=[("EXE", "*.exe")])
        if path:
            self.cfg["manual"].append({"name": Path(path).stem, "dir": str(Path(path).parent),
                                       "launch": path})
            self.save()
            self.refresh_games()

    def shortcut(self):
        target = sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__)
        safe = target.replace("'", "''")
        run("powershell", "-NoProfile", "-Command",
            "$s=(New-Object -ComObject WScript.Shell).CreateShortcut("
            "[Environment]::GetFolderPath('Desktop')+'\\Game Booster.lnk');"
            f"$s.TargetPath='{safe}';$s.Save()")
        self.status.set(self.t("done"))

    def start(self):
        index = self.selected.get()
        if index < 0 or self.busy:
            return
        self.busy = True
        self.remember()
        game = self.games[index]
        own = {p.name().lower() for p in game_processes(game["dir"])}
        running = user_processes()
        for name in self.cfg["kill"]:
            if name in running and name not in own:
                run("taskkill", "/IM", name, *(["/F"] if self.opt("force") else []))
        if self.opt("power"):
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
            messagebox.showerror("Game Booster", str(e))
            return
        self.status.set(self.t("playing"))
        if self.opt("mini"):
            self.root.iconify()
        threading.Thread(target=self.watch, args=(game, self.opt("priority"), self.opt("desktop")),
                         daemon=True).start()

    def watch(self, game, priority, hide_desktop):
        started, missing, deadline = False, 0, time.time() + 180
        while self.busy:
            procs = game_processes(game["dir"])
            for p in procs:
                try:
                    if priority:
                        p.nice(psutil.HIGH_PRIORITY_CLASS)
                except psutil.Error:
                    pass
            if procs:
                if not started and hide_desktop:
                    time.sleep(20)
                    self.no_desktop = True
                    run("taskkill", "/F", "/IM", "explorer.exe")
                started, missing = True, 0
            else:
                missing += 1
            if (started and missing >= 6) or (not started and time.time() > deadline):
                break
            time.sleep(5)
        self.root.after(0, self.restore)

    def restore(self):
        if self.no_desktop:
            subprocess.Popen("explorer.exe")
            self.no_desktop = False
        if self.old_plan:
            run("powercfg", "/setactive", self.old_plan)
            self.old_plan = None
        self.busy = False
        self.root.deiconify()
        self.status.set(self.t("ready"))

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
