"""반디데스크 (Windows).

사용자의 마우스 클릭/키보드 입력을 따라 무민이 움직인다.
손 역할 고정: 왼쪽 손=마우스, 오른쪽 손=키보드(한 손만). 시선 7시 고정.
- 입력 감지: 저수준 훅 + Raw Input + GetAsyncKeyState 폴링 병행.
  관리자 권한 게임에서 막히면 자동 승격(UAC)을 제안한다.
- 어떤 키를 눌렀는지는 기록·저장·전송하지 않는다. 눌림 여부(bool)만 본다.
- 자동실행/서비스 설치 없음. 우클릭 메뉴로 크기 조절/종료.
"""
import ctypes
import json
import os
import sys
import time
import tkinter as tk
from pathlib import Path

from PIL import Image, ImageTk

from autostart_win import is_enabled as autostart_enabled, set_enabled as autostart_set
from input_win import GlobalInput, foreground_higher_integrity, is_elevated, relaunch_elevated
from overlay_logic import InputArbiter, OverlayState
from sprite_layers import CLICK, IDLE, load_frames

KEY_COLOR = "#ff00ff"  # 투명 처리용 크로마키 (그림에 없는 색)
SIZES = (220, 300, 400, 520)
POLL_MS = 16

# 감지할 가상 키 범위: 마우스 버튼(0x01,0x02,0x04~0x06)은 클릭으로,
# 나머지는 '키 눌림' 여부만 본다. 어떤 키인지는 저장하지 않는다.
MOUSE_VKS = (0x01, 0x02, 0x04, 0x05, 0x06)
KEY_VK_RANGE = range(0x08, 0xFF)


def asset_dir() -> Path:
    if getattr(sys, "frozen", False):  # PyInstaller
        return Path(sys._MEIPASS) / "assets"  # type: ignore[attr-defined]
    return Path(__file__).parent / "assets"


class InputSampler:
    """GetAsyncKeyState 폴링. 반환값은 bool뿐, 키 종류는 남기지 않는다."""

    def __init__(self) -> None:
        self._user32 = ctypes.windll.user32 if sys.platform == "win32" else None
        self._prev_any_key = False
        self._prev_hook_events = 0
        self.global_input = GlobalInput()
        self.global_input.start()

    def _down(self, vk: int) -> bool:
        return bool(self._user32.GetAsyncKeyState(vk) & 0x8000)

    def sample(self) -> tuple[int, int, bool, bool, bool]:
        """(커서x, 커서y, 마우스 눌림, 키 눌림 엣지, 키 눌림 유지)"""
        if self._user32 is None:
            return 0, 0, False, False, False

        class POINT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

        pt = POINT()
        self._user32.GetCursorPos(ctypes.byref(pt))
        mouse_down = any(self._down(vk) for vk in MOUSE_VKS)
        any_key = any(self._down(vk) for vk in KEY_VK_RANGE
                      if vk not in MOUSE_VKS)
        # 훅/Raw Input 결과와 합친다. 어느 한쪽만 잡아도 반응한다.
        hook_key, hook_mouse, hook_events = self.global_input.snapshot()
        mouse_down = mouse_down or hook_mouse
        any_key = any_key or hook_key
        key_edge = (any_key and not self._prev_any_key) or \
            hook_events != self._prev_hook_events
        self._prev_any_key = any_key
        self._prev_hook_events = hook_events
        return pt.x, pt.y, mouse_down, key_edge, any_key


class PadSampler:
    """XInput 폴링. 버튼/트리거/스틱 입력 여부(bool)만 본다."""
    def __init__(self) -> None:
        self._x = None
        if sys.platform == "win32":
            for name in ("xinput1_4", "xinput1_3", "xinput9_1_0"):
                try:
                    self._x = getattr(ctypes.windll, name); break
                except Exception:
                    pass
    def active(self) -> bool:
        if not self._x:
            return False
        class GP(ctypes.Structure):
            _fields_ = [("buttons", ctypes.c_ushort), ("lt", ctypes.c_ubyte),
                        ("rt", ctypes.c_ubyte), ("lx", ctypes.c_short),
                        ("ly", ctypes.c_short), ("rx", ctypes.c_short),
                        ("ry", ctypes.c_short)]
        class ST(ctypes.Structure):
            _fields_ = [("packet", ctypes.c_ulong), ("gp", GP)]
        for i in range(4):
            st = ST()
            if self._x.XInputGetState(i, ctypes.byref(st)) == 0:
                g = st.gp
                if g.buttons or g.lt > 30 or g.rt > 30 or max(
                        abs(g.lx), abs(g.ly), abs(g.rx), abs(g.ry)) > 8000:
                    return True
        return False


