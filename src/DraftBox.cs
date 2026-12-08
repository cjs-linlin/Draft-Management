using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

[assembly: AssemblyTitle("草稿箱")]
[assembly: AssemblyProduct("草稿箱")]
[assembly: AssemblyDescription("本地草稿与素材收纳")]
[assembly: AssemblyVersion("1.0.0.0")]
[assembly: AssemblyFileVersion("1.0.0.0")]

namespace DraftBox
{
    internal static class Program
    {
        [STAThread]
        private static void Main()
        {
            bool first;
            using (var mutex = new Mutex(true, "Local\\DraftBox.Desktop.v1", out first))
            {
                if (!first) { Native.WakeExisting(); return; }
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                Application.Run(new DraftWindow(AppDomain.CurrentDomain.BaseDirectory,
                    Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "DraftBoxDesktop"), false));
                GC.KeepAlive(mutex);
            }
        }
    }

    internal static class Native
    {
        internal static readonly uint WakeMessage = RegisterWindowMessage("DraftBox.Desktop.Activate.v1");
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern uint RegisterWindowMessage(string name);
        [DllImport("user32.dll")] private static extern bool PostMessage(IntPtr h, uint message, IntPtr w, IntPtr l);
        [DllImport("user32.dll")] internal static extern bool ShowWindow(IntPtr h, int command);
        [DllImport("user32.dll")] internal static extern bool SetForegroundWindow(IntPtr h);
        [DllImport("user32.dll")] private static extern bool AllowSetForegroundWindow(int processId);
        internal static void WakeExisting()
        {
            // The first process may still be creating its window.
            for (int attempt = 0; attempt < 30; attempt++)
            {
                foreach (var process in Process.GetProcessesByName(Process.GetCurrentProcess().ProcessName))
                using (process)
                {
                    if (process.Id == Process.GetCurrentProcess().Id || process.MainWindowHandle == IntPtr.Zero) continue;
                    AllowSetForegroundWindow(process.Id);
                    PostMessage(process.MainWindowHandle, WakeMessage, IntPtr.Zero, IntPtr.Zero);
                    return;
                }
                Thread.Sleep(100);
            }
        }
    }

    internal sealed class DraftWindow : Form
    {
        internal readonly WebView2 Browser = new WebView2();
        internal readonly TaskCompletionSource<bool> Ready = new TaskCompletionSource<bool>();
        private readonly string appFolder;
        private readonly string dataFolder;
        private bool closing;
        private bool closeReady;
        private bool ready;
        private TaskCompletionSource<bool> closeSignal;
        private readonly Label loading = new Label();

        internal DraftWindow(string appPath, string profilePath, bool testing)
        {
            appFolder = appPath; dataFolder = profilePath;
            Text = testing ? "草稿箱 · 验证" : "草稿箱";
            StartPosition = FormStartPosition.CenterScreen;
            AutoScaleMode = AutoScaleMode.Dpi;
            ClientSize = new Size(1280, 800);
            MinimumSize = new Size(900, 620);
            BackColor = Color.FromArgb(242, 245, 250);
            Icon = new Icon(Path.Combine(appFolder, "app.ico"));
            Browser.Dock = DockStyle.Fill;
            Browser.DefaultBackgroundColor = BackColor;
            Controls.Add(Browser);
            loading.Text = "正在打开草稿箱…";
            loading.Dock = DockStyle.Fill;
            loading.TextAlign = ContentAlignment.MiddleCenter;
            loading.Font = new Font("Microsoft YaHei UI", 13);
            Controls.Add(loading);
            loading.BringToFront();
            Shown += async delegate { await Initialize(); };
            FormClosing += OnClosing;
        }

        private static bool IsLocal(string value)
        {
            Uri uri;
            return Uri.TryCreate(value, UriKind.Absolute, out uri) && uri.Scheme == "https" &&
                uri.Host.Equals("draftbox.local", StringComparison.OrdinalIgnoreCase) && uri.IsDefaultPort;
        }

        private async Task Initialize()
        {
            try
            {
                Directory.CreateDirectory(dataFolder);
                var options = new CoreWebView2EnvironmentOptions();
                options.Language = "zh-CN";
                var environment = await CoreWebView2Environment.CreateAsync(null, Path.Combine(dataFolder, "WebView2"), options);
                await Browser.EnsureCoreWebView2Async(environment);
                var core = Browser.CoreWebView2;
                core.SetVirtualHostNameToFolderMapping("draftbox.local", Path.Combine(appFolder, "web"), CoreWebView2HostResourceAccessKind.DenyCors);
                core.Settings.AreDefaultContextMenusEnabled = true;
                core.Settings.IsStatusBarEnabled = false;
                core.Settings.AreDevToolsEnabled = false;
                core.Settings.IsZoomControlEnabled = false;
                core.Settings.IsBuiltInErrorPageEnabled = false;
                core.PermissionRequested += delegate(object sender, CoreWebView2PermissionRequestedEventArgs e)
                {
                    bool expected = e.PermissionKind == CoreWebView2PermissionKind.ClipboardRead ||
                        e.PermissionKind == CoreWebView2PermissionKind.FileReadWrite ||
                        e.PermissionKind == CoreWebView2PermissionKind.PersistentStorage;
                    // The bundled page requests directory access after the native picker has selected it.
                    e.State = IsLocal(e.Uri) && expected ? CoreWebView2PermissionState.Allow : CoreWebView2PermissionState.Deny;
                };
                core.NavigationStarting += delegate(object sender, CoreWebView2NavigationStartingEventArgs e)
                {
                    if (!IsLocal(e.Uri)) e.Cancel = true;
                };
                core.NewWindowRequested += delegate(object sender, CoreWebView2NewWindowRequestedEventArgs e) { e.Handled = true; };
                core.DownloadStarting += OnDownload;
                core.WebMessageReceived += delegate(object sender, CoreWebView2WebMessageReceivedEventArgs e)
                {
                    if (!IsLocal(e.Source) || closeSignal == null) return;
                    try
                    {
                        string message = e.TryGetWebMessageAsString();
                        if (message == "draftbox-close-ready") closeSignal.TrySetResult(true);
                        else if (message == "draftbox-close-failed") closeSignal.TrySetResult(false);
                    }
                    catch (ArgumentException) { }
                };
                core.ProcessFailed += delegate(object sender, CoreWebView2ProcessFailedEventArgs e)
                {
                    Log("WebView2: " + e.ProcessFailedKind);
                    loading.Text = "草稿箱运行中断，请关闭后重新打开。";
                    loading.Show(); loading.BringToFront();
                };
                core.NavigationCompleted += delegate(object sender, CoreWebView2NavigationCompletedEventArgs e)
                {
                    if (e.IsSuccess) { ready = true; loading.Hide(); Ready.TrySetResult(true); }
                    else { loading.Text = "草稿箱加载失败，请关闭后重新打开。"; Ready.TrySetException(new IOException(e.WebErrorStatus.ToString())); }
                };
                core.Navigate("https://draftbox.local/index.html");
            }
            catch (Exception error)
            {
                Log(error.ToString());
                loading.Text = "无法打开草稿箱。请检查 WebView2 运行环境。\n错误记录：" + Path.Combine(dataFolder, "error.log");
                Ready.TrySetException(error);
            }
        }

        private void OnDownload(object sender, CoreWebView2DownloadStartingEventArgs e)
        {
            if (!IsLocal(Browser.CoreWebView2.Source)) { e.Cancel = true; return; }
            using (var dialog = new SaveFileDialog())
            {
                dialog.Title = "保存文件";
                dialog.FileName = Path.GetFileName(e.ResultFilePath);
                dialog.InitialDirectory = Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments);
                dialog.OverwritePrompt = true;
                dialog.RestoreDirectory = true;
                if (dialog.ShowDialog(this) != DialogResult.OK) { e.Cancel = true; return; }
                e.ResultFilePath = dialog.FileName;
                e.Handled = true;
            }
        }

        private async void OnClosing(object sender, FormClosingEventArgs e)
        {
            if (closeReady || !ready) return;
            e.Cancel = true;
            if (closing) return;
            closing = true;
            Enabled = false;
            bool saved = false;
            try
            {
                closeSignal = new TaskCompletionSource<bool>();
                await Browser.CoreWebView2.ExecuteScriptAsync("void window.draftboxPrepareClose()");
                var completed = await Task.WhenAny(closeSignal.Task, Task.Delay(8000));
                saved = completed == closeSignal.Task && closeSignal.Task.Result;
            }
            catch (Exception error) { Log(error.Message); }
            closeSignal = null;
            if (saved) { closeReady = true; Close(); }
            else
            {
                closing = false; Enabled = true;
                try { await Browser.CoreWebView2.ExecuteScriptAsync("document.getElementById('toast').textContent='保存尚未完成，请稍后再关闭或先导出备份。';document.getElementById('toast').classList.add('show')"); }
                catch { }
            }
        }

        private void Log(string message)
        {
            try { File.AppendAllText(Path.Combine(dataFolder, "error.log"), DateTime.Now.ToString("s") + " " + message + Environment.NewLine); }
            catch { }
        }

        protected override void WndProc(ref Message m)
        {
            if (m.Msg == Native.WakeMessage)
            {
                if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
                Show(); Activate(); Native.SetForegroundWindow(Handle);
            }
            base.WndProc(ref m);
        }
    }
}
