namespace 魔力脚本;

public partial class Form1
{
    private bool CanBindProfile(ListViewItem row, bool explain = false)
    {
        var account = (SavedAccount)row.Tag!;
        try
        {
            var name = PcLauncher.GetProfile(account.Email);
            row.SubItems[profileColumn.Index].Text = name ?? "未绑定";
            if (explain && name is not null)
                MessageBox.Show(this, "当前账号已绑定，不能换绑。请查看 Windows 用户列。", "绑定 Windows 用户");
            return name is null;
        }
        catch (Exception ex)
        {
            row.SubItems[profileColumn.Index].Text = "读取失败";
            MessageBox.Show(this, ex.Message, "读取 Windows 用户失败", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return false;
        }
    }

    private void BindProfileClick(object? sender, EventArgs e)
    {
        if (launching || ClosingOrDisposed) return;
        if (listView1.SelectedItems.Count != 1)
        {
            MessageBox.Show(this, "请单击选中一个账号。绑定只针对选中行，与勾选框无关。", "绑定 Windows 用户");
            return;
        }
        var row = listView1.SelectedItems[0];
        if (!CanBindProfile(row, explain: true)) return;

        using var dialog = new Form
        {
            Text = $"绑定 Windows 用户 · 第 {row.Index + 1} 行",
            FormBorderStyle = FormBorderStyle.FixedDialog, StartPosition = FormStartPosition.CenterParent,
            ShowInTaskbar = false, MinimizeBox = false, MaximizeBox = false,
            AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, Padding = new Padding(12)
        };
        var layout = new TableLayoutPanel { AutoSize = true, ColumnCount = 1, Dock = DockStyle.Fill };
        var help = new Label
        {
            AutoSize = true,
            Text = "请输入已有本地标准用户的短名，每个账号需使用不同用户。\r\n程序不会创建用户，绑定后不能更换。\r\n启动时请在系统 runas 窗口输入密码，勿在此输入密码。"
        };
        var name = new TextBox { Dock = DockStyle.Top, PlaceholderText = "本地用户短名", AccessibleName = "本地用户短名" };
        var actions = new FlowLayoutPanel { Anchor = AnchorStyles.Right, AutoSize = true };
        var save = new Button { AutoSize = true, Text = "确认绑定", DialogResult = DialogResult.OK, Enabled = false };
        var cancel = new Button { AutoSize = true, Text = "取消", DialogResult = DialogResult.Cancel };
        name.TextChanged += (_, _) => save.Enabled = !string.IsNullOrWhiteSpace(name.Text);
        actions.Controls.AddRange([save, cancel]);
        layout.Controls.Add(help, 0, 0);
        layout.Controls.Add(name, 0, 1);
        layout.Controls.Add(actions, 0, 2);
        dialog.Controls.Add(layout);
        dialog.AcceptButton = save;
        dialog.CancelButton = cancel;
        if (dialog.ShowDialog(this) != DialogResult.OK || ClosingOrDisposed) return;
        try
        {
            PcLauncher.BindProfile(((SavedAccount)row.Tag!).Email, name.Text.Trim());
            CanBindProfile(row);
        }
        catch (Exception ex)
        {
            MessageBox.Show(this, ex.Message, "绑定 Windows 用户失败", MessageBoxButtons.OK, MessageBoxIcon.Warning);
        }
    }
}
