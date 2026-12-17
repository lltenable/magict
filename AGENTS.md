# 新会话接续

先读 `README.md`、`docs/开发日志.md`、`docs/自动悬赏交接.md`。项目是 Windows 魔力脚本（WinForms + Node Runtime + Python/Frida 独立自动悬赏运行器）。

- 助手框架复用现有 WinForms/Node/SQLite 功能，不另造 Electron/Vue；说明在 `D:/harness工作区/mcgame-manager/README.md`。
- 用户规则：不接捕捉任务（需求整数 kind 3 单独或混合都排除；未知/空/字符串 kind 阻断）；不自动花金币/券/道具、不改游戏文件、不自动登录/切号、不取消任务、不停止/重置内置自动战斗、不用 CUA/截图/键鼠模拟。实机成功必须看官方回执+任务簿移除；离线测试不是实机结果。
- 当前事实与未完成项以开发日志/交接为准：HUD 主框架尚未接入；运行时独立在 `D:/harness工作区/mcgame-kit/`；最新实机在 map9 NPC277 已交清，其余 20 条可交跨图暂缓（等用户确认）。真实尝试记录在仓库外不要编造/改写。
- 文档/代码同步 GitHub。不要把真实账号、凭据、原始日志或本机私人配置提交进公开仓库。新会话不必让用户重述背景。
