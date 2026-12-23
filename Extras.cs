using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Threading;

public partial class Config
{
    public bool Auto { get; set; }
    public bool Calm { get; set; }
    public bool Services { get; set; }
    public bool Desktop { get; set; }
    public bool Minimize { get; set; } = true;
    public bool Overlay { get; set; }
    public List<string> Stopped { get; set; } = new List<string>();
}

public partial class App
{
    [DllImport("kernel32.dll")] static extern bool SetProcessWorkingSetSize(IntPtr p, IntPtr min, IntPtr max);
    [DllImport("kernel32.dll")] static extern bool GetSystemTimes(out long idle, out long kernel, out long user);

    readonly List<(Process p, ProcessPriorityClass old)> lowered = new List<(Process, ProcessPriorityClass)>();
    List<string> ownNames = new List<string>();
    bool desktopOff;
    int seen;
    Window overlay;
    Process monitor;
    DispatcherTimer overlayTimer;
    readonly List<double> frames = new List<double>();
    Dictionary<string, CounterSample> gpuLast = new Dictionary<string, CounterSample>();

    const string Style_ = @"<ResourceDictionary xmlns='http://schemas.microsoft.com/winfx/2006/xaml/presentation' xmlns:x='http://schemas.microsoft.com/winfx/2006/xaml'>
<Style TargetType='Button'><Setter Property='Foreground' Value='White'/><Setter Property='Background' Value='#6D28D9'/><Setter Property='Cursor' Value='Hand'/>
<Setter Property='Template'><Setter.Value><ControlTemplate TargetType='Button'><Border x:Name='b' Background='{TemplateBinding Background}' CornerRadius='9' Padding='{TemplateBinding Padding}'><ContentPresenter HorizontalAlignment='Center'/></Border>
<ControlTemplate.Triggers><Trigger Property='IsMouseOver' Value='True'><Setter TargetName='b' Property='Opacity' Value='0.8'/></Trigger></ControlTemplate.Triggers></ControlTemplate></Setter.Value></Setter></Style>
<Style TargetType='TabItem'><Setter Property='Foreground' Value='White'/><Setter Property='Template'><Setter.Value><ControlTemplate TargetType='TabItem'><Border x:Name='b' Background='#1F2937' CornerRadius='9' Padding='16,7' Margin='0,0,6,8'><ContentPresenter ContentSource='Header'/></Border>
<ControlTemplate.Triggers><Trigger Property='IsSelected' Value='True'><Setter TargetName='b' Property='Background' Value='#0891B2'/></Trigger></ControlTemplate.Triggers></ControlTemplate></Setter.Value></Setter></Style>
<Style TargetType='TabControl'><Setter Property='Background' Value='Transparent'/><Setter Property='BorderThickness' Value='0'/></Style>
<Style TargetType='ListBox'><Setter Property='Background' Value='#1F2937'/><Setter Property='Foreground' Value='White'/><Setter Property='BorderThickness' Value='0'/><Setter Property='FontSize' Value='15'/></Style>
<Style TargetType='CheckBox'><Setter Property='Foreground' Value='White'/><Setter Property='FontSize' Value='13'/></Style>
</ResourceDictionary>";

    void Theme()
    {
        RenderOptions.ProcessRenderMode = System.Windows.Interop.RenderMode.SoftwareOnly; // less memory, GPU stays free
        Resources = (ResourceDictionary)XamlReader.Parse(Style_);
        FontFamily = new FontFamily("Segoe UI");
    }

    void Trim()
    {
        GC.Collect();
        SetProcessWorkingSetSize(Process.GetCurrentProcess().Handle, (IntPtr)(-1), (IntPtr)(-1));
    }

    static string Run(string exe, string args)
    {
        using (var p = Process.Start(new ProcessStartInfo(exe, args) { UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true }))
        {
            var text = p.StandardOutput.ReadToEnd();
            p.WaitForExit();
            return text;
        }
    }

