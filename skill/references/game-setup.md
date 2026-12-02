# 换游戏：配置与前提

`uecheck.json` 每个字段怎么填，以及什么游戏**不适用**。

## 字段

| 字段 | 说明 | 怎么找 |
| --- | --- | --- |
| `game.process` | 进程名，不带 `.exe`，必须精确 | 启动游戏后 `tasklist \| findstr /i shipping`，或看 `Binaries/Win64/*-Shipping.exe` |
| `game.steam_appid` | Steam 游戏 ID，优先走 `steam -applaunch` | Steam 库页面 URL，或 `steamapps/appmanifest_<id>.acf` |
| `game.exe` | 没有 Steam 时直接跑的 exe | `<Game>/Binaries/Win64/*-Shipping.exe` |
| `game.paks_dir` | `.pak` 所在目录 | `<Game>/Content/Paks`（UE4/UE5 标准布局） |
| `game.crash_dir` | 崩溃转储目录，可留空 | `<Game>/Saved/Crashes` |
| `game.launch_args` | 静默启动参数 | 默认 `-windowed -ResX=480 -ResY=270 -nosound` |
| `sources.dir` | mod 来源目录 | 放 zip 或解包后的文件夹都行 |

`uecheck init` 会在 Steam 各库的 `steamapps/common/*/` 下找 `*/Content/Paks`，命中就填好大部分字段。

## 前提（不满足就别测）

1. **游戏能无 mod 正常进主菜单** —— 基线轮会验证，失败直接中止。
2. **mod 是 pak 形式**（zip 里含 `.pak` 即可，工具会自己解）。
   纯 UE4SS Lua mod、ini 配置类 mod **不适用**——它们不走 pak 挂载，也不该用崩溃判定。
3. **离线/单机**。有反作弊的联机游戏，塞文件可能触发封禁。
4. 已知 pak 目录且**有写权限**（Steam 装在 Program Files 时要管理员）。

## 与 mod 管理器共存

- 管理器（如 MintCat / Vortex）通常会把启用的 mod 合并成一个 `*_Mods.pak`。这是**基线**，别动它。
- 测试期间**不要让管理器执行"应用/安装"**，它重写合并包会让前后结果不可比。
- 想让基线就是某个框架组合，先在管理器里定好并应用一次，再开始测。
- 依赖库类 mod（DRGLib、SGG Framework 之类）应该留在基线里，不要当被测项。

## DRG（Deep Rock Galactic）现成参数

```
process        FSD-Win64-Shipping
steam_appid    548430
paks_dir       <SteamLibrary>/steamapps/common/Deep Rock Galactic/FSD/Content/Paks
crash_dir      <SteamLibrary>/steamapps/common/Deep Rock Galactic/FSD/Saved/Crashes
launch_args    -windowed -ResX=480 -ResY=270 -nosound
```

- 测试版分支（experimental）在 `appmanifest_548430.acf` 里体现为 `"BetaKey" "experimental"`，测之前确认分支，不同分支结论不通用。
- 启动到主菜单约 4–16 秒（Steam 冷握手慢时 16 秒），`alive_sec: 14` 可用。
- 崩溃信号典型：`Serial size mismatch` + `TimelineTemplate` → 蓝图资产版本不匹配。

## 其他引擎/游戏

- **UE5 游戏**：pak 版本不同但 `_P.pak` 命名与挂载规则相同，工具不用改。
- **不走 `Content/Paks` 的**（少数自定义打包）：把 `paks_dir` 指到真实目录即可，工具只做"拷进去 + 看是否被锁"。
- **启动器二段启动**（游戏由 launcher 拉起，如 Ubisoft/EA）：`process` 仍填真实游戏进程，`launch_args` 交给 launcher 时可能不生效；这种情况用 `exe` 直跑并确认能过 DRM。
