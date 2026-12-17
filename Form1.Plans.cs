namespace 魔力脚本;

public partial class Form1
{
    private Func<bool> CanClosePlans = () => true;

    private void InitializePlans(string? databasePath)
    {
        int Px(int n) => LogicalToDeviceUnits(n);
        var ink = Color.FromArgb(32, 54, 76);
        var page = new TabPage("任务计划")
        {
            Name = "plansPage", BackColor = Color.FromArgb(240, 245, 249), Padding = new Padding(Px(5))
        };
        TabControl.TabPages.Add(page);
        var layout = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 3, RowCount = 4, ForeColor = ink };
        foreach (int width in new[] { 30, 29, 41 }) layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, width));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        layout.RowStyles.Add(new RowStyle(SizeType.Absolute, Font.Height + Px(8)));
        page.Controls.Add(layout);

        void Bar(int x, int y, int span, params Control[] children)
        {
            var bar = new FlowLayoutPanel { AutoSize = true, Dock = DockStyle.Fill, Margin = Padding.Empty };
            bar.Controls.AddRange(children);
            layout.Controls.Add(bar, x, y);
            layout.SetColumnSpan(bar, span);
        }
        static Button Command(string text) => new() { Text = text, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink };
        static ListBox Rows(string label) => new()
        {
            AccessibleName = label, Dock = DockStyle.Fill, IntegralHeight = false, HorizontalScrollbar = true
        };
        var templates = new ComboBox { AccessibleName = "已存模板", DropDownStyle = ComboBoxStyle.DropDownList,
            DisplayMember = nameof(PlanTemplate.Name), Width = Px(155), DropDownWidth = Px(400), Anchor = AnchorStyles.Left };
        var load = Command("加载");
        var delete = Command("删除");
        var refresh = Command("刷新");
        var create = Command("新建");
        var name = new TextBox { AccessibleName = "模板名称", PlaceholderText = "模板名称（1–48 字）", Width = Px(160), MaxLength = 48, Anchor = AnchorStyles.Left };
        var save = Command("保存");
        Bar(0, 0, 3, templates, load, delete, refresh, create, name, save);
        var query = new TextBox { AccessibleName = "搜索任务", PlaceholderText = "任务名或 ID", Width = Px(133), Anchor = AnchorStyles.Left };
        var add = Command("添加");
        var up = Command("上移");
        var down = Command("下移");
        var remove = Command("移除");
        Bar(0, 1, 1, query, add);
        Bar(1, 1, 1, up, down, remove);
        var heading = new Label { Text = "离线预览 · 不执行任务", Dock = DockStyle.Fill, TextAlign = ContentAlignment.MiddleLeft, ForeColor = Color.Teal };
        layout.Controls.Add(heading, 2, 1);
        var results = Rows("搜索结果");
        var draft = Rows("计划顺序");
        var preview = new TextBox { AccessibleName = "计划预览", Dock = DockStyle.Fill, Multiline = true,
            ReadOnly = true, ScrollBars = ScrollBars.Vertical, BackColor = Color.White, ForeColor = ink };
        layout.Controls.Add(results, 0, 2);
        layout.Controls.Add(draft, 1, 2);
        layout.Controls.Add(preview, 2, 2);
        var status = new Label { Dock = DockStyle.Fill, AutoEllipsis = true, UseMnemonic = false, TextAlign = ContentAlignment.MiddleLeft };
        layout.Controls.Add(status, 0, 3);
        layout.SetColumnSpan(status, 3);

        PlanCatalog? catalog = null;
        PlanStore? store = null;
        PlanTemplate? original = null;
        PlanQuest[] found = [];
        var titles = new Dictionary<int, string>();
        var ids = new List<int>();
        bool busy = false, initialized = false;
        bool Closed() => ClosingOrDisposed || page.IsDisposed;
        bool Dirty() => name.Text != (original?.Name ?? "") || !ids.SequenceEqual(original?.QuestIds ?? []);
        bool Confirm(string text) => MessageBox.Show(this, text, "任务计划", MessageBoxButtons.YesNo,
            MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) == DialogResult.Yes;
        bool ReplaceDraft() => !Dirty() || Confirm("当前任务计划尚未保存。放弃修改并替换草稿吗？");
        void Notice(string text, bool error = false)
        {
            status.ForeColor = error ? Color.Firebrick : ink;
            status.Text = text.ReplaceLineEndings(" ");
        }
        void Actions()
        {
            int i = draft.SelectedIndex;
            add.Enabled = results.SelectedIndex >= 0 && ids.Count < 100;
            up.Enabled = i > 0;
            down.Enabled = i >= 0 && i + 1 < ids.Count;
            remove.Enabled = i >= 0;
            load.Enabled = delete.Enabled = templates.SelectedItem is PlanTemplate;
            save.Enabled = store != null && ids.Count > 0 && name.Text.Trim().Length > 0;
            heading.Text = $"离线预览 · {ids.Count}/100 · {(Dirty() ? "未保存" : "不执行任务")}";
        }
        async Task RunAsync(Func<Task> work)
        {
            if (busy || Closed()) return;
            busy = true;
            layout.Enabled = false;
            try { await work(); }
            catch (Exception ex) { if (!Closed()) Notice($"操作失败：{ex.Message} 请刷新或换名保存。", true); }
            finally
            {
                busy = false;
                if (!Closed()) { layout.Enabled = true; Actions(); }
            }
        }
        void Search()
        {
            if (catalog == null) return;
            found = catalog.Search(query.Text.Trim());
            results.BeginUpdate();
            try
            {
                results.Items.Clear();
                results.Items.AddRange(found.Select(q => (object)titles[q.Id]).ToArray());
                if (found.Length > 0) results.SelectedIndex = 0;
            }
            finally { results.EndUpdate(); }
            Actions();
            Notice(found.Length == 0 ? "没有匹配的任务。" : $"匹配 {found.Length} 项，双击或点添加加入计划。每个任务只可添加一次。");
        }
        void Render(int selected)
        {
            draft.BeginUpdate();
            try
            {
                draft.Items.Clear();
                for (int i = 0; i < ids.Count; i++)
                    draft.Items.Add($"{i + 1}. {titles.GetValueOrDefault(ids[i], $"#{ids[i]}（资料缺失）")}");
                draft.SelectedIndex = Math.Min(selected, ids.Count - 1);
            }
            finally { draft.EndUpdate(); }
            Actions();
            try { preview.Text = ids.Count == 0 ? "从左侧添加任务，在中间调整顺序。" : catalog?.Describe(ids.ToArray()) ?? "任务资料不可用，请刷新。"; }
            catch (Exception ex) { preview.Text = "无法生成预览：" + ex.Message; }
        }
        void SetDraft(PlanTemplate? template)
        {
            original = template;
            ids.Clear();
            if (template != null) ids.AddRange(template.QuestIds);
            name.Text = template?.Name ?? "";
            Render(0);
            Notice(template == null ? "已新建空白草稿。" : $"已加载模板：{template.Name}");
        }
        void SetTemplates(PlanTemplate[] list, string? select)
        {
            templates.Items.Clear();
            templates.Items.AddRange(list);
            if (list.Length > 0) templates.SelectedIndex = Math.Max(0, Array.FindIndex(list, t => t.Name == select));
        }
        async Task RefreshAsync()
        {
            Notice("正在读取离线资料和模板…");
            string? selected = (templates.SelectedItem as PlanTemplate)?.Name;
            if (catalog == null)
            {
                var loaded = await Task.Run(() => PlanCatalog.Load(Path.Combine(AppContext.BaseDirectory, "Data")));
                if (Closed()) return;
                titles = loaded.Search("").ToDictionary(q => q.Id, q => $"#{q.Id}  {q.Name}" + (q.Level is int level ? $" · Lv.{level}" : ""));
                catalog = loaded;
                Search();
                Render(0);
            }
            string directory = databasePath == null ? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "魔力脚本")
                : Path.GetDirectoryName(Path.GetFullPath(databasePath))!;
            var loadedStore = await Task.Run(() =>
            {
                var db = new PlanStore(Path.Combine(directory, "plans.sqlite"));
                return (db, list: db.List());
            });
            if (Closed()) return;
            store = loadedStore.db;
            SetTemplates(loadedStore.list, selected);
            Notice($"匹配 {found.Length} 项 · 已存 {templates.Items.Count} 个模板。选择模板后点加载；改名保存为新模板。");
        }
        void AddQuest()
        {
            if (busy || results.SelectedIndex < 0) return;
            int id = found[results.SelectedIndex].Id;
            if (ids.Contains(id)) { draft.SelectedIndex = ids.IndexOf(id); Notice("该任务已在计划中。", true); return; }
            if (ids.Count >= 100) { Notice("每个计划最多 100 项任务。", true); return; }
            ids.Add(id);
            Render(ids.Count - 1);
            Notice($"已添加任务 #{id}。");
        }
        void MoveQuest(int delta)
        {
            int i = draft.SelectedIndex, j = i + delta;
            if (i < 0 || j < 0 || j >= ids.Count) return;
            (ids[i], ids[j]) = (ids[j], ids[i]);
            Render(j);
            Notice("已调整任务顺序。");
        }
        CanClosePlans = () =>
        {
            if (busy) { Notice("正在处理模板，请稍后关闭。", true); return false; }
            return !Dirty() || Confirm("任务计划尚未保存。放弃草稿并退出吗？");
        };
        page.VisibleChanged += async (_, _) =>
        {
            if (!page.Visible || initialized || Closed()) return;
            initialized = true;
            await RunAsync(RefreshAsync);
        };
        refresh.Click += async (_, _) => await RunAsync(RefreshAsync);
        query.TextChanged += (_, _) => Search();
        results.SelectedIndexChanged += (_, _) => Actions();
        draft.SelectedIndexChanged += (_, _) => Actions();
        templates.SelectedIndexChanged += (_, _) => Actions();
        name.TextChanged += (_, _) => Actions();
        results.DoubleClick += (_, _) => AddQuest();
        add.Click += (_, _) => AddQuest();
        up.Click += (_, _) => MoveQuest(-1);
        down.Click += (_, _) => MoveQuest(1);
        remove.Click += (_, _) =>
        {
            int i = draft.SelectedIndex;
            if (i < 0) return;
            ids.RemoveAt(i);
            Render(i);
            Notice("已移除选中任务。");
        };
        create.Click += (_, _) => { if (ReplaceDraft()) SetDraft(null); };
        load.Click += async (_, _) =>
        {
            if (templates.SelectedItem is not PlanTemplate selected || store == null || !ReplaceDraft()) return;
            await RunAsync(async () =>
            {
                var list = await Task.Run(store.List);
                if (Closed()) return;
                SetTemplates(list, selected.Name);
                var latest = list.FirstOrDefault(t => t.Name == selected.Name);
                if (latest == null) { Notice("该模板已被删除，原草稿保留。", true); return; }
                SetDraft(latest);
            });
        };
        save.Click += async (_, _) => await RunAsync(async () =>
        {
            string title = name.Text.Trim();
            long expected = original != null && original.Name == title ? original.Revision : 0;
            var snapshot = ids.ToArray();
            var saved = await Task.Run(() => store!.Save(title, snapshot, expected));
            if (Closed()) return;
            original = saved;
            name.Text = saved.Name;
            SetTemplates(templates.Items.Cast<PlanTemplate>().Where(t => t.Name != saved.Name).Append(saved).OrderBy(t => t.Name).ToArray(), saved.Name);
            Notice($"已保存模板：{saved.Name}（{snapshot.Length} 项）");
        });
        delete.Click += async (_, _) =>
        {
            if (templates.SelectedItem is not PlanTemplate selected || store == null ||
                !Confirm($"删除模板“{selected.Name}”？当前草稿会保留。")) return;
            await RunAsync(async () =>
            {
                await Task.Run(() => store.Delete(selected.Name, selected.Revision));
                if (Closed()) return;
                if (original?.Name == selected.Name) original = null;
                templates.Items.Remove(selected);
                if (templates.Items.Count > 0) templates.SelectedIndex = 0;
                Notice("已删除模板，当前草稿已保留。");
            });
        };
        Actions();
    }
}
