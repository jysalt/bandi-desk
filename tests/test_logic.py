import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from overlay_logic import OverlayState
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


if __name__ == "__main__":
    unittest.main()
