import contextlib
import ctypes
import gc
import json
import math
import os
import queue
import re
import socket
import sys
import threading
import time
from pathlib import Path

try:
    import tkinter as tk
except Exception:
    tk = None

IS_WINDOWS = sys.platform == 'win32'

if IS_WINDOWS:
    from ctypes import wintypes

    USER32 = ctypes.WinDLL('user32')
    GWL_EXSTYLE = -20
    WS_EX_LAYERED = 0x00080000
    WS_EX_TRANSPARENT = 0x00000020
    WS_EX_NOACTIVATE = 0x08000000
    WS_EX_TOOLWINDOW = 0x00000080
else:
    USER32 = None


# Virtual-key codes on Windows for fast non-hook polling (AV-safe)
VK_MAP = {
    'SPACE': 0x20,
    'TAB': 0x09,
    'SHIFT': 0x10,
    'CTRL': 0x11,
    'ALT': 0x12,
    'ENTER': 0x0D,
    'ESC': 0x1B,
    'UP': 0x26,
    'DOWN': 0x28,
    'LEFT': 0x25,
    'RIGHT': 0x27,
    'F1': 0x70,
    'F2': 0x71,
    'F3': 0x72,
    'F4': 0x73,
    'F11': 0x7A,
    'RBUTTON': 0x02,
}
for _c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ':
    VK_MAP[_c] = ord(_c)
for _d in '0123456789':
    VK_MAP[_d] = ord(_d)

IGNORED_SYSTEM_PACKAGES = {
    '',
    'com.google.android.apps.nexuslauncher',
    'com.android.launcher3',
    'com.android.systemui',
    'com.android.settings',
    'com.android.vending',
    'com.google.android.gms',
    'com.android.chrome',
    'com.android.documentsui',
}

KEY_LABELS = {
    'UP': '↑',
    'DOWN': '↓',
    'LEFT': '←',
    'RIGHT': '→',
    'SPACE': 'SPC',
    'ENTER': 'ENT',
    'SHIFT': 'SHF',
    'CTRL': 'CTL',
}


def _display_key(name):
    k = str(name or '?').upper()
    return KEY_LABELS.get(k, k)


def _keysym_to_vk_name(keysym):
    sym = str(keysym or '').upper()
    mapping = {
        'SPACE': 'SPACE',
        'TAB': 'TAB',
        'SHIFT_L': 'SHIFT',
        'SHIFT_R': 'SHIFT',
        'CONTROL_L': 'CTRL',
        'CONTROL_R': 'CTRL',
        'ALT_L': 'ALT',
        'ALT_R': 'ALT',
        'RETURN': 'ENTER',
        'UP': 'UP',
        'DOWN': 'DOWN',
        'LEFT': 'LEFT',
        'RIGHT': 'RIGHT',
    }
    if sym in mapping:
        return mapping[sym]
    if len(sym) == 1 and sym in VK_MAP:
        return sym
    return ''


def _swipe_target(item):
    tx = item.get('tx')
    ty = item.get('ty')
    if isinstance(tx, (int, float)) and isinstance(ty, (int, float)):
        return max(0.03, min(0.97, float(tx))), max(0.04, min(0.96, float(ty)))
    return min(0.96, float(item.get('x', 0.5)) + 0.08), max(0.04, float(item.get('y', 0.5)) - 0.08)


PRESETS = {
    'moba': {
        'wasd': {'x': 0.16, 'y': 0.75, 'radius': 0.10, 'up': 'W', 'down': 'S', 'left': 'A', 'right': 'D'},
        'keys': [
            {'id': 1, 'key': 'SPACE', 'label': 'Đánh', 'type': 'tap', 'x': 0.88, 'y': 0.80},
            {'id': 2, 'key': 'Q', 'label': 'Chiêu 1', 'type': 'tap', 'x': 0.76, 'y': 0.83},
            {'id': 3, 'key': 'E', 'label': 'Chiêu 2', 'type': 'tap', 'x': 0.80, 'y': 0.65},
            {'id': 4, 'key': 'R', 'label': 'Chiêu cuối', 'type': 'tap', 'x': 0.90, 'y': 0.56},
            {'id': 5, 'key': 'F', 'label': 'Bổ trợ', 'type': 'tap', 'x': 0.66, 'y': 0.84},
            {'id': 6, 'key': '1', 'label': 'Hồi máu', 'type': 'tap', 'x': 0.58, 'y': 0.84},
        ],
    },
    'fps': {
        'wasd': {'x': 0.16, 'y': 0.74, 'radius': 0.10, 'up': 'W', 'down': 'S', 'left': 'A', 'right': 'D'},
        'keys': [
            {'id': 1, 'key': 'SPACE', 'label': 'Nhảy', 'type': 'tap', 'x': 0.89, 'y': 0.78},
            {'id': 2, 'key': 'C', 'label': 'Ngồi', 'type': 'tap', 'x': 0.80, 'y': 0.84},
            {'id': 3, 'key': 'R', 'label': 'Nạp đạn', 'type': 'tap', 'x': 0.88, 'y': 0.58},
            {'id': 4, 'key': 'F', 'label': 'Nhặt đồ', 'type': 'tap', 'x': 0.68, 'y': 0.62},
            {'id': 5, 'key': 'TAB', 'label': 'Balo', 'type': 'tap', 'x': 0.14, 'y': 0.48},
        ],
    },
    'rpg': {
        'wasd': {'x': 0.16, 'y': 0.75, 'radius': 0.10, 'up': 'W', 'down': 'S', 'left': 'A', 'right': 'D'},
        'keys': [
            {'id': 1, 'key': 'SPACE', 'label': 'Đánh', 'type': 'tap', 'x': 0.88, 'y': 0.80},
            {'id': 2, 'key': '1', 'label': 'Skill 1', 'type': 'tap', 'x': 0.76, 'y': 0.82},
            {'id': 3, 'key': '2', 'label': 'Skill 2', 'type': 'tap', 'x': 0.80, 'y': 0.66},
            {'id': 4, 'key': '3', 'label': 'Skill 3', 'type': 'tap', 'x': 0.89, 'y': 0.57},
            {'id': 5, 'key': '4', 'label': 'Bơm máu', 'type': 'tap', 'x': 0.66, 'y': 0.84},
        ],
    },
}


