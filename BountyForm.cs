namespace 魔力脚本;

internal sealed class BountyForm : Form
{
    private readonly CheckBox _live = new() { Text = "启用实机（将操作所选窗口）", AutoSize = true };
    private readonly FlowLayoutPanel _settings = Row();
    private readonly FlowLayoutPanel _actions = Row();
    private readonly Panel _calibration = new() { Dock = DockStyle.Fill, Visible = false };
    private readonly Button _stop = new() { Text = "停止 (Esc)", AutoSize = true, Enabled = false };
    private readonly TextBox _log = new()
    {
        Dock = DockStyle.Fill, Multiline = true, ReadOnly = true, ScrollBars = ScrollBars.Vertical
    };
    private IBountyPort _demo = new BountyDemo(BountyStage.Accept);
    private BountyWindowPanel? _window;
    private CancellationTokenSource? _running;
    private bool _closePending;

    public BountyForm()
    {
        Text = "单角色悬赏";
        StartPosition = FormStartPosition.CenterScreen;
        ClientSize = new Size(860, 660);
        MinimumSize = new Size(760, 640);
        var layout = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 1, RowCount = 4, Padding = new Padding(10) };
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        var panelRow = new RowStyle(SizeType.Percent, 0);
        layout.RowStyles.Add(panelRow);
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 25));
        Controls.Add(layout);

        var initial = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Width = 120 };
        var stages = Enum.GetValues<BountyStage>();
        foreach (var stage in stages) initial.Items.Add(StageName(stage));
        initial.SelectedIndex = Array.IndexOf(stages, BountyStage.Accept);
        var reset = new Button { Text = "重置演练", AutoSize = true };
        void ResetDemo()
        {
            var stage = stages[initial.SelectedIndex];
            _demo = new BountyDemo(stage);
            Log($"演练已重置：{StageName(stage)}");
        }
        reset.Click += (_, _) => ResetDemo();
        initial.SelectedIndexChanged += (_, _) => ResetDemo();
        _settings.Controls.AddRange((Control[])[_live, new Label { Text = "演练起点", AutoSize = true, Anchor = AnchorStyles.Left }, initial, reset]);
        layout.Controls.Add(_settings, 0, 0);
        layout.Controls.Add(_calibration, 0, 1);
        _live.CheckedChanged += (_, _) =>
        {
            if (_live.Checked && _window is null)
            {
                _window = new BountyWindowPanel { Dock = DockStyle.Fill };
                _calibration.Controls.Add(_window);
            }
            initial.Enabled = reset.Enabled = !_live.Checked;
            panelRow.Height = _live.Checked ? 75 : 0;
            _calibration.Visible = _live.Checked;
            Log(_live.Checked ? "实机模式：请先校准，再用“只检查”核对状态。" : "演练模式：继续上次演练进度。");
        };

        void AddAction(string title, BountyStage? single = null, bool inspect = false)
        {
            var button = new Button { Text = title, AutoSize = true };
            button.Click += async (_, _) => await RunAsync(title, single, inspect);
            _actions.Controls.Add(button);
        }
        AddAction("只检查", inspect: true);
        AddAction("接取", BountyStage.Accept);
        AddAction("追踪", BountyStage.Track);
        AddAction("交付", BountyStage.Deliver);
        AddAction("运行一轮");
        var bar = Row();
        bar.Controls.AddRange((Control[])[_actions, _stop]);
        layout.Controls.Add(bar, 0, 2);
        layout.Controls.Add(_log, 0, 3);
        _stop.Click += (_, _) => StopRun();
        FormClosing += (_, e) =>
        {
            if (_running is null) return;
            e.Cancel = _closePending = true;
            StopRun();
        };
        Log("演练模式：分步操作保留进度。更换起点或点击“重置演练”可重新开始。");
    }

    private static FlowLayoutPanel Row() => new() { AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, Dock = DockStyle.Top };

    private static string StageName(BountyStage stage) => stage switch
    {
        BountyStage.Accept => "可接取",
        BountyStage.Track => "可追踪",
        BountyStage.Waiting => "等待中",
        BountyStage.Deliver => "可交付",
        BountyStage.Done => "已完成",
        _ => "未知"
    };

    private void Log(string message) => _log.AppendText($"[{DateTime.Now:HH:mm:ss}] {message}{Environment.NewLine}");

    protected override bool ProcessCmdKey(ref Message msg, Keys keyData)
    {
        if (keyData != Keys.Escape || _running is null) return base.ProcessCmdKey(ref msg, keyData);
        StopRun();
        return true;
    }

    private void StopRun()
    {
        if (_running is not { IsCancellationRequested: false } active) return;
        Log("正在停止…");
        active.Cancel();
    }

    private async Task RunAsync(string title, BountyStage? single, bool inspect)
    {
        if (_running is not null) return;
        using var active = new CancellationTokenSource();
        _running = active;
        var token = active.Token;
        try
        {
            _settings.Enabled = _actions.Enabled = false;
            _stop.Enabled = true;
            IBountyPort? port = _live.Checked ? _window?.CreatePort() : _demo;
            if (port is null)
            {
                Log("未运行：请检查窗口选择与校准设置。");
                return;
            }
            _calibration.Enabled = false;
            Log($"{(_live.Checked ? "实机" : "演练")} · {title}");
            if (inspect)
            {
                var stage = await Task.Run(port.Observe, token);
                token.ThrowIfCancellationRequested();
                Log($"当前状态：{StageName(stage)}");
                return;
            }
            IProgress<string> progress = new Progress<string>(Log);
            var ok = await Task.Run(() => BountyFlow.RunAsync(port, single, progress.Report, token), token);
            token.ThrowIfCancellationRequested();
            Log(ok ? $"{title}成功。" : $"{title}未完成。");
        }
        catch (OperationCanceledException) when (token.IsCancellationRequested) { Log("已停止。"); }
        catch (Exception ex) { Log($"{title}出错：{ex.Message}"); }
        finally
        {
            _stop.Enabled = false;
            _settings.Enabled = _actions.Enabled = _calibration.Enabled = true;
            _running = null;
            if (_closePending) BeginInvoke(new Action(Close));
        }
    }
}
