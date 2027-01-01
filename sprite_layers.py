"""전체 프레임 스프라이트 선택.

손 패치 합성은 손목 번짐/책상 선 끊김을 만들어 폐기했다.
상태마다 기준 이미지에서 통째로 그린 프레임을 쓴다.
손 역할 고정: 왼쪽 손=마우스, 오른쪽 손=키보드(한 손만).
시선/고개는 7시 방향 고정.
"""
from pathlib import Path

from PIL import Image

IDLE = "idle"
MOUSE_MOVE = "mouse_move"
CLICK = "click"
KEY = "key"

_FILES = {
    (IDLE, False): "moomin_idle.png",
    (IDLE, True): "moomin_key.png",
    (CLICK, False): "moomin_click.png",
    (CLICK, True): "moomin_both.png",
    (MOUSE_MOVE, False): "moomin_mouse_move.png",
    (MOUSE_MOVE, True): "moomin_both.png",
}


def load_frames(asset_dir: Path, width: int):
    """{(마우스 상태, 키보드 활성): 프레임} 을 width로 스케일해 반환."""
    frames = {}
    for key, name in _FILES.items():
        img = Image.open(asset_dir / name).convert("RGBA")
        h = max(1, round(img.height * width / img.width))
        frames[key] = img.resize((width, h), Image.LANCZOS)
    return frames
