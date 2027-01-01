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

from sprite_layers import CLICK, IDLE

KEY_HOLD_MS = 130       # 키보드 손 애니메이션 최소 표시 시간
CLICK_HOLD_MS = 90      # 클릭 해제 후에도 잠깐 유지


@dataclass
class OverlayState:
    mouse_state: str = IDLE       # idle / click (마우스 손 전용, 이동 애니메이션 없음)
    key_active: bool = False      # 키보드 손 전용, 한 손만
    _click_until_ms: float = 0.0
    _key_until_ms: float = 0.0
    _key_cycle_start_ms: float = 0.0

    def update(self, now_ms: float, cursor_x: float, cursor_y: float,
               mouse_down: bool, key_edge: bool,
               dt_ms: float = 16.0,
               key_down: bool = False) -> tuple[str, int, bool]:
        """한 프레임 진행. (마우스 손 상태, 위치 단계, 키보드 손 활성) 반환."""
        # --- 마우스 손: 클릭이 이동보다 우선 (같은 손 안에서의 우선순위) ---
        if mouse_down:
            self._click_until_ms = now_ms + CLICK_HOLD_MS
        self.mouse_state = CLICK if now_ms < self._click_until_ms else IDLE

        # --- 키보드 손: 독립, 한 손만 타닥. 꾹 누르고 있어도(게임 이동 키)
        # 통통 사이클로 계속 친다. 엣지만으로는 한 번 치고 멈추던 문제 수정. ---
        if key_edge:
            self._key_until_ms = now_ms + KEY_HOLD_MS
            self._key_cycle_start_ms = now_ms
        if key_down:
            phase = (now_ms - self._key_cycle_start_ms) % (KEY_HOLD_MS + 70)
            self.key_active = phase < KEY_HOLD_MS
        else:
            self.key_active = now_ms < self._key_until_ms

        return self.mouse_state, 0, self.key_active


@dataclass
class InputArbiter:
    """마지막 입력 장치 기준 자세 전환.

    패드가 계속 활성(스틱 유지/드리프트)이어도 키보드·마우스 입력이 오면
    그쪽이 이긴다. 패드는 한 번 놓았다 다시 입력할 때 복귀한다.
    """
    mode: str = "kbm"             # kbm / pad
    _pad_suppressed: bool = False

    def update(self, pad_active: bool, kbm_active: bool) -> str:
        if kbm_active:
            self.mode = "kbm"
            if pad_active:
                self._pad_suppressed = True
        elif pad_active and not self._pad_suppressed:
            self.mode = "pad"
        if not pad_active:
            self._pad_suppressed = False
        return self.mode
