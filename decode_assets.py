"""assets/*.png.b64 를 PNG로 복원한다 (GitHub 텍스트 푸시용)."""
import base64
from pathlib import Path

ROOT = Path(__file__).parent / "assets"
for b64 in ROOT.rglob("*.png.b64"):
    out = b64.with_suffix("")  # .png
    out.write_bytes(base64.b64decode(b64.read_text()))
    print(out.relative_to(ROOT.parent))