def _safe_pkg_filename(pkg):
    cleaned = re.sub(r'[^A-Za-z0-9._-]+', '_', str(pkg or '').strip())
    return cleaned or '_default'


def _clone_preset(name):
    src = PRESETS.get(name, PRESETS['moba'])
    return {
        'wasd': dict(src['wasd']) if src.get('wasd') else None,
        'keys': [dict(k) for k in src.get('keys', [])],
        'opacity': 0.75,
    }


class KeymapStore:
    def __init__(self, data_dir):
        self.dir = Path(data_dir) / 'keymaps'
        self.dir.mkdir(parents=True, exist_ok=True)
        self._saved_cache = self._scan_saved()

    def _scan_saved(self):
        if not self.dir.is_dir():
            return set()
        return {p.stem for p in self.dir.glob('*.json') if p.stem != '_default'}

    def path_for(self, package_name):
        return self.dir / f'{_safe_pkg_filename(package_name)}.json'

    def has_profile(self, package_name):
        if not package_name or package_name in IGNORED_SYSTEM_PACKAGES:
            return False
        safe = _safe_pkg_filename(package_name)
        return safe in self._saved_cache or self.path_for(package_name).is_file()

    def load(self, package_name):
        p = self.path_for(package_name)
        if p.is_file():
            try:
                data = json.loads(p.read_text(encoding='utf-8'))
                if isinstance(data, dict):
                    data.setdefault('opacity', 0.75)
                    data.setdefault('keys', [])
                    return data
            except (OSError, ValueError):
                pass
        return None

    def save(self, package_name, profile):
        self.dir.mkdir(parents=True, exist_ok=True)
        p = self.path_for(package_name)
        p.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding='utf-8')
        safe = _safe_pkg_filename(package_name)
        if safe != '_default':
            self._saved_cache.add(safe)

    def list_saved_packages(self):
        return sorted(self._saved_cache)


class ConsoleTouchEngine:
    """Ultra-low-latency multi-touch injector via Android Emulator Console TCP (zero root)."""

    MAX_COORD = 32767

    def __init__(self, machine):
        self.machine = machine
        self.lock = threading.Lock()
        self.sock = None
        self.connected_port = None
        self.rotation = 0
        self.screen_w = 1080
        self.screen_h = 2400
        self.tracking_counter = 10
        self.active_slots = {}  # slot_id -> tracking_id

    def update_display_info(self, rotation, width, height):
        self.rotation = int(rotation) % 4
        if width > 0 and height > 0:
            self.screen_w = width
            self.screen_h = height

    def _read_auth_token(self):
        candidates = (
            Path.home() / '.emulator_console_auth_token',
            self.machine.avd_home.parent / '.emulator_console_auth_token',
        )
        for p in candidates:
            if p.is_file():
                with contextlib.suppress(OSError):
                    tok = p.read_text(encoding='utf-8').strip()
                    if tok:
                        return tok
        return ''

    def _ensure_connected(self):
        port = self.machine.port
        if not port or not self.machine.running:
            return False
        if self.sock is not None and self.connected_port == port:
            return True
        self.close()
        try:
            s = socket.create_connection(('127.0.0.1', int(port)), timeout=1.5)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            s.settimeout(0.8)
            with contextlib.suppress(socket.timeout):
                s.recv(4096)
            token = self._read_auth_token()
            if token:
                s.sendall(f'auth {token}\n'.encode('ascii'))
                with contextlib.suppress(socket.timeout):
                    resp = s.recv(4096).decode('utf-8', errors='replace')
                    if 'KO' in resp:
                        s.close()
                        return False
            s.settimeout(0.25)
            self.sock = s
            self.connected_port = port
            return True
        except OSError:
            return False

    def _send_cmd(self, line):
        if not self._ensure_connected():
            return False
        try:
            self.sock.sendall((line + '\n').encode('ascii'))
            # Drain quick OK response without blocking
            self.sock.setblocking(False)
            with contextlib.suppress(BlockingIOError, OSError):
                self.sock.recv(4096)
            self.sock.setblocking(True)
            self.sock.settimeout(0.25)
            return True
        except OSError:
            self.close()
            return False

    def _to_raw(self, nx, ny):
        nx = max(0.0, min(1.0, float(nx)))
        ny = max(0.0, min(1.0, float(ny)))
        r = self.rotation
        if r == 1:  # ROTATION_90 (landscape CCW)
            px, py = 1.0 - ny, nx
        elif r == 2:  # ROTATION_180
            px, py = 1.0 - nx, 1.0 - ny
        elif r == 3:  # ROTATION_270 (landscape CW)
            px, py = ny, 1.0 - nx
        else:
            px, py = nx, ny
        return int(round(px * self.MAX_COORD)), int(round(py * self.MAX_COORD))

    def touch_down(self, slot, nx, ny):
        with self.lock:
            rx, ry = self._to_raw(nx, ny)
            self.tracking_counter = (self.tracking_counter + 1) % 30000 + 1
            tid = self.tracking_counter
            first_finger = len(self.active_slots) == 0
            self.active_slots[slot] = tid
            parts = [
                f'EV_ABS:ABS_MT_SLOT:{slot}',
                f'EV_ABS:ABS_MT_TRACKING_ID:{tid}',
                f'EV_ABS:ABS_MT_POSITION_X:{rx}',
                f'EV_ABS:ABS_MT_POSITION_Y:{ry}',
                'EV_ABS:ABS_MT_PRESSURE:50',
            ]
            if first_finger:
                parts.append('EV_KEY:BTN_TOUCH:1')
            parts.append('EV_SYN:SYN_REPORT:0')
            cmd = 'event send ' + ' '.join(parts)
            if not self._send_cmd(cmd):
                self._adb_fallback('DOWN', nx, ny)

    def touch_move(self, slot, nx, ny):
        with self.lock:
            if slot not in self.active_slots:
                return
            rx, ry = self._to_raw(nx, ny)
            cmd = (
                f'event send EV_ABS:ABS_MT_SLOT:{slot} '
                f'EV_ABS:ABS_MT_POSITION_X:{rx} '
                f'EV_ABS:ABS_MT_POSITION_Y:{ry} '
                f'EV_SYN:SYN_REPORT:0'
            )
            self._send_cmd(cmd)

    def touch_up(self, slot):
        with self.lock:
            if slot not in self.active_slots:
                return
            self.active_slots.pop(slot, None)
            parts = [
                f'EV_ABS:ABS_MT_SLOT:{slot}',
                'EV_ABS:ABS_MT_TRACKING_ID:-1',
            ]
            if not self.active_slots:
                parts.append('EV_KEY:BTN_TOUCH:0')
            parts.append('EV_SYN:SYN_REPORT:0')
            cmd = 'event send ' + ' '.join(parts)
            self._send_cmd(cmd)

    def swipe(self, slot, x1, y1, x2, y2, steps=6, duration=0.09):
        def _run():
            self.touch_down(slot, x1, y1)
            dt = duration / max(1, steps)
            for i in range(1, steps + 1):
                time.sleep(dt)
                t = i / steps
                self.touch_move(slot, x1 + (x2 - x1) * t, y1 + (y2 - y1) * t)
            time.sleep(0.015)
            self.touch_up(slot)

        threading.Thread(target=_run, daemon=True).start()

    def release_all(self):
        with self.lock:
            slots = list(self.active_slots.keys())
        for s in slots:
            self.touch_up(s)

    def _adb_fallback(self, action, nx, ny):
        if not self.machine.serial:
            return
        px = int(round(nx * self.screen_w))
        py = int(round(ny * self.screen_h))
        threading.Thread(
            target=lambda: self.machine.run(
                [self.machine.adb, '-s', self.machine.serial, 'shell', 'input', 'motionevent', action, str(px), str(py)],
                2,
            ),
            daemon=True,
        ).start()

    def close(self):
        if self.sock is not None:
            with contextlib.suppress(OSError):
                self.sock.close()
            self.sock = None
            self.connected_port = None


