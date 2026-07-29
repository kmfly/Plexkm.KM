# Plexkm.KM

Kodi 21 Omega용 Plex KM 스킨과 플러그인 소스입니다.

## 구성

- `skin.plex.km`: Plex KM 스킨
- `plugin.video.plex_km`: Plex 서버 연동, 동기화 및 PKM 홈 실행 플러그인

## 공개 버전

- Skin: `1.0.1`
- Plugin: `1.0.1`

스킨과 플러그인은 각각 독립적으로 설치합니다. 스킨 설치 과정에서 플러그인을 필수 의존성으로 자동 설치하지 않습니다.

## 요구 사항

- Kodi 21 Omega
- Plex Media Server

## 설치 순서

1. Plexkm.KM 저장소를 설치합니다.
2. 저장소의 `외형 → 스킨`에서 `Plex KM Skin`을 설치하고 스킨으로 전환합니다.
3. 화면 안내에 따라 저장소의 `비디오 애드온`에서 `Plex KM`을 설치합니다.
4. 플러그인 설치 화면을 닫으면 PKM 홈이 자동으로 시작됩니다.

개발 테스트용 ZIP은 저장소 루트에서 다음 PowerShell 명령으로 만듭니다.

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\build_release.ps1
```

생성 파일은 `dist` 폴더에 저장됩니다.

## 라이선스

- `plugin.video.plex_km`: MIT License
- `skin.plex.km`: 포함된 `LICENSE.txt` 및 글꼴별 라이선스 파일 참조

Plex KM 스킨은 Kodi Estuary를 기반으로 수정되었습니다.
Plex, Kodi 및 관련 상표권자와 공식 제휴된 프로젝트가 아닙니다.