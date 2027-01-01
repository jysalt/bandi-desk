"""반디데스크 상태 머신 (입력 장치와 분리된 순수 로직).

손 역할 고정: 왼쪽 손은 항상 마우스, 오른쪽 손은 항상 키보드.
양손으로 키보드를 치는 상태는 없고, 좌/우 번갈아도 없다.
마우스 상태와 키보드 상태는 독립이라 동시 입력 시 양쪽 손이
동시에 애니메이션된다. 시선/고개는 7시 방향 고정, 커서를 따라가지 않는다.

보안 원칙: 어떤 키가 눌렸는지는 이 모듈에 들어오지 않는다.
호출자는 '키 눌림 엣지(bool)', '마우스 버튼 눌림(bool)', 커서 좌표만 넘긴다.
키 내용 기록/저장/전송 없음.
"""
from dataclasses import dataclass

from sprite_layers import CLICK, IDLE, MOUSE_MOVE

KEY_HOLD_MS = 130       # 키보드 손 애니메이션 최소 표시 시간
CLICK_HOLD_MS = 90      # 클릭 해제 후에도 잠깐 유지
MOVE_HOLD_MS = 140      # 마지막 마우스 이동 후 유지 시간
MOVE_SPEED_MIN = 0.04   # px/ms, 이보다 느리면 이동으로 안 봄
OFFSET_STEPS = (-2, -1, 0, 1, 2)  # 마우스 손 위치 단계 (사전 베이킹)


def quantize_offset(value: float) -> int:
    return max(-2, min(2, round(value)))


@dataclass
class OverlayState:
    mouse_state: str = IDLE       # idle / mouse_move / click (마우스 손 전용)
    offset: float = 0.0           # 마우스 손 위치 (-2..2, +는 오른쪽)
    key_active: bool = False      # 키보드 손 전용, 한 손만
    _click_until_ms: float = 0.0
    _key_until_ms: float = 0.0
    _move_until_ms: float = 0.0
    _prev_cursor: tuple[float, float] | None = None

    def update(self, now_ms: float, cursor_x: float, cursor_y: float,
               mouse_down: bool, key_edge: bool,
               dt_ms: float = 16.0) -> tuple[str, int, bool]:
        """한 프레임 진행. (마우스 손 상태, 위치 단계, 키보드 손 활성) 반환."""
        # --- 마우스 이동: 방향/속도로 손 위치 결정 (시선은 고정) ---
        if self._prev_cursor is not None and dt_ms > 0:
            vx = (cursor_x - self._prev_cursor[0]) / dt_ms
            vy = (cursor_y - self._prev_cursor[1]) / dt_ms
            speed = (vx * vx + vy * vy) ** 0.5
            if speed >= MOVE_SPEED_MIN:
                self._move_until_ms = now_ms + MOVE_HOLD_MS
                target = max(-2.0, min(2.0, vx * 1.6))
                alpha = min(1.0, dt_ms / 60.0)
                self.offset += (target - self.offset) * alpha
        self._prev_cursor = (cursor_x, cursor_y)
        if now_ms >= self._move_until_ms:
            self.offset *= max(0.0, 1.0 - dt_ms / 120.0)  # 제자리로 복귀

        # --- 마우스 손: 클릭이 이동보다 우선 (같은 손 안에서의 우선순위) ---
        if mouse_down:
            self._click_until_ms = now_ms + CLICK_HOLD_MS
        if now_ms < self._click_until_ms:
            self.mouse_state = CLICK
        elif now_ms < self._move_until_ms:
            self.mouse_state = MOUSE_MOVE
        else:
            self.mouse_state = IDLE

        # --- 키보드 손: 독립, 한 손만 타닥. 반복 입력은 유지 시간 연장 ---
        if key_edge:
            self._key_until_ms = now_ms + KEY_HOLD_MS
        self.key_active = now_ms < self._key_until_ms

        # idle/click 프레임은 offset 0만 베이킹됨. 이동 후 정지/클릭 시
        # 비0 offset을 반환하면 없는 프레임 키로 예외가 나 폴링이 끊긴다.
        offset = quantize_offset(self.offset) if self.mouse_state == MOUSE_MOVE else 0
        return self.mouse_state, offset, self.key_active