    void StartExtras()
    {
        var auto = new DispatcherTimer { Interval = TimeSpan.FromSeconds(5) };
        auto.Tick += (s, e) =>
        {
            if (playing != null || !cfg.Auto) return;
            var paths = Process.GetProcesses().Select(PathOf).ToList();
            var game = games.Items.Cast<Game>().FirstOrDefault(g => paths.Any(x => x.StartsWith(g.Dir.TrimEnd('\\') + "\\", StringComparison.OrdinalIgnoreCase)));
            if (game != null) { games.SelectedItem = game; Start(false); }
        };
        auto.Start();
        StateChanged += (s, e) => { if (WindowState == WindowState.Minimized) Trim(); };
    }

    void ExtraOptions(Panel o)
    {
        Check(o, T("Ավտոմատ boost, երբ խաղը բացվում է", "Auto boost when a game starts", "Авто-буст при запуске игры"), cfg.Auto, v => cfg.Auto = v);
        Check(o, T("Թաքցնել այս պատուհանը խաղի ժամանակ", "Minimize while playing", "Сворачивать во время игры"), cfg.Minimize, v => cfg.Minimize = v);
        Check(o, T("Իջեցնել մյուս ծրագրերի առաջնահերթությունը", "Lower priority of other programs", "Снизить приоритет других программ"), cfg.Calm, v => cfg.Calm = v);
        Check(o, T("Կանգնեցնել ֆոնային ծառայությունները (ադմին)", "Pause background services (admin)", "Останавливать службы (админ)"), cfg.Services, v => cfg.Services = v);
        Check(o, T("Խաղի ժամանակ անջատել Desktop-ը", "Turn off desktop while playing", "Отключать рабочий стол"), cfg.Desktop, v => cfg.Desktop = v);
        Check(o, T("Ցուցիչ խաղի վրա (FPS-ը՝ ադմինով)", "Overlay (FPS needs admin)", "Оверлей (FPS от админа)"), cfg.Overlay, v => cfg.Overlay = v);
        Btn(o, T("Մաքրել ժամանակավոր ֆայլերը", "Clean temporary files", "Очистить временные файлы"), () =>
        {
            var bytes = Clean(new DirectoryInfo(Path.GetTempPath()));
            status.Text = $"{bytes / 1048576} MB";
        });
    }

    static long Clean(DirectoryInfo dir)
    {
        long freed = 0;
        try
        {
            foreach (var f in dir.GetFiles())
                try { if (f.LastWriteTime < DateTime.Now.AddDays(-1)) { var n = f.Length; f.Delete(); freed += n; } } catch (Exception) { }
            foreach (var d in dir.GetDirectories())
                if ((d.Attributes & FileAttributes.ReparsePoint) == 0) freed += Clean(d);
        }
        catch (Exception) { }
        return freed;
    }

    void BeginExtras(List<string> own)
    {
        ownNames = own;
        seen = 0;
        if (cfg.Calm)
            foreach (var p in UserProcesses().Where(p => !own.Contains(p.ProcessName.ToLower())))
                try { var old = p.PriorityClass; p.PriorityClass = ProcessPriorityClass.BelowNormal; lowered.Add((p, old)); } catch (Exception) { }
        if (cfg.Services)
        {
            foreach (var s in new[] { "SysMain", "WSearch", "DiagTrack", "Spooler", "MapsBroker" })
                if (Run("sc", "query " + s).Contains("RUNNING"))
                {
                    Run("sc", "stop " + s);
                    System.Threading.Thread.Sleep(700);
                    if (!Run("sc", "query " + s).Contains("RUNNING")) cfg.Stopped.Add(s);
                }
            Log("services stopped: " + string.Join(", ", cfg.Stopped));
            Save();
        }
        if (cfg.Minimize) WindowState = WindowState.Minimized;
        Trim();
    }

    void TickExtras(List<Process> procs)
    {
        if (procs.Count == 0 || ++seen != 10) return; // about 20 seconds after the game appears
        if (cfg.Desktop) { desktopOff = true; Run("taskkill", "/F /IM explorer.exe"); }
        if (cfg.Overlay) ShowOverlay(procs.OrderByDescending(p => p.WorkingSet64).First().Id);
        Trim();
    }

