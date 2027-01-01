"""Windows 전역 입력 감지 (저수준 훅 + Raw Input).

GetAsyncKeyState 폴링만으로는 관리자 권한으로 실행된 게임이 포그라운드일 때
낮은 권한 프로세스가 입력을 못 보는 경우(UIPI)가 있다. 그래서
WH_KEYBOARD_LL / WH_MOUSE_LL 훅과 Raw Input(RIDEV_INPUTSINK)을 병행한다.
그래도 막히면 호출자가 관리자 권한 재실행을 안내/승격한다.

보안 원칙: 어떤 키/버튼인지는 저장하지 않는다. 눌림 여부(bool)와
마지막 입력 시각만 남긴다. 콜백은 즉시 CallNextHookEx로 넘긴다.
"""
import ctypes
import os
import subprocess
import sys
from contextlib import contextmanager
import threading
import time

WM_KEYDOWN, WM_KEYUP = 0x0100, 0x0101
WM_SYSKEYDOWN, WM_SYSKEYUP = 0x0104, 0x0105
WM_INPUT = 0x00FF
WH_KEYBOARD_LL, WH_MOUSE_LL = 13, 14
RIDEV_INPUTSINK = 0x00000100
RIM_TYPEMOUSE, RIM_TYPEKEYBOARD = 0, 1
RI_KEY_BREAK = 0x01
# RAWMOUSE 버튼 플래그: down 비트들
RI_MOUSE_BUTTON_DOWN = 0x0001 | 0x0004 | 0x0010 | 0x0040 | 0x0100
RI_MOUSE_BUTTON_UP = 0x0002 | 0x0008 | 0x0020 | 0x0080 | 0x0200


