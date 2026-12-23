"""Game Booster (Windows). Setup: pip install psutil   Run: python game_booster.py"""
import json, os, re, subprocess, sys, tempfile, threading, time
import tkinter as tk
from tkinter import filedialog, messagebox
from pathlib import Path
import winreg
import webbrowser
import urllib.request
import psutil
import customtkinter as ctk

VERSION = "1.0"  # raise this for every update: 1.1, 1.2 ...
REPO = "armandanelyan2005-stack/GameBooster"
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
# Windows background parts that are safe to close (Windows restarts them itself)
EXTRA = {"searchapp.exe", "searchhost.exe", "widgets.exe", "widgetservice.exe"}
# Services paused during the game: indexing, preloading, telemetry, printing, maps
SERVICES = ("SysMain", "WSearch", "DiagTrack", "Spooler", "MapsBroker")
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
                or (i["exe"].lower().startswith(windir) and name not in EXTRA) or not i["memory_info"]):
            continue
        result[name] = result.get(name, 0) + i["memory_info"].rss / 1024 ** 2
    return result


def game_processes(folder):
    prefix = os.path.normcase(os.path.abspath(folder)) + os.sep
    return [p for p in psutil.process_iter(["exe"])
            if p.info["exe"] and os.path.normcase(p.info["exe"]).startswith(prefix)]


def rss(p):
    try:
        return p.memory_info().rss
    except psutil.Error:
        return 0


def run(*args):
    return subprocess.run(args, capture_output=True, text=True, errors="ignore",
                          creationflags=NO_WINDOW).stdout


LOG = Path.home() / "game_booster.log"
PKEYS = ("kill", "priority", "power", "desktop", "mini", "force", "reopen", "services",
         "overlay", "fps", "frame", "cpu", "gpu", "ram", "calm")


def log(text):
    with LOG.open("a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")


OVERLAY_KEYS = ("fps", "frame", "cpu", "gpu", "ram")


class GpuLoad:
    """GPU 3D load from Windows performance counters"""
    def __init__(self):
        try:
            import ctypes as c
            from ctypes import wintypes as w

            class Value(c.Structure):
                _fields_ = [("status", w.DWORD), ("number", c.c_double)]

            class Item(c.Structure):
                _fields_ = [("name", w.LPWSTR), ("value", Value)]

            self.c, self.w, self.Item, self.pdh = c, w, Item, c.windll.pdh
            self.query, self.counter = w.HANDLE(), w.HANDLE()
            self.pdh.PdhOpenQueryW(None, None, c.byref(self.query))
            self.pdh.PdhAddEnglishCounterW(self.query, "\\GPU Engine(*engtype_3D)\\Utilization Percentage",
                                           None, c.byref(self.counter))
            self.pdh.PdhCollectQueryData(self.query)
        except Exception as e:
            log(f"GPU counter unavailable: {e}")
            self.pdh = None

    def read(self):
        if not self.pdh:
            return None
        c, size, count = self.c, self.w.DWORD(0), self.w.DWORD(0)
        self.pdh.PdhCollectQueryData(self.query)
        args = (self.counter, 0x200, c.byref(size), c.byref(count))
        self.pdh.PdhGetFormattedCounterArrayW(*args, None)
        if not size.value:
            return None
        buf = c.create_string_buffer(size.value)
        if self.pdh.PdhGetFormattedCounterArrayW(*args, buf):
            return None
        items = c.cast(buf, c.POINTER(self.Item))
        return min(100, sum(items[i].value.number for i in range(count.value)))


