# -*- coding: utf-8 -*-
"""
monitor.py —— 主循环

职责：
  * APScheduler BlockingScheduler，每 60 秒轮询一次。
  * 基准价管理：启动后取第一条「新鲜」主动积存价作为 base_price。
  * 新鲜度判断：当前时间 - 数据源报价时间戳 > MAX_STALE 即视为不新鲜，跳过判断不报警。
  * 调用 AlertGate 做冷却窗口判定，命中则 dispatch 通知。

首次运行前请确认操作系统已允许终端/IDE 发送通知（系统设置 → 通知），代码无法代开。
"""
import logging
import sys
from datetime import datetime
from decimal import Decimal

from apscheduler.schedulers.blocking import BlockingScheduler

import config
from alert import AlertGate
from ccb_source import CcbSource
from notifier import SystemNotifier, dispatch

# Windows 控制台默认编码可能不是 UTF-8，统一为 UTF-8 以便中文日志正常显示。
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

logging.basicConfig(
    level=getattr(logging, config.LOG_LEVEL, logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger("monitor")

NOTIFIERS = [SystemNotifier()]


def fmt_price(d: Decimal) -> str:
    """格式化价格，两位小数。"""
    return f"{d:.2f}"


def fmt_signed(d: Decimal) -> str:
    """格式化带符号的偏离，例如 +8.80 / -3.20。"""
    return f"{d:+.2f}"


class Monitor:
    def __init__(self):
        self.source = CcbSource()
        self.gate = AlertGate(config.TRIGGER_THRESHOLD, config.COOLDOWN_SECONDS)
        self.base_price = None
        self._was_stale = None  # None=刚启动未知, True=不新鲜, False=新鲜
        # 供网页看板读取的最新状态（只在取到报价后更新）。
        self.last_quote = None       # 最近一次成功取到的 Quote
        self.last_deviation = None   # 最近一次偏离（元/克）
        self.last_stale = None       # 最近一次是否「不新鲜」

    def tick(self):
        """单轮：取数 -> 判新鲜 -> 设基准 -> 判报警 -> 通知。"""
        quote = self.source.fetch()
        if quote is None:
            logger.info("本轮取数失败，跳过")
            return

        self.last_quote = quote

        now = datetime.now()
        age_seconds = (now - quote.source_time).total_seconds()
        stale = age_seconds > config.MAX_STALE_SECONDS
        self.last_stale = stale

        if stale:
            self._on_stale(quote, age_seconds)
            return

        # 新鲜：记录「不新鲜 -> 新鲜」恢复
        if self._was_stale is True:
            logger.info(
                "数据恢复新鲜：源时间 %s，距今 %.0f 秒",
                quote.source_time, age_seconds,
            )
            self._maybe_notify_staleness("数据恢复新鲜")
        self._was_stale = False

        # 基准价管理：第一条新鲜价作为 base_price
        if self.base_price is None:
            self.base_price = quote.price
            self.last_deviation = Decimal("0.00")
            logger.info(
                "基准价已建立：base_price=%s 元/克（主动积存价 %s，源时间 %s）",
                fmt_price(self.base_price), fmt_price(quote.price), quote.source_time,
            )
            return

        deviation = quote.price - self.base_price
        self.last_deviation = deviation
        logger.info(
            "主动积存价 %s 元/克；源时间 %s；偏离 %s 元/克",
            fmt_price(quote.price), quote.source_time, fmt_signed(deviation),
        )

        if self.gate.should_notify(quote.price, self.base_price):
            self._notify_alert(quote, deviation)

    def _on_stale(self, quote, age_seconds):
        """不新鲜：记日志，跳过阈值判断，不报警、不更新 last_notify。"""
        if self._was_stale is False:
            logger.info(
                "数据变为不新鲜：主动积存价 %s 元/克，源时间 %s，距今 %.0f 秒"
                "（窗口 %d 秒），跳过判断",
                fmt_price(quote.price), quote.source_time,
                age_seconds, config.MAX_STALE_SECONDS,
            )
            self._maybe_notify_staleness("数据变为不新鲜")
        else:
            logger.info(
                "数据不新鲜（跳过）：主动积存价 %s 元/克，源时间 %s，距今 %.0f 秒",
                fmt_price(quote.price), quote.source_time, age_seconds,
            )
        self._was_stale = True

    def _maybe_notify_staleness(self, status):
        """默认只记日志不发通知，避免噪音；可配置开关打开。"""
        if config.NOTIFY_ON_STALENESS_CHANGE:
            dispatch("建行积存金监控", f"{status}，详见日志", NOTIFIERS)

    def _notify_alert(self, quote, deviation):
        """构造报警消息（含数据源报价时间戳与本地触发时间）并派发。"""
        title = "建行积存金主动积存价异动报警"
        message = (
            f"建行积存金主动积存价 {fmt_price(quote.price)} 元/克；"
            f"基准 {fmt_price(self.base_price)}，偏离 {fmt_signed(deviation)} 元/克；"
            f"阈值 +{config.TRIGGER_THRESHOLD}；"
            f"数据时间 {quote.source_time:%Y-%m-%d %H:%M:%S}；"
            f"触发时间 {datetime.now():%H:%M}"
        )
        logger.warning("触发报警：%s", message)
        dispatch(title, message, NOTIFIERS)


def main():
    monitor = Monitor()
    scheduler = BlockingScheduler()
    logger.info(
        "建行积存金监控已启动：每 %d 秒轮询，阈值 %s 元/克，冷却 %d 秒，新鲜度窗口 %d 秒",
        config.POLL_INTERVAL_SECONDS, config.TRIGGER_THRESHOLD,
        config.COOLDOWN_SECONDS, config.MAX_STALE_SECONDS,
    )
    # 立即跑一轮，之后每 60 秒一次
    monitor.tick()
    scheduler.add_job(monitor.tick, "interval", seconds=config.POLL_INTERVAL_SECONDS)
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("监控已停止")


if __name__ == "__main__":
    main()
