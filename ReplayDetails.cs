using System.Text.Json;

namespace 魔力脚本;

internal sealed class ReplayDetails : Form
{
    private static string Value(JsonElement item, string key)
    {
        if (item.ValueKind != JsonValueKind.Object || !item.TryGetProperty(key, out var field)) return "—";
        // 不经过浮点数转换；原样保留 JSON 数字及字符串表示的长整数。
        if (field.ValueKind == JsonValueKind.Number) return field.GetRawText();
        if (field.ValueKind == JsonValueKind.String && !string.IsNullOrWhiteSpace(field.GetString())) return field.GetString()!;
        return "—";
    }

    private static JsonElement Member(JsonElement obj, string key) =>
        obj.ValueKind == JsonValueKind.Object && obj.TryGetProperty(key, out var field) ? field : default;

    private static (string Text, bool Done) Objective(JsonElement obj)
    {
        var progress = Member(obj, "progress");
        var goal = Member(obj, "required");
        string target = Value(obj, "required");
        bool done = Member(obj, "completed").ValueKind == JsonValueKind.True;
        if (progress.ValueKind != JsonValueKind.Number || !progress.TryGetInt64(out long count) || count < 0)
            return (done ? $"已完成（要求 {target}）" : $"进度 —/{target} · 剩余 —", done);
        if (goal.ValueKind != JsonValueKind.Number || !goal.TryGetInt64(out long required) || required < 0)
            return ($"{count}/— · 剩余 —", done);
        return ($"{count}/{required} · 剩余 {Math.Max(0L, required - count)}", count >= required);
    }

    internal static string FormatQuest(JsonElement quest, bool compact)
    {
        string id = Value(quest, "id");
        string name = Value(quest, "name");
        string title = name == "—" ? id : name;
        var objectives = Member(quest, "objectives");
        if (objectives.ValueKind != JsonValueKind.Array)
        {
            var legacy = Objective(quest);
            return $"{title}  {legacy.Text}" + (legacy.Done ? " · 目标达成" : "");
        }

        var lines = new List<string>();
        int completed = 0, total = objectives.GetArrayLength();
        foreach (var objective in objectives.EnumerateArray())
        {
            var progress = Objective(objective);
            if (progress.Done) completed++;
            string map = compact ? "" : $"  ·  地图：{Value(objective, "map")}";
            if (!compact || !progress.Done)
                lines.Add($"  {Value(objective, "name")}{map}  ·  {progress.Text}");
        }
        string status = total == 0 ? "目标 —" : completed == total ? "目标达成" : $"目标 {completed}/{total}";
        if (!compact)
        {
            title = $"【{Value(quest, "category")}】{title}  ·  ID {id}";
            var turnIn = Member(quest, "turnIn");
            lines.Add($"交付 NPC：{Value(turnIn, "npc")}  ·  地点：{Value(turnIn, "map")}");
            var reward = Member(quest, "reward");
            string items = Member(reward, "itemKnown").ValueKind switch
            {
                JsonValueKind.False => "物品未知",
                JsonValueKind.True => "物品已知（未提供明细）",
                _ => "物品 —"
            };
            lines.Add($"奖励：金钱 {Value(reward, "money")}  ·  经验 {Value(reward, "experience")}  ·  {items}");
        }
        lines.Insert(0, $"{title}  ·  {status}");
        return string.Join(Environment.NewLine, lines);
    }

