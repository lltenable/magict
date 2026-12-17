using System;
using System.Diagnostics;
using System.Threading;
using System.Threading.Tasks;
using static 魔力脚本.BountyStage;

namespace 魔力脚本;

internal enum BountyStage { Unknown, Accept, Track, Waiting, Deliver, Done }

internal interface IBountyPort
{
    BountyStage Observe();
    bool TryClick(BountyStage expected);
}

internal static class BountyFlow
{
    public static Task<bool> RunAsync(IBountyPort port, BountyStage? single, Action<string> log, CancellationToken token)
        => RunAsync(port, single, log, token, TimeSpan.FromMinutes(5), TimeSpan.FromMilliseconds(350));

    internal static async Task<bool> RunAsync(IBountyPort port, BountyStage? single, Action<string> log,
        CancellationToken token, TimeSpan timeout, TimeSpan poll)
    {
        token.ThrowIfCancellationRequested();
        if (poll < TimeSpan.FromMilliseconds(1)) throw new ArgumentOutOfRangeException(nameof(poll));
        if (single is not (null or Accept or Track or Deliver)) return Fail("无效的单步阶段。");

        var clock = Stopwatch.StartNew();
        BountyStage previous = Unknown, confirmed = Unknown;
        while (true)
        {
            token.ThrowIfCancellationRequested();
            if (clock.Elapsed >= timeout) break;
            var current = port.Observe();
            token.ThrowIfCancellationRequested();
            if (clock.Elapsed >= timeout) break;
            if (current is not (Accept or Track or Waiting or Deliver or Done))
                return Fail("阶段未知或不唯一，已停止。");
            if (current < previous) return Fail("阶段倒退，已停止。");
            if (single.HasValue && confirmed == Unknown && current != single)
                return Fail("当前阶段与所选步骤不符。");

            // 仅在连续两帧一致且尚未处理时进入阶段；旧画面持续存在也不补点。
            if (current == previous && current != confirmed)
            {
                if (confirmed != Unknown && !IsNext(confirmed, current))
                    return Fail($"阶段跳转异常：{confirmed} → {current}。");
                if (current == Done || (single.HasValue && confirmed != Unknown)) return true;
                confirmed = current;
                if (current == Waiting) log("等待内置寻路和战斗结束。");
                else
                {
                    log(current switch { Accept => "接取悬赏。", Track => "追踪悬赏。", _ => "交付悬赏。" });
                    token.ThrowIfCancellationRequested();
                    if (clock.Elapsed >= timeout) break;
                    bool clicked = port.TryClick(current);
                    token.ThrowIfCancellationRequested();
                    if (!clicked) return Fail("点击复核失败，已停止。");
                }
            }
            previous = current;
            var remaining = timeout - clock.Elapsed;
            if (remaining <= TimeSpan.Zero) break;
            await Task.Delay(remaining < poll ? remaining : poll, token).ConfigureAwait(false);
        }
        token.ThrowIfCancellationRequested();
        return Fail("等待阶段确认超时，已停止。");

        bool Fail(string message) { log(message); return false; }
    }

    private static bool IsNext(BountyStage from, BountyStage to) => (from, to) is
        (Accept, Track) or (Track, Waiting or Deliver) or (Waiting, Deliver) or (Deliver, Done);
}
