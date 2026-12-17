namespace 魔力脚本
{
    public partial class Form1 : Form
    {
        private const string LoginNote = "需手动登录，缓存隔离效果待验证。";
        private bool launching;
        private bool closing;
        private bool ClosingOrDisposed => closing || Disposing || IsDisposed;

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            base.OnFormClosing(e);
            if (e.Cancel) return;
            if (!configWork.IsCompleted && e.CloseReason == CloseReason.UserClosing)
            {
                e.Cancel = true;
                if (Enabled) CloseAfterConfigWork();
                return;
            }
            if (unsavedConfig && e.CloseReason == CloseReason.UserClosing &&
                MessageBox.Show(this, "配置尚未保存。仍要退出并放弃未保存的修改吗？", "数据管理",
                    MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes)
            {
                e.Cancel = true;
                return;
            }
            if (e.CloseReason == CloseReason.UserClosing && !CanClosePlans())
            {
                e.Cancel = true;
                return;
            }
            closing = true;
        }

        public Form1() : this(null) { }

        internal Form1(string? databasePath)
        {
            InitializeComponent();
            InitializeControlCenter();
            InitializeAutomation();
            InitializeWorld();
            InitializeReplay();
            InitializeCreatures();
            InitializeCatalog();
            InitializePersistence(databasePath);
            InitializePlans(databasePath);
            Load += (_, _) => RefreshClientPath();
        }

        private void RefreshClientPath()
        {
            try
            {
                clientPath.Text = PcLauncher.GetPath() ?? string.Empty;
                launchClient.Enabled = !string.IsNullOrWhiteSpace(clientPath.Text);
                clientStatus.Text = launchClient.Enabled
                    ? "优先启动勾选账号，未勾选时启动选中账号，每批最多 10 个。" + LoginNote
                    : "请先选择本地客户端 MCGame.exe。" + LoginNote;
            }
            catch (Exception ex)
            {
                clientPath.Clear();
                launchClient.Enabled = false;
                clientStatus.Text = $"读取客户端路径失败，请重新选择。{ex.Message}";
            }
        }

        private void ChooseClientClick(object? sender, EventArgs e)
        {
            using var picker = new OpenFileDialog
            {
                Title = "选择本地 PC 客户端 MCGame.exe",
                Filter = "本地客户端 (MCGame.exe)|MCGame.exe",
                CheckFileExists = true,
                RestoreDirectory = true
            };
            if (picker.ShowDialog(this) != DialogResult.OK) return;
            try
            {
                PcLauncher.SetPath(picker.FileName);
                RefreshClientPath();
            }
            catch (Exception ex)
            {
                MessageBox.Show(this, ex.Message, "设置客户端路径失败", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            }
        }

        private void SetLaunchResult(ListViewItem row, string message)
        {
            var email = ((SavedAccount)row.Tag!).Email.Trim();
            var text = message.Replace(email, "[账号]", StringComparison.OrdinalIgnoreCase);
            row.SubItems[resultColumn.Index].Text = text.ReplaceLineEndings(" ");
            row.ToolTipText = text;
        }

        private async void LaunchClientClick(object? sender, EventArgs e)
        {
            if (launching || ClosingOrDisposed) return;
            var source = listView1.CheckedItems.Count > 0
                ? listView1.CheckedItems.Cast<ListViewItem>() : SelectedAccounts();
            var rows = source.Where(row => row.Tag is SavedAccount account && !string.IsNullOrWhiteSpace(account.Email))
                .DistinctBy(row => ((SavedAccount)row.Tag!).Email.Trim(), StringComparer.OrdinalIgnoreCase)
                .ToArray();
            if (rows.Length is 0 or > 10)
            {
                clientStatus.Text = (rows.Length == 0 ? "请先勾选或选中账号。" : $"已勾选 {rows.Length} 个账号，每批最多 10 个，本次未启动。") + LoginNote;
                return;
            }

            launching = true;
            bindProfile.Enabled = chooseClient.Enabled = launchClient.Enabled = false;
            try
            {
                foreach (var row in rows) SetLaunchResult(row, "等待启动");
                int failures = 0;
                for (int i = 0; i < rows.Length; i++)
                {
                    if (ClosingOrDisposed) return;
                    var row = rows[i];
                    clientStatus.Text = $"正在处理第 {i + 1}/{rows.Length} 个账号。请在系统 runas 窗口输入密码，最多等待 {PcLauncher.PromptSeconds} 秒。";
                    SetLaunchResult(row, "正在启动…");
                    string result;
                    try
                    {
                        result = await PcLauncher.LaunchAsync(((SavedAccount)row.Tag!).Email.Trim());
                    }
                    catch (TimeoutException ex)
                    {
                        if (ClosingOrDisposed) return;
                        SetLaunchResult(row, ex.Message);
                        for (int j = i + 1; j < rows.Length; j++)
                            SetLaunchResult(rows[j], "本批已停止，未发起启动。");
                        clientStatus.Text = $"本批已停止。{ex.Message}";
                        return;
                    }
                    catch (Exception ex)
                    {
                        failures++;
                        result = $"启动失败：{ex.Message}";
                    }
                    if (ClosingOrDisposed) return;
                    SetLaunchResult(row, result);
                    if (i + 1 < rows.Length) await Task.Delay(50);
                }
                clientStatus.Text = $"已处理 {rows.Length} 个账号，异常 {failures} 个。请查看各行启动结果。" + LoginNote;
            }
            finally
            {
                launching = false;
                if (!ClosingOrDisposed) bindProfile.Enabled = chooseClient.Enabled = launchClient.Enabled = true;
            }
        }

        private IEnumerable<ListViewItem> SelectedAccounts() => listView1.SelectedItems.Cast<ListViewItem>();

        private void AddAccountClick(object? sender, EventArgs e)
        {
            if (!configReady || ClosingOrDisposed) return;
            using var dialog = new 添加账号();
            if (dialog.ShowDialog(this) != DialogResult.OK) return;
            if (listView1.Items.Cast<ListViewItem>().Any(row => string.Equals(row.SubItems[1].Text, dialog.Email, StringComparison.OrdinalIgnoreCase)))
            {
                MessageBox.Show(this, "该邮箱已在列表中，可在中控切换角色位置后再次加入队列。", "添加账号");
                return;
            }

            var row = AccountRow(new SavedAccount(dialog.Email, dialog.Server, dialog.RoleIndex));
            listView1.Items.Add(row);
            SaveConfig();
            CanBindProfile(row);
            row.Selected = true;
            row.Focused = true;
            row.EnsureVisible();
        }
    }
}