    public ReplayDetails(JsonElement role, string source, int position, int total)
    {
        string V(string key) => Value(role, key);
        string Percent(string key)
        {
            var value = V(key);
            return value == "—" ? value : value + "%";
        }
        int Px(int size) => LogicalToDeviceUnits(size);
        var ink = Color.FromArgb(32, 54, 76);
        var teal = Color.FromArgb(15, 111, 110);
        Text = "角色详情 · 离线回放";
        StartPosition = FormStartPosition.CenterParent;
        ShowInTaskbar = false;
        MinimizeBox = false;
        AutoScaleMode = AutoScaleMode.Dpi;
        MinimumSize = new Size(Px(500), Px(300));
        ClientSize = new Size(Px(710), Px(460));
        BackColor = Color.FromArgb(240, 245, 249);
        ForeColor = ink;
        Padding = new Padding(Px(8));
        Load += (_, _) =>
        {
            var area = Screen.FromControl(Owner ?? this).WorkingArea;
            Size = new Size(Math.Min(Width, area.Width), Math.Min(Height, area.Height));
        };

        var layout = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 1, RowCount = 3 };
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        layout.RowStyles.Add(new RowStyle(SizeType.Absolute, Font.Height + Px(16)));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        Controls.Add(layout);
        var header = new Label
        {
            Dock = DockStyle.Fill, AutoEllipsis = true, TextAlign = ContentAlignment.MiddleLeft,
            UseMnemonic = false, Padding = new Padding(Px(6), 0, Px(6), 0), BackColor = ink, ForeColor = Color.White,
            Text = $"打开时快照   /   {source} {position}/{total}   ·   版本 {V("revision")}   ·   {V("name")}   Lv. {V("level")}"
        };
        layout.Controls.Add(header, 0, 0);
        var tabs = new TabControl { Dock = DockStyle.Fill };
        layout.Controls.Add(tabs, 0, 1);
        var footer = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 2, AutoSize = true, Margin = Padding.Empty };
        footer.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        footer.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        footer.Controls.Add(new Label
        {
            Anchor = AnchorStyles.Left, AutoSize = true, ForeColor = teal,
            Text = "只读 · 不随回放更新 · — 表示未提供"
        }, 0, 0);
        var close = new Button { Text = "关闭", AutoSize = true, DialogResult = DialogResult.Cancel };
        footer.Controls.Add(close, 1, 0);
        CancelButton = close;
        layout.Controls.Add(footer, 0, 2);

        void Section(string title, params (string Label, string Value)[] fields)
        {
            var page = new TabPage(title) { Padding = new Padding(Px(4)), BackColor = Color.White };
            tabs.TabPages.Add(page);
            var grid = new DataGridView
            {
                AccessibleName = title, Dock = DockStyle.Fill, BackgroundColor = Color.White,
                ReadOnly = true, RowHeadersVisible = false, ColumnHeadersVisible = false,
                AllowUserToAddRows = false, AllowUserToDeleteRows = false, AllowUserToResizeRows = false,
                AllowUserToResizeColumns = false, BorderStyle = BorderStyle.None,
                CellBorderStyle = DataGridViewCellBorderStyle.SingleHorizontal, GridColor = BackColor,
                AutoSizeColumnsMode = DataGridViewAutoSizeColumnsMode.Fill,
                AutoSizeRowsMode = DataGridViewAutoSizeRowsMode.AllCells,
                DefaultCellStyle =
                {
                    WrapMode = DataGridViewTriState.True, ForeColor = ink, BackColor = Color.White,
                    Padding = new Padding(Px(4)), SelectionBackColor = teal, SelectionForeColor = Color.White
                }
            };
            for (int i = 0; i < 4; i++)
            {
                var column = new DataGridViewTextBoxColumn { SortMode = DataGridViewColumnSortMode.NotSortable };
                if (i % 2 == 0)
                {
                    column.AutoSizeMode = DataGridViewAutoSizeColumnMode.AllCellsExceptHeader;
                    column.DefaultCellStyle.BackColor = Color.FromArgb(232, 242, 246);
                    column.DefaultCellStyle.ForeColor = teal;
                    column.DefaultCellStyle.WrapMode = DataGridViewTriState.False;
                }
                grid.Columns.Add(column);
            }
            for (int i = 0; i < fields.Length; i += 2)
            {
                var left = fields[i];
                var right = i + 1 < fields.Length ? fields[i + 1] : ("", "");
                grid.Rows.Add(left.Label, left.Value, right.Item1, right.Item2);
            }
            page.Controls.Add(grid);
        }

        string battle = "—", round = "—";
        if (role.TryGetProperty("battle", out var state) && state.ValueKind == JsonValueKind.Object)
        {
            if (state.TryGetProperty("active", out var active))
                battle = active.ValueKind switch { JsonValueKind.True => "进行中", JsonValueKind.False => "未战斗", _ => "—" };
            round = Value(state, "round");
        }
        Section("角色与五维",
            ("角色名", V("name")), ("等级", V("level")),
            ("当前 HP", V("hp")), ("HP 上限", V("maxHp")),
            ("当前 MP", V("mp")), ("MP 上限", V("maxMp")),
            ("当前 SP", V("sp")), ("SP 上限", V("maxSp")),
            ("当前经验", V("experience")), ("升级经验", V("nextExperience")),
            ("力量", V("strength")), ("体力", V("stamina")),
            ("敏捷", V("agility")), ("智力", V("intelligence")),
            ("精力", V("energy")), ("潜能", V("potential")));
        Section("战斗属性",
            ("战斗状态", battle), ("回合", round),
            ("物理攻击", V("attack")), ("物理防御", V("defence")),
            ("魔法攻击", V("magicAttack")), ("魔法防御", V("magicDefence")),
            ("命中", V("hit")), ("闪避", V("dodge")),
            ("速度", V("speed")), ("暴击", V("critical")),
            ("连击", V("combo")), ("反击", V("counter")),
            ("重生", V("reborn")), ("破重生", V("breakReborn")),
            ("无视", V("defy")), ("抗无视", V("resistDefy")),
            ("抗暴击", V("resistCritical")), ("暴击伤害", Percent("criticalDamage")),
            ("物理减伤", Percent("physicalReduction")), ("魔法减伤", Percent("magicReduction")),
            ("物理增幅", Percent("physicalBoost")), ("魔法增幅", Percent("magicBoost")),
            ("物理减免", Percent("physicalMitigation")), ("魔法减免", Percent("magicMitigation")));
        Section("货币与容量",
            ("货币 (money)", V("money")), ("绑定货币", V("moneyBind")),
            ("金币 (gold)", V("gold")), ("绑定金币", V("goldBind")),
            ("背包已用", V("bagUsed")), ("背包容量", V("bagCapacity")),
            ("宠物已用", V("petUsed")), ("宠物容量", V("petCapacity")));
        Section("坐标与来源",
            ("地图名", V("mapName")), ("地图 ID", V("mapId")),
            ("原始 X", V("x")), ("原始 Y", V("y")),
            ("截图显示 X", V("displayX")), ("截图显示 Y", V("displayY")),
            ("账号 ID", V("accountId")), ("区服 ID", V("serverId")),
            ("角色 ID", V("characterId")), ("版本", V("revision")),
            ("数据来源", V("origin")), ("记录类型", V("kind")));

        var tasks = Member(role, "quests");
        var taskPage = new TabPage("任务") { Padding = new Padding(Px(8)), BackColor = Color.White };
        tabs.TabPages.Add(taskPage);
        string taskText = tasks.ValueKind != JsonValueKind.Array ? "任务 · —"
            : tasks.GetArrayLength() == 0 ? "任务 · 空"
            : string.Join("\r\n\r\n", tasks.EnumerateArray().Select(q => FormatQuest(q, compact: false)));
        string plan = QuestPlan.Describe(role);
        if (!string.IsNullOrWhiteSpace(plan))
            taskText += "\r\n\r\n" + plan.ReplaceLineEndings("\r\n");
        taskPage.Controls.Add(new TextBox
        {
            AccessibleName = "任务详情", Dock = DockStyle.Fill, Multiline = true, ReadOnly = true,
            ScrollBars = ScrollBars.Vertical, WordWrap = true, BackColor = Color.White, ForeColor = ink,
            BorderStyle = BorderStyle.None, MaxLength = 0, Text = taskText
        });
    }
}
