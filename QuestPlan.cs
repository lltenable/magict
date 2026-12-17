using System.Text.Json;

namespace 魔力脚本;

internal static class QuestPlan
{
    private const string Encounters =
        "遇敌规则（玩家实测，非静态模板计数）：同一地图各位置共用 4 种普通怪，随机出现。无增益时单人每场 1–3 只，组队后数量增加，最多 12 只；满怪增益下每场 12 只。\r\n" +
        "每图另有 1 种精英怪，每场有概率额外出现，是否计入 12 只上限待核实。不假设等概率，不推算固定场次。\r\n" +
        "已确认的精英怪：地图 35 的愤怒之王、地图 16 的光舞幻蝶。獠牙之主是普通怪。\r\n" +
        "击杀收集按 1:1 计算，每次对应击杀必掉 1 份。普通采集不折算，收集需求与击杀目标分开列出。";

    public static string Describe(JsonElement role)
    {
        var targets = new Dictionary<(string Map, string Name), Dictionary<string, (string Label, long Remaining)>>();
        var collections = new List<string>();
        foreach (var quest in Rows(role, "quests"))
        {
            var id = Text(quest, "id");
            if (string.IsNullOrWhiteSpace(id)) continue;
            var title = Text(quest, "name");
            var label = string.IsNullOrWhiteSpace(title) || title == id ? id : $"{title}（{id}）";
            foreach (var objective in Rows(quest, "objectives"))
            {
                var type = Text(objective, "type");
                var objectiveName = Text(objective, "name");
                bool legacyPork = type == "collect" && title == "野猪肉" && objectiveName == "野猪肉";
                if (type == "killCollect" || legacyPork)
                {
                    long remaining = Remaining(objective);
                    if (remaining > 0 && !string.IsNullOrWhiteSpace(objectiveName))
                    {
                        var item = title == objectiveName ? label : $"{label} · {objectiveName}";
                        collections.Add($"收集 · {item}：还需 {remaining} 份，需 {remaining} 次对应击杀（每次必掉 1 份，1:1）。");
                    }
                    continue;
                }
                if (type != "kill") continue;
                var map = Text(objective, "map")?.Trim();
                var name = objectiveName?.Trim();
                if (Unknown(map) || Unknown(name)) continue;

                var key = (map!, name!);
                if (!targets.TryGetValue(key, out var tasks)) targets[key] = tasks = new();
                // Even a completed duplicate makes this task's contribution ambiguous.
                if (!tasks.TryAdd(id, (label, Remaining(objective)))) tasks[id] = (label, -1);
            }
        }

        var lines = new List<string>();
        foreach (var (key, tasks) in targets)
        {
            var pending = tasks.Values.Where(t => t.Remaining > 0).ToArray();
            if (pending.Length == 0) continue;
            if (pending.Length == 1)
            {
                // Only a completed task, not an ambiguous duplicate, establishes a former group.
                if (tasks.Values.Any(t => t.Remaining == 0))
                    lines.Add($"{key.Map} · {key.Name}：现仅 1 个任务需要，{pending[0].Label} 还需 {pending[0].Remaining} 只。");
                continue;
            }
            var detail = string.Join("、", pending.Select(t => $"{t.Label} 还需 {t.Remaining} 只"));
            lines.Add($"{key.Map} · {key.Name}：共享击杀还需 {pending.Max(t => t.Remaining)} 只（取最大值）。{detail}。");
        }
        if (lines.Count == 0) lines.Add("当前角色暂无可确认的共享击杀目标。");
        lines.AddRange(collections);
        lines.Add(Encounters);
        return string.Join(Environment.NewLine, lines);
    }

    private static bool Unknown(string? value) => string.IsNullOrWhiteSpace(value)
        || value is "未知" or "未知地图" or "未指定" or "?" or "？" or "-" or "—"
        || value.Equals("unknown", StringComparison.OrdinalIgnoreCase);

    private static long Remaining(JsonElement objective)
    {
        if (!objective.TryGetProperty("required", out var required) || required.ValueKind != JsonValueKind.Number
            || !required.TryGetInt64(out long total) || total <= 0) return -1;
        objective.TryGetProperty("completed", out var completed);
        if (!objective.TryGetProperty("progress", out var progress))
            return completed.ValueKind == JsonValueKind.True ? 0 : -1;
        if (progress.ValueKind != JsonValueKind.Number || !progress.TryGetInt64(out long done)
            || done < 0 || total < done) return -1;
        if (completed.ValueKind != JsonValueKind.Undefined &&
            completed.ValueKind != (done == total ? JsonValueKind.True : JsonValueKind.False)) return -1;
        return total - done;
    }

    private static string? Text(JsonElement obj, string key) => obj.ValueKind == JsonValueKind.Object
        && obj.TryGetProperty(key, out var value) && value.ValueKind == JsonValueKind.String ? value.GetString() : null;

    private static IEnumerable<JsonElement> Rows(JsonElement obj, string key)
    {
        if (obj.ValueKind != JsonValueKind.Object || !obj.TryGetProperty(key, out var rows)
            || rows.ValueKind != JsonValueKind.Array) yield break;
        foreach (var row in rows.EnumerateArray()) yield return row;
    }
}