class GlobalInput:
    """훅/Raw Input으로 받은 '눌림 여부'만 노출한다."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._key_down = False
        self._mouse_buttons = 0
        self._last_key_at = 0.0
        self._last_mouse_at = 0.0
        self._key_events = 0
        self._thread: threading.Thread | None = None
        self._thread_id = 0
        self._hooks: list = []
        self._callbacks: list = []  # GC 방지용 참조 유지
        self.ok = False

    # --- 상태 갱신 (어떤 키인지는 받지 않는다) ---
    def _on_key(self, down: bool) -> None:
        with self._lock:
            if down:
                self._key_down = True
                self._last_key_at = time.perf_counter()
                self._key_events += 1
            else:
                self._key_down = False

    def _on_mouse(self, down: bool) -> None:
        with self._lock:
            self._mouse_buttons = max(
                0, self._mouse_buttons + (1 if down else -1))
            if down:
                self._last_mouse_at = time.perf_counter()

    def snapshot(self) -> tuple[bool, bool, int]:
        """(키 눌림, 마우스 눌림, 키 이벤트 누적 수)"""
        now = time.perf_counter()
        with self._lock:
            # keyup을 놓쳐도 0.3초 뒤에는 풀린 것으로 본다 (반복 입력으로 갱신됨)
            key = self._key_down and now - self._last_key_at < 0.3
            return key, self._mouse_buttons > 0, self._key_events

    # --- 시작/종료 ---
    def start(self) -> bool:
        if sys.platform != "win32" or self._thread:
            return False
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name="bandi-global-input")
        self._thread.start()
        return True

    def stop(self) -> None:
        if sys.platform == "win32" and self._thread_id:
            try:
                ctypes.windll.user32.PostThreadMessageW(
                    self._thread_id, 0x0012, 0, 0)  # WM_QUIT
            except Exception:
                pass

    def _run(self) -> None:
        u = ctypes.windll.user32
        k = ctypes.windll.kernel32
        self._thread_id = k.GetCurrentThreadId()
        LRESULT = ctypes.c_ssize_t
        HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int,
                                      ctypes.c_size_t, ctypes.c_ssize_t)

        def kb_proc(n_code, w_param, l_param):
            if n_code >= 0:
                if w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
                    self._on_key(True)
                elif w_param in (WM_KEYUP, WM_SYSKEYUP):
                    self._on_key(False)
            return u.CallNextHookEx(None, n_code, w_param, l_param)

        def mouse_proc(n_code, w_param, l_param):
            if n_code >= 0:
                if w_param in (0x0201, 0x0204, 0x0207, 0x020B):  # 버튼 down
                    self._on_mouse(True)
                elif w_param in (0x0202, 0x0205, 0x0208, 0x020C):  # 버튼 up
                    self._on_mouse(False)
            return u.CallNextHookEx(None, n_code, w_param, l_param)

        self._callbacks = [HOOKPROC(kb_proc), HOOKPROC(mouse_proc)]
        h_mod = k.GetModuleHandleW(None)
        for hook_id, cb in ((WH_KEYBOARD_LL, self._callbacks[0]),
                            (WH_MOUSE_LL, self._callbacks[1])):
            try:
                h = u.SetWindowsHookExW(hook_id, cb, h_mod, 0)
                if h:
                    self._hooks.append(h)
            except Exception:
                pass
        hwnd = self._make_raw_input_window(u)
        self.ok = bool(self._hooks or hwnd)

        class MSG(ctypes.Structure):
            _fields_ = [("hwnd", ctypes.c_void_p), ("message", ctypes.c_uint),
                        ("wParam", ctypes.c_size_t),
                        ("lParam", ctypes.c_ssize_t),
                        ("time", ctypes.c_ulong),
                        ("pt_x", ctypes.c_long), ("pt_y", ctypes.c_long)]

        msg = MSG()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u.TranslateMessage(ctypes.byref(msg))
            u.DispatchMessageW(ctypes.byref(msg))
        for h in self._hooks:
            try:
                u.UnhookWindowsHookEx(h)
            except Exception:
                pass
        self._hooks = []

    def _make_raw_input_window(self, u):
        """숨은 창에 Raw Input sink 등록. 게임이 Raw Input을 써도 받는다."""
        try:
            WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_void_p,
                                         ctypes.c_uint, ctypes.c_size_t,
                                         ctypes.c_ssize_t)

            def wnd_proc(hwnd, message, w_param, l_param):
                if message == WM_INPUT:
                    self._read_raw_input(u, l_param)
                    return 0
                return u.DefWindowProcW(hwnd, message, w_param, l_param)

            self._callbacks.append(WNDPROC(wnd_proc))

            class WNDCLASS(ctypes.Structure):
                _fields_ = [("style", ctypes.c_uint),
                            ("lpfnWndProc", WNDPROC),
                            ("cbClsExtra", ctypes.c_int),
                            ("cbWndExtra", ctypes.c_int),
                            ("hInstance", ctypes.c_void_p),
                            ("hIcon", ctypes.c_void_p),
                            ("hCursor", ctypes.c_void_p),
                            ("hbrBackground", ctypes.c_void_p),
                            ("lpszMenuName", ctypes.c_wchar_p),
                            ("lpszClassName", ctypes.c_wchar_p)]

            wc = WNDCLASS()
            wc.lpfnWndProc = self._callbacks[-1]
            wc.hInstance = ctypes.windll.kernel32.GetModuleHandleW(None)
            wc.lpszClassName = "BandiDeskRawInput"
            if not u.RegisterClassW(ctypes.byref(wc)):
                return None
            hwnd = u.CreateWindowExW(0, wc.lpszClassName, "bandi-desk",
                                     0, 0, 0, 0, 0, None, None,
                                     wc.hInstance, None)
            if not hwnd:
                return None

            class RAWINPUTDEVICE(ctypes.Structure):
                _fields_ = [("usUsagePage", ctypes.c_ushort),
                            ("usUsage", ctypes.c_ushort),
                            ("dwFlags", ctypes.c_ulong),
                            ("hwndTarget", ctypes.c_void_p)]

            devices = (RAWINPUTDEVICE * 2)(
                RAWINPUTDEVICE(0x01, 0x06, RIDEV_INPUTSINK, hwnd),  # 키보드
                RAWINPUTDEVICE(0x01, 0x02, RIDEV_INPUTSINK, hwnd))  # 마우스
            if not u.RegisterRawInputDevices(devices, 2,
                                             ctypes.sizeof(RAWINPUTDEVICE)):
                return None
            return hwnd
        except Exception:
            return None

    def _read_raw_input(self, u, l_param) -> None:
        try:
            size = ctypes.c_uint(0)
            u.GetRawInputData(l_param, 0x10000003, None,
                              ctypes.byref(size), 24)  # RID_INPUT, header 크기
            if not size.value:
                return
            buf = ctypes.create_string_buffer(size.value)
            if u.GetRawInputData(l_param, 0x10000003, buf,
                                 ctypes.byref(size), 24) != size.value:
                return
            raw = buf.raw
            # RAWINPUTHEADER: dwType(4) dwSize(4) hDevice(8) wParam(8) = 24
            dw_type = int.from_bytes(raw[0:4], "little")
            if dw_type == RIM_TYPEKEYBOARD and len(raw) >= 24 + 12:
                # RAWKEYBOARD: MakeCode(2) Flags(2) Reserved(2) VKey(2)...
                flags = int.from_bytes(raw[24 + 2:24 + 4], "little")
                self._on_key(not flags & RI_KEY_BREAK)
            elif dw_type == RIM_TYPEMOUSE and len(raw) >= 24 + 8:
                # RAWMOUSE: usFlags(2) usButtonFlags(2) ...
                btn = int.from_bytes(raw[24 + 2:24 + 4], "little")
                if btn & RI_MOUSE_BUTTON_DOWN:
                    self._on_mouse(True)
                if btn & RI_MOUSE_BUTTON_UP:
                    self._on_mouse(False)
        except Exception:
            pass


def _integrity_rid(pid: int) -> int | None:
    """프로세스 무결성 수준 RID (medium=0x2000, high=0x3000)."""
    if sys.platform != "win32":
        return None
    k = ctypes.windll.kernel32
    adv = ctypes.windll.advapi32
    proc = k.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
    if not proc:
        return None
    try:
        token = ctypes.c_void_p()
        if not adv.OpenProcessToken(proc, 0x0008, ctypes.byref(token)):
            return None
        try:
            need = ctypes.c_ulong(0)
            adv.GetTokenInformation(token, 25, None, 0, ctypes.byref(need))
            if not need.value:
                return None
            buf = ctypes.create_string_buffer(need.value)
            if not adv.GetTokenInformation(token, 25, buf, need.value,
                                           ctypes.byref(need)):
                return None
            sid = ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0]
            count = adv.GetSidSubAuthorityCount(sid)
            if not count:
                return None
            n = ctypes.cast(count, ctypes.POINTER(ctypes.c_ubyte))[0]
            sub = adv.GetSidSubAuthority(sid, n - 1)
            return ctypes.cast(sub, ctypes.POINTER(ctypes.c_ulong))[0]
        finally:
            k.CloseHandle(token)
    except Exception:
        return None
    finally:
        k.CloseHandle(proc)


def own_integrity_rid() -> int | None:
    import os
    return _integrity_rid(os.getpid())


def foreground_higher_integrity() -> bool:
    """포그라운드(게임)가 우리보다 높은 권한인지. 화면을 거의 덮을 때만."""
    if sys.platform != "win32":
        return False
    try:
        u = ctypes.windll.user32
        hwnd = u.GetForegroundWindow()
        if not hwnd:
            return False
        pid = ctypes.c_ulong(0)
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        import os
        if pid.value == os.getpid():
            return False

        class RECT(ctypes.Structure):
            _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long),
                        ("r", ctypes.c_long), ("b", ctypes.c_long)]

        rect = RECT()
        if not u.GetWindowRect(hwnd, ctypes.byref(rect)):
            return False
        sw, sh = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
        if (rect.r - rect.l) < sw * 0.8 or (rect.b - rect.t) < sh * 0.8:
            return False  # 게임 같은 큰 창일 때만 승격 제안
        fg, own = _integrity_rid(pid.value), own_integrity_rid()
        return fg is not None and own is not None and fg > own
    except Exception:
        return False


def is_elevated() -> bool:
    # IsUserAnAdmin 사용. 토큰 무결성 수준 조회는 ctypes 기본 반환형(int)이
    # 64비트 HANDLE을 잘라먹어 승격 후에도 False가 나올 수 있고, 그러면
    # main()이 승격 재실행을 무한 반복한다(마우스 작업중 커서만 계속 돎).
    if sys.platform != "win32":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        rid = own_integrity_rid()
        return rid is not None and rid >= 0x3000


ELEVATED_FLAG = "--bandi-elevated"


@contextmanager
def _without_pyinstaller_env():
    """onefile 부트로더 환경변수를 잠시 지운다.

    PyInstaller onefile 자식 프로세스는 _PYI_* 환경변수로 부모 부트로더를
    가리킨다. 이 상태로 ShellExecute(run as) 재실행하면 새 exe가 자신을
    옛 부모의 자식으로 착각해, 부모 종료 후
    "Security validation failure: invalid originating onefile parent
    process (PID not found)" 오류와 임시 폴더(_MEI...) 삭제 실패가 난다.
    승격 실행 동안만 지우고, 거부돼 계속 실행하면 원래대로 복원한다.
    """
    removed = {k: os.environ.pop(k) for k in list(os.environ)
               if k.startswith(("_PYI", "_MEI"))}
    try:
        yield
    finally:
        os.environ.update(removed)


def relaunch_elevated(force: bool = False) -> bool:
    """관리자 권한으로 다시 실행 (UAC). 성공하면 True, 거부하면 False.

    승격 재실행으로 뜬 프로세스(ELEVATED_FLAG 보유)는 다시 승격하지 않는다.
    권한 판정이 어떤 이유로든 틀려도 재실행 루프에 빠지지 않게 하는 안전장치.
    수동 토글처럼 사용자가 직접 누른 경우만 force=True로 우회한다.
    """
    if sys.platform != "win32":
        return False
    if ELEVATED_FLAG in sys.argv and not force:
        return False
    try:
        args = [a for a in sys.argv[1:] if a != ELEVATED_FLAG]
        args.append(ELEVATED_FLAG)
        if getattr(sys, "frozen", False):
            exe = sys.executable
        else:
            exe = sys.executable
            args = [sys.argv[0]] + args
        params = subprocess.list2cmdline(args)
        with _without_pyinstaller_env():
            rc = ctypes.windll.shell32.ShellExecuteW(
                None, "runas", exe, params, None, 1)  # SW_SHOWNORMAL
        return int(rc) > 32
    except Exception:
        return False
