# -*- coding: utf-8 -*-
"""
service.py —— 监控服务封装

把 monitor.Monitor 包装成「可启动/停止」的服务，供网页看板调用；
同时负责价格历史的记录与持久化（price_history.json）。

线程模型：
  * 调度器（APScheduler BackgroundScheduler）在自己的线程里跑 _tick()。
  * 网页看板的 HTTP 线程通过 start()/stop()/status()/history() 与它交互。
  * 历史列表用独立锁保护；scheduler 启停状态用另一把锁保护。
"""
import json
import logging
import threading

from apscheduler.schedulers.background import BackgroundScheduler

import config
from monitor import Monitor

logger = logging.getLogger("service")

HISTORY_FILE = "price_history.json"
MAX_HISTORY = 2000  # 历史条数上限，防止文件无限增长


class MonitorService:
    def __init__(self):
        self._monitor = Monitor()
        self._scheduler = None
        self._lock = threading.Lock()          # 保护 scheduler 启停状态
        self._history_lock = threading.Lock()  # 保护历史列表
        self._history = self._load_history()

    # ---- 历史持久化 ----
    def _load_history(self):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                return data[-MAX_HISTORY:]
        except (OSError, json.JSONDecodeError):
            pass
        return []

    def _save_history(self):
        try:
            with open(HISTORY_FILE, "w", encoding="utf-8") as f:
                json.dump(self._history, f, ensure_ascii=False)
        except OSError:
            logger.warning("价格历史写入失败", exc_info=True)

    def _record(self, quote):
        """把一条报价记入历史。按数据源报价时间戳去重，避免同一报价重复堆积。"""
        if quote is None:
            return
        t = quote.source_time.isoformat()
        entry = {"t": t, "price": float(quote.price)}
        with self._history_lock:
            if self._history and self._history[-1]["t"] == t:
                self._history[-1] = entry  # 同一报价时间戳，用最新值覆盖
            else:
                self._history.append(entry)
            del self._history[:-MAX_HISTORY]
            self._save_history()

    # ---- 启停 ----
    @property
    def running(self):
        with self._lock:
            return self._scheduler is not None and self._scheduler.running

    def start(self):
        with self._lock:
            if self._scheduler is not None:
                return  # 已在运行，幂等
            self._tick()  # 立即取一轮，让看板马上有数据
            scheduler = BackgroundScheduler()
            scheduler.add_job(
                self._tick, "interval", seconds=config.POLL_INTERVAL_SECONDS
            )
            scheduler.start()
            self._scheduler = scheduler
        logger.info("监控已启动：每 %d 秒轮询", config.POLL_INTERVAL_SECONDS)

    def stop(self):
        with self._lock:
            scheduler = self._scheduler
            self._scheduler = None
        if scheduler is not None:
            try:
                scheduler.shutdown(wait=False)
            except Exception:
                logger.warning("停止调度器失败", exc_info=True)
        logger.info("监控已停止")

    def _tick(self):
        self._monitor.tick()
        self._record(self._monitor.last_quote)

    # ---- 查询 ----
    def status(self):
        m = self._monitor
        quote = m.last_quote
        return {
            "running": self.running,
            "price": float(quote.price) if quote is not None else None,
            "source_time": quote.source_time.isoformat() if quote is not None else None,
            "base_price": float(m.base_price) if m.base_price is not None else None,
            "deviation": float(m.last_deviation) if m.last_deviation is not None else None,
            "stale": m.last_stale,
            "threshold": float(config.TRIGGER_THRESHOLD),
            "poll_interval_seconds": config.POLL_INTERVAL_SECONDS,
        }

    def history(self):
        with self._history_lock:
            return list(self._history)
