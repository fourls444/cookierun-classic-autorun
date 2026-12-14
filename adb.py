import random
import struct
import subprocess
import threading
import time
from contextvars import ContextVar

import cv2
import numpy as np

from config import DEVICE_IP, DEVICE_PORT


stop_signal = ContextVar('adb_stop_signal', default=None)

# Each worker thread can talk to a different LDPlayer instance.
_device = threading.local()

SCREEN_CAPTURE_TIMEOUT = 5
SCREEN_CAPTURE_RETRY_TIMEOUT = 10
SCREEN_CAPTURE_FINAL_TIMEOUT = 15
ADB_RECONNECT_TIMEOUT = 5
TAP_TIMEOUT = 3


def set_device(ip, port):
    """Point this thread's ADB commands at one device or LDPlayer instance."""
    ip, port = str(ip), int(port)
    _device.ip = ip
    _device.port = port
    return ip, port


def get_device():
    return getattr(_device, 'ip', DEVICE_IP), getattr(_device, 'port', DEVICE_PORT)


def _address(ip=None, port=None):
    current_ip, current_port = get_device()
    return (current_ip if ip is None else ip,
            current_port if port is None else port)


def device_address(ip=None, port=None):
    ip, port = _address(ip, port)
    return f'{ip}:{port}'


def run_adb(command, **kwargs):
    stop = stop_signal.get()
    if stop is not None:
        if stop.is_set():
            raise KeyboardInterrupt
        kwargs.setdefault('timeout', 15)
        kwargs.setdefault('creationflags', subprocess.CREATE_NO_WINDOW)
    return subprocess.run(command, **kwargs)


def device_connect(ip: str = None, port: int = None):
    _connect_address(device_address(ip, port), timeout=15)


def _connect_address(address, *, timeout):
    result = run_adb(
        ["adb", "connect", address],
        timeout=timeout,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True
    )
    reply = result.stdout.strip()
    if result.returncode or not reply.lower().startswith(('connected to ', 'already connected to ')):
        detail = ' '.join((reply + ' ' + result.stderr).split())
        raise RuntimeError(f"Failed to connect to {address}" + (f": {detail}" if detail else ""))
    print(f"🔌 {reply.capitalize()}")


def _decode_raw_capture(data):
    """Turn `screencap` raw output into a BGR frame, or None if unreadable."""
    if len(data) < 16:
        return None
    width, height, pixel_format = struct.unpack('<III', data[:12])
    if pixel_format != 1 or not 0 < width <= 4096 or not 0 < height <= 4096:
        return None
    size = width * height * 4
    if len(data) < size:
        return None
    pixels = np.frombuffer(data[-size:], dtype=np.uint8).reshape(height, width, 4)
    return cv2.cvtColor(pixels, cv2.COLOR_RGBA2BGR)


def _recover_capture_connection(address):
    # Only reset the affected instance. Leave the shared ADB server running.
    print('[WAIT] Reconnecting ADB')
    deadline = time.monotonic() + ADB_RECONNECT_TIMEOUT
    try:
        run_adb(['adb', 'disconnect', address], capture_output=True, timeout=2)
    except subprocess.TimeoutExpired:
        print('[WARN] ADB Disconnect Timed Out')
    try:
        _connect_address(address, timeout=max(0.1, deadline - time.monotonic()))
    except (subprocess.TimeoutExpired, RuntimeError):
        # The final capture also checks whether the connection recovered.
        print('[WARN] ADB Reconnect Unconfirmed')


def android_ready(address):
    try:
        boot = run_adb(['adb', '-s', address, 'shell', 'getprop', 'sys.boot_completed'],
                       capture_output=True, text=True, timeout=5)
        return boot.returncode == 0 and boot.stdout.strip() == '1'
    except subprocess.TimeoutExpired:
        return False


class DeviceOffline(RuntimeError):
    pass


def reconnect_android(wait):
    address = device_address()
    for attempt in range(1, 4):
        print(f'[WAIT] Checking ADB: {attempt}/3')
        _recover_capture_connection(address)
        if android_ready(address):
            return
        if attempt < 3:
            wait(2)
    raise DeviceOffline(f'ADB Device Offline ({address}). Check LDPlayer and local ADB.')


def wait_for_android_boot(wait):
    address = device_address()
    deadline = time.monotonic() + 150
    while time.monotonic() < deadline:
        wait(3)
        if android_ready(address):
            return True
        _recover_capture_connection(address)
        if android_ready(address):
            return True
    return False


def is_device_failure(error):
    command = error.cmd
    if not isinstance(command, (list, tuple)) or list(command[:3]) != ['adb', '-s', device_address()]:
        return False
    if isinstance(error, subprocess.TimeoutExpired):
        return 'screencap' in command or 'input' in command
    detail = str(error.stderr).lower()
    if 'device' in detail and 'not found' in detail:
        return True
    return any(term in detail for term in ('offline', 'no devices', 'transport error',
                                           'connection reset', 'closed'))


