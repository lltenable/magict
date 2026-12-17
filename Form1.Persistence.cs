namespace 魔力脚本;

public partial class Form1
{
    private ConfigStore configStore = null!;
    private StoragePage storagePage = null!;
    private bool configReady, applyingConfig, unsavedConfig;
    private Task configWork = Task.CompletedTask;
    private ManagerConfig? pendingConfig;
    private const string SaveErrorText = "本次配置未保存，请检查数据管理页。";

    private void InitializePersistence(string? databasePath)
    {
        addAccount.Enabled = tabPage2.Enabled = false;
        configStore = new ConfigStore(databasePath);
        storagePage = new StoragePage(CaptureConfig, RestoreConfig, CanRestoreConfig, configStore.DatabasePath);
        TabControl.TabPages.Add(storagePage);
        storagePage.SetStatus("等待加载本地配置…", false);
        Shown += LoadInitialConfig;
        Disposed += (_, _) =>
        {
            if (configWork.IsCompleted) configStore.Dispose();
            else _ = configWork.ContinueWith(_ => configStore.Dispose(), TaskScheduler.Default);
        };
    }

    private void LoadInitialConfig(object? sender, EventArgs e)
    {
        Shown -= LoadInitialConfig;
        if (!ClosingOrDisposed && !DesignMode) configWork = LoadConfigAsync();
    }

    private async Task LoadConfigAsync()
    {
        try
        {
            var config = await Task.Run(configStore.Load);
            if (ClosingOrDisposed) return;
            ApplyConfig(config);
            configReady = true;
            addAccount.Enabled = tabPage2.Enabled = true;
            storagePage.SetStatus($"已加载 {config.Accounts.Length} 个账号、{config.Queue.Length} 个角色。", false);
        }
        catch (Exception ex)
        {
            if (ClosingOrDisposed) return;
            configReady = false;
            clientStatus.Text = "配置加载失败，已停用账号和队列写入。请检查数据管理页并重启。";
            storagePage.SetStatus($"配置加载失败，未启用保存：{ex.Message}", true);
        }
    }

    private static ListViewItem AccountRow(SavedAccount account) => new(new[]
    {
        "", account.Email, "尚未启动", "未绑定", account.Server, account.RoleIndex.ToString()
    }) { Tag = account };

    private ManagerConfig CaptureConfig()
    {
        if (!configReady || applyingConfig || ClosingOrDisposed)
            throw new InvalidOperationException("配置尚未就绪，无法读取。");
        return new ManagerConfig(listView1.Items.Cast<ListViewItem>().Select(item => (SavedAccount)item.Tag!).ToArray(),
            Targets().ToArray(), (int)concurrency.Value);
    }

    private bool CanRestoreConfig() => configReady && !applyingConfig && !ClosingOrDisposed &&
        !queue.IsRunning && !launching && configWork.IsCompleted;

    private void RestoreConfig(ManagerConfig config)
    {
        if (!CanRestoreConfig()) throw new InvalidOperationException("请等待配置就绪、保存完成，并停止演练和客户端启动批次。");
        ConfigStore.Validate(config);
        // 导入回调为同步契约。写入失败直接抛给存储页，保留当前界面。
        configStore.Save(config);
        MarkConfigSaved();
        ApplyConfig(config);
        storagePage.SetStatus($"已恢复 {config.Accounts.Length} 个账号、{config.Queue.Length} 个角色。", false);
    }

    private void ApplyConfig(ManagerConfig config)
    {
        applyingConfig = true;
        listView1.BeginUpdate();
        roleGrid.SuspendLayout();
        try
        {
            listView1.Items.Clear();
            var rows = config.Accounts.Select(AccountRow).ToArray();
            listView1.Items.AddRange(rows);
            roleGrid.Rows.Clear();
            foreach (var target in config.Queue) AddTarget(target);
            resetQueue();
            concurrency.Value = Math.Clamp(config.Concurrency, 1, (int)concurrency.Maximum);
            roleGrid.ClearSelection();
            if (rows.Length > 0) _ = RefreshBindingsAsync(rows);
        }
        finally
        {
            roleGrid.ResumeLayout();
            listView1.EndUpdate();
            applyingConfig = false;
        }
    }

    private async Task RefreshBindingsAsync(ListViewItem[] rows)
    {
        // 绑定只从当前机器读取，不把 Windows 用户写入数据库或备份。
        var accounts = rows.Select(row => (SavedAccount)row.Tag!).ToArray();
        var names = await Task.Run(() => accounts.Select(account =>
        {
            try { return PcLauncher.GetProfile(account.Email) ?? "未绑定"; }
            catch { return "读取失败"; }
        }).ToArray());
        if (ClosingOrDisposed) return;
        for (int i = 0; i < rows.Length; i++)
        {
            if (rows[i].ListView != listView1) continue;
            var cell = rows[i].SubItems[profileColumn.Index];
            if (cell.Text == "未绑定") cell.Text = names[i];
        }
    }

    private void MarkConfigSaved()
    {
        unsavedConfig = false;
        if (!ClosingOrDisposed && clientStatus.Text == SaveErrorText) clientStatus.Text = "配置已保存。" + LoginNote;
    }

    private void SaveConfig()
    {
        if (!configReady || applyingConfig || ClosingOrDisposed) return;
        pendingConfig = CaptureConfig();
        if (configWork.IsCompleted) configWork = SavePendingAsync();
    }

    private async Task SavePendingAsync()
    {
        // 合并同一次界面变更引发的多次事件；写入过程中只保留最新完整快照。
        await Task.Yield();
        while (pendingConfig is { } snapshot)
        {
            pendingConfig = null;
            try
            {
                await Task.Run(() => configStore.Save(snapshot));
                MarkConfigSaved();
                if (!ClosingOrDisposed) storagePage.SetStatus($"已保存 {snapshot.Accounts.Length} 个账号、{snapshot.Queue.Length} 个角色。", false);
            }
            catch (Exception ex)
            {
                if (IsDisposed || Disposing) return;
                unsavedConfig = true;
                clientStatus.Text = SaveErrorText;
                storagePage.SetStatus($"保存失败：{ex.Message}", true);
            }
        }
    }

    private async void CloseAfterConfigWork()
    {
        Enabled = false;
        await configWork;
        if (ClosingOrDisposed) return;
        Enabled = true;
        Close();
    }
}
