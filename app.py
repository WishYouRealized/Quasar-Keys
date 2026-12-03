"""Quasar Keys - lock your keyboard to a scale for Roblox piano (Windows).
Run:  pip install pywebview   then   python app.py      (or build.bat for a single .exe)
"""
import ctypes, json, os, queue, sys, threading, time
from ctypes import wintypes as W
import webview

HERE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
APPDATA = os.environ.get("APPDATA", HERE)
CFG = os.path.join(APPDATA, "QuasarKeys", "config.json")
OLD_CFG = os.path.join(APPDATA, "Modeboard", "config.json")   # settings from earlier builds

SCALES = {
    "Major": [0, 2, 4, 5, 7, 9, 11], "Natural minor": [0, 2, 3, 5, 7, 8, 10],
    "Harmonic minor": [0, 2, 3, 5, 7, 8, 11], "Phrygian dominant": [0, 1, 4, 5, 7, 8, 10],
    "Dorian": [0, 2, 3, 5, 7, 9, 10], "Phrygian": [0, 1, 3, 5, 7, 8, 10],
    "Lydian": [0, 2, 4, 6, 7, 9, 11], "Mixolydian": [0, 2, 4, 5, 7, 9, 10],
    "Double harmonic": [0, 1, 4, 5, 7, 8, 11], "Hungarian minor": [0, 2, 3, 6, 7, 8, 11],
    "Major pentatonic": [0, 2, 4, 7, 9], "Minor pentatonic": [0, 3, 5, 7, 10],
    "Blues": [0, 3, 5, 6, 7, 10], "Whole tone": [0, 2, 4, 6, 8, 10],
    "Chromatic": list(range(12)),
}

# Virtual Piano layout: 61 keys, C2 (MIDI 36) to C7 (MIDI 96)
PHYS = "1234567890qwertyuiopasdfghjklzxcvbnm"
WHITE, BLACK = PHYS, "!@$%^*(QWETYIOPSDGHJLZCVB"
SHIFTED = dict(zip("!@$%^*(", "1245689"))
VP, _w, _b = {}, 0, 0
for _m in range(36, 97):
    if _m % 12 in (0, 2, 4, 5, 7, 9, 11):
        VP[_m] = WHITE[_w]; _w += 1
    else:
        VP[_m] = BLACK[_b]; _b += 1


def vp_key(ch):
    if ch in SHIFTED: return ord(SHIFTED[ch].upper()), True
    return ord(ch.upper()), ch.isupper()


def fold(n):
    """Wrap a note back into the Virtual Piano range (C2-C7) by whole octaves, keeping its pitch name."""
    while n > 96: n -= 12
    while n < 36: n += 12
    return n


# ---------- Win32 ----------
u = ctypes.WinDLL("user32", use_last_error=True)
k = ctypes.WinDLL("kernel32", use_last_error=True)
class KB(ctypes.Structure):
    _fields_ = [("vk", W.DWORD), ("scan", W.DWORD), ("flags", W.DWORD), ("time", W.DWORD), ("extra", ctypes.c_size_t)]
class KI(ctypes.Structure):
    _fields_ = [("wVk", W.WORD), ("wScan", W.WORD), ("dwFlags", W.DWORD), ("time", W.DWORD), ("dwExtraInfo", ctypes.c_size_t)]
class MI(ctypes.Structure):
    _fields_ = [("dx", W.LONG), ("dy", W.LONG), ("mouseData", W.DWORD), ("dwFlags", W.DWORD), ("time", W.DWORD), ("dwExtraInfo", ctypes.c_size_t)]
class IU(ctypes.Union):
    _fields_ = [("ki", KI), ("mi", MI)]
class INP(ctypes.Structure):
    _fields_ = [("type", W.DWORD), ("u", IU)]
HP = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, W.WPARAM, W.LPARAM)
u.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, W.WPARAM, W.LPARAM]
u.CallNextHookEx.restype = ctypes.c_ssize_t
u.SetWindowsHookExW.argtypes = [ctypes.c_int, HP, ctypes.c_void_p, W.DWORD]
u.SetWindowsHookExW.restype = ctypes.c_void_p
u.GetForegroundWindow.restype = ctypes.c_void_p
k.GetModuleHandleW.restype = ctypes.c_void_p


def send(vk, up=False):
    """Send a key as a hardware scancode (what games read)."""
    sc = u.MapVirtualKeyW(vk, 0)
    i = INP(1, IU(ki=KI(0, sc, 0x8 | (0x2 if up else 0), 0, 0)))
    u.SendInput(1, ctypes.byref(i), ctypes.sizeof(INP))