def _run_screencap(address, *, png=False):
    command = ["adb", "-s", address, "exec-out", "screencap"]
    if png:
        command.append("-p")
    capture_options = dict(stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    try:
        return run_adb(command, timeout=SCREEN_CAPTURE_TIMEOUT, **capture_options).stdout
    except subprocess.TimeoutExpired:
        print('[WAIT] Screen Capture Retry: 1/2')
    try:
        return run_adb(command, timeout=SCREEN_CAPTURE_RETRY_TIMEOUT, **capture_options).stdout
    except subprocess.TimeoutExpired:
        _recover_capture_connection(address)
    print('[WAIT] Screen Capture Retry: 2/2')
    return run_adb(command, timeout=SCREEN_CAPTURE_FINAL_TIMEOUT, **capture_options).stdout


def device_capture_screen(ip: str = None, port: int = None):
    address = device_address(ip, port)
    # Raw screencap skips PNG encoding on the device, which is roughly twice as
    # fast as screencap -p on LDPlayer.
    frame = _decode_raw_capture(_run_screencap(address))
    if frame is not None:
        return frame
    # Fall back to PNG for devices that do not emit a raw header.
    img = np.frombuffer(_run_screencap(address, png=True), dtype=np.uint8)
    return cv2.imdecode(img, cv2.IMREAD_COLOR)


def device_tap(x: int, y: int, ip: str = None, port: int = None):
    ip, port = _address(ip, port)
    run_adb(
        ["adb", "-s", f"{ip}:{port}", "shell", "input", "tap", str(x), str(y)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
        timeout=TAP_TIMEOUT,
    )


def safe_device_tap(x: int, y: int, ip: str = None, port: int = None):
    jitter_x = x + random.randint(-15, 15)
    jitter_y = y + random.randint(-15, 15)
    device_tap(jitter_x, jitter_y, ip=ip, port=port)


def safe_device_scroll(x: int, y: int, direction: str = "up", distance: int = 500, duration: int = 300,
                       ip: str = None, port: int = None):
    ip, port = _address(ip, port)
    jx = x + random.randint(-15, 15)
    jy = y + random.randint(-15, 15)
    direction_map = {
        "up":    (jx, jy + distance, jx, jy - distance),
        "down":  (jx, jy - distance, jx, jy + distance),
        "left":  (jx + distance, jy, jx - distance, jy),
        "right": (jx - distance, jy, jx + distance, jy),
    }
    if direction not in direction_map:
        raise ValueError(f"Invalid direction '{direction}'. Use: up, down, left, right.")
    x1, y1, x2, y2 = direction_map[direction]
    run_adb(
        ["adb", "-s", f"{ip}:{port}", "shell", "input", "swipe",
         str(x1), str(y1), str(x2), str(y2), str(duration)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True
    )


def device_is_app_running(package: str, ip: str = None, port: int = None) -> bool:
    ip, port = _address(ip, port)
    result = run_adb(
        ["adb", "-s", f"{ip}:{port}", "shell", "pidof", package],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True
    )
    return bool(result.stdout.strip())


def device_reset_app(*, startup_handler=None, package: str = "com.devsisters.crg", max_retries: int = 5,
                     ip: str = None, port: int = None):
    ip, port = _address(ip, port)
    print(f"🔄 Resetting app {package} on device at {ip}:{port}...")
    run_adb(
        ["adb", "-s", f"{ip}:{port}", "shell", "cmd", "activity", "force-stop", package],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True
    )
    print(f"⏳ Waiting 15 seconds for app {package} to stop...")
    time.sleep(15)

    for attempt in range(1, max_retries + 1):
        print(f"📱 Restarting app {package} on device at {ip}:{port} (attempt {attempt}/{max_retries})...")
        run_adb(
            ["adb", "-s", f"{ip}:{port}", "shell", "am", "start", "-W", "-n",
             f"{package}/com.devsisters.CookieRunForKakao.OvenbreakX"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )
        print(f"⏳ Waiting 15 seconds to check if app started...")
        time.sleep(15)
        if startup_handler is not None:
            startup_handler()

        if device_is_app_running(package):
            print(f"📊 App {package} is running, verifying stability...")
            stable = True
            for check in range(1, 4):
                time.sleep(20)
                if not device_is_app_running(package):
                    print(f"💥 App {package} crashed during stability check ({check}/3).")
                    stable = False
                    break
                print(f"✅ Stability check {check}/3 passed.")
            if stable:
                print(f"✅ App {package} is stable.")
                return

        print(f"💥 App {package} appears to have crashed after launch.")
        if attempt < max_retries:
            print(f"🔁 Retrying in 5 seconds...")
            time.sleep(5)

    raise Exception(f"❌ Failed to start {package} after {max_retries} attempts.")
