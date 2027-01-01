"""윈도우 시작 시 실행 (작업 스케줄러 최고 권한 우선, 레지스트리 폴백).

관리자 권한으로 계속 켜져야 하므로 Run 키(로그온마다 UAC) 대신
작업 스케줄러 ONLOGON + HIGHEST 로 등록해 UAC 없이 승격 실행한다.
등록 뒤 실제로 조회되는지 확인하고, 안 되면 HKCU Run 키로 폴백한다.
(등록 명령이 성공으로 끝나도 조회가 안 되는 경우가 있어, 그때는
체크 표시가 남지 않는 버그가 있었다.)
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


def _task_command() -> str:
    # schtasks /tr 은 따옴표가 겹치면 등록이 깨질 수 있어,
    # 공백 없는 경로는 따옴표 없이 넘긴다.
    if getattr(sys, "frozen", False) and " " not in sys.executable:
        return sys.executable
    return exe_command()


def _schtasks(*args: str) -> bool:
    try:
        r = subprocess.run(["schtasks", *args], capture_output=True,
                           timeout=15, creationflags=0x08000000)
        return r.returncode == 0
    except Exception:
        return False


def _registry_enabled() -> bool:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_VALUE)
            return True
    except Exception:
        return False


def is_enabled() -> bool:
    if sys.platform != "win32":
        return False
    if _schtasks("/query", "/tn", TASK_NAME):
        return True
    return _registry_enabled()


def set_enabled(on: bool) -> bool:
    if sys.platform != "win32":
        return False
    if on:
        if _schtasks("/create", "/tn", TASK_NAME, "/tr", _task_command(),
                     "/sc", "onlogon", "/rl", "highest", "/f") \
                and _schtasks("/query", "/tn", TASK_NAME):
            return True
        # 작업 등록이 실제로 안 잡히면 Run 키로 폴백하고 읽어 확인한다
        try:
            import winreg
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
                winreg.SetValueEx(k, RUN_VALUE, 0, winreg.REG_SZ,
                                  exe_command())
            return _registry_enabled()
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
    return ok and not is_enabled()
