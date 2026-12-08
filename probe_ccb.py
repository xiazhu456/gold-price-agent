#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
probe_ccb.py —— 建行积存金取数探测脚本（独立、零第三方依赖）

目的：复现建行积存金接口请求，打印完整 JSON 响应与 HTTP 状态，
     确认「主动积存价」与「报价时间戳」在 JSON 中的字段路径与格式。

依据（开源参考实现）：
  * ccb-gold-web/server.py  (BBJJCC)
  * dsh-gold-card/lib/sources.cjs  (ZCX26324)
两处实现一致：
  - 先 GET TXCODE=100119 建立会话（拿 Cookie）
  - 再带 Cookie GET TXCODE=NGJS01 取价
  - 主动积存价 = Cst_Buy_Prc；赎回价 = Cst_Sell_Prc；时间戳 = Tms
"""

import json
import ssl
import sys
from http.cookiejar import CookieJar
from urllib.request import HTTPSHandler, HTTPCookieProcessor, Request, build_opener

# Windows 控制台默认编码可能不是 UTF-8，统一为 UTF-8 以便中文输出正常显示。
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

BASE = "https://creditcard1.ccb.com"
PAGE = f"{BASE}/chn/home/gold_new/gjssy/index.shtml"
SESSION_URL = f"{BASE}/tran/WCCMainPlatV5?CCB_IBSVersion=V5&SERVLET_NAME=WCCMainPlatV5&TXCODE=100119"
PRICE_URL = f"{BASE}/tran/WCCMainPlatV5?CCB_IBSVersion=V5&SERVLET_NAME=WCCMainPlatV5&TXCODE=NGJS01"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"
)


def build_context():
    # 建行服务器使用旧式 TLS 重协商（unsafe legacy renegotiation），
    # OpenSSL 3.x 默认拒绝，需加 OP_LEGACY_SERVER_CONNECT，否则报 EPROTO。
    ctx = ssl.create_default_context()
    if hasattr(ssl, "OP_LEGACY_SERVER_CONNECT"):
        ctx.options |= ssl.OP_LEGACY_SERVER_CONNECT
    return ctx


def main() -> int:
    headers = {
        "User-Agent": UA,
        "Accept": "application/json,text/plain,*/*",
        "Referer": PAGE,
    }
    opener = build_opener(
        HTTPCookieProcessor(CookieJar()),
        HTTPSHandler(context=build_context()),
    )

    # 第一步：建立会话（拿 Cookie）
    print("=" * 60)
    print("[1] 建立会话 GET TXCODE=100119")
    print("URL:", SESSION_URL)
    try:
        resp1 = opener.open(Request(SESSION_URL, headers=headers), timeout=15)
        print("HTTP 状态:", resp1.status)
        body1 = resp1.read()
        print("响应体(前 300 字节):", body1[:300])
    except Exception as e:  # noqa: BLE001
        print("会话请求失败:", repr(e))
        return 1

    # 第二步：取价
    print("=" * 60)
    print("[2] 取价 GET TXCODE=NGJS01")
    print("URL:", PRICE_URL)
    try:
        resp2 = opener.open(Request(PRICE_URL, headers=headers), timeout=15)
        print("HTTP 状态:", resp2.status)
        raw = resp2.read()
    except Exception as e:  # noqa: BLE001
        print("取价请求失败:", repr(e))
        return 1

    text = raw.decode("utf-8", errors="ignore").strip()
    print("=" * 60)
    print("[3] 原始响应体（完整 JSON）:")
    print(text)

    try:
        payload = json.loads(text or "{}")
    except json.JSONDecodeError as e:
        print("响应体不是合法 JSON:", repr(e))
        return 1

    print("=" * 60)
    print("[4] 关键字段路径确认:")
    print("SUCCESS            =", payload.get("SUCCESS"))
    print("Cst_Buy_Prc (主动积存价/买入) =", payload.get("Cst_Buy_Prc"))
    print("Cst_Sell_Prc(赎回价)         =", payload.get("Cst_Sell_Prc"))
    print("MdlRate  (中间价)            =", payload.get("MdlRate"))
    print("Tms      (报价时间戳)        =", payload.get("Tms"))
    print("Mkt_Ofr_Tm(备用时间戳)       =", payload.get("Mkt_Ofr_Tm"))
    print("CcyCd    (币种)              =", payload.get("CcyCd"))
    print("retMsg   (错误信息)          =", payload.get("retMsg"))
    print("retCode  (错误码)            =", payload.get("retCode"))

    # 主动积存价与赎回价不应混淆：买入价应高于赎回价（建行点差固定 6 元/克）
    try:
        buy = float(payload.get("Cst_Buy_Prc") or 0)
        sell = float(payload.get("Cst_Sell_Prc") or 0)
        print("=" * 60)
        print(f"[5] 交叉校验: 买入 {buy:.2f} vs 赎回 {sell:.2f}, 价差 = {buy - sell:.2f} 元/克")
        if buy <= sell:
            print("  ⚠️ 买入价 <= 赎回价，字段方向可能反了，请人工确认！")
    except (TypeError, ValueError):
        pass

    return 0


if __name__ == "__main__":
    sys.exit(main())
