using System.Text;
using System.Text.Json;

namespace 魔力脚本;

public partial class Form1
{
    private static async Task<string> ReadReplayTextAsync(string path, CancellationToken token)
    {
        const int maxBytes = 1024 * 1024;
        await using var file = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read, 4096, true);
        if (file.Length > maxBytes) throw new InvalidDataException("JSONL 文件不能超过 1 MiB。");
        byte[] bytes = new byte[(int)file.Length];
        await file.ReadExactlyAsync(bytes, token);
        int offset = bytes.AsSpan().StartsWith(Encoding.UTF8.Preamble) ? 3 : 0;
        if (bytes.Length == offset) throw new InvalidDataException("JSONL 文件为空。");
        return new UTF8Encoding(false, true).GetString(bytes, offset, bytes.Length - offset);
    }

    private void InitializeReplay()
    {
        int Px(int n) => LogicalToDeviceUnits(n);
        var ink = Color.FromArgb(32, 54, 76);
        var teal = Color.FromArgb(15, 111, 110);
        var page = new TabPage("状态回放")
        {
            Name = "replayPage", BackColor = Color.FromArgb(240, 245, 249), Padding = new Padding(Px(5))
        };
        TabControl.TabPages.Add(page);
        var layout = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 3, RowCount = 5, ForeColor = ink };
        foreach (int width in new[] { 41, 29, 30 }) layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, width));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        for (int i = 0; i < 3; i++) layout.RowStyles.Add(new RowStyle(SizeType.Absolute, Font.Height + Px(7)));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        page.Controls.Add(layout);

        var bar = new FlowLayoutPanel { AutoSize = true, Dock = DockStyle.Fill, Margin = Padding.Empty };
        layout.Controls.Add(bar, 0, 0);
        layout.SetColumnSpan(bar, 3);
        var badge = new Label
        {
            AutoSize = true, Anchor = AnchorStyles.Left, BackColor = ink, ForeColor = Color.White,
            Text = "离线回放", Padding = new Padding(Px(5), Px(3), Px(5), Px(3))
        };
        bar.Controls.Add(badge);
        Button ActionButton(string name)
        {
            var button = new Button
            {
                AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, Text = name,
                Padding = new Padding(Px(6), 0, Px(6), 0), BackColor = Color.White, FlatStyle = FlatStyle.Flat,
                FlatAppearance = { BorderSize = 0 }
            };
            bar.Controls.Add(button);
            return button;
        }
        var demo = ActionButton("示例");
        var linked = ActionButton("任务联动");
        string linkedPath = Path.Combine(AppContext.BaseDirectory, "Runtime", "linked.jsonl");
        var import = ActionButton("导入");
        var step = ActionButton("单步");
        var play = ActionButton("播放");
        play.BackColor = teal;
        play.ForeColor = Color.White;
        var reset = ActionButton("重置");
        var details = ActionButton("详情");
        details.Enabled = false;
        var progress = new Label { AutoSize = true, Anchor = AnchorStyles.Left, ForeColor = teal, Text = "未载入" };
        bar.Controls.Add(progress);
        Label Line(int col, int row, int span, string text)
        {
            var line = new Label
            {
                Dock = DockStyle.Fill, Text = text, AutoEllipsis = true, UseMnemonic = false,
                TextAlign = ContentAlignment.MiddleLeft, Margin = new Padding(3, 0, 3, 0)
            };
            layout.Controls.Add(line, col, row);
            layout.SetColumnSpan(line, span);
            return line;
        }
        var status = Line(0, 1, 3, "离线模式。选择示例、任务联动或导入 UTF-8 JSONL（最多 1 MiB）后启动本地 Node。缺失字段显示为 —。");
        var list = new ListView
        {
            Dock = DockStyle.Fill, View = View.Details, FullRowSelect = true, MultiSelect = false,
            HideSelection = false, ShowItemToolTips = true, AccessibleName = "回放角色"
        };
        list.Columns.Add("角色", Px(93));
        list.Columns.Add("账号", Px(82));
        list.Columns.Add("区服", Px(55));
        list.Columns.Add("角色 ID", Px(72));
        layout.Controls.Add(list, 0, 2);
        layout.SetRowSpan(list, 3);
        var stats = Line(1, 2, 2, "请选择回放角色");
        stats.ForeColor = teal;
        var location = Line(1, 3, 2, "地图 —    坐标 —    战斗 —");
        TextBox Details(int column, string name)
        {
            var box = new TextBox
            {
                Dock = DockStyle.Fill, Multiline = true, ReadOnly = true, BackColor = Color.White,
                ForeColor = ink, BorderStyle = BorderStyle.None, ScrollBars = ScrollBars.Vertical,
                AccessibleName = name, Text = name + " · —"
            };
            layout.Controls.Add(box, column, 4);
            return box;
        }
        var bag = Details(1, "背包");
        var quests = Details(2, "任务");

        components ??= new System.ComponentModel.Container();
        var timer = new System.Windows.Forms.Timer(components) { Interval = 1000 };
        var lifetime = new CancellationTokenSource();
        NodeHost? host = null;
        bool busy = false, rendering = false;
        int position = 0, total = 0;
        string source = "";
        (string Account, string Server, string Character)? selected = null;
        bool Closed() => ClosingOrDisposed || page.IsDisposed || page.Disposing;
        void UpdateButtons()
        {
            bool playing = timer.Enabled;
            demo.Enabled = linked.Enabled = import.Enabled = !busy && !playing;
            step.Enabled = !busy && !playing && position < total;
            play.Enabled = playing || (!busy && position < total);
            play.Text = playing ? "暂停" : "播放";
            reset.Enabled = !busy && !playing && total > 0;
            details.Enabled = list.SelectedItems.Count == 1;
        }
        static string Field(JsonElement value, string key) =>
            value.ValueKind == JsonValueKind.Object && value.TryGetProperty(key, out var item)
            && item.ValueKind is JsonValueKind.Number or JsonValueKind.String ? item.ToString() : "—";
        static (string, string, string) Key(JsonElement role) =>
            (role.GetProperty("accountId").GetString()!, role.GetProperty("serverId").GetString()!, role.GetProperty("characterId").GetString()!);
        static string Entries(JsonElement role, string field, string title, Func<JsonElement, string> format)
        {
            if (role.ValueKind != JsonValueKind.Object || !role.TryGetProperty(field, out var array) || array.ValueKind != JsonValueKind.Array)
                return title + " · —";
            if (array.GetArrayLength() == 0) return title + " · 空";
            return $"{title} · {array.GetArrayLength()} 条\r\n" + string.Join("\r\n", array.EnumerateArray().Select(format));
        }
        void ShowRole(JsonElement role)
        {
            if (role.ValueKind == JsonValueKind.Object) selected = Key(role);
            string Value(string key) => Field(role, key);
            stats.Text = $"等级 {Value("level")}    HP {Value("hp")}/{Value("maxHp")}    MP {Value("mp")}/{Value("maxMp")}    版本 {Value("revision")}";
            string battle = "—";
            if (role.ValueKind == JsonValueKind.Object && role.TryGetProperty("battle", out var state)
                && state.ValueKind == JsonValueKind.Object && state.TryGetProperty("active", out var active))
                battle = active.GetBoolean() ? $"进行中 · 第 {Field(state, "round")} 回合" : "未战斗";
            location.Text = $"地图 {Value("mapId")}    原始 ({Value("x")}, {Value("y")})    截图 ({Value("displayX")}, {Value("displayY")})    战斗 {battle}";
            bag.Text = Entries(role, "items", "背包", item => $"{Field(item, "id")}  × {Field(item, "count")}");
            quests.Text = Entries(role, "quests", "任务", q => ReplayDetails.FormatQuest(q, compact: true));
        }
        void Render(JsonElement result)
        {
            position = result.GetProperty("position").GetInt32();
            total = result.GetProperty("total").GetInt32();
            if (position >= total) timer.Stop();
            rendering = true;
            list.BeginUpdate();
            try
            {
                list.Items.Clear();
                ListViewItem? match = null;
                foreach (var role in result.GetProperty("states").EnumerateArray())
                {
                    var key = Key(role);
                    var row = new ListViewItem(new[] { Field(role, "name"), key.Item1, key.Item2, key.Item3 })
                    {
                        Tag = role, ToolTipText = $"账号 {key.Item1} · 区服 {key.Item2} · 角色 {key.Item3}"
                    };
                    list.Items.Add(row);
                    if (selected is { } preferred && key == preferred) match = row;
                }
                if (list.Items.Count > 0)
                {
                    match ??= list.Items[0];
                    match.Selected = true;
                    match.EnsureVisible();
                    ShowRole((JsonElement)match.Tag!);
                }
                else ShowRole(default);
            }
            finally { list.EndUpdate(); rendering = false; }
            progress.Text = $"{source} · {position}/{total} · {list.Items.Count} 个角色";
            status.ForeColor = ink;
            status.Text = (total == 0 ? "没有回放记录" : position == total ? "回放结束" : position == 0 ? "已重置，单步或播放可重新开始" : timer.Enabled ? "播放中 · 每秒一条" : "已暂停")
                + "  ·  仅展示离线数据，— 表示未知";
        }
        async Task RunAsync(string type, string? path = null)
        {
            if (Closed() || busy) return;
            if (type == "replay.next" && position >= total || type == "replay.reset" && total == 0) return;
            busy = true;
            UpdateButtons();
            try
            {
                object? payload = null;
                if (path != null)
                {
                    payload = new { text = await ReadReplayTextAsync(path, lifetime.Token) };
                    if (Closed()) return;
                }
                if (host is null && type is not ("replay.demo" or "replay.load")) return;
                host ??= new NodeHost();
                var result = await host.RequestAsync(type, payload);
                if (Closed()) return;
                if (type is "replay.demo" or "replay.load")
                {
                    source = path == null ? "示例" : path == linkedPath ? "任务联动" : "本地文件";
                    selected = null;
                    if (result.GetProperty("total").GetInt32() > 0 && result.GetProperty("position").GetInt32() == 0)
                        result = await host.RequestAsync("replay.next");
                    if (Closed()) return;
                }
                Render(result);
            }
            catch (Exception ex)
            {
                if (Closed()) return;
                timer.Stop();
                status.ForeColor = Color.Firebrick;
                status.Text = "回放失败，请重新载入 · " + ex.Message.ReplaceLineEndings(" ");
                host?.Dispose();
                host = null;
                total = position = 0;
                progress.Text = "未载入";
                list.Items.Clear();
                ShowRole(default);
            }
            finally
            {
                busy = false;
                if (!Closed()) UpdateButtons();
            }
        }
        list.SelectedIndexChanged += (_, _) =>
        {
            if (rendering || Closed()) return;
            details.Enabled = list.SelectedItems.Count == 1;
            if (details.Enabled) ShowRole((JsonElement)list.SelectedItems[0].Tag!);
        };
        details.Click += (_, _) =>
        {
            if (Closed() || list.SelectedItems.Count != 1 || list.SelectedItems[0].Tag is not JsonElement role) return;
            using var dialog = new ReplayDetails(role.Clone(), source, position, total);
            dialog.ShowDialog(this);
        };
        demo.Click += async (_, _) => await RunAsync("replay.demo");
        linked.Click += async (_, _) => await RunAsync("replay.load", linkedPath);
        import.Click += async (_, _) =>
        {
            using var picker = new OpenFileDialog { Filter = "离线回放 (*.jsonl)|*.jsonl", RestoreDirectory = true };
            if (picker.ShowDialog(this) == DialogResult.OK) await RunAsync("replay.load", picker.FileName);
        };
        step.Click += async (_, _) => await RunAsync("replay.next");
        reset.Click += async (_, _) => await RunAsync("replay.reset");
        play.Click += (_, _) =>
        {
            timer.Enabled = !timer.Enabled;
            status.Text = timer.Enabled ? "播放中 · 每秒一条 · 仅展示离线数据" : "已暂停 · 仅展示离线数据";
            UpdateButtons();
        };
        timer.Tick += async (_, _) => { if (timer.Enabled) await RunAsync("replay.next"); };
        page.Disposed += (_, _) =>
        {
            lifetime.Cancel();
            lifetime.Dispose();
            host?.Dispose();
            host = null;
        };
        UpdateButtons();
    }
}
