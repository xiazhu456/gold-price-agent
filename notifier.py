# -*- coding: utf-8 -*-
"""
notifier.py —— 通知与声音

当前只实现「系统桌面通知 + 声音提示」。
微信 / 邮件只保留 Notifier 抽象类的扩展点，未实现：
    - WeChatNotifier（TODO：接入 Server酱 / 企业微信机器人 webhook）
    - EmailNotifier （TODO：接入 SMTP）
后续新增渠道只需继承 Notifier 实现 send()，再把它加入 notifiers 列表即可。
"""
import logging
import subprocess
import sys
import threading

logger = logging.getLogger("notifier")


class Notifier:
    """通知渠道抽象基类。新增渠道（微信/邮件）继承并实现 send 即可。"""

    def send(self, title: str, message: str) -> bool:
        """发送通知，成功返回 True，失败返回 False（内部应吞掉异常，不要抛给调用方）。"""
        raise NotImplementedError


class SystemNotifier(Notifier):
    """系统桌面通知 + 提示音。通知成功才播声音，失败静默返回 False。"""

    def send(self, title: str, message: str) -> bool:
        try:
            # plyer 的 Windows 实现基于 ctypes，无需额外 pywin32 依赖。
            from plyer import notification

            notification.notify(
                title=title,
                message=message,
                app_name="建行积存金监控",
                timeout=10,
            )
        except Exception:
            logger.exception("系统通知发送失败")
            return False

        # 通知成功，后台线程播放提示音（非阻塞，失败静默）。
        threading.Thread(target=play_alert_sound, daemon=True).start()
        return True


def play_alert_sound() -> None:
    """跨平台提示音：零额外依赖、非阻塞（调用方放进 daemon 线程）、失败静默。"""
    try:
        if sys.platform.startswith("win"):
            import winsound

            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        elif sys.platform == "darwin":
            subprocess.Popen(["afplay", "/System/Library/Sounds/Ping.aiff"])
        else:
            _play_linux_sound()
    except Exception:
        # 声音失败不影响主流程，静默忽略。
        pass


def _play_linux_sound() -> None:
    """Linux 提示音：优先 canberra-gtk-play，失败回退 paplay 播 freedesktop 标准音效。"""
    try:
        subprocess.Popen(["canberra-gtk-play", "-i", "dialog-warning"])
    except FileNotFoundError:
        subprocess.Popen(
            ["paplay", "/usr/share/sounds/freedesktop/stereo/dialog-warning.oga"]
        )


def dispatch(title: str, message: str, notifiers: list) -> None:
    """遍历所有通知渠道逐个发送；单个失败只记日志，不影响其它渠道与主循环。"""
    for n in notifiers:
        try:
            if not n.send(title, message):
                logger.warning("通知渠道发送失败：%s", type(n).__name__)
        except Exception:
            logger.exception("通知渠道异常：%s", type(n).__name__)