def _emulator_screen_rect(hwnd):
    """Return visible Android display rectangle (x, y, w, h) inside the Emulator window."""
    if not IS_WINDOWS or not hwnd or not USER32.IsWindow(hwnd) or not USER32.IsWindowVisible(hwnd):
        return None
    if USER32.IsIconic(hwnd):
        return None
    crect = wintypes.RECT()
    if not USER32.GetClientRect(hwnd, ctypes.byref(crect)):
        return None
    pt = wintypes.POINT(0, 0)
    if not USER32.ClientToScreen(hwnd, ctypes.byref(pt)):
        return None
    w = int(crect.right - crect.left)
    h = int(crect.bottom - crect.top)
    if w < 120 or h < 120:
        return None
    return pt.x, pt.y, w, h


def _key_down_win(vk):
    if not IS_WINDOWS or not vk:
        return False
    return bool(USER32.GetAsyncKeyState(vk) & 0x8000)


class MachineKeymapSession:
    """Manages per-game auto-detection, live keyboard-to-touch runtime, and visual overlay editor."""

    CHROMA_KEY = '#010203'

    def __init__(self, machine, store):
        self.machine = machine
        self.store = store
        self.touch = ConsoleTouchEngine(machine)
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.active_package = ''
        self.profile = None  # dict or None when no keymap active
        self.manual_enabled = True
        self.show_badges = True
        self.editing = False
        self.edit_grace_until = 0.0
        self.open_editor_requested = False
        self.close_overlay_requested = False
        self.status_message = ''

        # Runtime key states
        self._wasd_active = False
        self._wasd_vec = (0.0, 0.0)
        self._key_slots = {}  # key_id -> slot
        self._next_slot = 1
        self._edge_prev = {}  # special hotkeys edge detect

        # Overlay thread
        self._overlay_thread = None
        self._overlay_running = False

        # Start lightweight runtime + foreground watcher threads
        threading.Thread(target=self._watcher_loop, daemon=True).start()
        threading.Thread(target=self._input_loop, daemon=True).start()

    def open_editor(self):
        with self.lock:
            if not IS_WINDOWS or tk is None:
                return False, 'Tính năng Cài phím ảo hiện mới hỗ trợ trên Windows (đang phát triển cho macOS/Linux).'
            if self.machine.is_tv:
                return False, 'Android TV / Google TV dùng phím mũi tên D-Pad, không cần cài phím cảm ứng.'
            if not self.machine.running:
                return False, 'Hãy khởi động máy ảo trước khi mở giao diện cài phím.'
            if self.profile is None:
                pkg = self.active_package
                loaded = self.store.load(pkg) if pkg else None
                self.profile = loaded or _clone_preset('moba')
            self.editing = True
            self.edit_grace_until = time.monotonic() + 2.5
            self.manual_enabled = True
            self.show_badges = True
            self.open_editor_requested = True
            if IS_WINDOWS:
                hwnd = self.machine.window_handle()
                if hwnd:
                    with contextlib.suppress(Exception):
                        if USER32.IsIconic(hwnd):
                            USER32.ShowWindow(hwnd, 9)  # SW_RESTORE
                        USER32.SetForegroundWindow(hwnd)
            self._ensure_overlay_thread()
        return True, 'Đã mở lớp phủ cài phím trực tiếp trên cửa sổ máy ảo!'

    def toggle_enabled(self):
        with self.lock:
            self.manual_enabled = not self.manual_enabled
            if not self.manual_enabled:
                self.touch.release_all()
                self._wasd_active = False
                self._key_slots.clear()
        return self.manual_enabled

    def get_summary(self):
        with self.lock:
            has_prof = self.profile is not None
            return {
                'active': bool(has_prof and self.manual_enabled and not self.editing),
                'editing': self.editing,
                'package': self.active_package,
                'has_profile': has_prof,
                'saved_count': len(self.store.list_saved_packages()),
                'show_badges': self.show_badges,
            }

    def _ensure_overlay_thread(self):
        if not IS_WINDOWS or tk is None:
            return
        if self._overlay_running:
            return
        self._overlay_running = True
        _OVERLAY_HOST.attach(self)

    def _watcher_loop(self):
        while not self.stop_event.wait(1.4):
            if not self.machine.running or not self.machine.booted:
                self.touch.release_all()
                continue
            pkg, rot, w, h = self.machine.get_foreground_info()
            self.touch.update_display_info(rot, w, h)
            with self.lock:
                if pkg != self.active_package:
                    self.active_package = pkg
                    if not self.editing:
                        if self.store.has_profile(pkg):
                            self.profile = self.store.load(pkg)
                            self.touch.release_all()
                            self._wasd_active = False
                            self._key_slots.clear()
                            self._ensure_overlay_thread()
                        elif pkg in IGNORED_SYSTEM_PACKAGES:
                            # Auto-disable when returning to Home / Launcher / Chrome / Play Store
                            self.profile = None
                            self.touch.release_all()
                            self._wasd_active = False
                            self._key_slots.clear()

    def _edge_pressed(self, name):
        vk = VK_MAP.get(name, 0)
        now = _key_down_win(vk)
        prev = self._edge_prev.get(name, False)
        self._edge_prev[name] = now
        return now and not prev

    def _input_loop(self):
        while not self.stop_event.is_set():
            if not IS_WINDOWS or not self.machine.running:
                time.sleep(0.15)
                continue
            hwnd = self.machine.window_handle()
            fg = USER32.GetForegroundWindow() if hwnd else 0
            focused = bool(hwnd and fg == hwnd)

            if focused:
                if self._edge_pressed('F1'):
                    self.toggle_enabled()
                if self._edge_pressed('F2'):
                    with self.lock:
                        self.show_badges = not self.show_badges
                if self._edge_pressed('F11'):
                    with self.lock:
                        if self.editing:
                            self.editing = False
                        else:
                            self.open_editor()

            with self.lock:
                prof = self.profile
                enabled = self.manual_enabled and not self.editing and prof is not None

            if not focused or not enabled:
                if self._wasd_active or self._key_slots:
                    self.touch.release_all()
                    self._wasd_active = False
                    self._wasd_vec = (0.0, 0.0)
                    self._key_slots.clear()
                time.sleep(0.04)
                continue

            # Process 4-way movement joystick (slot 0, supports custom keys e.g. WASD or Arrows)
            wasd = prof.get('wasd')
            if wasd:
                k_left = VK_MAP.get(str(wasd.get('left', 'A')).upper(), 0)
                k_right = VK_MAP.get(str(wasd.get('right', 'D')).upper(), 0)
                k_up = VK_MAP.get(str(wasd.get('up', 'W')).upper(), 0)
                k_down = VK_MAP.get(str(wasd.get('down', 'S')).upper(), 0)
                dx = (-1.0 if _key_down_win(k_left) else 0.0) + (1.0 if _key_down_win(k_right) else 0.0)
                dy = (-1.0 if _key_down_win(k_up) else 0.0) + (1.0 if _key_down_win(k_down) else 0.0)
                if dx != 0.0 or dy != 0.0:
                    length = math.hypot(dx, dy)
                    nx = wasd['x'] + (dx / length) * wasd.get('radius', 0.10)
                    ny = wasd['y'] + (dy / length) * wasd.get('radius', 0.10)
                    if not self._wasd_active:
                        self.touch.touch_down(0, wasd['x'], wasd['y'])
                        time.sleep(0.012)
                        self.touch.touch_move(0, nx, ny)
                        self._wasd_active = True
                        self._wasd_vec = (dx, dy)
                    elif (dx, dy) != self._wasd_vec:
                        self.touch.touch_move(0, nx, ny)
                        self._wasd_vec = (dx, dy)
                elif self._wasd_active:
                    self.touch.touch_up(0)
                    self._wasd_active = False
                    self._wasd_vec = (0.0, 0.0)

            # Process Tap & Directional Swipe keys (slots 1..9)
            for item in prof.get('keys', []):
                kname = str(item.get('key', '')).upper()
                vk = VK_MAP.get(kname, 0)
                if not vk:
                    continue
                kid = item['id']
                is_down = _key_down_win(vk)
                was_down = kid in self._key_slots
                if is_down and not was_down:
                    slot = self._alloc_slot()
                    self._key_slots[kid] = slot
                    if item.get('type') == 'swipe':
                        tx, ty = _swipe_target(item)
                        self.touch.swipe(slot, item['x'], item['y'], tx, ty)
                    else:
                        self.touch.touch_down(slot, item['x'], item['y'])
                elif not is_down and was_down:
                    slot = self._key_slots.pop(kid)
                    if item.get('type') != 'swipe':
                        self.touch.touch_up(slot)

            time.sleep(0.008)  # ~120 Hz polling (< 5 ms latency)

    def _alloc_slot(self):
        used = set(self._key_slots.values())
        for s in range(1, 10):
            if s not in used:
                return s
        self._next_slot = (self._next_slot % 9) + 1
        return self._next_slot

    def _apply_click_through(self, root, click_through):
        if not IS_WINDOWS:
            return
        with contextlib.suppress(Exception):
            hwnd = USER32.GetParent(root.winfo_id()) or root.winfo_id()
            style = USER32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            if click_through:
                style = style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
            else:
                style = (style | WS_EX_LAYERED | WS_EX_TOOLWINDOW) & ~(WS_EX_TRANSPARENT | WS_EX_NOACTIVATE)
            USER32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)

    def _build_overlay_window(self, master):
        """Build a Toplevel overlay window inside the single shared Tk thread (prevents tcl86t.dll crashes)."""
        win = tk.Toplevel(master)
        win.overrideredirect(True)
        win.attributes('-topmost', True)
        win.configure(bg=self.CHROMA_KEY)
        win.attributes('-transparentcolor', self.CHROMA_KEY)

        canvas = tk.Canvas(win, bg=self.CHROMA_KEY, highlightthickness=0, bd=0)
        canvas.pack(fill='both', expand=True)

        # Top Liquid Glass Editor Toolbar (visible ONLY in Edit Mode)
        toolbar = tk.Frame(win, bg='#0f1c33', highlightbackground='#38bdf8', highlightthickness=1)
        pkg_lbl = tk.Label(toolbar, text='Cài phím chơi game', bg='#0f1c33', fg='#7dd3fc', font=('Segoe UI', 9, 'bold'))
        pkg_lbl.pack(side='left', padx=(8, 6))

        # Contextual Setup Bar (appears right below toolbar when a key or joystick is selected)
        setup_bar = tk.Frame(win, bg='#0c182c', highlightbackground='#34d399', highlightthickness=1)

        state = {
            'selected': None,      # None | 'wasd' | key_id (int)
            'bind_dir': None,      # None | 'up' | 'down' | 'left' | 'right'
            'drag': None,          # None | ('wasd', None) | ('key', id) | ('swipe_end', id)
            'last_rect': None,
            'last_edit': None,
            'last_sig': None,
            'last_setup_sig': None,
            'closed': False,
        }

        btn_style = {
            'bg': '#1b3152', 'fg': '#f1f5f9', 'activebackground': '#0284c7', 'activeforeground': '#ffffff',
            'relief': 'flat', 'bd': 0, 'padx': 7, 'pady': 3, 'font': ('Segoe UI', 8, 'bold'), 'cursor': 'hand2',
        }
        sub_btn = {
            'bg': '#172b47', 'fg': '#e2e8f0', 'activebackground': '#0284c7', 'activeforeground': '#ffffff',
            'relief': 'flat', 'bd': 0, 'padx': 6, 'pady': 2, 'font': ('Segoe UI', 8, 'bold'), 'cursor': 'hand2',
        }

        def find_selected_key():
            if not self.profile or not isinstance(state['selected'], int):
                return None
            for item in self.profile.get('keys', []):
                if item['id'] == state['selected']:
                    return item
            return None

        def add_tap():
            with self.lock:
                if not self.profile:
                    self.profile = _clone_preset('moba')
                keys = self.profile.setdefault('keys', [])
                nid = max((k['id'] for k in keys), default=0) + 1
                keys.append({'id': nid, 'key': 'G', 'label': 'Chạm', 'type': 'tap', 'x': 0.50, 'y': 0.50})
                state['selected'] = nid
                state['bind_dir'] = None
            redraw(force=True)

        def add_swipe():
            with self.lock:
                if not self.profile:
                    self.profile = _clone_preset('moba')
                keys = self.profile.setdefault('keys', [])
                nid = max((k['id'] for k in keys), default=0) + 1
                keys.append({'id': nid, 'key': 'A', 'label': 'Vuốt ←', 'type': 'swipe', 'x': 0.54, 'y': 0.50, 'tx': 0.34, 'ty': 0.50})
                state['selected'] = nid
                state['bind_dir'] = None
            redraw(force=True)

        def toggle_wasd():
            with self.lock:
                if not self.profile:
                    self.profile = _clone_preset('moba')
                if self.profile.get('wasd'):
                    self.profile['wasd'] = None
                    if state['selected'] == 'wasd':
                        state['selected'] = None
                        state['bind_dir'] = None
                else:
                    self.profile['wasd'] = {'x': 0.16, 'y': 0.75, 'radius': 0.10, 'up': 'W', 'down': 'S', 'left': 'A', 'right': 'D'}
                    state['selected'] = 'wasd'
                    state['bind_dir'] = None
            redraw(force=True)

        def apply_preset(name):
            with self.lock:
                self.profile = _clone_preset(name)
                state['selected'] = 'wasd' if self.profile.get('wasd') else None
                state['bind_dir'] = None
            redraw(force=True)

        def save_and_play():
            with self.lock:
                pkg = self.active_package or '_default'
                if self.profile:
                    self.store.save(pkg, self.profile)
                self.editing = False
                self.manual_enabled = True
                state['selected'] = None
                state['bind_dir'] = None
            redraw(force=True)

        def close_editor():
            with self.lock:
                self.editing = False
                state['selected'] = None
                state['bind_dir'] = None
            redraw(force=True)

        def delete_selected():
            with self.lock:
                if not self.profile:
                    return
                if state['selected'] == 'wasd':
                    self.profile['wasd'] = None
                elif isinstance(state['selected'], int):
                    self.profile['keys'] = [k for k in self.profile.get('keys', []) if k['id'] != state['selected']]
                state['selected'] = None
                state['bind_dir'] = None
            redraw(force=True)

        def set_wasd_preset(up, left, down, right):
            with self.lock:
                if self.profile and self.profile.get('wasd'):
                    self.profile['wasd'].update({'up': up, 'left': left, 'down': down, 'right': right})
                    state['bind_dir'] = None
            redraw(force=True)

        def adjust_wasd_radius(delta):
            with self.lock:
                if self.profile and self.profile.get('wasd'):
                    cur = float(self.profile['wasd'].get('radius', 0.10))
                    self.profile['wasd']['radius'] = round(max(0.06, min(0.18, cur + delta)), 3)
            redraw(force=True)

        def set_key_action(action):
            with self.lock:
                item = find_selected_key()
                if not item:
                    return
                x, y = float(item['x']), float(item['y'])
                if action == 'tap':
                    item['type'] = 'tap'
                    item.pop('tx', None)
                    item.pop('ty', None)
                    if str(item.get('label', '')).startswith('Vuốt'):
                        item['label'] = 'Chạm'
                else:
                    item['type'] = 'swipe'
                    offsets = {
                        'left': (-0.18, 0.0, 'Vuốt ←'),
                        'right': (0.18, 0.0, 'Vuốt →'),
                        'up': (0.0, -0.16, 'Vuốt ↑'),
                        'down': (0.0, 0.16, 'Vuốt ↓'),
                    }
                    dx, dy, lbl = offsets[action]
                    item['tx'] = round(max(0.04, min(0.96, x + dx)), 4)
                    item['ty'] = round(max(0.06, min(0.94, y + dy)), 4)
                    item['label'] = lbl
            redraw(force=True)

        def refresh_setup_bar():
            with self.lock:
                editing = self.editing
                sel = state['selected']
                bdir = state['bind_dir']
                wasd = (self.profile or {}).get('wasd') if sel == 'wasd' else None
                item = find_selected_key()
            sig = (editing, sel, bdir, json.dumps(wasd, sort_keys=True) if wasd else '', json.dumps(item, sort_keys=True) if item else '')
            if sig == state['last_setup_sig']:
                return
            state['last_setup_sig'] = sig
            for child in setup_bar.winfo_children():
                child.destroy()
            if not editing or (wasd is None and item is None):
                setup_bar.place_forget()
                return

            if wasd is not None:
                tk.Label(setup_bar, text='Di chuyển 4 hướng:', bg='#0c182c', fg='#6ee7b7', font=('Segoe UI', 8, 'bold')).pack(side='left', padx=(8, 4), pady=4)
                for dkey, dlabel in (('up', 'Lên'), ('left', 'Trái'), ('down', 'Xuống'), ('right', 'Phải')):
                    val = _display_key(wasd.get(dkey, {'up': 'W', 'left': 'A', 'down': 'S', 'right': 'D'}[dkey]))
                    is_wait = bdir == dkey
                    txt = f'{dlabel}: [Nhấn phím…]' if is_wait else f'{dlabel}: [{val}]'
                    bg = '#0284c7' if is_wait else '#172b47'
                    tk.Button(
                        setup_bar, text=txt, bg=bg, fg='#ffffff', activebackground='#0ea5e9', activeforeground='#ffffff',
                        relief='flat', bd=0, padx=6, pady=2, font=('Segoe UI', 8, 'bold'), cursor='hand2',
                        command=lambda dk=dkey: _select_wasd_dir(dk),
                    ).pack(side='left', padx=2, pady=4)
                tk.Button(setup_bar, text='WASD', command=lambda: set_wasd_preset('W', 'A', 'S', 'D'), **sub_btn).pack(side='left', padx=(6, 2), pady=4)
                tk.Button(setup_bar, text='↑←↓→', command=lambda: set_wasd_preset('UP', 'LEFT', 'DOWN', 'RIGHT'), **sub_btn).pack(side='left', padx=2, pady=4)
                tk.Button(setup_bar, text='Cỡ -', command=lambda: adjust_wasd_radius(-0.02), **sub_btn).pack(side='left', padx=(6, 1), pady=4)
                tk.Button(setup_bar, text='+', command=lambda: adjust_wasd_radius(0.02), **sub_btn).pack(side='left', padx=(1, 4), pady=4)
                tk.Button(setup_bar, text='✕ Xóa', command=delete_selected, bg='#7f1d1d', fg='#fecaca', activebackground='#b91c1c', activeforeground='#ffffff', relief='flat', bd=0, padx=6, pady=2, font=('Segoe UI', 8, 'bold'), cursor='hand2').pack(side='left', padx=(2, 8), pady=4)
            elif item is not None:
                kdisp = _display_key(item.get('key', '?'))
                tk.Label(setup_bar, text=f'Phím: [{kdisp}] (gõ phím bất kỳ để đổi)', bg='#0c182c', fg='#7dd3fc', font=('Segoe UI', 8, 'bold')).pack(side='left', padx=(8, 6), pady=4)
                is_tap = item.get('type') != 'swipe'
                tk.Button(setup_bar, text='Chạm', bg='#0284c7' if is_tap else '#172b47', fg='#ffffff', relief='flat', bd=0, padx=6, pady=2, font=('Segoe UI', 8, 'bold'), cursor='hand2', command=lambda: set_key_action('tap')).pack(side='left', padx=2, pady=4)
                for act, lbl in (('left', '← Vuốt Trái'), ('right', '→ Phải'), ('up', '↑ Lên'), ('down', '↓ Xuống')):
                    tk.Button(setup_bar, text=lbl, command=lambda a=act: set_key_action(a), **sub_btn).pack(side='left', padx=2, pady=4)
                tk.Button(setup_bar, text='✕ Xóa', command=delete_selected, bg='#7f1d1d', fg='#fecaca', activebackground='#b91c1c', activeforeground='#ffffff', relief='flat', bd=0, padx=6, pady=2, font=('Segoe UI', 8, 'bold'), cursor='hand2').pack(side='left', padx=(6, 8), pady=4)

            setup_bar.place(relx=0.5, y=42, anchor='n')

        def _select_wasd_dir(dkey):
            state['bind_dir'] = dkey
            refresh_setup_bar()
            win.focus_force()

        tk.Button(toolbar, text='+ Chạm', command=add_tap, **btn_style).pack(side='left', padx=2, pady=4)
        tk.Button(toolbar, text='+ Vuốt', command=add_swipe, **btn_style).pack(side='left', padx=2, pady=4)
        tk.Button(toolbar, text='Di chuyển', command=toggle_wasd, **btn_style).pack(side='left', padx=2, pady=4)
        tk.Button(toolbar, text='MOBA', command=lambda: apply_preset('moba'), **btn_style).pack(side='left', padx=2, pady=4)
        tk.Button(toolbar, text='FPS', command=lambda: apply_preset('fps'), **btn_style).pack(side='left', padx=2, pady=4)
        tk.Button(toolbar, text='RPG', command=lambda: apply_preset('rpg'), **btn_style).pack(side='left', padx=2, pady=4)
        tk.Button(
            toolbar, text='✓ Lưu & Chơi', command=save_and_play,
            bg='#0284c7', fg='#ffffff', activebackground='#0ea5e9', activeforeground='#ffffff',
            relief='flat', bd=0, padx=9, pady=3, font=('Segoe UI', 8, 'bold'), cursor='hand2',
        ).pack(side='left', padx=(6, 2), pady=4)
        tk.Button(toolbar, text='✕', command=close_editor, **btn_style).pack(side='left', padx=(2, 6), pady=4)

        def on_canvas_down(event):
            if not self.editing or not self.profile:
                return
            w = max(1, canvas.winfo_width())
            h = max(1, canvas.winfo_height())
            # Check swipe arrow endpoints first so user can drag swipe target cleanly
            for item in reversed(self.profile.get('keys', [])):
                if item.get('type') == 'swipe':
                    tx, ty = _swipe_target(item)
                    if math.hypot(event.x - tx * w, event.y - ty * h) <= 18:
                        state['selected'] = item['id']
                        state['bind_dir'] = None
                        state['drag'] = ('swipe_end', item['id'])
                        redraw(force=True)
                        return
            # Check key circles
            for item in reversed(self.profile.get('keys', [])):
                cx, cy = item['x'] * w, item['y'] * h
                if math.hypot(event.x - cx, event.y - cy) <= 26:
                    state['selected'] = item['id']
                    state['bind_dir'] = None
                    state['drag'] = ('key', item['id'])
                    redraw(force=True)
                    return
            # Check 4-way movement joystick
            wasd = self.profile.get('wasd')
            if wasd:
                cx, cy = wasd['x'] * w, wasd['y'] * h
                if math.hypot(event.x - cx, event.y - cy) <= 58:
                    state['selected'] = 'wasd'
                    state['bind_dir'] = None
                    state['drag'] = ('wasd', None)
                    redraw(force=True)
                    return
            state['selected'] = None
            state['bind_dir'] = None
            state['drag'] = None
            redraw(force=True)

        def on_canvas_drag(event):
            if not self.editing or not state['drag'] or not self.profile:
                return
            w = max(1, canvas.winfo_width())
            h = max(1, canvas.winfo_height())
            nx = max(0.04, min(0.96, event.x / w))
            ny = max(0.08, min(0.94, event.y / h))
            kind, target = state['drag']
            if kind == 'wasd' and self.profile.get('wasd'):
                self.profile['wasd']['x'] = round(nx, 4)
                self.profile['wasd']['y'] = round(ny, 4)
            elif kind == 'key':
                for item in self.profile.get('keys', []):
                    if item['id'] == target:
                        if item.get('type') == 'swipe':
                            tx, ty = _swipe_target(item)
                            dx, dy = tx - float(item['x']), ty - float(item['y'])
                            item['tx'] = round(max(0.04, min(0.96, nx + dx)), 4)
                            item['ty'] = round(max(0.06, min(0.94, ny + dy)), 4)
                        item['x'] = round(nx, 4)
                        item['y'] = round(ny, 4)
                        break
            elif kind == 'swipe_end':
                for item in self.profile.get('keys', []):
                    if item['id'] == target:
                        item['tx'] = round(nx, 4)
                        item['ty'] = round(ny, 4)
                        break
            redraw(force=True)

        def on_canvas_up(_event):
            state['drag'] = None

        def on_canvas_right_click(event):
            if not self.editing or not self.profile:
                return
            w = max(1, canvas.winfo_width())
            h = max(1, canvas.winfo_height())
            for item in reversed(self.profile.get('keys', [])):
                if math.hypot(event.x - item['x'] * w, event.y - item['y'] * h) <= 26:
                    self.profile['keys'] = [k for k in self.profile['keys'] if k['id'] != item['id']]
                    if state['selected'] == item['id']:
                        state['selected'] = None
                    redraw(force=True)
                    return

        def on_key_press(event):
            if not self.editing or not self.profile:
                return
            sym = (event.keysym or '').upper()
            if sym == 'ESCAPE':
                if state['bind_dir']:
                    state['bind_dir'] = None
                    refresh_setup_bar()
                else:
                    close_editor()
                return
            if not state['selected']:
                return
            if sym in ('DELETE', 'BACKSPACE') and not state['bind_dir']:
                delete_selected()
                return
            kname = _keysym_to_vk_name(event.keysym)
            if not kname:
                return
            if state['selected'] == 'wasd' and state['bind_dir'] and self.profile.get('wasd'):
                self.profile['wasd'][state['bind_dir']] = kname
                state['bind_dir'] = None
                redraw(force=True)
                return
            if isinstance(state['selected'], int):
                for item in self.profile.get('keys', []):
                    if item['id'] == state['selected']:
                        item['key'] = kname
                        break
                redraw(force=True)

        canvas.bind('<Button-1>', on_canvas_down)
        canvas.bind('<B1-Motion>', on_canvas_drag)
        canvas.bind('<ButtonRelease-1>', on_canvas_up)
        canvas.bind('<Button-3>', on_canvas_right_click)
        win.bind('<Key>', on_key_press)

        def redraw(force=False):
            with self.lock:
                prof = self.profile
                editing = self.editing
                show = self.show_badges and (editing or (prof is not None and self.manual_enabled))
                sel = state['selected']
                bdir = state['bind_dir']
                w = canvas.winfo_width()
                h = canvas.winfo_height()
                sig = (show, editing, sel, bdir, w, h, json.dumps(prof, sort_keys=True) if prof else '')
            refresh_setup_bar()
            if not force and sig == state['last_sig']:
                return
            state['last_sig'] = sig
            canvas.delete('all')
            if not show or not prof or w < 80 or h < 80:
                return
            if editing:
                canvas.create_rectangle(2, 2, w - 2, h - 2, outline='#22d3ee', width=2)
                canvas.create_text(
                    w / 2, h - 18,
                    text='Bấm vào nút để setup phím & hướng vuốt · Kéo thả vị trí · F1 tạm dừng khi chat · F2 ẩn/hiện',
                    fill='#bae6fd', font=('Segoe UI', 9, 'bold'),
                )
            wasd = prof.get('wasd')
            if wasd:
                cx, cy = wasd['x'] * w, wasd['y'] * h
                rad = max(36, min(88, int(round(float(wasd.get('radius', 0.10)) * 520))))
                outline = '#34d399' if sel == 'wasd' else '#7dd3fc'
                canvas.create_oval(cx - rad, cy - rad, cx + rad, cy + rad, fill='#0c1b33', outline=outline, width=2.4 if sel == 'wasd' else 1.8)
                canvas.create_oval(cx - 13, cy - 13, cx + 13, cy + 13, fill='#0284c7', outline='#e0f2fe', width=1.5)
                off = max(24, rad - 16)
                dirs = (
                    (_display_key(wasd.get('up', 'W')), 0, -off),
                    (_display_key(wasd.get('down', 'S')), 0, off),
                    (_display_key(wasd.get('left', 'A')), -off, 0),
                    (_display_key(wasd.get('right', 'D')), off, 0),
                )
                for lbl, ox, oy in dirs:
                    canvas.create_text(cx + ox, cy + oy, text=lbl, fill='#ffffff', font=('Segoe UI', 9, 'bold'))
            for item in prof.get('keys', []):
                cx, cy = item['x'] * w, item['y'] * h
                r = 22
                is_sel = sel == item['id']
                is_swipe = item.get('type') == 'swipe'
                if is_swipe:
                    tx, ty = _swipe_target(item)
                    ex, ey = tx * w, ty * h
                    canvas.create_line(
                        cx, cy, ex, ey,
                        fill='#34d399' if is_sel else '#c084fc',
                        width=3 if is_sel else 2.2,
                        arrow=tk.LAST,
                        arrowshape=(11, 13, 5),
                    )
                    if editing:
                        canvas.create_oval(ex - 7, ey - 7, ex + 7, ey + 7, fill='#a855f7', outline='#f5d0fe', width=1.5)
                outline = '#34d399' if is_sel else ('#c084fc' if is_swipe else '#7dd3fc')
                dash = (4, 3) if is_swipe else None
                canvas.create_oval(
                    cx - r, cy - r, cx + r, cy + r,
                    fill='#102342', outline=outline, width=2.6 if is_sel else 1.8, dash=dash,
                )
                canvas.create_text(cx, cy - 3, text=_display_key(item.get('key', '?')), fill='#ffffff', font=('Segoe UI', 9, 'bold'))
                if item.get('label'):
                    canvas.create_text(cx, cy + 10, text=str(item['label'])[:8], fill='#7dd3fc', font=('Segoe UI', 7))

        def cleanup():
            if not state['closed']:
                state['closed'] = True
                self._overlay_running = False
                with contextlib.suppress(Exception):
                    win.destroy()

        def tick_overlay():
            if state['closed'] or self.stop_event.is_set() or not self.machine.running:
                cleanup()
                return
            hwnd = self.machine.window_handle()
            rect = _emulator_screen_rect(hwnd) if hwnd else None
            ov_hwnd = 0
            if IS_WINDOWS:
                with contextlib.suppress(Exception):
                    ov_hwnd = USER32.GetParent(win.winfo_id()) or win.winfo_id()
            fg = USER32.GetForegroundWindow() if IS_WINDOWS else 0
            with self.lock:
                editing = self.editing
                prof = self.profile
                in_grace = time.monotonic() < self.edit_grace_until
                is_focused = (not IS_WINDOWS) or (fg in (hwnd, ov_hwnd)) or (editing and in_grace)
                visible = (
                    rect is not None
                    and is_focused
                    and (editing or (prof is not None and self.manual_enabled and self.show_badges))
                )
                pkg = self.active_package or 'Mặc định'
            if not visible:
                if win.state() != 'withdrawn':
                    win.withdraw()
                win.after(120, tick_overlay)
                return

            x, y, w, h = rect
            if win.state() == 'withdrawn':
                win.deiconify()
            if state['last_rect'] != rect:
                win.geometry(f'{w}x{h}+{x}+{y}')
                state['last_rect'] = rect
            if state['last_edit'] != editing:
                self._apply_click_through(win, click_through=not editing)
                win.attributes('-alpha', 0.92 if editing else float((prof or {}).get('opacity', 0.75)))
                if editing:
                    pkg_lbl.configure(text=f'⌨ {pkg[-26:]}')
                    toolbar.place(relx=0.5, y=6, anchor='n')
                    win.focus_force()
                else:
                    toolbar.place_forget()
                    setup_bar.place_forget()
                state['last_edit'] = editing
            redraw(force=False)
            win.after(60, tick_overlay)

        win.after(50, tick_overlay)
        return cleanup

    def stop(self):
        self.stop_event.set()
        self.touch.release_all()
        self.touch.close()
        _OVERLAY_HOST.detach(self)