class Overlay:
    def __init__(self, root, pid, show):
        self.show, self.frames, self.proc = show, [], None
        self.gpu = GpuLoad() if "gpu" in show else None
        exe = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "PresentMon.exe")
        if {"fps", "frame"} & set(show) and os.path.exists(exe):
            self.proc = subprocess.Popen(
                [exe, "--process_id", str(pid), "--output_stdout", "--v1_metrics",
                 "--session_name", "GameBooster", "--stop_existing_session", "--terminate_on_proc_exit"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, errors="ignore", creationflags=NO_WINDOW)
            threading.Thread(target=self.read_frames, daemon=True).start()
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", 0.8)
        self.win.geometry("+10+10")
        self.label = tk.Label(self.win, bg="black", fg="#22d3ee", font=("Consolas", 12, "bold"),
                              justify="left", padx=8, pady=4)
        self.label.pack()
        psutil.cpu_percent(None)
        self.update()

    def read_frames(self):
        column = None
        for line in self.proc.stdout:
            row = line.strip().split(",")
            if column is None:
                if "msBetweenPresents" in row or "MsBetweenPresents" in row:
                    column = next(i for i, n in enumerate(row) if n.lower() == "msbetweenpresents")
                continue
            try:
                self.frames.append(float(row[column]))
            except (ValueError, IndexError):
                pass

    def update(self):
        frames, self.frames = self.frames, []
        ms = sum(frames) / len(frames) if frames else 0
        gpu = self.gpu.read() if self.gpu else None
        values = {
            "fps": f"FPS  {1000 / ms:.0f}" if ms else "FPS  --",
            "frame": f"Frame {ms:.1f} ms" if ms else "Frame --",
            "cpu": f"CPU  {psutil.cpu_percent(None):.0f}%" if "cpu" in self.show else "",
            "gpu": f"GPU  {gpu:.0f}%" if gpu is not None else "GPU  --",
            "ram": f"RAM  {psutil.virtual_memory().used / 1024 ** 3:.1f} GB" if "ram" in self.show else "",
        }
        self.label.config(text="\n".join(values[k] for k in self.show))
        self.job = self.win.after(1000, self.update)

    def stop(self):
        if self.proc:
            self.proc.terminate()
        self.win.after_cancel(self.job)
        self.win.destroy()


STATE = Path.home() / "game_booster_state.json"


def kill(name, force):
    r = subprocess.run(["taskkill", "/IM", name] + (["/F"] if force else []), capture_output=True,
                       text=True, errors="ignore", creationflags=NO_WINDOW)
    if r.returncode:
        log(f"taskkill {name}: {str(r.stderr).strip()}")


LANGS = {"Հայերեն": 0, "English": 1, "Русский": 2}
T = {
 "games": ("Խաղեր", "Games", "Игры"),
 "procs": ("Ծրագրեր", "Programs", "Программы"),
 "settings": ("Կարգավորումներ", "Settings", "Настройки"),
 "add": ("+ Ավելացնել խաղ կամ մոդ (.exe)", "+ Add game or mod loader (.exe)", "+ Добавить игру или мод (.exe)"),
 "remove": ("Հանել ընտրված խաղը ցուցակից", "Remove selected game from list", "Убрать выбранную игру из списка"),
 "unhide": ("Վերադարձնել հանվածները", "Restore removed games", "Вернуть убранные игры"),
 "all": ("Նշել բոլորը", "Select all", "Отметить все"),
 "none": ("Հանել բոլոր նշումները", "Clear all", "Снять все отметки"),
 "refresh": ("Թարմացնել", "Refresh", "Обновить"),
 "rec": ("Նշել խորհուրդ տրվողները", "Select recommended", "Отметить рекомендуемые"),
 "force": ("Ստիպողաբար փակել (չպահված տվյալները կկորեն)", "Force close (unsaved data is lost)", "Закрывать принудительно (данные пропадут)"),
 "priority": ("Խաղին տալ բարձր առաջնահերթություն", "High priority for the game", "Высокий приоритет игре"),
 "power": ("High performance ռեժիմ", "High performance power plan", "Высокая производительность"),
 "desktop": ("Խաղի ժամանակ անջատել Desktop-ը", "Turn off the desktop while playing", "Отключать рабочий стол в игре"),
 "mini": ("Թաքցնել այս պատուհանը", "Minimize this window", "Сворачивать это окно"),
 "short": ("Դնել դյուրանցում Desktop-ում", "Create desktop shortcut", "Создать ярлык на рабочем столе"),
 "services": ("Կանգնեցնել ֆոնային ծառայությունները (ադմին)", "Pause background services (admin)", "Останавливать фоновые службы (админ)"),
 "overlay": ("Ցուցիչ խաղի վրա", "In-game overlay", "Оверлей в игре"),
 "fps": ("Ցուցիչ՝ FPS (ադմին)", "Overlay: FPS (admin)", "Оверлей: FPS (админ)"),
 "frame": ("Ցուցիչ՝ frame time (ադմին)", "Overlay: frame time (admin)", "Оверлей: время кадра (админ)"),
 "cpu": ("Ցուցիչ՝ CPU", "Overlay: CPU", "Оверлей: CPU"),
 "gpu": ("Ցուցիչ՝ GPU", "Overlay: GPU", "Оверлей: GPU"),
 "ram": ("Ցուցիչ՝ RAM", "Overlay: RAM", "Оверлей: RAM"),
 "auto": ("Ավտոմատ boost, երբ խաղը բացվում է", "Auto boost when a game starts", "Авто-буст при запуске игры"),
 "calm": ("Իջեցնել մյուս ծրագրերի առաջնահերթությունը", "Lower priority of other programs", "Снизить приоритет других программ"),
 "clean": ("Մաքրել ժամանակավոր ֆայլերը", "Clean temporary files", "Очистить временные файлы"),
 "update": ("Կա նոր տարբերակ {0}։ Բացե՞լ ներբեռնման էջը։", "Version {0} is available. Open the download page?", "Доступна версия {0}. Открыть страницу загрузки?"),
 "reopen": ("Խաղից հետո վերաբացել ծրագրերը", "Reopen programs after the game", "Открыть программы после игры"),
 "report": ("Փակվեց {0}/{1}, ազատվեց {2} MB RAM", "Closed {0}/{1}, freed {2} MB RAM", "Закрыто {0}/{1}, освобождено {2} МБ RAM"),
 "ready": ("Պատրաստ է", "Ready", "Готово"),
 "playing": ("Խաղը բացվում է...", "Starting the game...", "Игра запускается..."),
 "done": ("Արված է", "Done", "Сделано"),
}


class App:
    def __init__(self, root):
        self.root, self.cfg = root, load_config()
        self.old_plan, self.busy, self.no_desktop, self.checks = None, False, False, {}
        self.current, self.switches, self.closed, self.report = None, {}, [], ""
        self.stopped, self.overlay = [], None
        root.title(f"Game Booster {VERSION}")
        root.geometry("700x640")
        icon = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "logo.ico")
        if os.path.exists(icon):
            root.after(300, lambda: root.iconbitmap(icon))
        self.selected = tk.IntVar(value=-1)
        self.lowered = []
        self.recover()
        self.build()
        root.after(5000, self.autoscan)
        threading.Thread(target=self.check_update, daemon=True).start()
        root.protocol("WM_DELETE_WINDOW", self.close)

    def t(self, key):
        return T[key][LANGS.get(self.cfg.get("lang"), 0)]

    def opt(self, key):
        return self.cfg.get(key, key in ("priority", "power", "reopen") + OVERLAY_KEYS)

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
        self.button(games, "remove", self.remove_game, fg_color="#991b1b", hover_color="#7f1d1d")
        self.button(games, "unhide", self.unhide, fg_color="#334155")
        self.games_box = ctk.CTkScrollableFrame(games)
        self.games_box.pack(fill="both", expand=True)
        self.button(procs, "rec", self.recommend)
        self.button(procs, "all", lambda: self.set_all(True))
        self.button(procs, "none", lambda: self.set_all(False), fg_color="#334155")
        self.button(procs, "refresh", self.refresh_procs)
        self.proc_box = ctk.CTkScrollableFrame(procs)
        self.proc_box.pack(fill="both", expand=True)

        ctk.CTkSegmentedButton(opts, values=list(LANGS), command=self.set_lang,
                               variable=tk.StringVar(value=self.cfg.get("lang", "Հայերեն"))).pack(pady=10)
        scroll = ctk.CTkScrollableFrame(opts, height=250)
        scroll.pack(fill="both", expand=True)
        for key in ("priority", "power", "desktop", "mini", "force", "reopen", "services", "overlay", "calm", "auto") + OVERLAY_KEYS:
            var = self.switches[key] = tk.BooleanVar(value=self.opt(key))
            ctk.CTkSwitch(scroll, text=self.t(key), variable=var,
                          command=lambda k=key, v=var: self.set_opt(k, v.get())).pack(anchor="w", padx=16, pady=8)
        self.button(opts, "short", self.shortcut)
        self.button(opts, "clean", self.clean, fg_color="#334155")
        self.refresh_games()
        self.refresh_procs()

    def select(self):
        self.current = self.games[self.selected.get()]["launch"]
        profile = self.cfg.setdefault("profiles", {}).get(self.current)
        if profile:
            self.cfg.update(profile)
            for name, var in self.checks.items():
                var.set(name in self.cfg["kill"])
            for key, var in self.switches.items():
                var.set(self.opt(key))
        self.save()

    def save(self):
        if self.current:
            self.cfg.setdefault("profiles", {})[self.current] = {
                k: self.cfg[k] for k in PKEYS if k in self.cfg}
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
        hidden = set(self.cfg.get("hidden", []))
        self.games = [g for g in self.games if g["launch"] not in hidden]
        self.selected.set(-1)
        for w in self.games_box.winfo_children():
            w.destroy()
        for n, g in enumerate(self.games):
            ctk.CTkRadioButton(self.games_box, text=g["name"], variable=self.selected,
                               value=n, command=self.select).pack(anchor="w", pady=5)
            if g["launch"] == self.current:
                self.selected.set(n)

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

    def set_all(self, value):
        for var in self.checks.values():
            var.set(value)
        self.remember()

    def recommend(self):
        for name, var in self.checks.items():
            if name in RECOMMENDED:
                var.set(True)
        self.remember()

    def add_game(self):
        path = filedialog.askopenfilename(filetypes=[("EXE", "*.exe")])
        if path:
            if path in self.cfg.get("hidden", []):
                self.cfg["hidden"].remove(path)
            self.cfg["manual"].append({"name": Path(path).stem, "dir": str(Path(path).parent),
                                       "launch": path})
            self.save()
            self.refresh_games()

    def remove_game(self):
        index = self.selected.get()
        if index < 0 or self.busy:
            return
        launch = self.games[index]["launch"]
        manual = [g for g in self.cfg["manual"] if g["launch"] != launch]
        if len(manual) == len(self.cfg["manual"]):  # Steam / Epic: hide only
            self.cfg.setdefault("hidden", []).append(launch)
        self.cfg["manual"] = manual
        self.cfg.get("profiles", {}).pop(launch, None)
        self.current = None
        self.save()
        self.refresh_games()

    def unhide(self):
        self.cfg["hidden"] = []
        self.save()
        self.refresh_games()

    def check_update(self):
        try:
            url = f"https://api.github.com/repos/{REPO}/releases/latest"
            with urllib.request.urlopen(url, timeout=5) as r:
                latest = json.load(r)["tag_name"].lstrip("v")
            if tuple(map(int, latest.split("."))) > tuple(map(int, VERSION.split("."))):
                self.root.after(0, self.offer_update, latest)
        except (OSError, ValueError, KeyError) as e:
            log(f"update check: {e}")

    def offer_update(self, latest):
        if messagebox.askyesno("Game Booster", self.t("update").format(latest)):
            webbrowser.open(f"https://github.com/{REPO}/releases/latest")

    def recover(self):
        """Undo changes left over after a crash or reboot"""
        try:
            state = json.loads(STATE.read_text(encoding="utf-8"))
            if psutil.pid_exists(state["pid"]):
                return
            if state.get("plan"):
                run("powercfg", "/setactive", state["plan"])
            for svc in state.get("services", []):
                run("sc", "start", svc)
            STATE.unlink()
            log("restored settings after unexpected exit")
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def autoscan(self):
        self.root.after(5000, self.autoscan)
        if self.busy or not self.opt("auto"):
            return
        exes = [os.path.normcase(p.info["exe"]) for p in psutil.process_iter(["exe"]) if p.info["exe"]]
        for n, g in enumerate(self.games):
            prefix = os.path.normcase(os.path.abspath(g["dir"])) + os.sep
            if any(e.startswith(prefix) for e in exes):
                self.selected.set(n)
                self.select()
                self.start(launch=False)
                return

    def clean(self):
        freed, old = 0, time.time() - 86400
        for folder, _, files in os.walk(tempfile.gettempdir()):
            if "_MEI" in folder:
                continue
            for name in files:
                path = os.path.join(folder, name)
                try:
                    info = os.stat(path)
                    if info.st_mtime < old:
                        os.remove(path)
                        freed += info.st_size
                except OSError:
                    pass
        self.status.set(f"{self.t('done')}: {freed / 1024 ** 2:.0f} MB")

    def shortcut(self):
        target = sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__)
        safe = target.replace("'", "''")
        run("powershell", "-NoProfile", "-Command",
            "$s=(New-Object -ComObject WScript.Shell).CreateShortcut("
            "[Environment]::GetFolderPath('Desktop')+'\\Game Booster.lnk');"
            f"$s.TargetPath='{safe}';$s.Save()")
        self.status.set(self.t("done"))

    def start(self, launch=True):
        index = self.selected.get()
        if index < 0 or self.busy:
            return
        self.busy = True
        self.remember()
        game = self.games[index]
        own = {(p.info["exe"] or "").rsplit("\\", 1)[-1].lower() for p in game_processes(game["dir"])}
        running = user_processes()
        targets = [n for n in self.cfg["kill"] if n in running and n not in own]
        paths = {}
        for p in psutil.process_iter(["name", "exe"]):
            name = (p.info["name"] or "").lower()
            if name in targets and name not in EXTRA and p.info["exe"]:
                paths.setdefault(name, p.info["exe"])
        self.targets = targets
        before = psutil.virtual_memory().available
        for name in targets:
            kill(name, self.opt("force"))
        if targets:
            time.sleep(3)
        alive = user_processes()
        self.closed = [paths[n] for n in targets if n not in alive and n in paths]
        freed = max(0, psutil.virtual_memory().available - before) // 1024 ** 2
        count = sum(n not in alive for n in targets)
        self.report = self.t("report").format(count, len(targets), freed)
        log(f"{game['name']}: {self.report}; not closed: {[n for n in targets if n in alive]}")
        if self.opt("services"):
            for svc in SERVICES:
                if "RUNNING" in run("sc", "query", svc):
                    run("sc", "stop", svc)
                    time.sleep(1)
                    if "RUNNING" not in run("sc", "query", svc):
                        self.stopped.append(svc)
            self.report += f" | Services: {len(self.stopped)}"
            log(f"services stopped: {self.stopped}")
        if self.opt("power"):
            match = re.search(r"[0-9a-f-]{36}", run("powercfg", "/getactivescheme"))
            self.old_plan = match.group() if match else None
            run("powercfg", "/setactive", "SCHEME_MIN")
            if "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c" not in run("powercfg", "/getactivescheme"):
                self.report += " | High performance: ✗"
                log("High performance plan not applied")
        if self.opt("calm"):
            for p in psutil.process_iter(["name"]):
                name = (p.info["name"] or "").lower()
                if name in alive and name not in own:
                    try:
                        old = p.nice()
                        p.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
                        self.lowered.append((p, old))
                    except psutil.Error:
                        pass
        STATE.write_text(json.dumps({"pid": os.getpid(), "plan": self.old_plan,
                                     "services": self.stopped}), encoding="utf-8")
        try:
            if not launch:
                pass
            elif "://" in game["launch"]:
                os.startfile(game["launch"])
            else:
                os.startfile(game["launch"], cwd=game["dir"])
        except OSError as e:
            self.restore()
            messagebox.showerror("Game Booster", str(e))
            return
        self.status.set(self.report)
        if self.opt("mini"):
            self.root.iconify()
        threading.Thread(target=self.watch, args=(game, self.opt("priority"), self.opt("desktop")),
                         daemon=True).start()

    def watch(self, game, priority, hide_desktop):
        started, missing, deadline, tick = False, 0, time.time() + 180, 0
        while self.busy:
            tick += 1
            if self.opt("force") and tick % 5 == 0:  # close again what restarted itself
                again = [n for n in self.targets if n in user_processes()]
                for name in again:
                    kill(name, True)
                if again:
                    log(f"closed again: {again}")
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
                if not started and self.opt("overlay"):
                    self.root.after(20000, self.show_overlay, game)
                started, missing = True, 0
            else:
                missing += 1
            if (started and missing >= 8) or (not started and time.time() > deadline):
                break
            time.sleep(1)
        self.root.after(0, self.restore)

    def show_overlay(self, game):
        show = [k for k in OVERLAY_KEYS if self.opt(k)]
        if self.busy and show and not self.overlay:
            procs = game_processes(game["dir"])
            if procs:
                self.overlay = Overlay(self.root, max(procs, key=rss).pid, show)

    def restore(self):
        if self.overlay:
            self.overlay.stop()
            self.overlay = None
        if self.no_desktop:
            subprocess.Popen("explorer.exe")
            self.no_desktop = False
        for p, old in self.lowered:
            try:
                p.nice(old)
            except psutil.Error:
                pass
        self.lowered = []
        STATE.unlink(missing_ok=True)
        for svc in self.stopped:
            run("sc", "start", svc)
        self.stopped = []
        if self.old_plan:
            run("powercfg", "/setactive", self.old_plan)
            self.old_plan = None
        if self.opt("reopen"):
            for path in self.closed:
                try:
                    subprocess.Popen([path], cwd=os.path.dirname(path))
                except OSError as e:
                    log(f"reopen failed: {path}: {e}")
        self.closed = []
        self.busy = False
        self.root.deiconify()
        self.status.set(self.t("ready") + ". " + self.report)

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
