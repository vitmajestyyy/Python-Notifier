# === Auto-install required packages ===
import os, sys, subprocess

required = ["requests", "psutil", "mss", "Pillow"]
for pkg in required:
    try:
        __import__(pkg)
    except ImportError:
        print(f"Installing missing package: {pkg}")
        subprocess.check_call([sys.executable, "-m", "pip", "install", pkg])

import requests
import time
import os
import atexit
import subprocess
import datetime
import socket
import re
import io
import tempfile

# optional accelerated stats
try:
    import psutil
except Exception:
    psutil = None

# try to import screenshot helpers
try:
    from PIL import ImageGrab
except Exception:
    ImageGrab = None

try:
    import mss
    import mss.tools
except Exception:
    mss = None


# ============ CONFIG ============
BOT_TOKEN = "HERE"
CHAT_ID = "HERE"  # your personal chat id only
AUTHORIZED_USER_ID = int(CHAT_ID)  
CHECK_INTERVAL = 5  
# ================================

def send_message(text):
    """Send message to Telegram."""
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {"chat_id": CHAT_ID, "text": text}
    try:
        requests.post(url, data=payload)
    except Exception as e:
        print("Error sending message:", e)

def get_updates(offset=None):
    """Check for new messages."""
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates"
    params = {"timeout": 10, "offset": offset}
    try:
        resp = requests.get(url, params=params)
        return resp.json()
    except Exception:
        return None

def get_latest_update_id():
    """Return the next offset to use so we don't re-process old updates."""
    data = get_updates()
    if data and "result" in data and len(data["result"]) > 0:
        return data["result"][-1]["update_id"] + 1
    return None

# ========== Startup + Shutdown Notify ==========
send_message("💻 Your PC is now online ✅")

def on_exit():
    send_message("⚠️ Your PC is going offline ❌")

atexit.register(on_exit)
# ==============================================


# ========== Command Listener ==========
def is_authorized(message):
    """Allow only the configured user and only from a private chat."""
    from_user = message.get("from", {}) or {}
    chat = message.get("chat", {}) or {}
    from_id = from_user.get("id")
    chat_type = chat.get("type")
    # accept only if the sender id matches and the chat is private
    return from_id == AUTHORIZED_USER_ID and chat_type == "private"

def execute_command(cmd):
    if cmd == "/shutdown":
        send_message("🔴 Shutting down PC...")
        os.system("shutdown /s /t 3")
    elif cmd == "/restart":
        send_message("🔁 Restarting PC...")
        os.system("shutdown /r /t 3")
    elif cmd == "/status":
        send_message(get_status())
    elif cmd == "/screenshot":
        send_message("📸 Taking screenshot...")
        send_screenshot()

def listen_for_commands(initial_update_id=None):
    update_id = initial_update_id
    while True:
        data = get_updates(update_id)
        if data and "result" in data:
            for item in data["result"]:
                update_id = item["update_id"] + 1
                message = item.get("message", {}) or {}
                text = message.get("text", "")
                chat = message.get("chat", {}) or {}
                chat_id = chat.get("id")

                # Only allow commands from the authorized user in a private chat
                if is_authorized(message):
                    if text.lower() in ["/shutdown", "/restart", "/status", "/screenshot"]:
                        execute_command(text.lower())
                else:
                    # ignore messages that are not from the authorized user
                    continue

        time.sleep(CHECK_INTERVAL)
# ==============================================

def get_status():
    """Return a short status report for the PC (Windows)."""
    try:
        hostname = os.environ.get("COMPUTERNAME") or socket.gethostname()

        # Use psutil when available (recommended)
        if psutil:
            boot = datetime.datetime.fromtimestamp(psutil.boot_time())
            uptime_delta = datetime.datetime.now() - boot
            cpu = f"{int(psutil.cpu_percent(interval=1))}%"
            vm = psutil.virtual_memory()
            used_percent = vm.percent
            mem = f"{used_percent}% ({(vm.total - vm.available)//1024//1024}MB/{vm.total//1024//1024}MB)"
        else:
            # Fallback: uptime via GetTickCount64 (milliseconds since boot)
            import ctypes
            ms = ctypes.windll.kernel32.GetTickCount64()
            uptime_delta = datetime.timedelta(milliseconds=ms)

            # CPU via PowerShell counter (best effort)
            try:
                cpu_out = subprocess.check_output(
                    ["powershell", "-Command", "(Get-Counter '\\Processor(_Total)\\% Processor Time' -SampleInterval 1 -MaxSamples 1).CounterSamples.CookedValue"],
                    stderr=subprocess.DEVNULL,
                    universal_newlines=True,
                )
                cpu = f"{int(float(cpu_out.strip()))}%"
            except Exception:
                cpu = "unknown"

            # Memory via GlobalMemoryStatusEx
            try:
                class MEMORYSTATUS(ctypes.Structure):
                    _fields_ = [
                        ("dwLength", ctypes.c_ulong),
                        ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                    ]
                memstatus = MEMORYSTATUS()
                memstatus.dwLength = ctypes.sizeof(MEMORYSTATUS)
                ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memstatus))
                used_percent = memstatus.dwMemoryLoad
                total_mb = memstatus.ullTotalPhys // 1024 // 1024
                avail_mb = memstatus.ullAvailPhys // 1024 // 1024
                used_mb = total_mb - avail_mb
                mem = f"{used_percent}% ({used_mb}MB/{total_mb}MB)"
            except Exception:
                mem = "unknown"

        # Format uptime
        days = uptime_delta.days
        hours, rem = divmod(uptime_delta.seconds, 3600)
        minutes, _ = divmod(rem, 60)
        uptime = f"{days}d {hours}h {minutes}m"

        return f"💻PC Status:\n🤖Computer's Name: {hostname}\n⏱️Used For: {uptime}\n🔳CPU: {cpu}\n🧠Memory: {mem}"
    except Exception as e:
        return f"Could not determine status: {e}"

# --- added screenshot sender ---
def send_screenshot():
    """Capture a screenshot and send it to the configured Telegram chat."""
    try:
        buf = None
        if ImageGrab:
            img = ImageGrab.grab()
            bio = io.BytesIO()
            img.save(bio, format="PNG")
            bio.seek(0)
            files = {"photo": ("screenshot.png", bio, "image/png")}
        elif mss:
            with mss.mss() as s:
                sshot = s.grab(s.monitors[0])
                png = mss.tools.to_png(sshot.rgb, sshot.size)
                bio = io.BytesIO(png)
                files = {"photo": ("screenshot.png", bio, "image/png")}
        else:
            send_message("Screenshot not available: Pillow or mss required.")
            return

        url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto"
        data = {"chat_id": CHAT_ID, "caption": "📸 Screenshot"}
        resp = requests.post(url, data=data, files=files, timeout=30)
        if resp.status_code != 200:
            send_message(f"Failed to send screenshot ({resp.status_code}).")
    except Exception as e:
        send_message(f"Screenshot error: {e}")

if __name__ == "__main__":
    # Advance offset to the latest update so previously-sent commands aren't re-run
    initial_offset = get_latest_update_id()
    listen_for_commands(initial_offset)
