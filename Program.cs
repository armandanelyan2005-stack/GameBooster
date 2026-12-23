using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Net;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Threading;
using Microsoft.Win32;

public class Game
{
    public string Name { get; set; }
    public string Dir { get; set; }
    public string Launch { get; set; }
    public override string ToString() => Name;
}

// only the part of the 1.0 settings we need (its "lang" is text, not a number)
public class OldConfig
{
    public List<Game> Manual { get; set; } = new List<Game>();
}

public class Profile
{
    public List<string> Kill { get; set; } = new List<string>();
    public bool Force { get; set; }
    public bool Reopen { get; set; }
    public bool Power { get; set; }
    public bool Priority { get; set; }
}

public partial class Config
{
    public Dictionary<string, Profile> Profiles { get; set; } = new Dictionary<string, Profile>();
    public List<string> Kill { get; set; } = new List<string>();
    public List<string> Hidden { get; set; } = new List<string>();
    public List<Game> Manual { get; set; } = new List<Game>();
    public bool Force { get; set; }
    public bool Reopen { get; set; } = true;
    public bool Power { get; set; } = true;
    public bool Priority { get; set; } = true;
    public int Lang { get; set; }
    public string OldPlan { get; set; }
    public bool Imported { get; set; }
}

public partial class App : Window
{
    const string Repo = "armandanelyan2005-stack/GameBooster";
    static readonly string Data = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "game_booster2.json");
    static readonly HashSet<string> Protected = new HashSet<string>(StringComparer.OrdinalIgnoreCase) {
        "explorer", "steam", "steamwebhelper", "epicgameslauncher", "dwm", "taskmgr", "audiodg", "msmpeng",
        "easyanticheat", "beservice", "vgc", "vgtray", "gamebooster" };
    static readonly string[] Keep = { "amd", "ati", "radeon", "cncmd", "nvidia", "nvcontainer", "nvdisplay", "rtss", "msiafterburner", "vortex", "modorganizer", "overwolf", "curseforge" };

    Config cfg = new Config();
    readonly JavaScriptSerializer json = new JavaScriptSerializer();
    readonly DispatcherTimer timer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(2) };
    ListBox games;
    StackPanel programs;
    TextBlock status;
    Game playing;
    string current;
    readonly List<(CheckBox box, Func<bool> value)> options = new List<(CheckBox, Func<bool>)>();
    static readonly string LogFile = Path.ChangeExtension(Data, ".log");
    List<string> targets = new List<string>(), closed = new List<string>();
    bool started;
    int missing, ticks;

    string T(string hy, string en, string ru) => cfg.Lang == 1 ? en : cfg.Lang == 2 ? ru : hy;

    [STAThread]
    static void Main() => new Application().Run(new App());

    public App()
    {
        try { cfg = json.Deserialize<Config>(File.ReadAllText(Data)) ?? cfg; } catch (Exception) { }
        Title = "Game Booster 2.2.0";
        Width = 640; Height = 620;
        Background = new SolidColorBrush(Color.FromRgb(17, 24, 39));
        ImportOld();
        Theme();
        RestorePower();
        RestoreServices();
        Build();
        StartExtras();
        timer.Tick += (s, e) => Watch();
        Closing += (s, e) => { if (playing != null) Finish(); Save(); };
        Loaded += (s, e) => CheckUpdate();
    }

    void Save()
    {
        if (current != null)
            cfg.Profiles[current] = new Profile { Kill = cfg.Kill.ToList(), Force = cfg.Force, Reopen = cfg.Reopen, Power = cfg.Power, Priority = cfg.Priority };
        File.WriteAllText(Data, json.Serialize(cfg));
    }

    // games added by hand in the 1.0 (Python) version
    void ImportOld()
    {
        var old = Path.Combine(Path.GetDirectoryName(Data), "game_booster.json");
        if (cfg.Imported || !File.Exists(old)) return;
        try
        {
            foreach (var g in json.Deserialize<OldConfig>(File.ReadAllText(old)).Manual)
                if (!cfg.Manual.Any(x => string.Equals(x.Launch, g.Launch, StringComparison.OrdinalIgnoreCase)))
                    cfg.Manual.Add(g);
            cfg.Imported = true;
            Save();
        }
        catch (Exception e) { Log("import: " + e.Message); }
    }

    static void Log(string text)
    {
        try { File.AppendAllText(LogFile, $"{DateTime.Now:yyyy-MM-dd HH:mm:ss} {text}{Environment.NewLine}"); } catch (Exception) { }
    }

    void SelectGame()
    {
        if (!(games.SelectedItem is Game g)) return;
        current = g.Launch;
        if (cfg.Profiles.TryGetValue(current, out var p))
        {
            cfg.Kill = p.Kill.ToList(); cfg.Force = p.Force; cfg.Reopen = p.Reopen; cfg.Power = p.Power; cfg.Priority = p.Priority;
            foreach (var o in options) o.box.IsChecked = o.value();
            foreach (CheckBox c in programs.Children) c.IsChecked = cfg.Kill.Contains((string)c.Tag);
        }
        Save();
    }

    void Shortcut()
    {
        try
        {
            dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
            var desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
            dynamic link = shell.CreateShortcut(Path.Combine(desktop, "Game Booster.lnk"));
            link.TargetPath = Process.GetCurrentProcess().MainModule.FileName;
            link.Save();
            status.Text = T("Դյուրանցումը ստեղծված է", "Shortcut created", "Ярлык создан");
        }
        catch (Exception e) { Log("shortcut: " + e.Message); MessageBox.Show(e.Message); }
    }

    Button Btn(Panel panel, string text, Action action)
    {
        var b = new Button { Content = text, Margin = new Thickness(6), Padding = new Thickness(8) };
        b.Click += (s, e) => action();
        DockPanel.SetDock(b, Dock.Top);
        panel.Children.Add(b);
        return b;
    }

    CheckBox Check(Panel panel, string text, bool value, Action<bool> set)
    {
        var c = new CheckBox { Content = text, IsChecked = value, Margin = new Thickness(8) };
        c.Click += (s, e) => { set(c.IsChecked == true); Save(); };
        panel.Children.Add(c);
        return c;
    }

    void Build()
    {
        var root = new DockPanel { Margin = new Thickness(10) };
        status = new TextBlock { Foreground = Brushes.White, Margin = new Thickness(6), Text = T("Պատրաստ է", "Ready", "Готово"), TextWrapping = TextWrapping.Wrap };
        DockPanel.SetDock(status, Dock.Bottom);
        root.Children.Add(status);
        var start = Btn(root, "⚡ BOOST + START", () => Start());
        DockPanel.SetDock(start, Dock.Bottom);
        start.FontSize = 20;
        var tabs = new TabControl();
        root.Children.Add(tabs);

        var g = new DockPanel();
        Btn(g, T("+ Ավելացնել խաղ (.exe)", "+ Add game (.exe)", "+ Добавить игру (.exe)"), AddGame);
        Btn(g, T("Հանել ցուցակից", "Remove from list", "Убрать из списка"), RemoveGame);
        games = new ListBox();
        games.SelectionChanged += (s, e) => SelectGame();
        g.Children.Add(games);
        tabs.Items.Add(new TabItem { Header = T("Խաղեր", "Games", "Игры"), Content = g });

        var p = new DockPanel();
        Btn(p, T("Նշել բոլորը", "Select all", "Отметить все"), () => SetAll(true));
        Btn(p, T("Հանել նշումները", "Clear all", "Снять отметки"), () => SetAll(false));
        Btn(p, T("Թարմացնել", "Refresh", "Обновить"), LoadPrograms);
        programs = new StackPanel();
        p.Children.Add(new ScrollViewer { Content = programs });
        tabs.Items.Add(new TabItem { Header = T("Ծրագրեր", "Programs", "Программы"), Content = p });

        var o = new StackPanel();
        var lang = new ComboBox { ItemsSource = new[] { "Հայերեն", "English", "Русский" }, SelectedIndex = cfg.Lang, Margin = new Thickness(8) };
        lang.SelectionChanged += (s, e) => { if (playing == null) { cfg.Lang = lang.SelectedIndex; Save(); Build(); } };
        o.Children.Add(lang);
        options.Clear();
        void Option(string text, Func<bool> value, Action<bool> set) => options.Add((Check(o, text, value(), set), value));
        Option(T("Ստիպողաբար փակել (չպահվածը կկորի)", "Force close (unsaved data is lost)", "Закрывать принудительно"), () => cfg.Force, v => cfg.Force = v);
        Option(T("Խաղից հետո վերաբացել", "Reopen after the game", "Открыть после игры"), () => cfg.Reopen, v => cfg.Reopen = v);
        Option("High performance", () => cfg.Power, v => cfg.Power = v);
        Option(T("Խաղի բարձր առաջնահերթություն", "High game priority", "Высокий приоритет игры"), () => cfg.Priority, v => cfg.Priority = v);
        Btn(o, T("Դյուրանցում Desktop-ում", "Create desktop shortcut", "Ярлык на рабочем столе"), Shortcut);
        ExtraOptions(o);
        tabs.Items.Add(new TabItem { Header = T("Կարգավորումներ", "Settings", "Настройки"), Content = new ScrollViewer { Content = o } });

        Content = root;
        LoadGames();
        LoadPrograms();
    }

    static string Read(string file) { try { return File.ReadAllText(file); } catch (Exception) { return ""; } }
    static string Field(string text, string key) => Regex.Match(text, "\"" + key + "\"\\s*:?\\s*\"([^\"]*)\"").Groups[1].Value.Replace("\\\\", "\\");

    void LoadGames()
    {
        var list = new List<Game>(cfg.Manual);
        var steam = Registry.GetValue(@"HKEY_CURRENT_USER\Software\Valve\Steam", "SteamPath", null) as string;
        if (steam == null)
            steam = Registry.GetValue(@"HKEY_LOCAL_MACHINE\SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath", null) as string;
        var libraries = new List<string>();
        if (steam != null)
        {
            libraries.Add(steam.Replace('/', '\\'));
            foreach (Match m in Regex.Matches(Read(Path.Combine(steam, @"steamapps\libraryfolders.vdf")), "\"path\"\\s+\"([^\"]+)\""))
                libraries.Add(m.Groups[1].Value.Replace("\\\\", "\\"));
        }
        Log($"Steam: {steam ?? "not found"}; libraries: {string.Join(" | ", libraries)}");
            foreach (var lib in libraries.Distinct(StringComparer.OrdinalIgnoreCase))
            {
                var apps = Path.Combine(lib, "steamapps");
                if (!Directory.Exists(apps)) continue;
                Log($"{apps}: {Directory.GetFiles(apps, "appmanifest_*.acf").Length} manifest files");
                foreach (var f in Directory.GetFiles(apps, "appmanifest_*.acf"))
                {
                    var t = Read(f);
                    var id = Field(t, "appid");
                    if (id == "" || id == "228980" || Field(t, "installdir") == "") continue;
                    list.Add(new Game { Name = Field(t, "name"), Dir = Path.Combine(apps, "common", Field(t, "installdir")), Launch = "steam://rungameid/" + id });
                }
            }
        var epic = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData), @"Epic\EpicGamesLauncher\Data\Manifests");
        if (Directory.Exists(epic))
            foreach (var f in Directory.GetFiles(epic, "*.item"))
            {
                var t = Read(f);
                if (Field(t, "InstallLocation") == "") continue;
                list.Add(new Game { Name = Field(t, "DisplayName"), Dir = Field(t, "InstallLocation"), Launch = "com.epicgames.launcher://apps/" + Field(t, "AppName") + "?action=launch&silent=true" });
            }
        Log($"games found: {list.Count - cfg.Manual.Count}, manual: {cfg.Manual.Count}, hidden: {cfg.Hidden.Count}");
        var shown = list.Where(x => !cfg.Hidden.Contains(x.Launch)).OrderBy(x => x.Name).ToList();
        games.ItemsSource = shown;
        games.SelectedItem = shown.FirstOrDefault(x => x.Launch == current);
    }

    void AddGame()
    {
        var d = new OpenFileDialog { Filter = "EXE|*.exe" };
        if (d.ShowDialog() != true) return;
        cfg.Hidden.Remove(d.FileName);
        cfg.Manual.Add(new Game { Name = Path.GetFileNameWithoutExtension(d.FileName), Dir = Path.GetDirectoryName(d.FileName), Launch = d.FileName });
        Save(); LoadGames();
    }

    void RemoveGame()
    {
        if (!(games.SelectedItem is Game g)) return;
        if (cfg.Manual.RemoveAll(x => x.Launch == g.Launch) == 0) cfg.Hidden.Add(g.Launch);
        cfg.Profiles.Remove(g.Launch);
        current = null;
        Save(); LoadGames();
    }

    static string PathOf(Process p) { try { return p.MainModule.FileName; } catch (Exception) { return ""; } }

    static List<Process> InFolder(string dir) =>
        Process.GetProcesses().Where(p => PathOf(p).StartsWith(dir.TrimEnd('\\') + "\\", StringComparison.OrdinalIgnoreCase)).ToList();

    static List<Process> UserProcesses()
    {
        var windows = Environment.GetFolderPath(Environment.SpecialFolder.Windows);
        int session = Process.GetCurrentProcess().SessionId;
        return Process.GetProcesses().Where(p =>
        {
            var name = p.ProcessName.ToLower();
            if (p.SessionId != session || Protected.Contains(name) || Keep.Any(name.StartsWith)) return false;
            var path = PathOf(p);
            return path != "" && !path.StartsWith(windows, StringComparison.OrdinalIgnoreCase);
        }).ToList();
    }

    void LoadPrograms()
    {
        programs.Children.Clear();
        foreach (var group in UserProcesses().GroupBy(p => p.ProcessName.ToLower()).OrderByDescending(x => x.Sum(p => p.WorkingSet64)))
        {
            var name = group.Key;
            var box = Check(programs, $"{name}  ({group.Sum(p => p.WorkingSet64) / 1048576} MB)", cfg.Kill.Contains(name),
                v => { cfg.Kill.Remove(name); if (v) cfg.Kill.Add(name); });
            box.Tag = name;
        }
    }

    void SetAll(bool value)
    {
        foreach (CheckBox c in programs.Children)
            if (c.IsChecked != value) { c.IsChecked = value; c.RaiseEvent(new RoutedEventArgs(Button.ClickEvent)); }
    }

    void CloseTargets()
    {
        foreach (var p in UserProcesses().Where(p => targets.Contains(p.ProcessName.ToLower())))
            try { if (cfg.Force) p.Kill(); else p.CloseMainWindow(); } catch (Exception) { }
    }

    static string Powercfg(string args)
    {
        var p = Process.Start(new ProcessStartInfo("powercfg", args) { UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true });
        var text = p.StandardOutput.ReadToEnd();
        p.WaitForExit();
        return text;
    }

    void RestorePower()
    {
        if (string.IsNullOrEmpty(cfg.OldPlan)) return;
        Powercfg("/setactive " + cfg.OldPlan);
        cfg.OldPlan = null;
        Save();
    }

    void Start(bool launch = true)
    {
        if (playing != null || !(games.SelectedItem is Game game)) return;
        var own = InFolder(game.Dir).Select(p => p.ProcessName.ToLower()).ToList();
        var running = UserProcesses().Where(p => cfg.Kill.Contains(p.ProcessName.ToLower()) && !own.Contains(p.ProcessName.ToLower())).ToList();
        targets = running.Select(p => p.ProcessName.ToLower()).Distinct().ToList();
        var paths = running.GroupBy(p => p.ProcessName.ToLower()).ToDictionary(x => x.Key, x => PathOf(x.First()));
        CloseTargets();
        System.Threading.Thread.Sleep(2000);
        var alive = UserProcesses().Select(p => p.ProcessName.ToLower()).ToList();
        closed = targets.Where(n => !alive.Contains(n)).Select(n => paths[n]).ToList();
        Log($"{game.Name}: closed {closed.Count}/{targets.Count}; still running: {string.Join(", ", targets.Where(alive.Contains))}");
        playing = game;
        started = false; missing = ticks = 0;
        try
        {
            if (cfg.Power)
            {
                cfg.OldPlan = Regex.Match(Powercfg("/getactivescheme"), "[0-9a-f-]{36}").Value;
                Save();
                Powercfg("/setactive SCHEME_MIN");
            }
            if (launch) Process.Start(new ProcessStartInfo(game.Launch) { UseShellExecute = true, WorkingDirectory = game.Launch.Contains("://") ? "" : game.Dir });
        }
        catch (Exception e) { Log("start: " + e.Message); Finish(); MessageBox.Show(e.Message); return; }
        status.Text = T("Փակվեց", "Closed", "Закрыто") + $" {closed.Count}/{targets.Count}";
        timer.Start();
        BeginExtras(own);
    }

    void Watch()
    {
        var procs = InFolder(playing.Dir);
        if (cfg.Force) CloseTargets();
        if (cfg.Priority)
            foreach (var p in procs)
                try { p.PriorityClass = ProcessPriorityClass.High; } catch (Exception) { }
        ticks++;
        TickExtras(procs);
        if (procs.Count > 0) { started = true; missing = 0; }
        else missing++;
        if ((started && missing >= 5) || (!started && ticks >= 90)) Finish();
    }

    void Finish()
    {
        timer.Stop();
        Log("game finished");
        playing = null;
        RestorePower();
        EndExtras();
        if (cfg.Reopen)
            foreach (var path in closed)
                try { Process.Start(new ProcessStartInfo(path) { UseShellExecute = true, WorkingDirectory = Path.GetDirectoryName(path) }); } catch (Exception) { }
        closed.Clear();
        status.Text = T("Պատրաստ է", "Ready", "Готово");
    }

    async void CheckUpdate()
    {
        try
        {
            using (var web = new WebClient())
            {
                web.Headers.Add("User-Agent", "GameBooster");
                var tag = Field(await web.DownloadStringTaskAsync($"https://api.github.com/repos/{Repo}/releases/latest"), "tag_name").TrimStart('v');
                if (new Version(tag) > new Version("2.2.0") &&
                    MessageBox.Show(T("Կա նոր տարբերակ։ Բացե՞լ", "New version. Open?", "Новая версия. Открыть?"), Title, MessageBoxButton.YesNo) == MessageBoxResult.Yes)
                    Process.Start($"https://github.com/{Repo}/releases/latest");
            }
        }
        catch (Exception) { }
    }
}