def send_many(seq):
    """Send several key events in ONE call so nothing can slip in between them."""
    arr = (INP * len(seq))()
    for i, (vk, up) in enumerate(seq):
        arr[i] = INP(1, IU(ki=KI(0, u.MapVirtualKeyW(vk, 0), 0x8 | (0x2 if up else 0), 0, 0)))
    u.SendInput(len(seq), arr, ctypes.sizeof(INP))


_fg = [None, "other"]
def where():
    h = u.GetForegroundWindow()
    if h != _fg[0]:
        pid = W.DWORD(); u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        buf = ctypes.create_unicode_buffer(256); u.GetWindowTextW(h, buf, 256)
        _fg[:] = [h, "app" if pid.value == os.getpid() else "roblox" if buf.value == "Roblox" else "other"]
    return _fg[1]


# ---------- Engine ----------
class Engine:
    def __init__(s):
        s.cfg = dict(root=0, scale="Phrygian dominant", intervals=SCALES["Phrygian dominant"],
                     start=0, sound=True, layouts={}, overrides={}, transpose=0, tap=True)
        for p in (CFG, OLD_CFG):
            try: s.cfg.update(json.load(open(p))); break
            except Exception: pass
        s.on, s.held, s.q, s.win, s.capture = False, {}, queue.Queue(), None, False
        s.lock, s.last = threading.Lock(), 0.0
        threading.Thread(target=s._watch, daemon=True).start()
        s.owner, s.sout = {}, False          # which physical key owns each output key; is our Shift down
        s.remap()

    def remap(s):
        c = s.cfg
        s.notes = [m for m in range(36, 97) if (m - c["root"]) % 12 in c["intervals"]]
        c["start"] = max(0, min(c["start"], max(0, len(s.notes) - 1)))
        sel = s.notes[c["start"]:c["start"] + 36]
        s.map = {ord(ch.upper()): ((sel[i], VP[sel[i]]) if i < len(sel) else None) for i, ch in enumerate(PHYS)}
        for ch, m in c["overrides"].items():          # per-key edits
            if ch in PHYS: s.map[ord(ch.upper())] = None if m < 0 else (m, VP[m])
        t = int(c.get("transpose", 0))
        if t:                                         # transposition: same keys, shifted pitch
            for vk, v in s.map.items():
                if v:
                    n = fold(v[0] + t)
                    s.map[vk] = (n, VP[n])
        s.sel = sel
        try:
            os.makedirs(os.path.dirname(CFG), exist_ok=True); json.dump(c, open(CFG, "w"))
        except Exception: pass

    def push(s, js): s.q.put(js)

    def _watch(s):                           # let go of Shift shortly after the last note
        while True:
            time.sleep(0.1)
            with s.lock:
                if s.sout and not s.owner and time.time() - s.last > 0.4:
                    send_many([(0x10, True)]); s.sout = False

    def toggle(s):
        s.on = not s.on; s.push(f"eng({int(s.on)})")

    def handle(s, vk, down):
        if vk == 0x77:                       # F8 = global on/off
            if down: s.toggle()
            return True
        if vk in (0x75, 0x76) and s.on:      # F6 / F7 = transpose down / up
            if down:
                s.cfg["transpose"] = max(-24, min(24, s.cfg["transpose"] + (1 if vk == 0x76 else -1)))
                s.remap(); s.push("sync()")
            return True
        if vk in s.held:                     # finish a note we started
            if down: return True
            out, m = s.held.pop(vk)
            with s.lock:
                if out and s.owner.get(out) == vk:      # only release a key if this note still owns it
                    del s.owner[out]; seq = [(out, True)]
                    if not s.owner and s.sout: seq.append((0x10, True)); s.sout = False
                    send_many(seq)
            s.push(f"pk({m},0)"); return True
        if vk in (0x10, 0xA0, 0xA1) and down and s.on and where() == "roblox": return True   # Shift is handled for you
        if s.capture and where() == "app": return False   # key-picking: let the page see real keys
        if not s.on or vk not in s.map: return False
        if u.GetAsyncKeyState(0x11) & 0x8000 or u.GetAsyncKeyState(0x12) & 0x8000: return False
        w, tgt = where(), s.map[vk]
        if w == "other": return False        # Roblox only
        if not down: return True
        if tgt is None: return True          # key has no note in this layout
        m, ch = tgt
        if w == "app":                       # practice mode: sound only, nothing sent
            s.held[vk] = (0, m)
        else:
            out, shift = vp_key(ch)
            with s.lock:
                seq = []
                if out in s.owner: seq.append((out, True))     # same key still down from another note: let go first
                if shift != s.sout: seq.append((0x10, not shift)); s.sout = shift
                seq.append((out, False))
                if s.cfg["tap"]:                  # tap: press and release at once, so held keys never get in the way
                    seq.append((out, True)); s.held[vk] = (0, m)
                else:                             # hold: the note lasts as long as you hold the key
                    s.owner[out] = vk; s.held[vk] = (out, m)
                s.last = time.time()
                send_many(seq)
        s.push(f"pk({m},1)"); return True

    def state(s):
        c = s.cfg; t = c["transpose"]
        return dict(on=s.on, root=c["root"], scale=c["scale"], intervals=c["intervals"], start=c["start"],
                    sound=c["sound"], tap=c["tap"], layouts=c["layouts"], over=sorted(c["overrides"]), scales=SCALES, vp=VP,
                    notes=sorted({fold(m + t) for m in s.notes}), transpose=t, eroot=(c["root"] + t) % 12,
                    nn=len(s.notes), low=(fold(s.sel[0] + t) if s.sel else 36), map=[[ch, v[0]] for ch, v in ((ch, s.map[ord(ch.upper())]) for ch in PHYS) if v])


