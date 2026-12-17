using static 魔力脚本.BountyStage;

namespace 魔力脚本;

internal sealed class BountyDemo(BountyStage start) : IBountyPort
{
    private BountyStage _stage = start;
    private int _waitingFrames;

    public BountyStage Observe()
    {
        if (_stage == Waiting && ++_waitingFrames > 4) _stage = Deliver;
        return _stage;
    }

    public bool TryClick(BountyStage expected)
    {
        if (_stage != expected) return false;
        switch (expected)
        {
            case Accept: _stage = Track; break;
            case Track: _stage = Waiting; break;
            case Deliver: _stage = Done; break;
            default: return false;
        }
        return true;
    }
}