    void RestoreServices()
    {
        foreach (var s in cfg.Stopped) Run("sc", "start " + s);
        cfg.Stopped.Clear();
        Save();
    }

    void EndExtras()
    {
        foreach (var x in lowered)
            try { x.p.PriorityClass = x.old; } catch (Exception) { }
        lowered.Clear();
        if (desktopOff) { Process.Start("explorer.exe"); desktopOff = false; }
        RestoreServices();
        overlayTimer?.Stop();
        overlay?.Close();
        overlay = null;
        try { monitor?.Kill(); } catch (Exception) { }
        monitor = null;
        WindowState = WindowState.Normal;
    }

    void StartMonitor(int pid)
    {
        try
        {
            var exe = Path.Combine(Path.GetTempPath(), "GameBooster_PresentMon.exe");
            using (var source = typeof(App).Assembly.GetManifestResourceStream("PresentMon.exe"))
            using (var target = File.Create(exe))
                source.CopyTo(target);
            monitor = new Process { StartInfo = new ProcessStartInfo(exe, $"--process_id {pid} --output_stdout --v1_metrics --session_name GameBooster --stop_existing_session --terminate_on_proc_exit") { UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true } };
            int column = -1;
            monitor.OutputDataReceived += (s, e) =>
            {
                if (e.Data == null) return;
                var row = e.Data.Split(',');
                if (column < 0) column = Array.FindIndex(row, x => x.Equals("msBetweenPresents", StringComparison.OrdinalIgnoreCase));
                else if (column < row.Length && double.TryParse(row[column], System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var ms))
                    lock (frames) frames.Add(ms);
            };
            monitor.Start();
            monitor.BeginOutputReadLine();
        }
        catch (Exception e) { Log("PresentMon: " + e.Message); }
    }

    string Gpu()
    {
        try
        {
            var data = new PerformanceCounterCategory("GPU Engine").ReadCategory()["utilization percentage"];
            var now = new Dictionary<string, CounterSample>();
            double sum = 0;
            foreach (System.Diagnostics.InstanceData i in data.Values)
            {
                if (!i.InstanceName.EndsWith("engtype_3D", StringComparison.OrdinalIgnoreCase)) continue;
                now[i.InstanceName] = i.Sample;
                if (gpuLast.TryGetValue(i.InstanceName, out var old)) sum += CounterSample.Calculate(old, i.Sample);
            }
            gpuLast = now;
            return $"{Math.Min(100, sum):0}%";
        }
        catch (Exception) { return "--"; }
    }

    void ShowOverlay(int pid)
    {
        StartMonitor(pid);
        var text = new TextBlock { Foreground = Brushes.Cyan, FontFamily = new FontFamily("Consolas"), FontSize = 15, Margin = new Thickness(8) };
        overlay = new Window { WindowStyle = WindowStyle.None, AllowsTransparency = true, Background = new SolidColorBrush(Color.FromArgb(180, 0, 0, 0)),
            Topmost = true, ShowInTaskbar = false, ShowActivated = false, Left = 10, Top = 10, SizeToContent = SizeToContent.WidthAndHeight, Content = text };
        overlay.Show();
        long idle0 = 0, total0 = 0;
        var info = new Microsoft.VisualBasic.Devices.ComputerInfo();
        overlayTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(1) };
        overlayTimer.Tick += async (s, e) =>
        {
            double ms;
            lock (frames) { ms = frames.Count > 0 ? frames.Average() : 0; frames.Clear(); }
            GetSystemTimes(out var idle, out var kernel, out var user);
            var total = kernel + user;
            var cpu = total > total0 ? 100.0 * (1 - (double)(idle - idle0) / (total - total0)) : 0;
            idle0 = idle; total0 = total;
            var gpu = await Task.Run(() => Gpu());
            var fps = ms > 0 ? $"{1000 / ms:0}" : "--";
            text.Text = $"FPS  {fps}\nFrame {ms:0.0} ms\nCPU  {cpu:0}%\nGPU  {gpu}\nRAM  {(info.TotalPhysicalMemory - info.AvailablePhysicalMemory) / 1073741824.0:0.0} GB";
        };
        overlayTimer.Start();
    }
}
