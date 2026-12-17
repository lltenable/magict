namespace 魔力脚本;

internal sealed record RoleTarget(string Account, string Server, int RoleIndex);

// 仅由 UI 线程调用。每个账号队列只会位于待调度或运行列表中的一处。
internal sealed class RoleQueue
{
    private const int TicksPerRole = 10; // 500 ms × 10
    private readonly Queue<Queue<RoleTarget>> _ready = new();
    private readonly List<Queue<RoleTarget>> _active = new();
    private readonly Dictionary<RoleTarget, int> _progress = new();
    private int _limit;
    private int _completed;

    public bool IsRunning { get; private set; }
    public bool IsPaused { get; private set; }
    public event Action<string>? Log;

    private static RoleTarget Key(RoleTarget role) => role with
    {
        Account = role.Account.Trim().ToUpperInvariant(),
        Server = role.Server.Trim().ToUpperInvariant()
    };

    public void Start(IEnumerable<RoleTarget> roles, int concurrency)
    {
        ArgumentNullException.ThrowIfNull(roles);
        var groups = roles.Select(Key).Distinct().GroupBy(r => r.Account).ToArray();
        _ready.Clear();
        _active.Clear();
        _progress.Clear();
        _completed = 0;
        _limit = Math.Max(1, concurrency);
        IsPaused = false;
        foreach (var group in groups)
        {
            _ready.Enqueue(new Queue<RoleTarget>(group));
            foreach (var role in group)
                _progress.Add(role, -1);
        }

        FillSlots();
        IsRunning = _active.Count > 0;
        Log?.Invoke(IsRunning
            ? $"本地演练开始，共 {groups.Length} 个账号、{_progress.Count} 个角色，并发上限 {_limit}。"
            : "没有待演练的角色。");
    }

    private void FillSlots()
    {
        while (_active.Count < _limit && _ready.TryDequeue(out var group))
        {
            _progress[group.Peek()] = 0;
            _active.Add(group);
        }
    }

    public void Tick()
    {
        if (!IsRunning || IsPaused) return;

        int before = _completed;
        for (int i = _active.Count - 1; i >= 0; i--)
        {
            var group = _active[i];
            if (++_progress[group.Peek()] < TicksPerRole) continue;

            _completed++;
            group.Dequeue();
            _active.RemoveAt(i);
            if (group.Count > 0) _ready.Enqueue(group);
        }

        if (_completed == before) return;
        // 本轮全部结算后再补位，新角色从下次 Tick 开始计时。
        FillSlots();
        IsRunning = _active.Count > 0;
        Log?.Invoke(IsRunning
            ? $"本地演练进度 {_completed}/{_progress.Count}。"
            : $"本地演练结束，全部 {_completed} 个角色已完成。");
    }

    public void Pause()
    {
        if (!IsRunning || IsPaused) return;
        IsPaused = true;
        Log?.Invoke("本地演练已暂停。");
    }

    public void Resume()
    {
        if (!IsPaused) return;
        IsPaused = false;
        Log?.Invoke("本地演练已继续。");
    }

    public void Stop()
    {
        if (!IsRunning) return;
        IsRunning = IsPaused = false;
        _active.Clear();
        _ready.Clear();
        Log?.Invoke($"本地演练已停止，已完成 {_completed}/{_progress.Count}。");
    }

    public string Status(RoleTarget role)
    {
        if (!_progress.TryGetValue(Key(role), out int ticks)) return "未开始";
        if (ticks == TicksPerRole) return "已完成";
        if (!IsRunning) return "已停止";
        if (ticks < 0) return "排队中";
        return IsPaused ? "已暂停" : "运行中";
    }
}
