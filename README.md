# 建行积存金分钟级金价监控报警 Agent（最小可运行版）

监控建行积存金「主动积存价」（客户主动买入价，人民币元/克），每 60 秒轮询一次，
偏离基准价达到阈值且满足冷却窗口时，发系统桌面通知 + 提示音。

> 完整设计说明、架构与路线图见 [PRODUCT_REPORT.md](PRODUCT_REPORT.md)。

## 目录结构

```
config.py      全局配置（轮询间隔、阈值、冷却、新鲜度窗口、日志级别）
ccb_source.py  建行积存金取数（主动积存价 + 源时间戳）
alert.py       报警判定（纯冷却窗口，无状态机）
notifier.py    通知抽象 + 系统通知实现 + 声音 + dispatch
monitor.py     APScheduler 主循环、基准价管理、新鲜度判断
probe_ccb.py   独立探测脚本（打印完整响应，确认字段路径）
requirements.txt
```

## 安装

```bash
pip install -r requirements.txt
```

## 运行

```bash
# 先探测一次接口，确认能取到主动积存价与源时间戳
python probe_ccb.py

# 启动监控（首次运行前请到 系统设置→通知 给终端/IDE 开启通知权限）
python monitor.py
```

按 `Ctrl+C` 停止。

## 配置修改位置

全部在 [config.py](config.py)：

| 参数 | 默认 | 含义 |
|---|---|---|
| `POLL_INTERVAL_SECONDS` | 60 | 轮询间隔（秒） |
| `TRIGGER_THRESHOLD` | `Decimal("8.00")` | 报警阈值（元/克，单向上涨） |
| `COOLDOWN_SECONDS` | 1800 | 冷却窗口（秒） |
| `MAX_STALE_SECONDS` | 300 | 新鲜度窗口（秒） |
| `HTTP_TIMEOUT` | 15 | 请求超时（秒） |
| `NOTIFY_ON_STALENESS_CHANGE` | `False` | 新鲜度变化是否发通知 |
| `LOG_LEVEL` | `"INFO"` | 日志级别 |

## 已知限制

- **建行接口未文档化**，字段与域名可能变动。若取数失败，先用 `probe_ccb.py` 查看最新响应核对字段。
- **非交易时段**建行可能返回最后一次报价（旧时间戳）；超过 `MAX_STALE_SECONDS` 后监控会跳过判断、不报警。
- **时间戳为北京时间**：`Tms` 是 naive 时间，代码用 `datetime.now()`（本地时间）算距今时长，假设本机时区是北京时间。
- **单向报警**：当前只对「上涨偏离 ≥ 阈值」报警，下跌不报警（见 `alert.py` 注释）。
- **系统通知依赖**：Windows 通知走 `plyer`，需系统通知权限；Win11 上托盘气泡提示可能不如 Toast 稳定（如需更可靠可后续换 PowerShell Toast）。
- **需本机常开**：程序在本机运行，关机即停止监控。
