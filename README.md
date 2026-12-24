# WorkBuddy 每日自动领积分

每天自动帮你领 WorkBuddy 的积分：每日签到 100 分、猫猫旅行奖励、连登奖励和免费抽奖。**不用点界面，不用输密码，重复运行也不会多领或扣分。**

---

## 用之前只需准备一次

1. 电脑上装好 WorkBuddy 桌面端，**打开它并登录**（每天运行时也要保持打开、登录，最小化到托盘也算打开）。
2. 下载脚本文件：Windows 下载 `wbipc_win.py`，Mac 下载 `wbipc_mac.py`。

下面两种用法**任选一种**，用的都是同一个脚本文件。

---

# 一、用 WorkBuddy 来操作（Windows / Mac 通用，最简单）

不用记命令、不用改路径，把文件加入对话，给一段提示词就行。

## 1. 第一次运行（马上领一次）

1. 打开 WorkBuddy，把脚本文件**直接加入对话**（Windows 加 `wbipc_win.py`，Mac 加 `wbipc_mac.py`）。
2. 把下面这段提示词复制发送：

```text
用我加入对话的脚本文件（Windows 是 wbipc_win.py，Mac 是 wbipc_mac.py），自己找到它的完整路径，帮我领取 WorkBuddy 积分。

1. 先运行检查命令：Windows 用 python "<脚本完整路径>" selftest，Mac 用 python3 "<脚本完整路径>" selftest；确认输出里 "ok": true 后再继续。
2. 再运行领取命令：把上面的 selftest 换成 all。
3. 全程不要点任何界面。不要输出凭据，不要贴命令、JSON 或脚本的原始输出，也不要写专业术语。
4. 用普通人看得懂的大白话，按四部分给我一份中文简报：
   - 每日签到：有没有领到、多少分、连续几天（已领过就写「今日已领」）
   - 连登奖励：兑了哪几档、各得多少；没兑就说明原因
   - 抽奖：抽到什么、多少积分；没次数就写「无抽奖次数，跳过」
   - 猫猫旅行：派出的话写地点、预计到达时间和这次锁定的积分；领取的话写领到多少分；跳过就说明原因

提示已签到、已兑过、未解锁、没有抽奖次数或猫猫在路上都属正常，如实说明即可，不要反复重试。
```

## 2. 每天自动运行（设一次就不管了）

1. 在 WorkBuddy 里打开「定时任务」（或「自动化」），新建一个**每天 8:30** 执行的任务。
2. 把**同一个脚本文件**加入这个任务，粘贴**上面同一段提示词**，保存即可。

以后每天 8:30 WorkBuddy 会自动领一次，还会给你发一条中文汇报。想换时间就改任务的触发时间。

---

# 二、用电脑自带功能操作脚本（不依赖 WorkBuddy 的定时任务）

## 1. 第一次运行（马上领一次）

**Windows**：打开放脚本的文件夹 → 在空白处按住 `Shift` 点右键 → 选「在此处打开 PowerShell 窗口」（Win11 叫「在终端中打开」）→ 依次粘贴两行：

```powershell
python wbipc_win.py selftest
python wbipc_win.py all
```

**Mac**：打开「终端」→ 输入 `cd `（后面跟一个空格），把脚本所在文件夹拖进终端窗口 → 回车 → 依次粘贴两行：

```bash
python3 wbipc_mac.py selftest
python3 wbipc_mac.py all
```

第一行看到 `"ok": true` 就正常，第二行就是领今天的积分。

> 如果 Windows 提示「找不到 python」，去微软商店搜 **Python** 装一下，再重跑。
> 如果提示「找不到端点 / 没登录 / 管道不存在」，把 WorkBuddy 打开并登录好，再重跑一次就行。

## 2. 每天自动运行（设一次就不管了）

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

---

## 两种方式的区别

**脚本完全一样**（Windows 都是 `wbipc_win.py`，Mac 都是 `wbipc_mac.py`，跑的都是同一条命令），区别只是谁来按时启动：一类由 WorkBuddy 到点运行并给你发中文汇报，另一类由电脑系统后台直接运行、不显示对话。**选一种就好，不用两个都设。**

## 跑完的结果在哪看

脚本每次跑完都会输出一段结果（签到得几分、连登奖励、抽到什么、猫猫旅行派出还是领取），**不弹窗、不发通知、也不会自动存成文件**。

- **用 WorkBuddy 跑（方式一）**：不用看原始输出，WorkBuddy 会按上面的提示词把它整理成四部分大白话中文简报发给你。
- **电脑自带功能、手动跑（方式二第 1 步）**：直接在终端窗口里就能看到。
- **电脑自带功能、定时跑（方式二第 2 步）**：后台执行，默认看不到输出。想留一份记录，按下面改一下：
  - **Mac**：在 `crontab` 那一行末尾加上 ` >> ~/Downloads/wb-credits.log 2>&1`。以后打开「下载」文件夹里的 `wb-credits.log` 就能看到每次结果。
  - **Windows**：在放脚本的文件夹里用记事本新建一个 `run-credits.bat`，内容如下；再把方式二那条 `schtasks` 命令里引号中的 `python "C:\...\wbipc_win.py" all` 换成 `"C:\Users\你的用户名\Downloads\run-credits.bat"`（改成你的实际路径）。以后打开「下载」文件夹里的 `wb-credits.log` 就能看到每次结果。

    ```bat
    @echo off
    python "%~dp0wbipc_win.py" all >> "%USERPROFILE%\Downloads\wb-credits.log" 2>&1
    ```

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
