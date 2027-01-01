import sys
import os
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from input_win import ELEVATED_FLAG, _without_pyinstaller_env, relaunch_elevated
from overlay_logic import InputArbiter, OverlayState
from sprite_layers import CLICK, IDLE


class TestOverlayLogic(unittest.TestCase):
    def test_idle_default(self):
        s = OverlayState()
        self.assertEqual(s.update(0, 500, 500, False, False), (IDLE, 0, False))

    def test_click_mouse_hand_only(self):
        s = OverlayState()
        state, _, key = s.update(0, 500, 500, True, False)
        self.assertEqual(state, CLICK)
        self.assertFalse(key)  # 클릭해도 키보드 손은 안 움직임
        state, _, _ = s.update(50, 500, 500, False, False)
        self.assertEqual(state, CLICK)  # 유지 시간
        state, _, _ = s.update(500, 500, 500, False, False)
        self.assertEqual(state, IDLE)

    def test_key_one_hand_no_alternation(self):
        s = OverlayState()
        t = 0
        for _ in range(4):
            state, _, key = s.update(t, 500, 500, False, True)
            self.assertTrue(key)
            self.assertEqual(state, IDLE)  # 마우스 손은 키보드로 안 감
            t += 200
            _, _, key = s.update(t, 500, 500, False, False)
            self.assertFalse(key)
            t += 200

    def test_simultaneous_click_and_key(self):
        s = OverlayState()
        state, _, key = s.update(0, 500, 500, True, True)
        self.assertEqual(state, CLICK)
        self.assertTrue(key)  # 양쪽 손 동시

    def test_mouse_move_no_animation(self):
        s = OverlayState()
        s.update(0, 500, 500, False, False)
        # 빠르게 움직여도 이동 애니메이션 없이 idle 유지
        self.assertEqual(s.update(16, 900, 900, False, False), (IDLE, 0, False))
        self.assertEqual(s.update(32, 100, 100, False, False), (IDLE, 0, False))

    def test_key_held_keeps_bouncing(self):
        # 게임 이동 키를 꾹 눌러도 한 번 치고 멈추지 않는다
        s = OverlayState()
        _, _, key = s.update(0, 0, 0, False, True, key_down=True)
        self.assertTrue(key)
        _, _, key = s.update(150, 0, 0, False, False, key_down=True)
        self.assertFalse(key)  # 통통 사이클의 쉼 구간
        _, _, key = s.update(250, 0, 0, False, False, key_down=True)
        self.assertTrue(key)   # 다시 침
        _, _, key = s.update(1000, 0, 0, False, False, key_down=False)
        self.assertFalse(key)

    def test_kbm_wins_over_held_pad(self):
        # 패드 스틱 유지/드리프트 중에도 키보드·마우스 입력이 이긴다
        a = InputArbiter()
        self.assertEqual(a.update(True, False), "pad")
        self.assertEqual(a.update(True, True), "kbm")
        self.assertEqual(a.update(True, False), "kbm")   # 패드 놓기 전엔 유지
        self.assertEqual(a.update(False, False), "kbm")
        self.assertEqual(a.update(True, False), "pad")   # 다시 입력하면 복귀


    def test_elevation_strips_pyinstaller_env(self):
        # 승격 재실행 시 onefile 부모 환경변수가 새 exe로 넘어가면
        # "invalid originating onefile parent process" 오류가 난다
        os.environ["_PYI_PARENT_PROCESS_LEVEL"] = "1"
        os.environ["_MEIPASS2"] = "x"
        os.environ["BANDI_KEEP"] = "1"
        try:
            with _without_pyinstaller_env():
                self.assertNotIn("_PYI_PARENT_PROCESS_LEVEL", os.environ)
                self.assertNotIn("_MEIPASS2", os.environ)
                self.assertEqual(os.environ["BANDI_KEEP"], "1")
            self.assertEqual(os.environ["_PYI_PARENT_PROCESS_LEVEL"], "1")
        finally:
            for k in ("_PYI_PARENT_PROCESS_LEVEL", "_MEIPASS2", "BANDI_KEEP"):
                os.environ.pop(k, None)

    def test_no_elevation_loop(self):
        # 승격 재실행으로 뜬 프로세스는 다시 승격하지 않는다 (루프 방지)
        old = sys.argv
        sys.argv = [old[0], ELEVATED_FLAG]
        try:
            self.assertFalse(relaunch_elevated())
        finally:
            sys.argv = old


if __name__ == "__main__":
    unittest.main()
