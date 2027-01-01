"""윈도우 시작 시 실행 (작업 스케줄러 최고 권한 우선, 레지스트리 폴백).

관리자 권한으로 계속 켜져야 하므로 Run 키(로그온마다 UAC) 대신
작업 스케줄러 ONLOGON + HIGHEST 로 등록해 UAC 없이 승격 실행한다.
작업 등록은 관리자 권한이 필요해, 실패하면 HKCU Run 키로 폴백한다.
"""
import subprocess
import sys

TASK_NAME = "BandiDesk"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "BandiDesk"


def exe_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    return f'"{sys.executable}" "{sys.argv[0]}"'


def _schtasks(*args: str) -> bool:
    try:
        r = subprocess.run(["schtasks", *args], capture_output=True,
                           timeout=15, creationflags=0x08000000)
        return r.returncode == 0
    except Exception:
        return False


def is_enabled() -> bool:
    if sys.platform != "win32":
        return False
    if _schtasks("/query", "/tn", TASK_NAME):
        return True
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_VALUE)
            return True
    except Exception:
        return False


def set_enabled(on: bool) -> bool:
    if sys.platform != "win32":
        return False
    if on:
        if _schtasks("/create", "/tn", TASK_NAME, "/tr", exe_command(),
                     "/sc", "onlogon", "/rl", "highest", "/f"):
            return True
        try:
            import winreg
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
                winreg.SetValueEx(k, RUN_VALUE, 0, winreg.REG_SZ,
                                  exe_command())
            return True
        except Exception:
            return False
    ok = _schtasks("/delete", "/tn", TASK_NAME, "/f")
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, RUN_VALUE)
        ok = True
    except Exception:
        pass
    return ok
