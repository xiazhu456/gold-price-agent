# -*- coding: utf-8 -*-
"""
ccb_source.py —— 建行积存金取数

只负责一件事：调用建行网银公开行情接口，取回「主动积存价」与「报价时间戳」。
任何失败都返回 None 并记日志，不让主循环崩溃。

接口要点（来自开源参考实现 ccb-gold-web / dsh-gold-card，并经 probe_ccb.py 实测确认）：
  1. 建行服务器使用旧式 TLS 重协商，必须加 SSL_OP_LEGACY_SERVER_CONNECT，否则报 EPROTO。
  2. 两步请求：先 GET TXCODE=100119 建会话拿 Cookie，再带 Cookie GET TXCODE=NGJS01 取价。
  3. 字段路径（实测）：
       - SUCCESS          : "true" 表示成功（字符串）
       - Cst_Buy_Prc      : 主动积存价（客户主动买入价格），单位元/克 —— 主监控价
       - Cst_Sell_Prc     : 赎回价（卖出价），比主动积存价低约 6 元/克 —— 不要混淆
       - MdlRate          : 中间价
       - Tms / Mkt_Ofr_Tm : 报价时间戳，格式 "YYYY-MM-DD HH:MM:SS.mmm"
       - CcyCd            : 币种代码（156 = 人民币）
  4. 主动积存价 Cst_Buy_Prc 始终高于赎回价 Cst_Sell_Prc（点差固定 6 元/克）。
"""
import json
import logging
import ssl
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from http.cookiejar import CookieJar
from urllib.request import HTTPSHandler, HTTPCookieProcessor, Request, build_opener

import config

logger = logging.getLogger("ccb_source")

BASE = "https://creditcard1.ccb.com"
PAGE = f"{BASE}/chn/home/gold_new/gjssy/index.shtml"
SESSION_URL = f"{BASE}/tran/WCCMainPlatV5?CCB_IBSVersion=V5&SERVLET_NAME=WCCMainPlatV5&TXCODE=100119"
PRICE_URL = f"{BASE}/tran/WCCMainPlatV5?CCB_IBSVersion=V5&SERVLET_NAME=WCCMainPlatV5&TXCODE=NGJS01"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"
)

TIME_FMT = "%Y-%m-%d %H:%M:%S.%f"  # 例如 "2026-12-07 21:06:05.812"


@dataclass
class Quote:
    """一条积存金报价：主动积存价 + 数据源报价时间戳。"""

    price: Decimal        # 主动积存价，元/克，已 quantize 到 0.01
    source_time: datetime  # 数据源报价时间戳（naive，北京时间）


def _build_opener():
    """构造带旧式 TLS 兼容与 Cookie 处理的 opener。"""
    ctx = ssl.create_default_context()
    if hasattr(ssl, "OP_LEGACY_SERVER_CONNECT"):
        # 建行服务器旧式 TLS 重协商，OpenSSL 3.x 默认拒绝，需显式开启。
        ctx.options |= ssl.OP_LEGACY_SERVER_CONNECT
    return build_opener(
        HTTPCookieProcessor(CookieJar()),
        HTTPSHandler(context=ctx),
    )


def _to_price(value) -> Decimal | None:
    """把接口返回的字符串价格转成 Decimal，quantize 到 0.01。失败返回 None。"""
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return None


def _to_time(value) -> datetime | None:
    """解析数据源报价时间戳。格式优先带毫秒，兼容不带毫秒。失败返回 None。"""
    if not value:
        return None
    text = str(value).strip()
    for fmt in (TIME_FMT, "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


class CcbSource:
    """建行积存金主动积存价数据源。"""

    def fetch(self) -> Quote | None:
        """取一次价。成功返回 Quote，失败返回 None（不抛异常）。"""
        headers = {
            "User-Agent": UA,
            "Accept": "application/json,text/plain,*/*",
            "Referer": PAGE,
        }
        opener = _build_opener()
        try:
            # 第一步：建立会话，拿 Cookie（响应体无用，但请求必须成功）。
            with opener.open(Request(SESSION_URL, headers=headers), timeout=config.HTTP_TIMEOUT) as r:
                r.read()
            # 第二步：带 Cookie 取价。
            with opener.open(Request(PRICE_URL, headers=headers), timeout=config.HTTP_TIMEOUT) as r:
                raw = r.read()
        except Exception as e:  # noqa: BLE001 —— 网络/接口异常统一兜底
            logger.warning("取数失败（网络/接口异常）：%s", e)
            return None

        try:
            payload = json.loads(raw.decode("utf-8", errors="ignore").strip() or "{}")
        except json.JSONDecodeError as e:
            logger.warning("取数失败（返回非 JSON）：%s", e)
            return None

        if str(payload.get("SUCCESS")).lower() != "true":
            logger.warning(
                "接口返回失败：retCode=%s retMsg=%s",
                payload.get("retCode"),
                payload.get("retMsg"),
            )
            return None

        # 主动积存价（买入价），注意不要误用赎回价 Cst_Sell_Prc。
        price = _to_price(payload.get("Cst_Buy_Prc"))
        if price is None:
            logger.warning("接口缺少/无法解析主动积存价字段 Cst_Buy_Prc")
            return None

        # 报价时间戳：必须有，否则无法判断新鲜度。不能用本地时间冒充源时间。
        source_time = _to_time(payload.get("Tms") or payload.get("Mkt_Ofr_Tm"))
        if source_time is None:
            logger.warning("接口未返回报价时间戳 Tms/Mkt_Ofr_Tm，无法判断新鲜度，本次丢弃")
            return None

        return Quote(price=price, source_time=source_time)
