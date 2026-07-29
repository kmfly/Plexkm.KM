# Plexkm.KM

Kodi 21 Omega용 Plex KM 스킨과 플러그인 소스입니다.

## 구성

- `skin.plex.km`: Plex KM 스킨
- `plugin.video.plex_km`: Plex 서버 연동, 동기화 및 PKM 홈 실행 플러그인

## 최초 공개 버전

- Skin: `1.0.0`
- Plugin: `1.0.0`

`skin.plex.km`은 `plugin.video.plex_km` 1.0.0 이상을 필수 의존성으로 사용합니다.
Kodi 저장소에서 스킨 설치를 선택하면 Kodi가 플러그인을 자동으로 설치한 뒤 스킨 설치를 완료합니다.

## 요구 사항

- Kodi 21 Omega
- Plex Media Server

## 설치

일반 사용자는 KM 저장소에서 Plex KM 스킨을 설치합니다.
개발 테스트용 ZIP은 저장소 루트에서 다음 PowerShell 명령으로 만들 수 있습니다.

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\build_release.ps1
```

생성 파일은 `dist` 폴더에 저장됩니다.

## 라이선스

- `plugin.video.plex_km`: MIT License
- `skin.plex.km`: 포함된 `LICENSE.txt` 및 글꼴별 라이선스 파일 참조

Plex KM 스킨은 Kodi Estuary를 기반으로 수정되었습니다.
Plex, Kodi 및 관련 상표권자와 공식 제휴된 프로젝트가 아닙니다.
