# WorkBuddy 每日积分自动领取（WBIPC · Windows + macOS）

通过本机 **WBIPC 本地 IPC 通道**调用 WorkBuddy 桌面端自己的接口，完成每日签到、成长中心连登兑换/抽奖与猫猫旅行调度。全程**不使用 GUI 点击**、不读取/保存/输出任何 token 或 cookie —— 鉴权头由桌面端在转发时注入。

> 两个脚本各自独立、零第三方依赖，Python 3.9+ 标准库即可。仅支持个人单账号在自己电脑上日常使用。

| 平台 | 脚本 | 通道 | 端点文件 |
|---|---|---|---|
| Windows 10/11 | `wbipc_win.py` | 命名管道 `\\.\pipe\wbipc-<id>` | `%USERPROFILE%\.workbuddy\wbipc\endpoint.json` |
| macOS | `wbipc_mac.py` | Unix domain socket | `~/.workbuddy/wbipc/endpoint.json` |

## 前置条件

1. 已安装并**正在运行** WorkBuddy 桌面端，且**已登录**；
2. 桌面端启动后会自动生成 `wbipc/endpoint.json`（**不要从别的机器拷贝**）；
3. Windows 端可用 `WBIPC_ENDPOINT_PATH` 直接指定端点文件绝对路径，或用 `WORKBUDDY_CONFIG_DIR` 覆盖配置根目录。

## 快速开始

Windows（PowerShell）：

```powershell
python .\wbipc_win.py selftest
python .\wbipc_win.py all
```

macOS / Linux 终端（仅 macOS）：

```bash
python3 wbipc_mac.py selftest
python3 wbipc_mac.py all
```

`selftest` 只做握手与列管道，无业务副作用；看到 `"ok": true` 再跑 `all`。若报 `E_NO_ENDPOINT` / `E_PIPE_GONE` / `E_NOT_LOGGED_IN`，说明桌面端未运行或未登录，启动并登录后重试即可。

## 子命令（两平台完全一致）

| 命令 | 作用 |
|---|---|
| `selftest` | 握手 + 列管道健康检查，无副作用 |
| `status` | 只读：签到状态 + 旅行状态 |
| `checkin` | 只做每日签到（幂等） |
| `streak` | 只做成长中心连登奖励 7/14/28 天档兑换（幂等） |
| `lottery` | 只做抽奖，把免费次数抽掉（幂等） |
| `travel` | 旅行智能调度：`idle`→派出；`traveling`→报到达时间；`arrived`→**领取后同轮补派**（幂等） |
| `all` | 签到 + 连登兑换 + 抽奖 + 旅行，**日常用这个**（幂等） |
| `all --location 4` | 指定旅行地点：1 咖啡馆 / 2 商场店铺 / 3 健身房 / 4 古镇客栈，不传则随机 |

## 幂等与结果解读

- **签到**：`code=0` 表示新领到 100 分；`code=10001`「今天已签到」属正常，不重试。
- **连登奖励**：活跃地图（`/activity/growth/streak`）7/14/28 天档，每档每月限兑 1 次；`action=redeem` 看 `redeemed[]` 的积分/能量/补登卡/抽奖次数，`noop` 表示已兑过或未解锁，不重试。
- **抽奖**：`GET /activity/growth/lottery/chances` 读余额，为 0 时 `action=noop` + `reason=no_chances`；`action=draw` 看 `drawn[]`。
- **旅行**：`arrived` 时先 `claim`，再重读状态；若回到 `idle` 且未达每日上限，立刻 `depart`，输出 `action=claim_and_depart`（同时含 `claim` 和 `depart` 明细）。若额度已用完则 `action=claim` + `depart_skipped.daily_limit_reached`。`traveling` / `noop` / `403 no active buddy` 均属正常。
- 退出码：`0` 成功；`1` 业务/连接错误（stdout 含 `error.code` 与 `action`）；`2` 参数或平台非法。瞬时错误（`E_TIMEOUT`、`E_DISCONNECTED`）脚本内部自动重试 1 次。

## 定时调度

- **Windows 任务计划程序**（每天 08:30）：

```powershell
schtasks /create /tn "WorkBuddyDailyCredits" /tr "python \"C:\path\to\wbipc_win.py\" all" /sc daily /st 08:30
```

- **macOS cron**：

```cron
30 8 * * * /usr/bin/python3 /path/to/wbipc_mac.py all >> /tmp/wb-daily-credits.log 2>&1
```

触发时桌面端必须处于「运行 + 已登录」；机器休眠或桌面端退出会导致 `E_NO_ENDPOINT` / `E_PIPE_GONE`。

## 安全边界

- 只走本机 WBIPC 通道，不模拟点击、不操作图形界面、不碰付费/升级/邀请/分享功能；
- 握手采用双向 HMAC-SHA256（`wbipc-s` / `wbipc-c` transcript），先验证 `server_proof` 防端点抢占；
- 脚本不读取、不保存、不打印 `endpoint.json` 中的 ticket，也不输出任何 token/cookie；
- 请不要把本机 `endpoint.json` 或任何凭据文件提交到仓库。

## 错误码速查

| code | 含义 | 处理 |
|---|---|---|
| `E_NO_ENDPOINT` | 找不到端点文件 | 启动并登录 WorkBuddy 桌面端 |
| `E_PIPE_GONE` | Windows 命名管道不存在/正忙 | 启动并登录桌面端；关闭多余实例 |
| `E_SPOOFED_ENDPOINT` | 端点校验失败 | 关闭多余实例或重启桌面端 |
| `E_TIMEOUT` / `E_DISCONNECTED` | 瞬时错误 | 已自动重试 1 次；仍失败等 10 秒重跑 |
| `E_NOT_LOGGED_IN` | 桌面端未登录 | 登录一次 |
| `E_BAD_LOCATION` | `--location` 非法 | 用 1–4，或不传 |
| `E_UNSUPPORTED_PLATFORM` | 用错平台脚本 | Windows 用 `wbipc_win.py`，macOS 用 `wbipc_mac.py` |

## 免责声明

WBIPC 与上述活动接口属于 WorkBuddy 客户端内部实现，官方不保证稳定性，客户端改版可能失效。本工具与腾讯公司无官方关联，仅供个人在自己账号上学习与自动化使用，风险自负。
