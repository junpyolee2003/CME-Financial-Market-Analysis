"""Local notification adapters. External channels are inert until configured."""
from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass


@dataclass(frozen=True)
class ChannelStatus:
    channel: str
    configured: bool
    enabled_by_default: bool
    status: str
    external_send_performed: bool = False


def channel_statuses() -> list[ChannelStatus]:
    windows = os.name == "nt" and shutil.which("powershell.exe") is not None
    return [
        ChannelStatus("IN_APP", True, True, "AVAILABLE_BROWSER_LOCAL"),
        ChannelStatus("WINDOWS", windows, False, "AVAILABLE_RUNTIME_ACTIVE" if windows else "UNAVAILABLE_NON_WINDOWS"),
        ChannelStatus(
            "TELEGRAM",
            bool(
                (os.getenv("TELEGRAM_ALERT_BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN"))
                and (os.getenv("TELEGRAM_ALERT_CHAT_ID") or os.getenv("TELEGRAM_CHAT_ID"))
            ),
            False,
            "ADAPTER_DISABLED_USER_OPT_IN_REQUIRED",
        ),
        ChannelStatus("EMAIL", bool(os.getenv("SMTP_HOST") and os.getenv("SMTP_FROM")), False, "ADAPTER_DISABLED_USER_OPT_IN_REQUIRED"),
    ]


def send_windows(title: str, message: str) -> dict:
    """Best-effort local Windows toast; never impacts dashboard availability."""
    if os.name != "nt" or not shutil.which("powershell.exe"):
        return {"sent": False, "status": "UNAVAILABLE_NON_WINDOWS"}
    safe_title = title.replace("'", "''")[:120]
    safe_message = message.replace("'", "''")[:500]
    script = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$n=New-Object System.Windows.Forms.NotifyIcon; $n.Icon=[System.Drawing.SystemIcons]::Information; "
        f"$n.BalloonTipTitle='{safe_title}'; $n.BalloonTipText='{safe_message}'; "
        "$n.Visible=$true; $n.ShowBalloonTip(5000); Start-Sleep -Milliseconds 5500; $n.Dispose()"
    )
    try:
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return {"sent": True, "status": "WINDOWS_TOAST_REQUESTED"}
    except OSError:
        return {"sent": False, "status": "WINDOWS_NOTIFICATION_DEGRADED"}
