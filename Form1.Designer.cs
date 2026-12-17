namespace 魔力脚本
{
    partial class Form1
    {
        private System.ComponentModel.IContainer components = null;

        protected override void Dispose(bool disposing)
        {
            if (disposing && components != null) components.Dispose();
            base.Dispose(disposing);
        }

        #region Windows Form Designer generated code
        private void InitializeComponent()
        {
            header = new TableLayoutPanel();
            addAccount = new Button();
            chooseClient = new Button();
            launchClient = new Button();
            clientPath = new TextBox();
            clientStatus = new Label();
            bindProfile = new Button();
            profileHelp = new Label();
            splitContainer2 = new SplitContainer();
            listView1 = new ListView();
            checkColumn = new ColumnHeader();
            accountColumn = new ColumnHeader();
            lineColumn = new ColumnHeader();
            roleColumn = new ColumnHeader();
            resultColumn = new ColumnHeader();
            profileColumn = new ColumnHeader();
            TabControl = new TabControl();
            tabPage2 = new TabPage();
            header.SuspendLayout();
            ((System.ComponentModel.ISupportInitialize)splitContainer2).BeginInit();
            splitContainer2.Panel1.SuspendLayout();
            splitContainer2.Panel2.SuspendLayout();
            splitContainer2.SuspendLayout();
            TabControl.SuspendLayout();
            SuspendLayout();
            // header
            header.AutoSize = true;
            header.AutoSizeMode = AutoSizeMode.GrowAndShrink;
            header.BackColor = Color.FromArgb(240, 245, 249);
            header.ColumnCount = 4;
            header.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            header.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            header.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100F));
            header.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            header.Controls.Add(addAccount, 0, 0);
            header.Controls.Add(chooseClient, 1, 0);
            header.Controls.Add(clientPath, 2, 0);
            header.Controls.Add(launchClient, 3, 0);
            header.Controls.Add(clientStatus, 0, 1);
            header.Controls.Add(bindProfile, 0, 2);
            header.Controls.Add(profileHelp, 2, 2);
            header.Dock = DockStyle.Top;
            header.Name = "header";
            header.Padding = new Padding(8);
            header.RowCount = 3;
            header.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            header.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            header.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            header.TabIndex = 0;
            // addAccount
            addAccount.AutoSize = true;
            addAccount.Name = "addAccount";
            addAccount.TabIndex = 0;
            addAccount.Text = "添加账号";
            addAccount.UseVisualStyleBackColor = true;
            addAccount.Click += AddAccountClick;
            // chooseClient
            chooseClient.AutoSize = true;
            chooseClient.Name = "chooseClient";
            chooseClient.TabIndex = 1;
            chooseClient.Text = "选择 PC 客户端…";
            chooseClient.UseVisualStyleBackColor = true;
            chooseClient.Click += ChooseClientClick;
            // clientPath
            clientPath.AccessibleName = "PC 客户端路径";
            clientPath.Anchor = AnchorStyles.Left | AnchorStyles.Right;
            clientPath.BackColor = Color.White;
            clientPath.Name = "clientPath";
            clientPath.ReadOnly = true;
            clientPath.TabIndex = 2;
            // launchClient
            launchClient.AutoSize = true;
            launchClient.Enabled = false;
            launchClient.Name = "launchClient";
            launchClient.TabIndex = 3;
            launchClient.Text = "启动勾选或所选客户端";
            launchClient.UseVisualStyleBackColor = true;
            launchClient.Click += LaunchClientClick;
            // clientStatus
            clientStatus.AutoSize = true;
            header.SetColumnSpan(clientStatus, 4);
            clientStatus.ForeColor = Color.FromArgb(32, 54, 76);
            clientStatus.Name = "clientStatus";
            clientStatus.Text = "请先选择本地客户端 MCGame.exe。需手动登录，缓存隔离效果待验证。";
            // bindProfile
            header.SetColumnSpan(bindProfile, 2);
            bindProfile.AutoSize = true;
            bindProfile.Name = "bindProfile";
            bindProfile.TabIndex = 4;
            bindProfile.Text = "为选中账号绑定 Windows 用户";
            bindProfile.UseVisualStyleBackColor = true;
            bindProfile.Click += BindProfileClick;
            // profileHelp
            header.SetColumnSpan(profileHelp, 2);
            profileHelp.Anchor = AnchorStyles.Left | AnchorStyles.Right;
            profileHelp.AutoSize = true;
            profileHelp.Name = "profileHelp";
            profileHelp.Text = "每个账号需不同的已有本地标准用户。启动时仅在系统 runas 窗口手动输入密码。";
            // splitContainer2
            splitContainer2.Dock = DockStyle.Fill;
            splitContainer2.Name = "splitContainer2";
            splitContainer2.Orientation = Orientation.Horizontal;
            splitContainer2.Panel1.Controls.Add(listView1);
            splitContainer2.Panel2.Controls.Add(TabControl);
            splitContainer2.Size = new Size(1100, 635);
            splitContainer2.SplitterDistance = 172;
            splitContainer2.TabIndex = 1;
            // listView1
            listView1.CheckBoxes = true;
            listView1.Columns.AddRange(new ColumnHeader[] { checkColumn, accountColumn, resultColumn, profileColumn, lineColumn, roleColumn });
            listView1.Dock = DockStyle.Fill;
            listView1.FullRowSelect = true;
            listView1.HideSelection = false;
            listView1.MultiSelect = false;
            listView1.ShowItemToolTips = true;
            listView1.Name = "listView1";
            listView1.TabIndex = 0;
            listView1.UseCompatibleStateImageBehavior = false;
            listView1.View = View.Details;
            checkColumn.Text = "";
            checkColumn.Width = 40;
            accountColumn.Text = "账号";
            accountColumn.Width = 220;
            profileColumn.Text = "Windows 用户";
            profileColumn.Width = 150;
            resultColumn.Text = "最近一次启动结果（悬停查看详情）";
            resultColumn.Width = 350;
            lineColumn.Text = "区服 / 线路";
            lineColumn.Width = 100;
            roleColumn.Text = "默认角色位置";
            roleColumn.Width = 120;
            // TabControl
            TabControl.Controls.Add(tabPage2);
            TabControl.Dock = DockStyle.Fill;
            TabControl.Name = "TabControl";
            TabControl.SelectedIndex = 0;
            TabControl.TabIndex = 0;
            tabPage2.Name = "tabPage2";
            tabPage2.TabIndex = 0;
            tabPage2.Text = "角色中控";
            // Form1
            AutoScaleDimensions = new SizeF(7F, 17F);
            AutoScaleMode = AutoScaleMode.Font;
            ClientSize = new Size(1100, 720);
            Controls.Add(splitContainer2);
            Controls.Add(header);
            MinimumSize = new Size(800, 540);
            Name = "Form1";
            Text = "魔力脚本 · PC 客户端与角色中控";
            header.ResumeLayout(false);
            header.PerformLayout();
            splitContainer2.Panel1.ResumeLayout(false);
            splitContainer2.Panel2.ResumeLayout(false);
            ((System.ComponentModel.ISupportInitialize)splitContainer2).EndInit();
            splitContainer2.ResumeLayout(false);
            TabControl.ResumeLayout(false);
            ResumeLayout(false);
            PerformLayout();
        }
        #endregion

        private TableLayoutPanel header;
        private Button addAccount;
        private Button chooseClient;
        private Button launchClient;
        private TextBox clientPath;
        private Label clientStatus;
        private SplitContainer splitContainer2;
        private ListView listView1;
        private TabControl TabControl;
        private TabPage tabPage2;
        private ColumnHeader checkColumn;
        private ColumnHeader accountColumn;
        private ColumnHeader lineColumn;
        private ColumnHeader roleColumn;
        private ColumnHeader resultColumn;
        private ColumnHeader profileColumn;
        private Button bindProfile;
        private Label profileHelp;
    }
}
