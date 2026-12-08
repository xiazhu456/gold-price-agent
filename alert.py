# -*- coding: utf-8 -*-
"""
alert.py —— 报警判定（纯冷却窗口，无状态机）

设计说明：
  * 只用 last_notify 时间戳 + 冷却窗口防抖，防止价格在阈值附近抖动导致报警风暴。
  * 冷却计时使用 time.monotonic()（单调时钟，不受系统时间调整影响），不要用 time.time()。
  * 当前只实现「上涨偏离」（price - base >= threshold）单向报警。
    如果未来需要「持续偏离反复提醒」「下跌报警」或「警报解除通知」，再引入
    ARMED/TRIGGERED 状态机，而不是在现有冷却窗口上打补丁。
"""
import time
from decimal import Decimal


class AlertGate:
    """纯冷却窗口的报警门：偏离达标且距上次报警超过冷却窗口才放行。"""

    def __init__(self, trigger_threshold: Decimal, cooldown_seconds: float):
        self.trigger_threshold = trigger_threshold
        self.cooldown_seconds = cooldown_seconds
        self._last_notify = None  # 上次报警的 monotonic 时间戳，None 表示从未报警

    def should_notify(self, price: Decimal, base: Decimal) -> bool:
        """偏离达到阈值且冷却期满返回 True（并更新 last_notify），否则 False。"""
        deviation = price - base
        if deviation >= self.trigger_threshold:
            now = time.monotonic()
            if self._last_notify is None or (now - self._last_notify) >= self.cooldown_seconds:
                self._last_notify = now
                return True
        return False
