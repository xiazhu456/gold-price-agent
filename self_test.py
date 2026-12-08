# -*- coding: utf-8 -*-
"""self_test.py —— 逻辑自测（不依赖真实网络，快速验证报警门/新鲜度/通知容错/消息内容）"""
import sys
from datetime import datetime, timedelta
from decimal import Decimal

for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        try:
            _s.reconfigure(encoding="utf-8")
        except Exception:
            pass

from alert import AlertGate
from ccb_source import Quote

results = []


def check(name, cond):
    results.append((name, bool(cond)))
    print(("PASS" if cond else "FAIL"), name)


# --- 3. 低阈值可触发（对应临时把阈值改成 0.01 的验收） ---
g_low = AlertGate(Decimal("0.01"), 1800)
check("阈值 0.01 时 +10 偏离触发报警", g_low.should_notify(Decimal("810.00"), Decimal("800.00")) is True)

# --- 4. 冷却窗口：阈值内不报、触发后冷却期内不重复报、冷却期满再报 ---
g = AlertGate(Decimal("8.00"), 1800)
check("偏离 +5（未达阈值）不报警", g.should_notify(Decimal("805.00"), Decimal("800.00")) is False)
check("偏离 +10 首次报警", g.should_notify(Decimal("810.00"), Decimal("800.00")) is True)
check("冷却期内再次 +10 不重复报警", g.should_notify(Decimal("810.00"), Decimal("800.00")) is False)

g0 = AlertGate(Decimal("8.00"), 0)  # 冷却=0 模拟冷却期满
check(
    "冷却期满后再次报警",
    g0.should_notify(Decimal("810.00"), Decimal("800.00")) is True
    and g0.should_notify(Decimal("810.00"), Decimal("800.00")) is True,
)

# --- 5. 新鲜度：旧时间戳跳过、不设基准、不报警 ---
import monitor as mon

mon.dispatch = lambda title, message, notifiers: None  # 拦截真实通知
m = mon.Monitor()
old = datetime.now() - timedelta(minutes=10)
m.source.fetch = lambda: Quote(price=Decimal("809.12"), source_time=old)
m.tick()
check("stale 跳过：base 仍为 None", m.base_price is None)
check("stale 状态被记录", m._was_stale is True)

fresh = datetime.now()
m.source.fetch = lambda: Quote(price=Decimal("809.12"), source_time=fresh)
m.tick()
check("恢复新鲜后建立基准价", m.base_price == Decimal("809.12"))

# --- 6. 通知失败静默、不崩 ---
from plyer import notification as plyer_notification

plyer_notification.notify = lambda **kw: (_ for _ in ()).throw(RuntimeError("模拟通知失败"))
from notifier import SystemNotifier, dispatch

sn = SystemNotifier()
check("通知失败返回 False 不抛异常", sn.send("t", "m") is False)
dispatch("t", "m", [sn])  # 不应抛出
check("dispatch 遍历失败渠道不崩", True)

# --- 7. 报警消息含源时间戳（而非只有本地时间） ---
captured = {}
mon.dispatch = lambda title, message, notifiers: captured.update(title=title, message=message)
m2 = mon.Monitor()
m2.base_price = Decimal("800.00")
q = Quote(price=Decimal("810.00"), source_time=datetime(2026, 12, 7, 10, 15, 0))
m2._notify_alert(q, Decimal("10.00"))
msg = captured.get("message", "")
check("消息含数据源时间戳 2026-12-07 10:15", "2026-12-07 10:15" in msg)
check("消息含现价/基准/偏离/阈值", all(k in msg for k in ["810.00", "800.00", "+10.00", "阈值"]))
check("消息含触发时间", "触发时间" in msg)

# --- 8. Notifier 扩展点存在 ---
check("Notifier 抽象类存在", hasattr(__import__("notifier"), "Notifier"))
check("SystemNotifier 是 Notifier 子类", issubclass(SystemNotifier, __import__("notifier").Notifier))

print("=" * 40)
failed = [n for n, ok in results if not ok]
print("合计:", len(results), "项，失败:", len(failed))
for n in failed:
    print("  FAILED:", n)
sys.exit(1 if failed else 0)
