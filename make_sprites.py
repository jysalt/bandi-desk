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
NAMES = ("moomin_idle", "moomin_click", "moomin_key", "moomin_both")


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


def main() -> None:
    for name in NAMES:
        src = next(FRAMES.glob(name + ".*"))
        img = Image.open(src).convert("RGB").crop(CROP)
        img = img.resize((WIDTH, round(img.height * WIDTH / img.width)),
                         Image.LANCZOS)
        img = fill_white_desk(remove_background(img))
        path = OUT / (name + ".png")
        img.save(path)
        (OUT / (name + ".png.b64")).write_text(
            base64.b64encode(path.read_bytes()).decode())
        print(name, img.size)


if __name__ == "__main__":
    main()
