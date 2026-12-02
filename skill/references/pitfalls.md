# 坑与判据（实测）

## 1. 分组遮挡：最贵的一个坑

同组内多个 pak 会改同一批游戏资产，**挂载顺序靠后的覆盖靠前的**。坏资产被好的盖住 → 游戏不崩 → 误判"兼容"。

实测证据（DRG 测试版，2026-11）：
- 单独装 `No more Dollar Store flashlights 3x 39.104409.0_P.pak` → 100% 崩，`LowLevelFatalError ... Serial size mismatch: Got 69, Expected 553`
- 与其他两个 mod 同组 → 判 **OK**

推论：分组只能当**快速粗筛**（找到崩溃就二分），不能让组内任何 mod 获得"可用"资格。
工具默认在分组后自动逐个确认；`--fast` 跳过确认，报告里会单独标注 `ok-group`。

想减少漏检可选：组内 mod 数 2–3、按资产类别分组（同类资产越少互相覆盖越少）。但**任何**分组都不能替代单独验证。

## 2. Steam DRM

直接 `Start-Process FSD-Win64-Shipping.exe` → 卡在"等待 STEAM 加载 / 你的 Steam 会话似乎有问题"。
正确：`steam.exe -applaunch <appid> <args>`，Steam 已登录后台即可。工具优先用 `steam_appid`，没配才退回直接跑 exe。

## 3. 崩溃报告器挡住"退出"

崩溃后弹出独立进程（`CrashReport.exe` / `CrashReportClient.exe`），游戏主进程的退出时序被拖长，看起来像"活了很久"。
处理：监控循环里每 400ms 杀一次 `CrashReport*`；判定以"崩溃目录新增 + 事件日志 1000/1001"为准，不以退出码为准。

## 4. 判定 pak 是否真被挂载

`Start-Sleep` 等 8 秒后，对每个探针 pak 用 `FileShare.None` 打开：
- 抛异常 = 被引擎锁住 = **已挂载**
- 能打开 = 引擎根本没读 = **NO-MOUNT**（多半是命名不对，不是 mod 坏）

探针命名：`zzz_uecheck_<label>_NN_P.pak`。`_P` 后缀是 UE 的 patch pak 约定，`zzz` 前缀保证排序靠后。

## 5. PowerShell 5.1 只认 ANSI

`.ps1` 里出现任何 UTF-8 中文/emoji 注释，会被按 GBK 解析 → `NamedParameterNotFound` 之类的怪错。
**规则：runner.ps1 保持纯 ASCII**，注释用英文。另一坑：`$args` 是保留变量，参数名别叫 `args`。

## 6. 传数组参数给 -File 会散架

`powershell -File x.ps1 -Probes a b c` 只会把 `a` 绑给 `-Probes`，后面的变成位置参数并报错，路径带空格更糟。
做法：拼成一个字符串传进去，脚本里 `-split '\|'`。

## 7. 观察窗（alive_sec）怎么定

- 太小 → 启动慢的机器上把"还没到菜单"判成 OK（假阴性）
- 太大 → 每个 mod 多等，85 个 mod 每多 10 秒就是 14 分钟
经验值：能稳定进主菜单后 **12–14 秒**；首次冷启动/编译着色器的游戏要 25–30 秒，先用 `uecheck run --vanilla` 测基线启动耗时，再定 `alive_sec`。

## 8. 截图不可靠，别拿它当判据

`PrintWindow` 对 DX 独占全屏/部分 D3D11 窗口返回空白位图（实测每次都只有 2KB）。窗口小窗化后仍可能是黑的。
**只用进程存活 + 崩溃目录 + 事件日志判定**；截图仅用于人工排查。

## 9. 残留进程 / 残留 pak

上一轮被强杀时，游戏进程与探针 pak 都可能残留，导致下一轮把上一轮的结果算进来（窗口标题为 null、exitSec 0.5 之类的假信号）。
工具每轮开头：杀残留进程 → 清 `probe_prefix*` 的 pak → 再装新探针。中断后先 `uecheck restore`。

## 10. 清理纪律

探针 pak 在 `finally` 里删；`state.json` 记录已判定的 mod，中断重跑会续，不会重测。
换游戏/换 Paks 路径时 `state.json` 自动作废（config key 变了），防止把上一个游戏的结论套到新游戏上。
