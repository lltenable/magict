using System.Text.Json;

namespace 魔力脚本;

internal sealed record PlanTemplate(string Name, int[] QuestIds, long Revision);

internal sealed class PlanStore
{
    private const int ApplicationId = 0x4D47504C; // MGPL
    private const int SchemaVersion = 1;
    private const string ClockSchema = "CREATE TABLE plan_clock(singleton INTEGER PRIMARY KEY CHECK(singleton=1),revision INTEGER NOT NULL)";
    private const string PlansSchema = "CREATE TABLE plans(position INTEGER PRIMARY KEY,name TEXT NOT NULL UNIQUE,quest_ids TEXT NOT NULL,revision INTEGER NOT NULL UNIQUE)";
    private readonly string path;

    public PlanStore(string path)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(path);
        this.path = Path.GetFullPath(path);
        if (string.Equals(Path.GetFileName(this.path), "manager.sqlite", StringComparison.OrdinalIgnoreCase))
            throw new ArgumentException("模板库必须使用独立文件。", nameof(path));
    }

    public PlanTemplate[] List() => Transaction(true, (_, plans, _) => plans);

    public PlanTemplate Save(string name, int[] questIds, long expectedRevision)
    {
        ValidateName(name);
        if (questIds is not { Length: >= 1 and <= 100 }) throw new InvalidDataException("请选择 1–100 个任务。");
        int[] ids = [.. questIds];
        ValidateIds(ids);
        if (expectedRevision < 0) throw new ArgumentOutOfRangeException(nameof(expectedRevision));
        return Transaction(expectedRevision == 0, (db, plans, clock) =>
        {
            CheckRevision(plans, name, expectedRevision);
            // 全库时钟独立于模板行，删除最后一个模板后也不重用已发出的版本号。
            long next = checked(clock + 1);
            db.Execute("UPDATE plan_clock SET revision=? WHERE singleton=1", next);
            string json = JsonSerializer.Serialize(ids);
            if (expectedRevision == 0)
                db.Execute("INSERT INTO plans(name,quest_ids,revision) VALUES(?,?,?)", name, json, next);
            else
                db.Execute("UPDATE plans SET quest_ids=?,revision=? WHERE name=? AND revision=?", json, next, name, expectedRevision);
            return new PlanTemplate(name, ids, next);
        });
    }

    public void Delete(string name, long expectedRevision)
    {
        ValidateName(name);
        if (expectedRevision <= 0) throw new InvalidOperationException("删除模板需要有效版本，请刷新列表。");
        Transaction(false, (db, plans, _) =>
        {
            CheckRevision(plans, name, expectedRevision);
            db.Execute("DELETE FROM plans WHERE name=? AND revision=?", name, expectedRevision);
            return true;
        });
    }

    private static void CheckRevision(PlanTemplate[] plans, string name, long expected)
    {
        var current = plans.FirstOrDefault(p => p.Name == name);
        if ((current?.Revision ?? 0) != expected)
            throw new InvalidOperationException("模板已存在、被修改或删除，请刷新列表后重试。");
    }

    private static void ValidateName(string name)
    {
        if (string.IsNullOrWhiteSpace(name) || name.Length > 48 || name.Any(char.IsControl))
            throw new InvalidDataException("模板名称应为 1–48 个字符，不能全为空白或含控制字符。");
    }

    private static void ValidateIds(int[]? ids)
    {
        if (ids is not { Length: >= 1 and <= 100 } || ids.Any(id => id <= 0) || ids.Distinct().Count() != ids.Length)
            throw new InvalidDataException("模板应包含 1–100 个不同的正整数任务编号。");
    }

    private T Transaction<T>(bool allowCreate, Func<WinSqlite, PlanTemplate[], long, T> operation)
    {
        bool create = !File.Exists(path);
        if (create && !allowCreate) throw new InvalidOperationException("模板库已不存在，请刷新列表。");
        if (create) Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        using var db = new WinSqlite(path, create);
        db.Execute("BEGIN IMMEDIATE");
        try
        {
            long clock = CheckDatabase(db, create);
            var plans = db.Query("SELECT name,quest_ids,revision FROM plans ORDER BY position", row =>
            {
                string name = row.Text(0);
                ValidateName(name);
                string json = row.Text(1);
                long revision = row.Integer(2);
                if (json.Length > 1101 || revision <= 0 || revision > clock)
                    throw new InvalidDataException("模板记录长度或版本异常。");
                int[]? ids;
                try { ids = JsonSerializer.Deserialize<int[]>(json); }
                catch (JsonException ex) { throw new InvalidDataException("模板任务列表损坏。", ex); }
                ValidateIds(ids);
                return new PlanTemplate(name, ids!, revision);
            });
            var result = operation(db, plans.ToArray(), clock);
            db.Execute("COMMIT");
            return result;
        }
        catch
        {
            try { db.Execute("ROLLBACK"); }
            catch (IOException) { /* SQLite 可能已因 I/O 错误回滚。 */ }
            throw;
        }
    }

    private static long CheckDatabase(WinSqlite db, bool create)
    {
        long app = db.Query("PRAGMA application_id", r => r.Integer(0)).Single();
        long version = db.Query("PRAGMA user_version", r => r.Integer(0)).Single();
        if (create && app == 0 && version == 0 && db.Query("SELECT count(*) FROM sqlite_master", r => r.Integer(0)).Single() == 0)
        {
            db.Execute($"PRAGMA application_id={ApplicationId}");
            db.Execute($"PRAGMA user_version={SchemaVersion}");
            db.Execute(ClockSchema);
            db.Execute(PlansSchema);
            db.Execute("INSERT INTO plan_clock(singleton,revision) VALUES(1,0)");
            return 0;
        }
        if (app != ApplicationId || version != SchemaVersion)
            throw new InvalidDataException("不是受支持的任务模板库或版本不符。");
        var schema = db.Query("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY name", r => r.Text(0));
        if (!schema.SequenceEqual([ClockSchema, PlansSchema]) ||
            db.Query("PRAGMA integrity_check(1)", r => r.Text(0)) is not ["ok"])
            throw new InvalidDataException("模板库结构异常或文件损坏。");
        var clocks = db.Query("SELECT revision FROM plan_clock WHERE singleton=1", r => r.Integer(0));
        if (clocks.Count != 1 || clocks[0] < 0) throw new InvalidDataException("模板库版本记录无效。");
        return clocks[0];
    }
}
