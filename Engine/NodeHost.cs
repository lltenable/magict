using System.Diagnostics;
using System.Text;
using System.Text.Json;

namespace 魔力脚本;

internal sealed class NodeHost : IDisposable
{
    private readonly SemaphoreSlim serial = new(1, 1);
    private readonly CancellationTokenSource shutdown = new();
    private Process? worker;

    public async Task<JsonElement> RequestAsync(string type, object? payload = null)
    {
        ObjectDisposedException.ThrowIf(shutdown.IsCancellationRequested, this);
        if (string.IsNullOrWhiteSpace(type)) throw new ArgumentException("请求类型不能为空。", nameof(type));
        await serial.WaitAsync(shutdown.Token).ConfigureAwait(false);
        try
        {
            // 进程启动和大批量 JSON 编解码也不占用窗体线程。
            return await Task.Run(() => ExchangeAsync(type, payload)).ConfigureAwait(false);
        }
        catch (Exception ex) when (ex is JsonException or NotSupportedException)
        {
            throw new InvalidOperationException("状态引擎请求内容无法转换为 JSON。", ex);
        }
        finally
        {
            serial.Release();
            if (shutdown.IsCancellationRequested) Stop();
        }
    }

    private async Task<JsonElement> ExchangeAsync(string type, object? payload)
    {
        ObjectDisposedException.ThrowIf(shutdown.IsCancellationRequested, this);
        string id = Guid.NewGuid().ToString("N");
        string request = payload is null ? JsonSerializer.Serialize(new { id, type })
                                         : JsonSerializer.Serialize(new { id, type, payload });
        var process = worker ??= Start();
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(shutdown.Token);
        timeout.CancelAfter(TimeSpan.FromSeconds(10));
        string? error;
        try
        {
            // Windows 匿名管道的写入可能已阻塞；取消时关闭对端以解除读写等待。
            using var cancellation = timeout.Token.Register(() => Kill(process));
            if (process.HasExited) throw new EndOfStreamException();
            await process.StandardInput.WriteLineAsync(request.AsMemory(), timeout.Token);
            await process.StandardInput.FlushAsync(timeout.Token);
            string? line = await process.StandardOutput.ReadLineAsync(timeout.Token);
            if (line is null) throw new EndOfStreamException();
            using var reply = JsonDocument.Parse(line);
            var root = reply.RootElement;
            if (root.ValueKind != JsonValueKind.Object || !root.TryGetProperty("id", out var responseId) ||
                responseId.GetString() != id || !root.TryGetProperty("ok", out var ok))
                throw new JsonException();
            if (ok.GetBoolean())
            {
                if (!root.TryGetProperty("data", out var data) || data.ValueKind != JsonValueKind.Object)
                    throw new JsonException();
                return data.Clone();
            }
            if (!root.TryGetProperty("error", out var failure)) throw new JsonException();
            error = failure.GetString();
        }
        catch (Exception ex) when (ex is IOException or InvalidOperationException or OperationCanceledException or JsonException)
        {
            Stop();
            ObjectDisposedException.ThrowIf(shutdown.IsCancellationRequested, this);
            string reason = timeout.IsCancellationRequested ? "响应超时" : ex switch
            {
                JsonException or InvalidOperationException => "响应格式或请求编号异常",
                _ => "已退出或通信中断"
            };
            throw new InvalidOperationException($"状态引擎{reason}，下次请求将自动重启，请重新加载数据。", ex);
        }
        // 业务错误已收到完整响应，保留进程及已加载的回放。
        throw new InvalidOperationException($"状态引擎请求失败：{error}");
    }

    private static Process Start()
    {
        string entry = Path.Combine(AppContext.BaseDirectory, "Runtime", "master.mts");
        if (!File.Exists(entry)) throw new InvalidOperationException("未找到状态引擎入口 Runtime/master.mts。请检查安装文件。");
        string? node = Environment.GetEnvironmentVariable("MOLI_NODE_PATH");
        if (string.IsNullOrWhiteSpace(node))
        {
            string[] candidates = [@"D:\nodejs\node.exe", Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "nodejs", "node.exe")];
            node = candidates.FirstOrDefault(IsSupported);
        }
        if (!IsSupported(node))
            throw new InvalidOperationException("需要 Node.js 24 或更高版本，请将 MOLI_NODE_PATH 设为 node.exe 的绝对路径。");

        var info = new ProcessStartInfo(node!)
        {
            UseShellExecute = false, CreateNoWindow = true,
            WorkingDirectory = Path.GetDirectoryName(entry)!,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            StandardInputEncoding = new UTF8Encoding(false), StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8
        };
        info.ArgumentList.Add(entry);
        var process = new Process { StartInfo = info };
        try
        {
            if (!process.Start()) throw new InvalidOperationException();
            process.BeginErrorReadLine(); // 持续排空 stderr，避免写满管道阻塞 JSONL。
            return process;
        }
        catch (Exception ex)
        {
            Terminate(process);
            throw new InvalidOperationException("无法启动状态引擎，请检查 Node.js 路径和运行权限。", ex);
        }
    }

    private static bool IsSupported(string? path) => Path.IsPathFullyQualified(path ?? "") &&
        File.Exists(path) && FileVersionInfo.GetVersionInfo(path).FileMajorPart >= 24;

    private void Stop()
    {
        if (Interlocked.Exchange(ref worker, null) is { } process) Terminate(process);
    }

    private static void Kill(Process process)
    {
        try { if (!process.HasExited) process.Kill(entireProcessTree: true); }
        catch (InvalidOperationException) { }
        catch (System.ComponentModel.Win32Exception) { }
    }

    private static void Terminate(Process process)
    {
        Kill(process);
        process.Dispose();
    }

    public void Dispose()
    {
        _ = shutdown.CancelAsync();
        // 空闲时立即回收；请求中由取消后的 finally 回收，避免并发关闭管道。
        if (!serial.Wait(0)) return;
        try { Stop(); }
        finally { serial.Release(); }
    }
}
