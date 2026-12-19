"""Find LDPlayer instances that ADB can reach, including LDMultiplayer clones."""
import ctypes
from ctypes import wintypes
import re
import subprocess
import time
from pathlib import Path

from config import DEVICE_IP, DEVICE_PORT


INSTANCE_PORT_STEP = 2  # LDPlayer gives each instance a port 2 above the previous one
PROBED_INSTANCES = 8
ADB_TIMEOUT = 5


def instance_port(index):
    return DEVICE_PORT + index * INSTANCE_PORT_STEP


def instance_index(port):
    offset = port - DEVICE_PORT
    if offset >= 0 and offset % INSTANCE_PORT_STEP == 0:
        return offset // INSTANCE_PORT_STEP
    return None


def instance_label(port):
    index = instance_index(port)
    if index is None:
        return f'{DEVICE_IP}:{port}'
    return f'LDPlayer {index} · {port}'


def _run(arguments):
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    return subprocess.run(arguments, capture_output=True, text=True, errors="replace",
                          timeout=20 if arguments[0] == 'powershell.exe' else ADB_TIMEOUT,
                          creationflags=flags)


def connected_ports(ports):
    try:
        result = _run(['adb', 'devices'])
    except (OSError, subprocess.SubprocessError):
        return
    for line in result.stdout.splitlines():
        match = re.match(r'^(?:127\.0\.0\.1|localhost):(\d+)\s+device\b', line.strip())
        if match:
            ports.add(int(match.group(1)))


def available_ports():
    """Return the ports of ADB-visible LDPlayer instances, plus the configured default."""
    ports = {DEVICE_PORT}
    connected_ports(ports)
    for index in range(PROBED_INSTANCES):
        port = instance_port(index)
        if port in ports:
            continue
        try:
            result = _run(['adb', 'connect', f'{DEVICE_IP}:{port}'])
        except (OSError, subprocess.SubprocessError):
            continue
        if 'connected' in result.stdout and 'cannot' not in result.stdout:
            ports.add(port)
    return sorted(ports)


def instance_pid(console, index):
    listing = _run([str(console), 'list2'])
    listing.check_returncode()
    for row in listing.stdout.splitlines():
        fields = row.split(',')
        if len(fields) >= 7 and fields[0] == str(index):
            return int(fields[5])
    raise RuntimeError('LDPlayer Instance Not Found')


def installed_consoles():
    """Find machine-installed LDPlayer copies even after dnplayer exits."""
    if not hasattr(ctypes, 'windll'):
        return
    import winreg
    key = r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall'
    for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key, 0, winreg.KEY_READ | view) as root:
                for n in range(winreg.QueryInfoKey(root)[0]):
                    name = winreg.EnumKey(root, n)
                    if not name.lower().startswith('ldplayer'):
                        continue
                    try:
                        with winreg.OpenKey(root, name) as app:
                            icon = winreg.QueryValueEx(app, 'DisplayIcon')[0]
                    except OSError:
                        continue
                    exe = Path(icon.split(',')[0].strip('"'))
                    if exe.is_absolute() and exe.name.lower() == 'dnplayer.exe' and exe.is_file():
                        yield exe.with_name('ldconsole.exe')
        except OSError:
            continue


def last_adb_port(console, index):
    log = console.parent / 'vms' / f'leidian{index}' / 'Logs' / 'VBox.log'
    try:
        ports = re.findall(r'Set redirect TCP [^ ]+:(\d+) -> [^ ]+:5555\b',
                           log.read_text(errors='replace'))
    except OSError:
        return None
    return int(ports[-1]) if ports else None


def find_instance(port):
    """Verify a running PID or a stopped VM's last recorded local ADB port."""
    index = instance_index(port)
    if index is None or DEVICE_IP not in ('127.0.0.1', 'localhost'):
        raise RuntimeError('Unknown LDPlayer Port')
    players = _run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                    'Get-Process -Name dnplayer -ErrorAction SilentlyContinue | '
                    'ForEach-Object { "$($_.Id)|$($_.Path)" }'])
    matches = []
    for row in players.stdout.splitlines():
        pid, _, path = row.partition('|')
        if not path or not pid.isdigit():
            continue
        console = Path(path).with_name('ldconsole.exe')
        if not console.is_file():
            continue
        try:
            if instance_pid(console, index) != int(pid):
                continue
        except RuntimeError:
            continue
        if last_adb_port(console, index) not in (None, port):
            continue
        matches.append((console, index))
    if not matches:
        for console in set(installed_consoles()):
            if not console.is_file() or last_adb_port(console, index) != port:
                continue
            try:
                if instance_pid(console, index) <= 0:
                    matches.append((console, index))
            except RuntimeError:
                continue
    if len(matches) != 1:
        raise RuntimeError('LDPlayer Instance Unconfirmed')
    return matches[0]


def resize_player(console, index, wait, width=640, height=360):
    """Resize the game viewport only. Leave placement and Android resolution alone."""
    if not hasattr(ctypes, 'windll'):
        return False
    user = ctypes.windll.user32
    previous = user.SetThreadDpiAwarenessContext(-4)
    try:
        for attempt in range(4):
            if attempt:
                wait(0.5)
            rows = _run([str(console), 'list2']).stdout.splitlines()
            fields = next((line.split(',') for line in rows if line.startswith(f'{index},')), [])
            if len(fields) < 7:
                continue
            hwnd, view = (wintypes.HWND(int(value)) for value in fields[2:4])
            pid = wintypes.DWORD()
            user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if not pid.value or pid.value != int(fields[5]) or not user.IsChild(hwnd, view):
                continue
            if user.IsIconic(hwnd) or user.IsZoomed(hwnd):
                return False
            outer, inner = wintypes.RECT(), wintypes.RECT()
            if not (user.GetWindowRect(hwnd, ctypes.byref(outer))
                    and user.GetWindowRect(view, ctypes.byref(inner))):
                continue
            dx = width - (inner.right - inner.left)
            dy = height - (inner.bottom - inner.top)
            if abs(dx) <= 1 and abs(dy) <= 1:
                return True
            if attempt == 3:
                break
            # SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_ASYNCWINDOWPOS
            user.SetWindowPos(hwnd, None, 0, 0, outer.right - outer.left + dx,
                              outer.bottom - outer.top + dy, 0x4016)
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    finally:
        if previous:
            user.SetThreadDpiAwarenessContext(previous)
    return False


def restart_instance(console, index, wait):
    """Close only the selected instance and wait until its window has exited."""
    target = ['--index', str(index)]
    if instance_pid(console, index) > 0:
        wait(0)
        _run([str(console), 'quit', *target]).check_returncode()
        deadline = time.monotonic() + 30
        while instance_pid(console, index) > 0:
            if time.monotonic() >= deadline:
                raise RuntimeError('LDPlayer Close Timed Out')
            wait(1)
    wait(0)
    _run([str(console), 'launch', *target]).check_returncode()
