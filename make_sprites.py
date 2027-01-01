"""상태별 전체 프레임 원본에서 투명 스프라이트를 만든다.

손 패치 합성은 손목 번짐/책상 선 끊김을 만들어 폐기했다.
각 상태는 기준 이미지(흰자 순백, 동공 밝은 하늘색, 입 없음,
고개 7시)에서 통째로 그린 프레임을 쓴다.
원본 프레임은 assets/frames/ 에 둔다.
"""
import base64
from collections import deque
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).parent
FRAMES = HERE / "assets" / "frames"
OUT = HERE / "assets"
CROP = (280, 120, 1480, 860)  # 귀 위 여백 확보 (귀 잘림 방지)
WIDTH = 1000
NAMES = ("moomin_idle", "moomin_click")
# 키보드 손 폴리곤 (1000x617 스프라이트 좌표). 손목 각도를 바꾸지 않고
# 손 전체를 위로 옮겨 통통 치는 프레임을 만든다.
KEY_HAND_POLY = [(592, 458), (545, 482), (515, 512), (508, 532),
                 (522, 546), (548, 548), (572, 540), (585, 528),
                 (625, 514), (658, 502), (668, 494), (640, 472), (615, 460)]
KEY_BOUNCE_DY = 18


def remove_background(img: Image.Image) -> Image.Image:
    """가장자리에서 연결된 밝은 배경만 투명하게."""
    img = img.convert("RGB")
    w, h = img.size
    # 선의 작은 틈으로 배경이 몸통 안으로 새지 않게, 어두운 픽셀을
    # 팽창시킨 마스크로 벽을 만든다
    gray = img.convert("L").point(lambda v: 255 if v < 242 else 0)
    wall = gray.filter(ImageFilter.MaxFilter(9)).load()
    px = img.load()
    seen = bytearray(w * h)
    q = deque()
    for x in range(w):
        q += [(x, 0), (x, h - 1)]
    for y in range(h):
        q += [(0, y), (w - 1, y)]
    while q:
        x, y = q.popleft()
        if seen[y * w + x]:
            continue
        r, g, b = px[x, y]
        if wall[x, y] or r < 235 or g < 235 or b < 235:
            continue
        seen[y * w + x] = 1
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < w and 0 <= ny < h:
                q.append((nx, ny))
    out = img.convert("RGBA")
    alpha = Image.new("L", (w, h), 255)
    ap = alpha.load()
    for y in range(h):
        for x in range(w):
            if seen[y * w + x]:
                ap[x, y] = 0
    out.putalpha(alpha)
    return out


def fill_white_desk(img: Image.Image) -> Image.Image:
    """책상 선 아래 면을 흰색으로 채워 투명 배경과 구분되게 한다.

    책상 선은 프레임 좌표에서 y = 576 + 0.161 * x_crop (실측).
    리사이즈 후 좌표로 환산해 그 아래 투명 픽셀만 흰색 불투명으로.
    """
    w, h = img.size
    scale = w / (CROP[2] - CROP[0])
    y0 = scale * (576 - CROP[1])
    y1 = y0 + 0.161 * w
    desk = Image.new("L", (w, h), 0)
    ImageDraw.Draw(desk).polygon([(0, y0), (w, y1), (w, h), (0, h)], fill=255)
    white = Image.new("RGBA", (w, h), (255, 255, 255, 255))
    # 책상 영역을 먼저 깔고 스프라이트를 위에 합성 (선/패드/키보드 유지)
    base = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    base.paste(white, (0, 0), desk)
    base.alpha_composite(img)
    return base


def bounce_keyboard_hand(img: Image.Image) -> Image.Image:
    """키보드 손 전체를 손목 각도 그대로 위로 옮긴 프레임.

    손목 꺾기/손가락 처짐 없이 통통 튀는 느낌만 낸다.
    원래 손 자리 아래 키보드는 옆 키를 복제해 메운다.
    """
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).polygon(KEY_HAND_POLY, fill=255)
    hand = Image.new("RGBA", img.size, (0, 0, 0, 0))
    hand.paste(img, (0, 0), mask.filter(ImageFilter.MinFilter(5)))
    base = img.copy()
    white = Image.new("RGBA", img.size, (255, 255, 255, 255))
    base.paste(white, (0, 0), mask.filter(ImageFilter.MaxFilter(5)))
    clone = img.crop((600, 500, 695, 555))
    cmask = Image.new("L", (95, 55), 0)
    ImageDraw.Draw(cmask).polygon(
        [(x - 505, y - 500) for x, y in KEY_HAND_POLY], fill=255)
    base.paste(clone, (505, 500), cmask.filter(ImageFilter.MinFilter(3)))
    base.alpha_composite(hand, (0, -KEY_BOUNCE_DY))
    return base


def save(img: Image.Image, name: str) -> None:
    path = OUT / (name + ".png")
    img.save(path)
    (OUT / (name + ".png.b64")).write_text(
        base64.b64encode(path.read_bytes()).decode())
    print(name, img.size)


def main() -> None:
    made = {}
    for name in NAMES:
        src = next(FRAMES.glob(name + ".*"))
        img = Image.open(src).convert("RGB").crop(CROP)
        img = img.resize((WIDTH, round(img.height * WIDTH / img.width)),
                         Image.LANCZOS)
        img = fill_white_desk(remove_background(img))
        made[name] = img
        save(img, name)
    # key = idle에서 키보드 손만 통통, both = click에서 키보드 손만 통통
    save(bounce_keyboard_hand(made["moomin_idle"]), "moomin_key")
    save(bounce_keyboard_hand(made["moomin_click"]), "moomin_both")


if __name__ == "__main__":
    main()
