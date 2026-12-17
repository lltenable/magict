namespace 魔力脚本;

internal sealed class BountyWindowPanel : UserControl
{
    private readonly ComboBox windows = new() { DropDownStyle = ComboBoxStyle.DropDownList, Width = 270 };
    private readonly ComboBox stages = new() { DropDownStyle = ComboBoxStyle.DropDownList, Width = 155 };
    private Bitmap? frameImage;
    private readonly PictureBox preview = new() { Dock = DockStyle.Fill, BackColor = Color.FromArgb(32, 36, 42), Cursor = Cursors.Cross };
    private readonly Label hint = new() { AutoSize = true, Text = "选择 MCGame.exe，再明确选择已进游戏的窗口。切换或重新扫描会清除校准。" };
    private readonly Dictionary<BountyStage, BountyCalibration> samples = [];
    private readonly BountyStage[] order = [BountyStage.Accept, BountyStage.Track, BountyStage.Waiting, BountyStage.Deliver, BountyStage.Done];
    private readonly string[] names = ["接取按钮", "追踪按钮", "等待标志（不点）", "交付按钮", "完成凭证（不点）"];
    private Point? start;
    private Rectangle region;
    private string? path;
    private BountyStage Current => stages.SelectedIndex < 0 ? BountyStage.Unknown : order[stages.SelectedIndex];

