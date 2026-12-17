using System.Runtime.InteropServices;
using System.Text;

namespace 魔力脚本;

// One short-lived connection per operation. No SQL text or parameter values in diagnostics.
internal sealed class WinSqlite : IDisposable
{
    private const string Library = "winsqlite3.dll";
    private const CallingConvention Cdecl = CallingConvention.Cdecl;
    private const int Row = 100, Done = 101;
    private static readonly UTF8Encoding Utf8 = new(false, true);
    private nint db;

    public WinSqlite(string path, bool create)
    {
        const int readWrite = 2, allowCreate = 4;
        try
        {
            Check(sqlite3_open_v2(path, out db, readWrite | (create ? allowCreate : 0), 0));
            Check(sqlite3_busy_timeout(db, 500));
            Execute("PRAGMA trusted_schema=OFF");
        }
        catch { Dispose(); throw; }
    }

    public void Dispose()
    {
        if (db == 0) return;
        sqlite3_close_v2(db);
        db = 0;
    }

    private static void Check(int code)
    {
        if (code == 0) return;
        if (code is 5 or 6) throw new IOException("配置库正忙，请稍后再试。");
        if (code is 11 or 26) throw new InvalidDataException("配置库损坏或不是 SQLite 文件。");
        throw new IOException($"配置库操作失败（SQLite {code}）。");
    }

    public void Execute(string sql, params object[] parameters) => Run(sql, null, parameters);

    public List<T> Query<T>(string sql, Func<RowReader, T> read)
    {
        var result = new List<T>();
        Run(sql, statement => result.Add(read(new RowReader(statement))), []);
        return result;
    }

    private void Run(string sql, Action<nint>? read, object[] parameters)
    {
        ObjectDisposedException.ThrowIf(db == 0, this);
        int status = sqlite3_prepare_v2(db, sql, -1, out var statement, 0);
        try
        {
            Check(status);
            if (statement == 0 || sqlite3_bind_parameter_count(statement) != parameters.Length)
                throw new InvalidOperationException("配置语句参数数量错误。");
            for (int i = 0; i < parameters.Length; i++)
            {
                int index = i + 1;
                switch (parameters[i])
                {
                    case string value:
                        // SQLITE_TRANSIENT copies the marshalled UTF-8 string before the call returns.
                        Check(sqlite3_bind_text(statement, index, value, Utf8.GetByteCount(value), -1));
                        break;
                    case int number: Check(sqlite3_bind_int64(statement, index, number)); break;
                    case long number: Check(sqlite3_bind_int64(statement, index, number)); break;
                    default: throw new ArgumentException("不支持的配置类型。");
                }
            }
            while ((status = sqlite3_step(statement)) == Row) read?.Invoke(statement);
            if (status != Done) Check(status);
        }
        finally { if (statement != 0) sqlite3_finalize(statement); }
    }

    public readonly struct RowReader(nint statement)
    {
        public long Integer(int column)
        {
            if (sqlite3_column_type(statement, column) != 1) throw new InvalidDataException("配置数字格式错误。");
            return sqlite3_column_int64(statement, column);
        }

        public string Text(int column)
        {
            if (sqlite3_column_type(statement, column) != 3) throw new InvalidDataException("配置文字格式错误。");
            var pointer = sqlite3_column_text(statement, column);
            if (pointer == 0) throw new InvalidDataException("无法读取配置文字。");
            var bytes = new byte[sqlite3_column_bytes(statement, column)];
            Marshal.Copy(pointer, bytes, 0, bytes.Length);
            return Utf8.GetString(bytes);
        }
    }

    [DllImport(Library, CallingConvention = Cdecl)]
    private static extern int sqlite3_open_v2([MarshalAs(UnmanagedType.LPUTF8Str)] string file, out nint db, int flags, nint vfs);
    [DllImport(Library, CallingConvention = Cdecl)] private static extern int sqlite3_close_v2(nint db);
    [DllImport(Library, CallingConvention = Cdecl)] private static extern int sqlite3_busy_timeout(nint db, int ms);
    [DllImport(Library, CallingConvention = Cdecl)]
    private static extern int sqlite3_prepare_v2(nint db, [MarshalAs(UnmanagedType.LPUTF8Str)] string sql, int length, out nint statement, nint tail);
    [DllImport(Library, CallingConvention = Cdecl)] private static extern int sqlite3_bind_parameter_count(nint statement);
    [DllImport(Library, CallingConvention = Cdecl)]
    private static extern int sqlite3_bind_text(nint statement, int index, [MarshalAs(UnmanagedType.LPUTF8Str)] string value, int length, nint destructor);
    [DllImport(Library, CallingConvention = Cdecl)] private static extern int sqlite3_bind_int64(nint statement, int index, long value);
    [DllImport(Library, CallingConvention = Cdecl)] private static extern int sqlite3_step(nint statement);
    [DllImport(Library, CallingConvention = Cdecl)] private static extern int sqlite3_finalize(nint statement);
    [DllImport(Library, CallingConvention = Cdecl)] private static extern int sqlite3_column_type(nint statement, int column);
    [DllImport(Library, CallingConvention = Cdecl)] private static extern long sqlite3_column_int64(nint statement, int column);
    [DllImport(Library, CallingConvention = Cdecl)] private static extern nint sqlite3_column_text(nint statement, int column);
    [DllImport(Library, CallingConvention = Cdecl)] private static extern int sqlite3_column_bytes(nint statement, int column);
}
