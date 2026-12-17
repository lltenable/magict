using System.Text.Json;

namespace 魔力脚本;

internal sealed record RoleSnapshot(string Id, string Name, int Level, int Hp, int MaxHp,
    int MapId, int X, int Y, DateTimeOffset UpdatedAt);

internal static class SnapshotReader
{
    private const int MaxBytes = 1024 * 1024;
    private const int MaxRoles = 1000;

    public static RoleSnapshot[] Load(string path)
    {
        try
        {
            using var stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
            long size = stream.Length;
            if (size > MaxBytes) throw new InvalidDataException("快照文件不能超过 1 MiB。");
            var bytes = new byte[(int)size];
            stream.ReadExactly(bytes);
            if (stream.Length != size) throw new InvalidDataException("快照正在写入，请稍后重试。");

            int start = bytes.AsSpan().StartsWith(System.Text.Encoding.UTF8.Preamble) ? 3 : 0;
            using var doc = JsonDocument.Parse(bytes.AsMemory(start), new JsonDocumentOptions { MaxDepth = 2 });
            var root = doc.RootElement;
            if (root.ValueKind != JsonValueKind.Array) throw new InvalidDataException("快照顶层必须是角色数组。");
            if (root.GetArrayLength() > MaxRoles) throw new InvalidDataException($"快照最多支持 {MaxRoles} 个角色。");

            var result = new RoleSnapshot[root.GetArrayLength()];
            var ids = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            int i = 0;
            foreach (var item in root.EnumerateArray())
            {
                var role = ReadRole(item, i + 1);
                if (!ids.Add(role.Id)) throw new InvalidDataException($"第 {i + 1} 个角色的 ID 重复。");
                result[i++] = role;
            }
            return result;
        }
        catch (Exception ex) when (ex is JsonException or InvalidOperationException or FormatException)
        {
            throw new InvalidDataException("快照格式错误，请使用有效的 UTF-8 JSON 数组。");
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException or NotSupportedException)
        {
            throw new InvalidDataException("无法读取快照，请检查文件是否可访问或正在写入。");
        }
    }

    private static RoleSnapshot ReadRole(JsonElement item, int index)
    {
        InvalidDataException Error(string message) => new($"第 {index} 个角色{message}。");
        if (item.ValueKind != JsonValueKind.Object) throw Error("必须是对象");
        var fields = new Dictionary<string, JsonElement>(StringComparer.OrdinalIgnoreCase);
        foreach (var field in item.EnumerateObject())
        {
            if (!fields.TryAdd(field.Name, field.Value)) throw Error("存在重复字段");
            if (fields.Count > 9) throw Error("包含多余字段");
        }

        string Text(string key)
        {
            if (!fields.TryGetValue(key, out var value) || value.ValueKind != JsonValueKind.String)
                throw Error($"缺少字符串字段 {key} 或类型错误");
            string raw = value.GetString()!;
            string text = raw.Trim();
            if (text.Length is 0 or > 128 || raw.Any(char.IsControl) || raw.Contains('\uFFFD'))
                throw Error($"的 {key} 应为 1 至 128 个有效字符且不能包含控制字符");
            return text;
        }
        int Number(string key, int min = 0)
        {
            if (!fields.TryGetValue(key, out var value) || value.ValueKind != JsonValueKind.Number ||
                !value.TryGetInt32(out int number) || number < min)
                throw Error($"的 {key} 必须是大于等于 {min} 的 32 位整数");
            return number;
        }

        string timestamp = Text("UpdatedAt");
        bool hasOffset = timestamp.EndsWith('Z') || (timestamp.Length >= 22 && timestamp[^6] is '+' or '-');
        if (!hasOffset || !fields["UpdatedAt"].TryGetDateTimeOffset(out var time) || time == default)
            throw Error("的 UpdatedAt 必须是带时区的 ISO 8601 时间");
        int hp = Number("Hp"), maxHp = Number("MaxHp", 1);
        if (hp > maxHp) throw Error("的当前生命值不能超过最大生命值");
        return new RoleSnapshot(Text("Id"), Text("Name"), Number("Level", 1), hp, maxHp,
            Number("MapId"), Number("X"), Number("Y"), time);
    }
}
