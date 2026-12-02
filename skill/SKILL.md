---
name: testing-ue-mods
description: 批量检测 UE4/UE5 游戏 mod 是否会导致启动崩溃——把 mod 逐个塞进 Paks 目录、屏幕外静默启动、判定崩溃/可用/未挂载并出报告。Use when asked to find which mods crash a game, verify mod compatibility after a game update, or bisect a mod-induced crash. 触发词：mod 崩溃、mod 兼容性、哪些 mod 会闪退、模组排查、DRG mod 测试、pak 测试、mod 冲突、更新后 mod 失效。
license: MIT
user-invocable: true
---

# testing-ue-mods

判定"哪个 mod 会让游戏崩"的唯一可靠方法：**单独装、真启动、看证据**。
本 skill 配套工具 `uecheck`（`g:\EricDasha.github.io\ClaudeCode\ue-modcheck\`），零依赖，已在 DRG 测试版 + 100 mod 上实测。

## 何时使用

- 游戏更新后要确认哪些 mod 失效
- 一堆 mod 里有一个让游戏启动即崩，要定位
- 装机/重装后验收 mod 组合
- 用户问"这些 mod 有没有不兼容的"

## 铁律

1. **组内通过 ≠ 单个可用**。同组 pak 会互相覆盖同名资产，坏的被好的盖住就看不出来。
   实测：一个单独装 100% 崩的 mod，混在 3 个里"通过"了。对外只能把单独验证过的说成"可用"。
2. **只报证据**。`crash` 要有崩溃目录或事件日志；"活过观察期"才能说 OK；没挂上的报 `no-mount`，不许猜。
3. **每轮结束必清探针**。`uecheck restore` 随时可跑；中途被 kill 也要先清，否则游戏下次带着残留包启动。
4. **不动用户原有 mod**。探针用独立文件名（`zzz_uecheck_*_P.pak`），不替换、不删除别人的 pak。
5. **先跑基线**。无 mod 启动必须能进主菜单，否则一切结论无效——工具会强制这一步。

## 快速流程

```bat
cd /d G:\EricDasha.github.io\ClaudeCode\ue-modcheck
python -m uecheck init                 :: 找游戏、写 uecheck.json（只跑一次）
python -m uecheck list                 :: 扫 mods/ 目录
python -m uecheck --root <work> screen :: 基线→分组→二分→逐个确认
python -m uecheck --root <work> report
```

耗时参考：DRG 每个 mod 约 20 秒（启动 4–8 秒 + 观察 14 秒 + 清理）。85 个约 30 分钟，可随时 Ctrl-C 续跑。

## 判定口径

| 状态 | 含义 | 能不能对外说"能用" |
| --- | --- | --- |
| `crash` | 有崩溃证据，可复现 | 不能，要修/停用 |
| `ok-single` | 单独装活满观察期 | 能 |
| `ok-group` | 只在组里活下来 | **不能**，必须再单独跑 |
| `unknown` | 提前退出但无崩溃证据 | 不能，要看日志 |
| `no-mount` | 引擎没打开 pak | 不能，是文件名问题 |

## 四个会让结论变假的坑

1. **直接跑 exe 卡"等待 Steam"** —— 有 DRM 的游戏必须走 `steam -applaunch <appid>`，否则你测的是 DRM，不是 mod。
2. **崩溃报告器挂着不退出** —— 杀掉 `CrashReport*` 进程，否则计时和"是否崩溃"都失真；崩溃原因从 `Saved/Crashes/*/CrashContext.runtime-xml` 读。
3. **pak 被引擎忽略** —— 启动 8 秒后用独占方式打开探针 pak：被挂载的必然被锁，没锁就是没挂上。名字必须 `*_P.pak`。
4. **窗口抢焦点/炸屏** —— 移到 `-32000,-32000`、`SW_SHOWMINNOACTIVE`、Idle 优先级；用户在用电脑时不要弹 85 次窗口。

细节与更多坑（PowerShell 编码、pak 挂载顺序、观察窗调参）见
[references/pitfalls.md](references/pitfalls.md)；换游戏/换引擎版本的配置见
[references/game-setup.md](references/game-setup.md)。

## 排查崩因

拿到 `crash` 后按这个顺序读证据，别猜：

1. `report.md` 里的 `signal` 列（来自 CrashContext 的 ErrorMessage）
2. `results/<round>.json` 的 `crashSummary.callStack` 前 8 帧
3. 典型信号对照：
   - `Serial size mismatch` / `TimelineTemplate` → mod 带的蓝图资产是旧版本，与当前游戏不兼容（更新后最常见）
   - `EXCEPTION_ACCESS_VIOLATION reading address 0xffffffffffffffff` → 空指针/坏资产，多半同前
   - `Assertion failed` → mod 改了游戏不期望改的字段
4. 同一个 mod 复现两次再下结论；偶发崩溃归 `unknown`，重跑。

## 交付格式

给用户的结论必须分三块，不许混：

- **单独验证必崩**：mod 名 + 崩溃信号一句话
- **单独验证可用**：数量 + 名单
- **未判定**：数量 + 原因（没挂上/提前退出）

并明确说明：只测了启动期崩溃，玩到一半才炸的抓不到。

## 相关

- 工具仓库：`g:\EricDasha.github.io\ClaudeCode\ue-modcheck`（MIT，含 README / 测试 / 示例配置）
- 若需要汉化 mod 而不是测 mod，走 `drg-mod-zh-localization` 那套 repak + UAssetAPI 流程