class _TkOverlayHost:
    """Single dedicated Tk thread owning one hidden root and Toplevel overlays for all machines.
    Eliminates tcl86t.dll multi-thread crashes (0x80000003) when using Keymapper across multiple VMs.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._queue = queue.Queue()
        self._started = False
        self._thread = None
        self._cleanups = {}

    def _ensure_started(self):
        if not IS_WINDOWS or tk is None:
            return False
        with self._lock:
            if not self._started:
                self._started = True
                self._thread = threading.Thread(target=self._run_loop, daemon=True)
                self._thread.start()
            return True

    def attach(self, session):
        if self._ensure_started():
            self._queue.put(('attach', session))

    def detach(self, session):
        if self._started:
            self._queue.put(('detach', session))

    def shutdown(self):
        with self._lock:
            t = self._thread
            started = self._started
        if started:
            self._queue.put(('quit', None))
            if t is not None and t is not threading.current_thread():
                t.join(timeout=1.5)

    def _run_loop(self):
        root = None
        try:
            root = tk.Tk()
            root.withdraw()

            def pump():
                while True:
                    try:
                        cmd, sess = self._queue.get_nowait()
                    except queue.Empty:
                        break
                    if cmd == 'quit':
                        for cb in list(self._cleanups.values()):
                            with contextlib.suppress(Exception):
                                cb()
                        self._cleanups.clear()
                        gc.collect()
                        with contextlib.suppress(Exception):
                            root.quit()
                        return
                    sid = id(sess)
                    if cmd == 'attach':
                        old = self._cleanups.pop(sid, None)
                        if old:
                            with contextlib.suppress(Exception):
                                old()
                        if not sess.stop_event.is_set() and sess.machine.running:
                            with contextlib.suppress(Exception):
                                self._cleanups[sid] = sess._build_overlay_window(root)
                    elif cmd == 'detach':
                        cb = self._cleanups.pop(sid, None)
                        if cb:
                            with contextlib.suppress(Exception):
                                cb()
                root.after(40, pump)

            root.after(20, pump)
            root.mainloop()
        finally:
            self._cleanups.clear()
            if root is not None:
                with contextlib.suppress(Exception):
                    root.destroy()
                if getattr(tk, '_default_root', None) is root:
                    tk._default_root = None
                root = None
            gc.collect()
            with self._lock:
                self._started = False
                self._thread = None


_OVERLAY_HOST = _TkOverlayHost()


class KeymapManager:
    """Registry holding one KeymapSession per running Android machine."""

    def __init__(self, data_dir):
        self.store = KeymapStore(data_dir)
        self.sessions = {}
        self.lock = threading.Lock()

    def ensure_session(self, machine):
        with self.lock:
            sess = self.sessions.get(machine.index)
            if sess is None or sess.stop_event.is_set():
                sess = MachineKeymapSession(machine, self.store)
                self.sessions[machine.index] = sess
            return sess

    def open_editor(self, machine):
        sess = self.ensure_session(machine)
        return sess.open_editor()

    def get_summary(self, machine):
        with self.lock:
            sess = self.sessions.get(machine.index)
            if sess is None:
                return {'active': False, 'editing': False, 'package': '', 'has_profile': False, 'saved_count': len(self.store.list_saved_packages()), 'show_badges': True}
            return sess.get_summary()

    def stop_machine(self, index):
        with self.lock:
            sess = self.sessions.pop(index, None)
        if sess is not None:
            sess.stop()

    def stop_all(self):
        with self.lock:
            all_sess = list(self.sessions.values())
            self.sessions.clear()
        for sess in all_sess:
            sess.stop()
        _OVERLAY_HOST.shutdown()
