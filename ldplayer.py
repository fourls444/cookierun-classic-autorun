"""Find LDPlayer instances that ADB can reach, including LDMultiplayer clones."""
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
                          timeout=ADB_TIMEOUT, creationflags=flags)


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


def find_instance(port):
    """Verify the selected local ADB port against the running LDPlayer VM."""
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
        if not console.is_file() or instance_pid(console, index) != int(pid):
            continue
        log = console.parent / 'vms' / f'leidian{index}' / 'Logs' / 'VBox.log'
        if log.is_file():
            ports = re.findall(r'Set redirect TCP [^ ]+:(\d+) -> [^ ]+:5555\b',
                               log.read_text(errors='replace'))
            if ports and int(ports[-1]) != port:
                continue
        matches.append((console, index))
    if len(matches) != 1:
        raise RuntimeError('LDPlayer Instance Unconfirmed')
    return matches[0]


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
