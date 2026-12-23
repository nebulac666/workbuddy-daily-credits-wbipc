# WorkBuddy 每日自动领积分

每天自动帮你领 WorkBuddy 的积分：每日签到 100 分、猫猫旅行奖励、连登奖励和免费抽奖。**不用点界面，不用输密码，重复运行也不会多领或扣分。**

---

## 用之前只需准备一次

1. 电脑上装好 WorkBuddy 桌面端，**打开它并登录**（以后每天运行时也要保持打开、登录状态，最小化到托盘也算打开）。
2. 下载这个仓库里的脚本：
   - **Windows 电脑**：只下载 `wbipc_win.py`
   - **Mac 电脑**：只下载 `wbipc_mac.py`

建议把文件放在一个固定文件夹，比如 `下载` 或桌面新建一个 `领积分` 文件夹，后面定时任务要用这个路径。

---

## 第一次运行（试一下能不能用）

**Windows**：打开放脚本的文件夹 → 在文件夹空白处按住 `Shift` 点右键 → 选「在此处打开 PowerShell 窗口」（Win11 叫「在终端中打开」）→ 依次粘贴两行：

```powershell
python wbipc_win.py selftest
python wbipc_win.py all
```

**Mac**：打开「终端」→ 输入 `cd `（后面跟一个空格），把脚本所在文件夹拖进终端窗口 → 回车 → 依次粘贴两行：

```bash
python3 wbipc_mac.py selftest
python3 wbipc_mac.py all
```

第一行是检查，看到 `"ok": true` 就说明正常；第二行就是领今天的积分。以后每天只需要跑第二行，或者设成自动运行。

> 如果 Windows 提示「找不到 python」，去微软商店搜 **Python** 装一下，再重跑。
> 如果提示「找不到端点 / 没登录 / 管道不存在」，把 WorkBuddy 打开并登录好，再重跑一次就行。

---

## 设成每天自动运行（推荐，设一次就不管了）

有两种方式，**任选一种**即可，不需要都设。

### 方式一：在 WorkBuddy 里建定时任务（Windows / Mac 通用，最简单）

在 WorkBuddy 里打开「定时任务」（或「自动化」），新建一个**每天 8:30** 执行的任务：

1. **把脚本文件直接上传到任务里**（Windows 传 `wbipc_win.py`，Mac 传 `wbipc_mac.py`），不用自己改路径；
2. 把下面这段话原样复制进任务内容，保存即可：

```text
每天自动领取 WorkBuddy 积分。使用我上传的脚本文件（Windows 是 wbipc_win.py，Mac 是 wbipc_mac.py），自己找到它的完整路径，全程不要点任何界面、不要输出凭据或原始结果。

先运行检查命令，确认输出里 "ok": true 后再运行领取命令：
- Windows：python "<脚本完整路径>" selftest，然后 python "<脚本完整路径>" all
- Mac：python3 "<脚本完整路径>" selftest，然后 python3 "<脚本完整路径>" all

按四部分用中文简要汇报：每日签到（有没有领到、多少分、连续几天）、连登奖励、抽奖、猫猫旅行（派出地点和到达时间，或领到多少分）。
如果提示已签到、已兑过、未解锁、没有抽奖次数或猫猫在路上，都属正常，如实说明即可，不要反复重试。
```

这种方式不用记系统命令、不用改路径，每天还能顺便收到一条中文汇报。到点时保持 WorkBuddy 打开并登录即可。

### 方式二：用电脑自带的定时任务（不依赖 WorkBuddy 的定时任务）

**Windows**：打开 PowerShell（按 `Win + R`，输入 `powershell` 回车），把下面这行里的**路径改成你实际放脚本的文件夹**，粘贴回车：

```powershell
schtasks /Create /TN "WorkBuddyDailyCredits" /TR 'python "C:\Users\你的用户名\Downloads\wbipc_win.py" all' /SC DAILY /ST 08:30 /F
```

这样每天 **8:30** 会自动领一次。想换时间就改 `/ST 08:30`。

- 检查有没有设成功：`schtasks /Query /TN "WorkBuddyDailyCredits"`
- 不想自动了：`schtasks /Delete /TN "WorkBuddyDailyCredits" /F`

**Mac**：打开「终端」，输入 `crontab -e` 回车，在文件末尾加一行（路径改成你实际放脚本的位置），保存退出：

```bash
30 8 * * * /usr/bin/python3 /Users/你的用户名/Downloads/wbipc_mac.py all
```

这样每天 **8:30** 会自动领一次。想换时间就改前面的 `30 8`（分 时）。

- 查看已设的任务：`crontab -l`
- 不想自动了：再运行 `crontab -e`，把那一行删掉保存。

**注意**：到点时电脑要开着、不能休眠，WorkBuddy 要处于打开并登录状态；如果当时没开机，那天就跳过，第二天照常继续。

### 两种方式用的脚本一样吗？

**一样。** Windows 都用 `wbipc_win.py`，Mac 都用 `wbipc_mac.py`，执行的也是同一条命令。区别只是谁来按时启动它：WorkBuddy 定时任务由 WorkBuddy 到点运行并给你发一条中文汇报；电脑自带定时任务由系统后台直接运行，不显示对话。两种都要求到点时 WorkBuddy 打开并登录，**选一种就好，不用两个都设**。

---

## 看到这些提示都是正常的，不用管

| 看到什么 | 什么意思 |
|---|---|
| 今日已签到 | 今天已经领过了，不会重复领 |
| 猫猫旅行中 / 今天没次数 | 等下次自动运行会继续，不用操作 |
| 奖励已兑过 / 未解锁 | 这个档位领过了或还没到天数 |
| 无抽奖次数，跳过 | 这次没有免费抽奖机会 |

---

## 放心用

脚本只让本机已登录的 WorkBuddy 自己去领官方免费积分，**不碰账号密码、不点付费/升级/邀请/分享、不弹窗、不操作鼠标键盘**。仅用于自己电脑上的个人账号。
