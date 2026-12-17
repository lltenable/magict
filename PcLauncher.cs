using Microsoft.Win32.SafeHandles;
using System.ComponentModel;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Security.Principal;

namespace 魔力脚本;

internal static partial class PcLauncher
{
    private static readonly string SettingsDirectory = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "魔力脚本");
    private static readonly string PathFile = Path.Combine(SettingsDirectory, "pc-path.txt");

    private static readonly SemaphoreSlim LaunchGate = new(1, 1);
    private static Process? pendingPrompt; // Accessed only while holding LaunchGate.
    internal const int PromptSeconds = 90;
    private const int ConfirmationSeconds = 10;
    private const int MaxClients = 10;

    public static string GetPath() => File.Exists(PathFile) ? File.ReadAllText(PathFile)
        : @"D:\game\magicgame\MCGame-windows\MCGame.exe";

    public static void SetPath(string path)
    {
        string executable = ValidatePath(path);
        Directory.CreateDirectory(SettingsDirectory);
        File.WriteAllText(PathFile, executable);
    }

    public static async Task<string> LaunchAsync(string account)
    {
        await LaunchGate.WaitAsync().ConfigureAwait(false);
        try { return await Task.Run(() => LaunchCoreAsync(account)).ConfigureAwait(false); }
        finally { LaunchGate.Release(); }
    }

    private static async Task<string> LaunchCoreAsync(string account)
    {
        if (pendingPrompt is not null)
        {
            if (!pendingPrompt.HasExited)
                throw new TimeoutException("上次 runas 提示仍在等待，请手动关闭该系统窗口，核对游戏进程后再试。");
            pendingPrompt.Dispose();
            pendingPrompt = null;
        }
        string executable = ValidatePath(GetPath());
        var profile = RequireProfile(account);
        // Serialize separate copies of the control panel running under this Windows profile too.
        using var launchLock = File.Open(Path.Combine(SettingsDirectory, "pc-launch.lock"),
            FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
        if (FindClient(profile.Sid, executable, beforeLaunch: true) is not null)
            throw new InvalidOperationException("该 Windows 用户已有 MCGame 实例。");

        var start = new ProcessStartInfo
        {
            FileName = Path.Combine(Environment.SystemDirectory, "runas.exe"),
            WorkingDirectory = Path.GetDirectoryName(executable)!,
            UseShellExecute = true,
            CreateNoWindow = false,
            WindowStyle = ProcessWindowStyle.Normal
        };
        start.ArgumentList.Add("/profile");
        start.ArgumentList.Add($"/user:{Environment.MachineName}\\{profile.UserName}");
        // runas expects one command line, including the quotes around the program path.
        start.ArgumentList.Add($"\"{executable}\"");
        var runAs = Process.Start(start) ?? throw new InvalidOperationException("未能打开系统 runas 控制台。");
        pendingPrompt = runAs;
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(PromptSeconds));
        try
        {
            await runAs.WaitForExitAsync(timeout.Token).ConfigureAwait(false);
        }
        catch (OperationCanceledException) when (timeout.IsCancellationRequested)
        {
            // Cancel only the wait. Retain the handle to prevent another prompt until this one exits.
            throw new TimeoutException($"等待 runas 超过 {PromptSeconds} 秒，启动未确认。请手动关闭未完成的系统提示并检查游戏进程。");
        }
        pendingPrompt = null;
        using (runAs)
        {
            if (runAs.ExitCode != 0)
                throw new InvalidOperationException($"runas 退出码 {runAs.ExitCode}，请检查用户登录和程序访问权限。");
        }

        var elapsed = Stopwatch.StartNew();
        while (elapsed.Elapsed < TimeSpan.FromSeconds(ConfirmationSeconds))
        {
            await Task.Delay(250).ConfigureAwait(false);
            try
            {
                if (FindClient(profile.Sid, executable, beforeLaunch: false) is int pid)
                    return $"已核对 {profile.UserName} 的 SID 和程序路径（PID {pid}），请手动登录。路径为 {executable}";
            }
            catch (Win32Exception ex)
            {
                return $"启动未确认，无法核验进程 SID 或程序路径（错误 {ex.NativeErrorCode}），请先人工检查。";
            }
        }
        throw new TimeoutException($"启动未确认，{ConfirmationSeconds} 秒内未找到 SID 和程序路径均匹配的 MCGame。请检查游戏进程，勿重复启动。");
    }

    private static int? FindClient(string sid, string executable, bool beforeLaunch)
    {
        var clients = Process.GetProcessesByName("MCGame");
        try
        {
            if (beforeLaunch && clients.Length >= MaxClients)
                throw new InvalidOperationException($"现有 {clients.Length} 个 MCGame 进程，最多允许 {MaxClients} 个。");
            foreach (var client in clients)
            {
                try
                {
                    using var process = OpenProcess(0x1000 /* PROCESS_QUERY_LIMITED_INFORMATION */, false, client.Id);
                    if (process.IsInvalid) throw new Win32Exception(Marshal.GetLastWin32Error());
                    if (ReadOwnerSid(process) != sid) continue;
                    // Block an existing instance for the user regardless of path. Confirm only the selected file.
                    if (beforeLaunch || executable.Equals(ReadImagePath(process), StringComparison.OrdinalIgnoreCase))
                        return client.Id;
                }
                catch (Win32Exception ex) when (beforeLaunch)
                {
                    throw new InvalidOperationException($"无法核验 MCGame 进程 {client.Id} 的用户（错误 {ex.NativeErrorCode}），已阻止启动。", ex);
                }
            }
            return null;
        }
        finally { foreach (var client in clients) client.Dispose(); }
    }

    private static string ReadImagePath(SafeProcessHandle process)
    {
        var buffer = new char[32768];
        int length = buffer.Length;
        if (!QueryFullProcessImageNameW(process, 0, buffer, ref length))
            throw new Win32Exception(Marshal.GetLastWin32Error());
        return Path.GetFullPath(new string(buffer, 0, length));
    }

    private static string ReadOwnerSid(SafeProcessHandle process)
    {
        const uint tokenQuery = 0x0008;
        if (!OpenProcessToken(process, tokenQuery, out var token))
            throw new Win32Exception(Marshal.GetLastWin32Error());
        using (token)
        {
            // TOKEN_USER begins with a SID pointer. Copy the SID before releasing the buffer.
            const int tokenUser = 1, size = 256;
            IntPtr buffer = Marshal.AllocHGlobal(size);
            try
            {
                if (!GetTokenInformation(token, tokenUser, buffer, size, out _))
                    throw new Win32Exception(Marshal.GetLastWin32Error());
                return new SecurityIdentifier(Marshal.ReadIntPtr(buffer)).Value;
            }
            finally { Marshal.FreeHGlobal(buffer); }
        }
    }

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern SafeProcessHandle OpenProcess(uint access, bool inherit, int pid);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, ExactSpelling = true, SetLastError = true)]
    private static extern bool QueryFullProcessImageNameW(SafeProcessHandle process, uint flags, [Out] char[] path, ref int size);
    [DllImport("advapi32.dll", SetLastError = true)]
    private static extern bool OpenProcessToken(SafeProcessHandle process, uint access, out SafeAccessTokenHandle token);
    [DllImport("advapi32.dll", SetLastError = true)]
    private static extern bool GetTokenInformation(SafeAccessTokenHandle token, int kind, IntPtr buffer, int size, out int required);

    private static string ValidatePath(string path)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(path);
        if (!Path.IsPathFullyQualified(path) || path[1] != ':' || path.AsSpan(2).Contains(':'))
            throw new ArgumentException("请选择本地磁盘上的绝对路径。", nameof(path));

        string executable = Path.GetFullPath(path);
        if (!string.Equals(Path.GetFileName(executable), "MCGame.exe", StringComparison.OrdinalIgnoreCase)
            || new DriveInfo(Path.GetPathRoot(executable)!).DriveType == DriveType.Network)
            throw new ArgumentException("请选择本地磁盘上的 MCGame.exe。", nameof(path));
        if (!File.Exists(executable))
            throw new FileNotFoundException("找不到 PC 客户端，请重新选择。", executable);
        return executable;
    }
}
