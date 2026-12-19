# 영수짝 백엔드

영수짝 모바일 앱이 호출하는 FastAPI 서버입니다. 인증은 JWT이고, 데이터는 Postgres에 저장합니다.

## 실행

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
docker compose up -d
uvicorn app.main:app --reload --port 8001
```

8000번 포트가 Windows에서 막혀 있으면 다른 포트를 사용합니다. 문서는 [http://localhost:8001/docs](http://localhost:8001/docs)에서 볼 수 있습니다.

프론트 앱 origin은 `.env`의 `CORS_ORIGINS`에 넣습니다. 기본값은 `http://localhost:3000`, `http://localhost:4000`, `http://localhost:4001`입니다.

## 문서

- [개발 작업 목록](docs/TASKS.md)
- [모바일 API 명세](docs/API.md)

## 범위

회원가입, JWT 로그인, 기준정보, 영수증 인식·제출·목록을 제공합니다. 실제 OCR 서버, ERP 전표, 재무팀 확인 API는 포함하지 않습니다. 인식 API는 현재 빈 초안을 반환합니다.
