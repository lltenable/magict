using System.Globalization;
using System.Windows.Forms;

namespace 魔力脚本;

public sealed class LevelPanel : UserControl
{
    private readonly ComboBox _track = new() { DropDownStyle = ComboBoxStyle.DropDownList, Width = 150 };
    private readonly TextBox _input = new() { Width = 180 };
    private readonly ComboBox _mode = new() { DropDownStyle = ComboBoxStyle.DropDownList, Width = 95 };
    private readonly Label _inputLabel = new() { AutoSize = true, Padding = new Padding(4, 7, 0, 0) };
    private readonly Label _result = new() { AutoSize = true, Padding = new Padding(8) };
    public LevelPanel()
    {
        AutoScaleMode = AutoScaleMode.Font;
        var row = new FlowLayoutPanel { Dock = DockStyle.Top, AutoSize = true, Padding = new Padding(8) };
        foreach (var track in LevelCalculator.AvailableTracks)
            _track.Items.Add(new TrackChoice(track, track switch { LevelTrack.Character => "人物等级", LevelTrack.CharacterRebirth => "人物转生等级", LevelTrack.Pet => "宠物等级", _ => "宠物转生等级" }));
        if (_track.Items.Count == 0) _track.Items.Add(new TrackChoice(LevelTrack.Character, "等级资料不可用"));
        _track.SelectedIndex = 0;
        _mode.Items.AddRange(new object[] { "累计经验", "查询等级" }); _mode.SelectedIndex = 0;
        _input.Text = "0"; UpdateLabelAndResult();
        row.Controls.Add(_track); row.Controls.Add(_mode); row.Controls.Add(_inputLabel); row.Controls.Add(_input); row.Controls.Add(_result);
        Controls.Add(row);
        _input.TextChanged += (_, _) => UpdateResult();
        _track.SelectedIndexChanged += (_, _) => UpdateLabelAndResult();
        _mode.SelectedIndexChanged += (_, _) => UpdateLabelAndResult();
    }
    private LevelTrack SelectedTrack => ((TrackChoice)_track.SelectedItem!).Track;
    private void UpdateLabelAndResult()
    {
        _inputLabel.Text = _mode.SelectedIndex == 0 ? "累计经验：" : "等级：";
        UpdateResult();
    }
    private void UpdateResult()
    {
        if (!long.TryParse(_input.Text, NumberStyles.None, CultureInfo.InvariantCulture, out var value) || value < 0)
        { _result.Text = "请输入非负整数"; return; }
        if (_mode.SelectedIndex == 1)
        {
            if (value > int.MaxValue || LevelCalculator.GetThreshold(SelectedTrack, (int)value) is not long threshold)
            { _result.Text = "等级超出资料范围"; return; }
            _result.Text = $"等级 {value}　累计经验阈值 {threshold:N0}";
            return;
        }
        if (!LevelCalculator.TryGetProgress(SelectedTrack, value, out var p) || p is null)
        { _result.Text = "等级资料缺失或经验输入无效"; return; }
        _result.Text = p.NextThreshold is long next
            ? $"等级 {p.Level}　距下级 {p.ExperienceToNext:N0}　下级阈值 {next:N0}"
            : $"等级 {p.Level}（已达资料上限）";
    }
    private sealed record TrackChoice(LevelTrack Track, string Name)
    { public override string ToString() => Name; }
}
