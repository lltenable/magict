using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Data;
using System.Drawing;
using System.Text;
using System.Windows.Forms;

namespace 魔力脚本
{
    public partial class 添加账号 : Form
    {
        public string Email => textBox1.Text.Trim();
        public int RoleIndex => radioButton1.Checked ? 1 : radioButton2.Checked ? 2 : 3;
        public string Server => comboBox1.SelectedItem?.ToString() ?? "3";

        public 添加账号()
        {
            InitializeComponent();
            Text = "添加账号";
            label4.Text = "线路";
            comboBox1.DropDownStyle = ComboBoxStyle.DropDownList;
            comboBox1.Items.AddRange(["1", "2", "3", "4", "5", "6", "7", "8"]);
            comboBox1.SelectedItem = "3";
            radioButton1.Checked = true;
            textBox1.PlaceholderText = "name@example.com";
            button1.DialogResult = DialogResult.OK;
            button2.DialogResult = DialogResult.Cancel;
            AcceptButton = button1;
            CancelButton = button2;
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            if (DialogResult == DialogResult.OK &&
                (!System.Net.Mail.MailAddress.TryCreate(Email, out var address) ||
                 !string.Equals(address.Address, Email, StringComparison.OrdinalIgnoreCase)))
            {
                MessageBox.Show(this, "请输入有效邮箱。", "账号信息不完整");
                e.Cancel = true;
            }
            base.OnFormClosing(e);
        }
    }
}
