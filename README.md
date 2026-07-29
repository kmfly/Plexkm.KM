# Plexkm.KM

Kodi 21 Omega용 Plex KM 스킨과 플러그인 소스입니다.

## 구성

- `skin.plex.km`: Plex KM 스킨
- `plugin.video.plex_km`: Plex 서버 연동, 동기화 및 PKM 홈 실행 플러그인

## 공개 버전

- Skin: `1.0.1`
- Plugin: `1.0.2`

스킨과 플러그인은 각각 독립적으로 설치합니다. 어느 항목을 먼저 설치해도 안전하게 안내하고 대기합니다.

## 설치 방법

### 스킨을 먼저 설치하는 경우

1. KM 저장소의 `외형 → 스킨`에서 `Plex KM Skin`을 설치하고 전환합니다.
2. 화면 안내에 따라 KM 저장소의 `비디오 애드온`에서 `Plex KM`을 설치합니다.
3. 플러그인 설치 화면을 닫으면 PKM 홈이 시작됩니다.

### 플러그인을 먼저 설치하는 경우

1. KM 저장소의 `비디오 애드온`에서 `Plex KM`을 설치합니다.
2. `Plex KM Skin`이 없으면 KM 저장소의 `외형 → 스킨`에서 설치하라는 안내가 표시됩니다.
3. 스킨이 설치돼 있지만 활성화되지 않았으면 `Plex KM Skin`으로 전환하라는 안내가 표시됩니다.
4. 스킨 설치와 전환이 완료되면 PKM 초기화와 홈 실행이 한 번만 진행됩니다.

## 요구 사항

- Kodi 21 Omega
- Plex Media Server

## 빌드

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\build_release.ps1
```

생성 파일은 `dist` 폴더에 저장됩니다.

## 라이선스

- `plugin.video.plex_km`: MIT License
- `skin.plex.km`: 포함된 `LICENSE.txt` 및 글꼴별 라이선스 파일 참조

Plex KM 스킨은 Kodi Estuary를 기반으로 수정되었습니다.
Plex, Kodi 및 관련 상표권자와 공식 제휴된 프로젝트가 아닙니다.