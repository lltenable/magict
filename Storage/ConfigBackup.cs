using System.Text.Json;
using System.Text.Json.Serialization;

namespace 魔力脚本;

internal static class ConfigBackup
{
    public const int Version = 1;
    public const int MaxBytes = 4 * 1024 * 1024;
    private sealed record Envelope(int Version, ManagerConfig Config);
    private static readonly JsonSerializerOptions Options = new()
    {
        MaxDepth = 8,
        AllowDuplicateProperties = false,
        UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow,
        RespectRequiredConstructorParameters = true,
        RespectNullableAnnotations = true
    };

    public static ManagerConfig Load(string path)
    {
        using var file = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read);
        if (file.Length is <= 0 or > MaxBytes)
            throw new InvalidDataException("备份为空或超过 4 MiB。");
        var bytes = new byte[(int)file.Length];
        file.ReadExactly(bytes);
        ReadOnlySpan<byte> json = bytes;
        if (json.StartsWith(System.Text.Encoding.UTF8.Preamble)) json = json[3..];
        Envelope? backup;
        try { backup = JsonSerializer.Deserialize<Envelope>(json, Options); }
        catch (JsonException ex) { throw new InvalidDataException("备份格式或字段无效。", ex); }
        if (backup is null || backup.Version != Version)
            throw new InvalidDataException("不支持此备份版本。");
        ConfigStore.Validate(backup.Config);
        return backup.Config;
    }

    public static void Save(string path, ManagerConfig config)
    {
        ConfigStore.Validate(config);
        var bytes = JsonSerializer.SerializeToUtf8Bytes(new Envelope(Version, config), Options);
        if (bytes.Length > MaxBytes) throw new InvalidDataException("配置超过 4 MiB，未写入备份。");
        var destination = Path.GetFullPath(path);
        var directory = Path.GetDirectoryName(destination)!;
        Directory.CreateDirectory(directory);
        var temp = Path.Combine(directory, $".{Guid.NewGuid():N}.tmp");
        try
        {
            using (var file = new FileStream(temp, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            {
                file.Write(bytes);
                file.Flush(flushToDisk: true);
            }
            File.Move(temp, destination, overwrite: true);
        }
        finally { File.Delete(temp); }
    }

    // 调用方已确认预览；使用同一份内存数据，不再重新打开选中的文件。
    public static string Restore(string databasePath, ManagerConfig incoming, Func<ManagerConfig> capture,
        Action<ManagerConfig> restore, Func<bool> canRestore)
    {
        if (!canRestore()) throw new InvalidOperationException("请先停止队列再恢复。");
        ConfigStore.Validate(incoming);
        var directory = Path.GetDirectoryName(Path.GetFullPath(databasePath))!;
        var backup = Path.Combine(directory, "Backups", $"before-restore-{DateTime.Now:yyyyMMdd-HHmmss}-{Guid.NewGuid():N}.json");
        Save(backup, capture());
        if (!canRestore()) throw new InvalidOperationException("队列已启动，恢复已取消。");
        restore(incoming);
        return backup;
    }
}
