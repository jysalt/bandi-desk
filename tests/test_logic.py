import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from overlay_logic import OverlayState, quantize_offset
from sprite_layers import CLICK, IDLE, MOUSE_MOVE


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

    def test_mouse_move_direction(self):
        s = OverlayState()
        s.update(0, 500, 500, False, False)
        state, offset, _ = s.update(16, 560, 500, False, False)
        self.assertEqual(state, MOUSE_MOVE)
        self.assertGreater(offset, 0)
        s2 = OverlayState()
        s2.update(0, 500, 500, False, False)
        state, offset, _ = s2.update(16, 440, 500, False, False)
        self.assertEqual(state, MOUSE_MOVE)
        self.assertLess(offset, 0)

    def test_quantize_offset(self):
        self.assertEqual(quantize_offset(0.4), 0)
        self.assertEqual(quantize_offset(9), 2)
        self.assertEqual(quantize_offset(-9), -2)

    def test_move_then_click_offset_zero(self):
        s = OverlayState(); s.update(0,0,0,False,False)
        for i in range(1,10): s.update(i*16,i*50,0,False,False)
        state, offset, _ = s.update(200,450,0,True,False)
        self.assertEqual((state,offset),(CLICK,0))

    def test_move_then_stop_offset_zero(self):
        s = OverlayState(); s.update(0,0,0,False,False)
        for i in range(1,10): s.update(i*16,i*50,0,False,False)
        for t in range(200,800,16):
            state, offset, _ = s.update(t,450,0,False,False)
            if state==IDLE: self.assertEqual(offset,0)


if __name__ == "__main__":
    unittest.main()
