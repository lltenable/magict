using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Text.Json;

namespace 魔力脚本;

internal static partial class PcLauncher
{
    private sealed record Profile(string UserName, string Sid);
    private static string ProfileFile => Path.Combine(SettingsDirectory, "pc-profiles.json");

    private static string AccountKey(string account)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(account);
        return Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(account.Trim().ToUpperInvariant())));
    }

    private static Dictionary<string, Profile> ReadProfiles()
    {
        Dictionary<string, Profile> profiles;
        try
        {
            using var file = File.Open(ProfileFile, FileMode.Open, FileAccess.Read, FileShare.Read | FileShare.Delete);
            profiles = JsonSerializer.Deserialize<Dictionary<string, Profile>>(file)
                ?? throw new InvalidDataException("用户绑定表为空。");
        }
        catch (FileNotFoundException) { return new(); }
        catch (DirectoryNotFoundException) { return new(); }

        var users = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var sids = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var profile in profiles.Values)
            if (profile is null || string.IsNullOrWhiteSpace(profile.UserName) || string.IsNullOrWhiteSpace(profile.Sid)
                || !users.Add(profile.UserName) || !sids.Add(profile.Sid))
                throw new InvalidDataException("用户绑定表无效或存在重复绑定。");
        return profiles;
    }

    public static string? GetProfile(string account) => ReadProfiles().GetValueOrDefault(AccountKey(account))?.UserName;

    public static void BindProfile(string account, string userName)
    {
        string key = AccountKey(account);
        Directory.CreateDirectory(SettingsDirectory);
        using var writer = File.Open(ProfileFile + ".lock", FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
        var profiles = ReadProfiles();
        if (profiles.ContainsKey(key))
            throw new InvalidOperationException("该账号已绑定，不能重复绑定或更换用户。");
        var profile = ResolveUser(userName);
        if (profiles.Values.Any(p => p.Sid == profile.Sid || p.UserName.Equals(profile.UserName, StringComparison.OrdinalIgnoreCase)))
            throw new InvalidOperationException("该 Windows 用户已绑定其他账号。");
        profiles.Add(key, profile);
        string temporary = ProfileFile + ".tmp";
        File.WriteAllText(temporary, JsonSerializer.Serialize(profiles));
        File.Move(temporary, ProfileFile, overwrite: true);
    }

    private static Profile RequireProfile(string account)
    {
        var profile = ReadProfiles().GetValueOrDefault(AccountKey(account))
            ?? throw new InvalidOperationException("请先绑定本机标准用户。");
        var current = ResolveUser(profile.UserName);
        if (current.Sid != profile.Sid)
            throw new InvalidOperationException("用户 SID 已变更，已阻止启动。");
        return current;
    }

    // USER_INFO_23 contains the local SAM account name, flags and SID.
    [StructLayout(LayoutKind.Sequential)]
    private struct UserInfo23
    {
        public IntPtr Name, FullName, Comment;
        public uint Flags;
        public IntPtr UserSid;
    }

    private static Profile ResolveUser(string userName)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(userName);
        string name = userName.Trim();
        if (name.Length > 20 || name.IndexOfAny("\\/\"@:*?<>|".ToCharArray()) >= 0 || name.Any(char.IsControl))
            throw new ArgumentException("请输入本机标准用户短名，不含域名或邮箱。");
        int error = NetUserGetInfo(null, name, 23, out var buffer);
        if (error != 0) throw new Win32Exception(error, $"无法核验本机用户（错误 {error}）。");
        try
        {
            var info = Marshal.PtrToStructure<UserInfo23>(buffer);
            string? canonical = Marshal.PtrToStringUni(info.Name);
            const uint disabled = 0x2, locked = 0x10, normalAccount = 0x200;
            if (canonical is null || !canonical.Equals(name, StringComparison.OrdinalIgnoreCase)
                || (info.Flags & (disabled | locked | normalAccount)) != normalAccount)
                throw new InvalidOperationException("请选择已启用且未锁定的本机标准用户。");
            var sid = new SecurityIdentifier(info.UserSid);
            using var identity = WindowsIdentity.GetCurrent();
            if (identity.User is null || sid.Equals(identity.User) || sid.IsWellKnown(WellKnownSidType.AccountGuestSid)
                || sid.IsWellKnown(WellKnownSidType.AccountAdministratorSid))
                throw new InvalidOperationException("不能使用当前用户、内置管理员或来宾账号。");
            EnsureStandardUser(canonical);
            return new Profile(canonical, sid.Value);
        }
        finally { NetApiBufferFree(buffer); }
    }

    private static void EnsureStandardUser(string name)
    {
        static string GroupName(WellKnownSidType type) => new SecurityIdentifier(type, null)
            .Translate(typeof(NTAccount)).Value.Split('\\')[^1];
        string admins = GroupName(WellKnownSidType.BuiltinAdministratorsSid);
        string users = GroupName(WellKnownSidType.BuiltinUsersSid);
        // Level 0 returns an array of group name pointers. Include indirect memberships.
        int error = NetUserGetLocalGroups(null, name, 0, 1, out var groups, -1, out int count, out _);
        try
        {
            if (error != 0) throw new Win32Exception(error, $"无法核验本地用户组（错误 {error}）。");
            bool standard = false;
            for (int i = 0; i < count; i++)
            {
                string? group = Marshal.PtrToStringUni(Marshal.ReadIntPtr(groups, i * IntPtr.Size));
                if (admins.Equals(group, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidOperationException("不能绑定管理员用户。");
                standard |= users.Equals(group, StringComparison.OrdinalIgnoreCase);
            }
            if (!standard) throw new InvalidOperationException("请选择本机 Users 组的标准用户。");
        }
        finally { if (groups != IntPtr.Zero) NetApiBufferFree(groups); }
    }

    [DllImport("Netapi32.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
    private static extern int NetUserGetInfo(string? server, string name, int level, out IntPtr buffer);
    [DllImport("Netapi32.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
    private static extern int NetUserGetLocalGroups(string? server, string name, int level, int flags,
        out IntPtr buffer, int maxSize, out int count, out int total);
    [DllImport("Netapi32.dll")]
    private static extern int NetApiBufferFree(IntPtr buffer);
}
