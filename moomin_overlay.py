"""반디데스크 (Windows).

사용자의 마우스 이동/클릭/키보드 입력을 따라 무민이 움직인다.
손 역할 고정: 왼쪽 손=마우스, 오른쪽 손=키보드(한 손만). 시선 7시 고정.
- 입력 감지: ctypes GetAsyncKeyState / GetCursorPos 폴링만 사용.
- 어떤 키를 눌렀는지는 기록·저장·전송하지 않는다. 눌림 여부(bool)만 본다.
- 자동실행/서비스 설치 없음. 우클릭 메뉴로 크기 조절/종료.
"""
import ctypes
import sys
import time
import tkinter as tk
from pathlib import Path

from PIL import Image, ImageTk

from overlay_logic import OFFSET_STEPS, OverlayState
from sprite_layers import CLICK, IDLE, MOUSE_MOVE, load_frames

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

    def _down(self, vk: int) -> bool:
        return bool(self._user32.GetAsyncKeyState(vk) & 0x8000)

    def sample(self) -> tuple[int, int, bool, bool]:
        """(커서x, 커서y, 마우스 눌림, 키 눌림 엣지)"""
        if self._user32 is None:
            return 0, 0, False, False

        class POINT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

        pt = POINT()
        self._user32.GetCursorPos(ctypes.byref(pt))
        mouse_down = any(self._down(vk) for vk in MOUSE_VKS)
        any_key = any(self._down(vk) for vk in KEY_VK_RANGE
                      if vk not in MOUSE_VKS)
        key_edge = any_key and not self._prev_any_key
        self._prev_any_key = any_key
        return pt.x, pt.y, mouse_down, key_edge


def bake_frames(size: int) -> dict[tuple[str, int, bool], ImageTk.PhotoImage]:
    """마우스 상태 x 손 위치 x 키보드 활성 조합을 미리 합성해 캐싱한다.
    동시 입력 시 양쪽 손이 동시에 움직이는 프레임이 포함된다."""
    sprites = load_frames(asset_dir(), size)
    frames: dict[tuple[str, int, bool], ImageTk.PhotoImage] = {}
    key_rgb = (255, 0, 255)
    combos = [(IDLE, 0), (CLICK, 0)] + [(MOUSE_MOVE, o) for o in OFFSET_STEPS]
    for state, offset in combos:
        for key_active in (False, True):
            img = sprites[(state, key_active)]
            if state == MOUSE_MOVE and offset:
                # 이동 방향으로 프레임 전체를 살짝 밀어 손 위치 변화를 강조
                shifted = Image.new("RGBA", img.size, (0, 0, 0, 0))
                shifted.alpha_composite(img, (offset * 3, 0))
                img = shifted
            bg = Image.new("RGB", img.size, key_rgb)
            alpha = img.getchannel("A").point(lambda a: 255 if a >= 128 else 0)
            bg.paste(img, (0, 0), alpha)
            frames[(state, offset, key_active)] = ImageTk.PhotoImage(bg)
    return frames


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
        self.size_idx = 1
        self.frames = bake_frames(SIZES[self.size_idx])
        self.label = tk.Label(self.root, bg=KEY_COLOR, bd=0, highlightthickness=0)
        self.label.pack()
        self.state = OverlayState()
        self.sampler = InputSampler()
        self._current: tuple[str, int, bool] | None = None
        self._last_t = time.perf_counter()
        self._drag: tuple[int, int] | None = None

        # 화면 오른쪽 아래에 배치
        self.root.update_idletasks()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.root.geometry(f"+{sw - SIZES[self.size_idx] - 40}+{sh - 360}")

        self.label.bind("<ButtonPress-1>", self._drag_start)
        self.label.bind("<B1-Motion>", self._drag_move)
        self.label.bind("<ButtonPress-3>", self._menu)
        self.root.after(POLL_MS, self._tick)

    def _drag_start(self, e: tk.Event) -> None:
        self._drag = (e.x_root - self.root.winfo_x(),
                      e.y_root - self.root.winfo_y())

    def _drag_move(self, e: tk.Event) -> None:
        if self._drag:
            self.root.geometry(f"+{e.x_root - self._drag[0]}+{e.y_root - self._drag[1]}")

    def _menu(self, e: tk.Event) -> None:
        m = tk.Menu(self.root, tearoff=0)
        m.add_command(label="크게", command=lambda: self._resize(1))
        m.add_command(label="작게", command=lambda: self._resize(-1))
        m.add_separator()
        m.add_command(label="종료", command=self.root.destroy)
        m.tk_popup(e.x_root, e.y_root)

    def _resize(self, delta: int) -> None:
        self.size_idx = max(0, min(len(SIZES) - 1, self.size_idx + delta))
        self.frames = bake_frames(SIZES[self.size_idx])
        self._current = None

    def _tick(self) -> None:
        now = time.perf_counter()
        dt_ms = max(1.0, (now - self._last_t) * 1000)
        self._last_t = now
        cx, cy, mouse_down, key_edge = self.sampler.sample()
        # 오버레이 위에서 드래그 중이면 클릭 애니메이션과 겹치지 않게
        if self._drag and mouse_down:
            mouse_down = False
        else:
            self._drag = self._drag if mouse_down else None
        frame_key = self.state.update(now * 1000, cx, cy,
                                      mouse_down, key_edge, dt_ms)
        if frame_key != self._current:
            self._current = frame_key
            self.label.configure(image=self.frames[frame_key])
        self.root.after(POLL_MS, self._tick)

    def run(self) -> None:
        self.root.mainloop()


if __name__ == "__main__":
    Overlay().run()