def bake_frames(size: int, flipped: bool = False) -> dict[tuple[str, int, bool], ImageTk.PhotoImage]:
    """마우스 상태 x 손 위치 x 키보드 활성 조합을 미리 합성해 캐싱한다.
    동시 입력 시 양쪽 손이 동시에 움직이는 프레임이 포함된다."""
    sprites = load_frames(asset_dir(), size)
    frames: dict[tuple[str, int, bool], ImageTk.PhotoImage] = {}
    key_rgb = (255, 0, 255)
    combos = [(IDLE, 0), (CLICK, 0)]
    for state, offset in combos:
        for key_active in (False, True):
            img = sprites[(state, key_active)]
            if flipped:
                img = img.transpose(Image.FLIP_LEFT_RIGHT)
            bg = Image.new("RGB", img.size, key_rgb)
            alpha = img.getchannel("A").point(lambda a: 255 if a >= 128 else 0)
            bg.paste(img, (0, 0), alpha)
            frames[(state, offset, key_active)] = ImageTk.PhotoImage(bg)
    for name, key in (("moomin_pad.png", ("pad", 0, False)),
                      ("moomin_pad_active.png", ("pad", 0, True))):
        try:
            img = Image.open(asset_dir() / name).convert("RGBA")
            img = img.resize((size, round(img.height * size / img.width)),
                             Image.LANCZOS)
            if flipped:
                img = img.transpose(Image.FLIP_LEFT_RIGHT)
            bg = Image.new("RGB", img.size, key_rgb)
            alpha = img.getchannel("A").point(lambda a: 255 if a >= 128 else 0)
            bg.paste(img, (0, 0), alpha)
            frames[key] = ImageTk.PhotoImage(bg)
        except Exception:
            pass
    return frames


def settings_path() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "bandi-desk" / "settings.json"


def load_settings() -> dict:
    try:
        return json.loads(settings_path().read_text(encoding="utf-8"))
    except Exception:
        return {"size_idx": 1, "locked": False}


def save_settings(s: dict) -> None:
    try:
        settings_path().parent.mkdir(parents=True, exist_ok=True)
        settings_path().write_text(json.dumps(s, ensure_ascii=False),
                                   encoding="utf-8")
    except Exception:
        pass