    public BountyWindowPanel()
    {
        var choose = new Button { Text = "选择 MCGame.exe", AutoSize = true };
        var scan = new Button { Text = "重新扫描", AutoSize = true, Enabled = false };
        var refresh = new Button { Text = "刷新预览", AutoSize = true };
        var save = new Button { Text = "保存选区", AutoSize = true };
        var remove = new Button { Text = "删除本阶段", AutoSize = true };
        var top = new FlowLayoutPanel { AutoSize = true, Dock = DockStyle.Top };
        top.Controls.AddRange(new Control[] { choose, scan, windows, refresh });
        var tools = new FlowLayoutPanel { AutoSize = true, Dock = DockStyle.Top };
        tools.Controls.AddRange(new Control[] { stages, save, remove, new Label { AutoSize = true, Anchor = AnchorStyles.Left, Text = "拖框标注，动作点为框中心" } });
        var layout = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 1, RowCount = 4 };
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        for (int i = 0; i < 3; i++) layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        layout.Controls.Add(top, 0, 0);
        layout.Controls.Add(tools, 0, 1);
        layout.Controls.Add(hint, 0, 2);
        layout.Controls.Add(preview, 0, 3);
        Controls.Add(layout);
        choose.Click += (_, _) =>
        {
            using var picker = new OpenFileDialog { Filter = "游戏客户端|MCGame.exe", RestoreDirectory = true };
            if (picker.ShowDialog(this) != DialogResult.OK) return;
            path = picker.FileName;
            scan.Enabled = true;
            Scan();
        };
        scan.Click += (_, _) => Scan();
        windows.SelectedIndexChanged += (_, _) => ResetTarget();
        refresh.Click += (_, _) =>
        {
            SetFrame(null);
            if (windows.SelectedItem is not BountyWindowTarget target) { hint.Text = "请先选择一个窗口。"; return; }
            SetFrame(target.Capture());
            hint.Text = frameImage == null ? "取图失败：请检查窗口大小、遮挡和最小化状态，必要时重新扫描。" :
                "确认角色与阶段后，紧框独有、稳定的图文。换阶段请刷新预览，保存只在本次选窗有效。";
        };
        stages.SelectedIndexChanged += (_, _) => ClearSelection();
        UpdateStages();
        save.Click += (_, _) => SaveRegion();
        remove.Click += (_, _) =>
        {
            samples.Remove(Current);
            UpdateStages();
            hint.Text = "已清除本阶段标注。";
        };
        preview.Paint += Draw;
        preview.Resize += (_, _) => preview.Invalidate();
        preview.MouseDown += (_, e) =>
        {
            if (e.Button != MouseButtons.Left) return;
            ClearSelection();
            start = ToClientPixel(e.Location);
        };
        preview.MouseMove += (_, e) =>
        {
            if (start is not Point a || e.Button != MouseButtons.Left) return;
            region = ToClientPixel(e.Location) is Point b ? Rectangle.FromLTRB(Math.Min(a.X,b.X), Math.Min(a.Y,b.Y),
                Math.Max(a.X,b.X) + 1, Math.Max(a.Y,b.Y) + 1) : Rectangle.Empty;
            preview.Invalidate();
        };
        preview.MouseUp += (_, _) => start = null;
    }

    private void Scan()
    {
        windows.Items.Clear();
        ResetTarget();
        if (path == null) return;
        foreach (var window in BountyWindowTarget.Find(path)) windows.Items.Add(window);
        windows.SelectedIndex = -1;
        hint.Text = windows.Items.Count == 0 ? "未找到路径一致、可见且未最小化的游戏窗口。" : "请选择已进游戏的窗口，然后刷新预览核对角色。";
    }

    private void ResetTarget()
    {
        samples.Clear();
        SetFrame(null);
        UpdateStages();
        hint.Text = "请刷新预览，确认是目标角色且游戏窗口未被遮挡。";
    }

    private void UpdateStages()
    {
        int index = Math.Max(0, stages.SelectedIndex);
        stages.Items.Clear();
        for (int i = 0; i < names.Length; i++) stages.Items.Add((samples.ContainsKey(order[i]) ? "✓ " : "　") + names[i]);
        stages.SelectedIndex = index;
        ClearSelection();
    }

    private void ClearSelection()
    {
        start = null;
        region = Rectangle.Empty;
        preview.Invalidate();
    }

    private void SetFrame(Bitmap? frame)
    {
        var previous = frameImage;
        frameImage = frame;
        previous?.Dispose();
        ClearSelection();
    }

    private void SaveRegion()
    {
        if (frameImage is not Bitmap frame || BountyCalibration.Create(Current, frame, region) is not { } sample)
        {
            hint.Text = "请在清晰预览中拖框，范围 16×10 至 512×256 像素，避免纯色或黑屏。";
            return;
        }
        if (BountyCalibration.Match(frame, samples.Values.Where(s => s.Stage != Current).Append(sample)) != Current)
        {
            hint.Text = "与其他阶段冲突，未保存。请改选仅在当前阶段出现的标志。";
            return;
        }
        samples[Current] = sample;
        hint.Text = $"已保存{names[stages.SelectedIndex]}（共 {samples.Count} 项）。换阶段后刷新预览，运行前先用“只检查”。";
        UpdateStages();
    }

    public IBountyPort? CreatePort()
    {
        if (windows.SelectedItem is not BountyWindowTarget target || samples.Count == 0 || !region.IsEmpty)
        {
            hint.Text = "请明确选择游戏窗口并保存选区；刷新预览可放弃未保存选区。";
            return null;
        }
        return new BountyWindowPort(samples.Values, target.Capture, target.Click);
    }

    private Rectangle DisplayArea(Image image)
    {
        var size = preview.ClientSize;
        double ratio = Math.Min((double)size.Width / image.Width, (double)size.Height / image.Height);
        int w = (int)(image.Width * ratio), h = (int)(image.Height * ratio);
        return new((size.Width - w) / 2, (size.Height - h) / 2, w, h);
    }

    private Point? ToClientPixel(Point p)
    {
        if (frameImage is not { } image) return null;
        var box = DisplayArea(image);
        if (!box.Contains(p)) return null;
        return new Point((p.X - box.Left) * image.Width / box.Width, (p.Y - box.Top) * image.Height / box.Height);
    }

    private void Draw(object? sender, PaintEventArgs e)
    {
        if (frameImage is not { } image) return;
        var box = DisplayArea(image);
        if (box.Width == 0 || box.Height == 0) return;
        e.Graphics.DrawImage(image, box);
        var r = region.IsEmpty && samples.TryGetValue(Current, out var saved) ? saved.Region : region;
        if (r.IsEmpty) return;
        float sx = (float)box.Width / image.Width, sy = (float)box.Height / image.Height;
        using var pen = new Pen(region.IsEmpty ? Color.Lime : Color.Gold, 2);
        e.Graphics.DrawRectangle(pen, box.X + r.X * sx, box.Y + r.Y * sy, r.Width * sx, r.Height * sy);
        if (BountyCalibration.IsAction(Current))
            e.Graphics.FillEllipse(Brushes.Red, box.X + (r.X + r.Width / 2) * sx - 3, box.Y + (r.Y + r.Height / 2) * sy - 3, 6, 6);
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing && !preview.IsDisposed) SetFrame(null);
        base.Dispose(disposing);
    }
}
