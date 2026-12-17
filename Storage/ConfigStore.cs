using System.Net.Mail;

namespace 魔力脚本;

internal sealed record ManagerConfig(SavedAccount[] Accounts, RoleTarget[] Queue, int Concurrency);

internal sealed class ConfigStore : IDisposable
{
    private const int ApplicationId = 0x4D474354; // MGCT
    private const int SchemaVersion = 1;
    private readonly object gate = new();
    private (string Id, long Revision)? loaded;
    private bool disposed;

    public string DatabasePath { get; }

    public ConfigStore(string? path = null)
    {
        DatabasePath = Path.GetFullPath(path ?? Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "魔力脚本", "manager.sqlite"));
    }

    public void Dispose()
    {
        lock (gate)
        {
            disposed = true;
            loaded = null;
        }
    }

    public static void Validate(ManagerConfig config)
    {
        static bool ValidRole(string? server, int index) => server is { Length: 1 }
            && server[0] is >= '1' and <= '8' && index is >= 1 and <= 3;
        if (config?.Accounts == null || config.Queue == null) throw new InvalidDataException("配置缺少账号或队列。");
        var accounts = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var item in config.Accounts)
        {
            if (item == null || string.IsNullOrWhiteSpace(item.Email) || item.Email.Any(char.IsControl)
                || !MailAddress.TryCreate(item.Email, out var email)
                || !string.Equals(email.Address, item.Email, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("账号邮箱格式无效。");
            if (!accounts.Add(item.Email)) throw new InvalidDataException("账号邮箱重复。");
            if (!ValidRole(item.Server, item.RoleIndex)) throw new InvalidDataException("账号线路应为 1–8，角色位置应为 1–3。");
        }
        var queued = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var roles = new HashSet<RoleTarget>();
        foreach (var role in config.Queue)
        {
            if (role == null || !accounts.Contains(role.Account)) throw new InvalidDataException("队列引用了不存在的账号。");
            if (!ValidRole(role.Server, role.RoleIndex)) throw new InvalidDataException("队列线路应为 1–8，角色位置应为 1–3。");
            if (!roles.Add(role with { Account = role.Account.ToUpperInvariant() }))
                throw new InvalidDataException("队列存在重复的账号、线路和角色组合。");
            queued.Add(role.Account);
        }
        int limit = Math.Clamp(queued.Count, 1, 10);
        if (config.Concurrency < 1 || config.Concurrency > limit)
            throw new InvalidDataException($"当前队列并发数应为 1–{limit}。");
    }

    public ManagerConfig Load()
    {
        lock (gate)
        {
            ObjectDisposedException.ThrowIf(disposed, this);
            loaded = null;
            Directory.CreateDirectory(Path.GetDirectoryName(DatabasePath)!);
            bool newFile = !File.Exists(DatabasePath) || new FileInfo(DatabasePath).Length == 0;
            using var db = new WinSqlite(DatabasePath, create: true);
            var result = Transaction(db, () =>
            {
                var settings = ReadSettings(db, newFile);
                var accounts = db.Query("SELECT email,server,role_index FROM accounts ORDER BY position",
                    r => new SavedAccount(r.Text(0), r.Text(1), checked((int)r.Integer(2))));
                var queue = db.Query("SELECT account,server,role_index FROM role_queue ORDER BY position",
                    r => new RoleTarget(r.Text(0), r.Text(1), checked((int)r.Integer(2))));
                var config = new ManagerConfig(accounts.ToArray(), queue.ToArray(), settings.Concurrency);
                Validate(config);
                return (settings, config);
            });
            loaded = (result.settings.Id, result.settings.Revision);
            return result.config;
        }
    }

    public void Save(ManagerConfig config)
    {
        lock (gate)
        {
            ObjectDisposedException.ThrowIf(disposed, this);
            if (loaded is not { } previous) throw new InvalidOperationException("请先加载配置再保存。");
            if (config?.Accounts == null || config.Queue == null) throw new InvalidDataException("配置缺少账号或队列。");
            var snapshot = new ManagerConfig([.. config.Accounts], [.. config.Queue], config.Concurrency);
            Validate(snapshot);
            using var db = new WinSqlite(DatabasePath, create: false);
            long revision = Transaction(db, () =>
            {
                var current = ReadSettings(db, false);
                if (previous != (current.Id, current.Revision))
                    throw new InvalidOperationException("配置已被其他实例修改或替换，请重新加载后再保存。");
                long next = checked(current.Revision + 1);
                db.Execute("DELETE FROM role_queue");
                db.Execute("DELETE FROM accounts");
                int position = 0;
                foreach (var item in snapshot.Accounts)
                    db.Execute("INSERT INTO accounts(position,email,server,role_index) VALUES(?,?,?,?)",
                        position++, item.Email, item.Server, item.RoleIndex);
                position = 0;
                foreach (var role in snapshot.Queue)
                    db.Execute("INSERT INTO role_queue(position,account,server,role_index) VALUES(?,?,?,?)",
                        position++, role.Account, role.Server, role.RoleIndex);
                db.Execute("UPDATE settings SET revision=?,concurrency=? WHERE singleton=1", next, snapshot.Concurrency);
                return next;
            });
            loaded = (previous.Id, revision);
        }
    }

    private static T Transaction<T>(WinSqlite db, Func<T> operation)
    {
        // Acquire the writer lock before reading the revision, including first-time initialization.
        db.Execute("BEGIN IMMEDIATE");
        try
        {
            var result = operation();
            db.Execute("COMMIT");
            return result;
        }
        catch
        {
            try { db.Execute("ROLLBACK"); }
            catch (IOException) { /* An I/O failure may already have rolled back the transaction. */ }
            throw;
        }
    }

    private static (string Id, long Revision, int Concurrency) ReadSettings(WinSqlite db, bool allowInitialize)
    {
        long app = db.Query("PRAGMA application_id", r => r.Integer(0)).Single();
        long version = db.Query("PRAGMA user_version", r => r.Integer(0)).Single();
        if (allowInitialize && app == 0 && version == 0 && db.Query("SELECT count(*) FROM sqlite_master", r => r.Integer(0)).Single() == 0)
        {
            db.Execute($"PRAGMA application_id={ApplicationId}");
            db.Execute($"PRAGMA user_version={SchemaVersion}");
            db.Execute("CREATE TABLE accounts(position INTEGER PRIMARY KEY,email TEXT NOT NULL UNIQUE,server TEXT NOT NULL,role_index INTEGER NOT NULL)");
            db.Execute("CREATE TABLE role_queue(position INTEGER PRIMARY KEY,account TEXT NOT NULL,server TEXT NOT NULL,role_index INTEGER NOT NULL,UNIQUE(account,server,role_index))");
            db.Execute("CREATE TABLE settings(singleton INTEGER PRIMARY KEY CHECK(singleton=1),store_id TEXT NOT NULL,revision INTEGER NOT NULL,concurrency INTEGER NOT NULL)");
            db.Execute("INSERT INTO settings(singleton,store_id,revision,concurrency) VALUES(1,?,0,1)", Guid.NewGuid().ToString("N"));
        }
        else if (app != ApplicationId) throw new InvalidDataException("不是本应用的配置库。");
        else if (version != SchemaVersion) throw new InvalidDataException("不支持该配置库版本。");

        var rows = db.Query("SELECT store_id,revision,concurrency FROM settings WHERE singleton=1",
            r => (Id: r.Text(0), Revision: r.Integer(1), Concurrency: checked((int)r.Integer(2))));
        if (rows.Count != 1 || !Guid.TryParseExact(rows[0].Id, "N", out _) || rows[0].Revision < 0)
            throw new InvalidDataException("配置库标识或版本记录无效。");
        return rows[0];
    }
}
