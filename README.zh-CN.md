# uecheck · UE 游戏 mod 崩溃批量检测

把一堆 mod 丢进去，自动逐个装进游戏、屏幕外静默启动、盯崩溃、出报告。**不用你守着看 85 次启动。**

在《深岩银河》测试版 + 100 多个 mod 上实测打磨过。

```bat
uecheck list       :: 扫描 mods 目录
uecheck screen     :: 先分组粗筛，再逐个确认
uecheck report     :: 生成 report.md
```

## 它解决的四类"假结论"

| 坑 | 不处理会怎样 | uecheck 怎么做 |
| --- | --- | --- |
| **分组遮挡** | 5 个 mod 一起装没事，因为健康 mod 的 pak 后挂载、把坏资产覆盖掉了，坏 mod 看着无辜 | 分组只当粗筛，幸存者一律单独重测（`--fast` 可跳过，报告会标注） |
| **Steam DRM** | 直接跑 `*-Shipping.exe` 会卡在"等待 Steam" | 配了 appid 就走 `steam -applaunch` |
| **崩溃弹窗** | 崩溃报告器挂着等人点，游戏"三十秒后才退出"，计时全废 | 运行时杀掉报告器进程，崩溃原因读 `Saved/Crashes/*/CrashContext.runtime-xml` |
| **pak 没挂上** | 名字不规范的 pak 被引擎忽略，游戏正常跑，你把它判成"兼容" | 启动 8 秒时以独占方式打开每个探针 pak：被引擎挂载的必然被锁住，没锁就是 `NO-MOUNT` |

另外：游戏窗口移到屏幕外、不抢焦点、空闲优先级，不打扰你用电脑。

## 判定口径

- `crash` —— 有崩溃证据（转储目录或事件日志），可复现
- `ok-single` —— 单独装活满观察期，**真证据**
- `ok-group` —— 只在组里活下来了，**不算证据**，报告单列并提示
- `unknown` —— 提前退出但无崩溃证据 / 没启动起来
- `no-mount` —— 引擎根本没打开这个 pak，该改文件名

默认流程会把所有 `ok-group` 再单独跑一遍，最终报告全部是单独验证过的结论。原因很实在：
我们自己的测试里，一个单独装 100% 崩的 mod，混在三个里居然"通过"了。

## 安装

零依赖：Python 3.10+ 和 Windows 自带的 PowerShell。

```bat
git clone https://github.com/EricDasha/uecheck.git
cd uecheck
python -m uecheck init     :: 自动在 Steam 库里找带 Content/Paks 的游戏，写出 uecheck.json
```

GitHub 访问不畅时走 jsDelivr（同样的文件，CDN 分发）：

```bat
powershell -ExecutionPolicy Bypass -File install.ps1
:: 也可以先单独取安装器
curl -O https://cdn.jsdelivr.net/gh/EricDasha/uecheck@v1.0.1/install.ps1
```

单文件浏览地址 `https://cdn.jsdelivr.net/gh/EricDasha/uecheck@v1.0.1/`，
例如 skill 就在 `.../skill/SKILL.md`。想连 skill 一起装：`install.ps1 -WithSkill`。

把 mod 的 `.zip`（或解包后的文件夹）丢进 `mods/`，然后 `uecheck screen`。
不想走 `init` 也可以复制 `uecheck.example.json` 成 `uecheck.json` 手改路径。

## 给 Claude Code 用（可选）

`skill/` 是配套的 Claude Code skill，装一次：

```bat
xcopy /E /I skill "%USERPROFILE%\.claude\skills\testing-ue-mods"
```

之后直接问"更新后哪些 mod 还会闪退"，就会走这套流程，判定口径和报告格式与命令行一致。

## 主要命令

| 命令 | 作用 |
| --- | --- |
| `uecheck list` | 扫描 mods 目录，列出可测项 |
| `uecheck screen [--group-size N] [--alive 秒] [--only a,b] [--fast] [--dry-run]` | 基线→分组→二分→逐个确认；中断后重跑可续 |
| `uecheck verify` | 把还没单独验证的挨个跑一遍 |
| `uecheck run --mod <id>` / `--vanilla` | 手动跑一轮，打印原始判定 |
| `uecheck status` / `report` / `restore` | 看进度 / 出报告 / 清理探针包 |

## 已知边界

- 只抓**启动期**崩溃，玩到一半才炸的 mod 抓不到
- 游戏本身必须能无 mod 正常进主菜单（基线轮会强制校验）
- pak 挂载顺序不完全受控，所以"组通过"永远不等于"没问题"
- 有反作弊的网游别用，离线单机再来
- `runner.ps1` 必须保持纯 ASCII：PowerShell 5.1 按 ANSI 代码页解析脚本，一个 UTF-8 注释就能让整个文件报错

详细说明见 [README.md](README.md)。MIT 协议。
