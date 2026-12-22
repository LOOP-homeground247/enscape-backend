# 영수짝 백엔드

영수짝 모바일 앱과 재무회계 웹이 호출하는 FastAPI 서버입니다. 인증은 JWT이고, 데이터는 Postgres에 저장합니다.

## 실행

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
docker compose up -d
uvicorn app.main:app --reload --port 8001
```

8000번 포트가 Windows에서 막혀 있으면 다른 포트를 사용합니다. 문서는 [http://localhost:8001/docs](http://localhost:8001/docs)에서 볼 수 있습니다.

프론트 앱은 `/api` 요청을 이 서버로 프록시합니다. 앱을 백엔드에 직접 붙일 때는 `.env`의 `CORS_ORIGINS`에 origin을 넣습니다.

영수증 인식은 `.env`의 OCR 키를 사용합니다. `GEMINI_API_KEY`, `OPENAI_API_KEY`, `GOOGLE_CLOUD_VISION_API_KEY`, `LLM_KEY` 중 사용할 모델의 키를 넣으면 `GET /api/ocr/models`에 표시됩니다. 사내 LLM은 enscape24 Wi-Fi에서만 접속됩니다.

## 문서

- [개발 작업 목록](docs/TASKS.md)
- [모바일 API 명세](docs/API.md)
- 웹 API 명세는 프론트 저장소 `enscape-web/docs/API.md`를 따릅니다.
- [검증 작업 API](docs/WEB_JOBS.md)

## 범위

회원가입, JWT 로그인, 기준정보, 영수증 인식·제출·목록을 제공합니다. 인식 API는 선택한 OCR 모델로 영수증 항목을 읽습니다. 한 사진에 영수증이 여러 장이면 LLM으로 위치를 찾아 장마다 읽습니다. 재무회계 웹의 `/api/web` 로그인, 검증 목록, 영수증 확인·수정·재제출도 제공합니다. 관리자 검증 작업은 ERP 전표 엑셀과 서버 제출 영수증을 작업 단위로 저장·비교합니다. 실제 ERP 전표 등록 API는 포함하지 않습니다.