E = Engine()


class Api:
    def state(self): return E.state()
    def toggle(self): E.toggle(); return E.state()
    def set_root(self, r): E.cfg["root"] = int(r); E.remap(); return E.state()
    def set_scale(self, n): E.cfg.update(scale=n, intervals=SCALES[n], start=0); E.remap(); return E.state()
    def set_start(self, n): E.cfg["start"] = int(n); E.remap(); return E.state()
    def flip(self, i):
        s = set(E.cfg["intervals"]); i = int(i)
        if i: s ^= {i}
        E.cfg.update(intervals=sorted(s), scale="Custom"); E.remap(); return E.state()
    def opt(self, key, val): E.cfg[key] = bool(val); E.remap(); return E.state()
    def save_layout(self, name):
        name, c = name.strip()[:24], E.cfg
        if name:
            c["layouts"][name] = dict(root=c["root"], scale=c["scale"], intervals=c["intervals"], start=c["start"], overrides=dict(c["overrides"]), transpose=c["transpose"])
            E.remap()
        return E.state()
    def load_layout(self, name):
        l = E.cfg["layouts"].get(name)
        if l: E.cfg.update(dict(l, overrides=dict(l.get("overrides", {})), transpose=l.get("transpose", 0))); E.remap()
        return E.state()
    def delete_layout(self, name): E.cfg["layouts"].pop(name, None); E.remap(); return E.state()
    def set_key(self, ch, m):
        if ch in PHYS:
            if m is None: E.cfg["overrides"].pop(ch, None)
            else: E.cfg["overrides"][ch] = int(m)
        E.remap(); return E.state()
    def set_transpose(self, n): E.cfg["transpose"] = max(-24, min(24, int(n))); E.remap(); return E.state()
    def capture(self, on): E.capture = bool(on)
    def reset_keys(self): E.cfg["overrides"] = {}; E.remap(); return E.state()
    def minimize(self): E.win.minimize()
    def close(self): os._exit(0)


def pump():
    while True:
        js = E.q.get()
        try: E.win.evaluate_js(js)
        except Exception: pass


_cb = None
def hook_thread():
    global _cb
    def proc(n, wp, lp):
        if n == 0:
            e = KB.from_address(lp)
            if not e.flags & 0x10:           # ignore our own injected keys
                try:
                    if E.handle(e.vk, wp in (0x100, 0x104)): return 1
                except Exception: pass
        return u.CallNextHookEx(None, n, wp, lp)
    _cb = HP(proc)
    u.SetWindowsHookExW(13, _cb, k.GetModuleHandleW(None), 0)
    msg = W.MSG()
    while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        u.TranslateMessage(ctypes.byref(msg)); u.DispatchMessageW(ctypes.byref(msg))


if __name__ == "__main__":
    E.win = webview.create_window("Quasar Keys", os.path.join(HERE, "ui.html"), js_api=Api(),
                                  width=1240, height=820, min_size=(1000, 700), frameless=True,
                                  background_color="#000000")
    threading.Thread(target=hook_thread, daemon=True).start()
    threading.Thread(target=pump, daemon=True).start()
    webview.start()
