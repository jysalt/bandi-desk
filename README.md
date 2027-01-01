# 반디데스크

사용자가 마우스를 움직이거나 클릭하고, 키보드를 치는 것을 무민이 따라 하는
Windows용 투명 오버레이입니다.

- 고개·시선은 7시 방향 고정 (커서를 따라가지 않아요)
- 손 역할 고정: 왼쪽 손은 항상 마우스, 오른쪽 손은 항상 키보드
  (양손으로 키보드 치는 일 없음, 좌/우 번갈아 없음)
- 마우스 이동: 마우스 손이 패드 위에서 커서 방향/속도로 움직임
- 마우스 클릭: 마우스 손 눌림
- 키보드 입력: 키보드 손만 타닥
- 동시 입력 시 양쪽 손 동시 애니메이션
- 드래그로 위치 이동, 우클릭 메뉴로 크기 조절/종료, 항상 위에 표시

## 보안

- 입력 감지는 `GetAsyncKeyState` / `GetCursorPos` 폴링만 사용합니다.
- **어떤 키를 눌렀는지는 기록·저장·전송하지 않습니다.** 눌림 여부(bool)만 봅니다.
- 자동실행 등록, 서비스 설치, 네트워크 통신이 없습니다.

## 실행

`bandi-desk.exe` 더블클릭. 소스로 실행하려면:

```
pip install Pillow
python moomin_overlay.py
```

## exe 빌드

- GitHub Actions: `.github/workflows/build-exe.yml`이 Windows에서
  `bandi-desk.exe`를 빌드해 아티팩트로 올려줍니다.
- 로컬: Windows에서 `build_exe.bat` 실행.

## 스프라이트 다시 만들기

기준 이미지를 `assets/source.webp`로 교체한 뒤 `python make_sprites.py`.
`assets/moomin_idle.png`, `moomin_mouse_move.png`, `moomin_click.png`,
상태별 전체 프레임 5장이 생성됩니다.