class Overlay:
    def __init__(self) -> None:
        if sys.platform == "win32":
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except Exception:
                pass
        self.root = tk.Tk()
        self.root.title("반디데스크")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        if sys.platform == "win32":
            self.root.attributes("-transparentcolor", KEY_COLOR)
        self.root.configure(bg=KEY_COLOR)
        self.settings = load_settings()
        self.size_idx = max(0, min(len(SIZES) - 1,
                                   int(self.settings.get("size_idx", 1))))
        self._visible = True
        self._tray = None
        self.frames = bake_frames(SIZES[self.size_idx], self.flipped)
        self.label = tk.Label(self.root, bg=KEY_COLOR, bd=0, highlightthickness=0)
        self.label.pack()
        self.state = OverlayState()
        self.sampler = InputSampler()
        self.pad = PadSampler()
        self.arbiter = InputArbiter()
        self._pad_until = 0.0
        self._elevate_prompted = is_elevated()
        self._higher_since: float | None = None
        self._last_integrity_check = 0.0
        self._current: tuple[str, int, bool] | None = None
        self._last_t = time.perf_counter()
        self._last_topmost = 0.0
        self._drag: tuple[int, int] | None = None

        self.root.update_idletasks()
        self._place()
        self._start_tray()

        self.label.bind("<ButtonPress-1>", self._drag_start)
        self.label.bind("<B1-Motion>", self._drag_move)
        self.label.bind("<ButtonPress-3>", self._menu)
        self.root.after(POLL_MS, self._tick)

    @property
    def locked(self) -> bool:
        return bool(self.settings.get("locked", False))

    @property
    def flipped(self) -> bool:
        return bool(self.settings.get("flipped", False))

    def _assert_topmost(self) -> None:
        """게임(테두리 없는 창)이 topmost를 가져가도 주기적으로 다시 올린다."""
        if sys.platform != "win32" or not self._visible:
            return
        try:
            u = ctypes.windll.user32
            hwnd = u.GetAncestor(self.root.winfo_id(), 2) or self.root.winfo_id()
            # HWND_TOPMOST=-1, SWP_NOMOVE|NOSIZE|NOACTIVATE|SHOWWINDOW
            u.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0002|0x0001|0x0010|0x0040)
        except Exception:
            pass

    def _drag_start(self, e: tk.Event) -> None:
        if self.locked:  # 위치 고정 시 드래그로 안 움직임
            self._drag = None
            return
        self._drag = (e.x_root - self.root.winfo_x(),
                      e.y_root - self.root.winfo_y())

    def _drag_move(self, e: tk.Event) -> None:
        if self._drag and not self.locked:
            x, y = e.x_root - self._drag[0], e.y_root - self._drag[1]
            self.root.geometry(f"+{x}+{y}")
            self.settings["x"], self.settings["y"] = x, y
            save_settings(self.settings)

    def _toggle_flip(self) -> None:
        self.settings["flipped"] = not self.flipped
        self.frames = bake_frames(SIZES[self.size_idx], self.flipped)
        self._current = None
        save_settings(self.settings)

    def _toggle_lock(self) -> None:
        self.settings["locked"] = not self.locked
        self._drag = None
        save_settings(self.settings)

    def _toggle_always_admin(self) -> None:
        self.settings["always_admin"] = not bool(
            self.settings.get("always_admin", True))
        save_settings(self.settings)
        if self.settings["always_admin"] and not is_elevated():
            self._relaunch_elevated()

    def _toggle_autostart(self) -> None:
        autostart_set(not autostart_enabled())

    def _place(self) -> None:
        # 저장된 위치 그대로 (모니터 경계 넘어 드래그한 위치 포함),
        # 없으면 기본 화면 우하단
        w = SIZES[self.size_idx]
        h = round(w * 617 / 1000)  # 귀 여백 포함 스프라이트 비율
        x = int(self.settings.get("x", self.root.winfo_screenwidth() - w))
        y = int(self.settings.get("y", self.root.winfo_screenheight() - h))
        self.root.geometry(f"+{x}+{y}")

    def _toggle_visible(self) -> None:
        self._visible = not self._visible
        if self._visible:
            self.root.deiconify(); self.root.attributes("-topmost", True)
        else:
            self.root.withdraw()  # 트레이에는 남음

    def _quit(self) -> None:
        self.sampler.global_input.stop()
        if self._tray:
            self._tray.stop()
        self.root.destroy()

    def _start_tray(self) -> None:
        if sys.platform != "win32":
            return
        try:
            from tray_win import TrayIcon
            ico = asset_dir() / "icon_candidates" / "icon4_pink_circle.ico"
            if not ico.exists():
                ico = settings_path().parent / "tray.ico"
                ico.parent.mkdir(parents=True, exist_ok=True)
                face = Image.open(asset_dir() / "moomin_idle.png").crop(
                    (280, 20, 640, 340))
                face.save(ico, sizes=[(32, 32), (16, 16)])
            self._tray = TrayIcon(
                ico,
                lambda: self.root.after(0, self._toggle_visible),
                lambda: self.root.after(0, self._quit))
            self._tray.start()
        except Exception:
            self._tray = None

    def _relaunch_elevated(self) -> None:
        # 메뉴에서 사용자가 직접 누른 승격이라 루프 방지 플래그를 우회한다
        if relaunch_elevated(force=True):
            self._quit()

    def _menu(self, e: tk.Event) -> None:
        m = tk.Menu(self.root, tearoff=0)
        m.add_command(label="크게", command=lambda: self._resize(1))
        m.add_command(label="작게", command=lambda: self._resize(-1))
        m.add_checkbutton(label="좌우반전", onvalue=True, offvalue=False,
                          variable=tk.BooleanVar(value=self.flipped),
                          command=self._toggle_flip)
        m.add_checkbutton(label="위치 고정", onvalue=True, offvalue=False,
                          variable=tk.BooleanVar(value=self.locked),
                          command=self._toggle_lock)
        m.add_checkbutton(
            label="항상 관리자 권한으로 실행", onvalue=True, offvalue=False,
            variable=tk.BooleanVar(
                value=bool(self.settings.get("always_admin", True))),
            command=self._toggle_always_admin)
        m.add_checkbutton(
            label="윈도우 시작 시 실행", onvalue=True, offvalue=False,
            variable=tk.BooleanVar(value=autostart_enabled()),
            command=self._toggle_autostart)
        m.add_separator()
        m.add_command(label="종료", command=self._quit)
        m.tk_popup(e.x_root, e.y_root)

    def _resize(self, delta: int) -> None:
        self.size_idx = max(0, min(len(SIZES) - 1, self.size_idx + delta))
        self.frames = bake_frames(SIZES[self.size_idx], self.flipped)
        self._current = None
        self.settings["size_idx"] = self.size_idx
        save_settings(self.settings)

    def _maybe_elevate(self, now: float) -> None:
        """관리자 권한 게임이 3초 이상 포그라운드면 한 번만 승격 제안(UAC).

        낮은 권한에서는 훅/Raw Input/GetAsyncKeyState가 모두 막힐 수 있어
        같은 권한으로 다시 실행하는 게 확실한 해결이다. 거부하면 이번
        실행에서는 다시 묻지 않는다.
        """
        if self._elevate_prompted or now - self._last_integrity_check < 1.0:
            return
        self._last_integrity_check = now
        if foreground_higher_integrity():
            if self._higher_since is None:
                self._higher_since = now
            elif now - self._higher_since >= 3.0:
                self._elevate_prompted = True
                self._relaunch_elevated()
        else:
            self._higher_since = None

    def _tick(self) -> None:
        try:
            now = time.perf_counter()
            dt_ms = max(1.0, (now - self._last_t) * 1000)
            self._last_t = now
            if now - self._last_topmost > 0.4:
                self._last_topmost = now
                self._assert_topmost()
            cx, cy, mouse_down, key_edge, key_down = self.sampler.sample()
            # 오버레이 위에서 드래그 중이면 클릭 애니메이션과 겹치지 않게
            if self._drag and mouse_down:
                mouse_down = False
            else:
                self._drag = self._drag if mouse_down else None
            pad_now = self.pad.active()
            if pad_now:
                self._pad_until = now + 0.15
            # 마지막 입력 장치 우선: 패드 유지 중이어도 키보드·마우스가 이긴다
            mode = self.arbiter.update(pad_now, mouse_down or key_edge
                                       or key_down)
            self._maybe_elevate(now)
            if mode == "pad" and ("pad", 0, False) in self.frames:
                frame_key = ("pad", 0, now < self._pad_until)
            else:
                frame_key = self.state.update(now * 1000, cx, cy,
                                              mouse_down, key_edge, dt_ms,
                                              key_down=key_down)
            if frame_key != self._current:
                img = self.frames.get(frame_key) or self.frames[(IDLE, 0, False)]
                self.label.configure(image=img)
                self._current = frame_key
        except tk.TclError:
            return  # 종료 중
        except Exception:
            pass  # 한 프레임 오류로 폴링 체인이 끊기지 않게
        try:
            self.root.after(POLL_MS, self._tick)
        except tk.TclError:
            pass

    def run(self) -> None:
        self.root.mainloop()


def main() -> None:
    # 관리자 권한으로 계속 켜지게: 기본 켜짐. 승격 성공하면 이 프로세스는 종료,
    # UAC 거부하면 일반 권한으로 계속 실행(게임 입력은 막힐 수 있음).
    settings = load_settings()
    if (sys.platform == "win32" and settings.get("always_admin", True)
            and not is_elevated() and relaunch_elevated()):
        return
    Overlay().run()


if __name__ == "__main__":
    main()
