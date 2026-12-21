# 영수짝 모바일 API

프론트 `enscape-app`이 호출하는 서버 계약입니다. 앱은 브라우저에서 `/api`로 요청하고, Next.js가 이 백엔드로 프록시합니다.

## 공통

- 서버 Base URL: `http://localhost:8001/api`
- 앱 Base URL: `/api` (Next.js rewrite → 백엔드)
- 로컬 백엔드 주소는 프론트 환경 변수 `BACKEND_URL`입니다. 기본값은 `http://127.0.0.1:8001`입니다.
- 인증: `Authorization: Bearer <token>` 또는 쿠키 `yeongsujjak_token`
- 응답 형식: `application/json`
- 파일 업로드: `multipart/form-data`
- 오류 형식:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "프로젝트는 필수입니다."
  }
}
```

| HTTP | code | 의미 |
| --- | --- | --- |
| 400 | `VALIDATION_ERROR` | 요청 값 오류 |
| 401 | `UNAUTHORIZED` | 인증 필요 또는 아이디·비밀번호 불일치 |
| 404 | `NOT_FOUND` | 대상 없음 |
| 409 | `CONFLICT` | 이미 사용 중인 아이디 |
| 413 | `FILE_TOO_LARGE` | 파일 용량 초과 |
| 415 | `UNSUPPORTED_MEDIA_TYPE` | 허용되지 않은 파일 형식 |
| 503 | `OCR_UNAVAILABLE` | 영수증 인식 불가 |

카드번호와 카드 소유자는 요청·응답·저장 대상이 아닙니다. 비밀번호는 응답에 포함하지 않습니다.

헬스체크는 인증 없이 `GET /health`, `GET /health/db`로 확인합니다.

## 인증

JWT는 HS256으로 서명합니다. 비밀키는 환경 변수 `JWT_SECRET`입니다. 토큰 유효 기간은 7일입니다.

페이로드: `sub`, `username`, `name`, `department`, `role`, `iat`, `exp`

로그인·회원가입 성공 시 JSON으로 토큰을 반환하고, `HttpOnly` 쿠키 `yeongsujjak_token`에도 같은 JWT를 저장합니다.

### `POST /api/auth/signup`

요청:

```json
{
  "department": "시스템개발팀",
  "name": "홍길동",
  "username": "hong",
  "password": "receipt123"
}
```

| 필드 | 규칙 |
| --- | --- |
| `department` | 필수. 앞뒤 공백 제거 후 `GET /api/departments` 목록에 있는 부서명 |
| `name` | 필수. 앞뒤 공백 제거 후 1자 이상 |
| `username` | 필수. 영문 소문자, 숫자, `_`만. 3~20자. 대문자는 소문자로 바꿉니다 |
| `password` | 필수. 8자 이상 |

응답 `201`:

```json
{
  "token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "tokenType": "Bearer",
  "expiresIn": 604800,
  "user": {
    "id": "usr_01",
    "username": "hong",
    "name": "홍길동",
    "role": "일반 사원",
    "department": "시스템개발팀"
  }
}
```

이미 있는 아이디면 `409 CONFLICT`입니다.

### `POST /api/auth/login`

요청:

```json
{
  "username": "hong",
  "password": "receipt123"
}
```

응답 `200`: 회원가입 성공과 같은 형식입니다.

아이디가 없거나 비밀번호가 틀리면 `401 UNAUTHORIZED`와 `아이디 또는 비밀번호가 올바르지 않습니다.`를 반환합니다.

### `POST /api/auth/logout`

쿠키의 JWT를 삭제합니다.

응답 `200`:

```json
{
  "ok": true
}
```

### 인증이 필요한 요청

`GET /api/me`를 포함한 보호 API는 아래 중 하나로 요청자를 식별합니다.

1. `Authorization: Bearer <JWT>`
2. 쿠키 `yeongsujjak_token`

토큰이 없거나 서명이 틀리거나 만료되었거나, 토큰의 사용자가 더 이상 없으면 `401 UNAUTHORIZED`입니다. `Authorization` 헤더가 유효하지 않아도 쿠키의 JWT가 유효하면 쿠키로 인증합니다.

## 현재 사용자

### `GET /api/me`

응답:

```json
{
  "id": "usr_01",
  "username": "hong",
  "name": "홍길동",
  "role": "일반 사원",
  "department": "시스템개발팀"
}
```

## 부서 목록

### `GET /api/departments`

회원가입 화면의 부서 선택에 사용합니다. 로그인 없이 호출할 수 있습니다. 조직도 부서 데이터를 내려 주며, 회사 루트인 `(주)인스케이프`는 포함하지 않습니다.

응답:

```json
{
  "items": [
    {
      "id": "69",
      "name": "시스템개발팀"
    }
  ]
}
```

## 사원 검색

### `GET /api/employees?query=`

`query`는 이름 또는 부서입니다. 빈 문자열이면 빈 목록을 반환합니다. 동명이인이 있으면 모두 반환합니다.

조직도 사원 데이터를 검색합니다. `department`는 소속 부서명입니다.

응답:

```json
{
  "items": [
    {
      "id": "emp_69_1",
      "name": "김민수",
      "department": "시스템개발팀"
    }
  ]
}
```

## 프로젝트

### `GET /api/projects`

사용 정보 화면의 프로젝트 선택에 사용합니다. `id`는 프로젝트 번호, `name`은 프로젝트명입니다.

응답:

```json
{
  "items": [
    {
      "id": "CSP2609007",
      "name": "LGES NFF FDC Data 생성 및 PC 부하 모니터링 개발"
    }
  ]
}
```

## 비용 계정

### `GET /api/expense-categories`

계정과목과 세부계정을 제공합니다. 목록은 `app/data/accounts.json` 시드를 기준으로 하며, 세부계정이 없는 계정은 `subs`가 빈 배열입니다.

응답:

```json
{
  "items": [
    {
      "account": "부가세대급금",
      "subs": []
    },
    {
      "account": "(판)복리후생비",
      "subs": [
        { "name": "조식대" },
        { "name": "중식대" }
      ]
    }
  ]
}
```

## OCR 모델

### `GET /api/ocr/models`

촬영 화면의 모델 선택에 사용합니다. 로그인한 사용자만 호출할 수 있습니다.

응답:

```json
{
  "items": [
    {
      "id": "gemini-4-carbon",
      "name": "Gemini 4 Carbon",
      "provider": "Google",
      "description": "영수증 사진에서 항목을 읽습니다.",
      "configured": true
    }
  ]
}
```

지원 모델은 OCR 프로젝트와 같습니다.

| id | 이름 |
| --- | --- |
| `gemini-4-carbon` | Gemini 4 Carbon |
| `gpt-6.2-sol` | GPT-6.2 Sol |
| `qwen-3.5-27b` | Qwen 3.5 27B |
| `google-cloud-vision` | Google Cloud Vision OCR |

키가 없는 모델은 `configured: false`입니다.

## 영수증 인식

### `POST /api/receipts/recognize`

사진 한 장을 보냅니다. 서버는 LLM으로 사진 속 영수증 위치를 찾고, 한 장이면 기존처럼 원본을 읽습니다. 여러 장이면 영수증마다 잘라 읽습니다.

요청: `multipart/form-data`

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| `file` | file | 영수증 이미지. `image/*` |
| `model` | string | 선택. OCR 모델 id. 생략하면 사용 가능한 첫 모델 |

응답:

```json
{
  "items": [
    {
      "doc": "카드매출전표",
      "tax": "taxable",
      "aiNote": "",
      "values": {
        "biz": "312-00-04175",
        "merchant": "가람한식당",
        "date": "2026-12-16",
        "approval": "30418826",
        "total": 66000,
        "supply": 60000,
        "exempt": 0,
        "vat": 6000
      },
      "states": {
        "biz": "ai",
        "merchant": "ai",
        "date": "ai",
        "approval": "ai",
        "total": "ai",
        "supply": "ai",
        "exempt": "ai",
        "vat": "ai"
      },
      "image": null
    }
  ]
}
```

여러 장인 경우 각 항목의 `image`에 잘라 낸 원본을 넣습니다.

```json
{
  "image": {
    "mimeType": "image/jpeg",
    "name": "receipt-1.jpg",
    "base64": "/9j/4AAQSkZJRgABAQ..."
  }
}
```

규칙:

- 읽지 못한 필드는 키를 생략하거나 값을 `null`로 둡니다. `0`으로 채우지 않습니다.
- `states`의 값은 `ai`, `entered`, `unknown`, `na`, `zero`입니다.
- `doc`은 `미확인`, `카드매출전표`, `현금영수증`, `세금계산서/계산서`, `카드사 이용확인서`, `거래명세표`, `주문내역`, `간이영수증`, `해외 영수증`, `기타` 중 하나입니다.
- `tax`는 `unknown`, `taxable`, `exempt`, `mixed`, `foreign` 중 하나입니다.
- `aiNote`는 손글씨 비고 초안입니다. 계정과목이나 금액에 자동 반영하지 않습니다.
- 카드번호와 카드 소유자는 인식 결과에도 넣지 않습니다.
- 사진에 영수증이 한 장이면 `items`는 1건이고 `image`는 `null`입니다. 앱은 올린 원본을 그대로 씁니다.
- 사진에 영수증이 여러 장이면 `items`는 장수만큼이고, 각 항목의 `image`는 해당 영수증만 잘라 낸 그림입니다.
- 위치 감지에 실패하면 사진 전체를 영수증 한 장으로 읽습니다.
- 인식 처리 자체가 실패하면 `503 OCR_UNAVAILABLE`입니다.

## 금액 검산

### `POST /api/receipts/validate-amounts`

총 결제금액, 과세 공급가액, 면세 물품가액, 부가세를 규칙으로 검산합니다. 원본 값은 바꾸지 않고 계산 후보와 결과만 반환합니다. 로그인이 필요합니다.

요청 예:

```json
{
  "currency": "KRW",
  "tax": "mixed",
  "compositionComplete": true,
  "values": {
    "total": "18000",
    "supply": "10000",
    "exempt": "",
    "vat": "1000"
  },
  "states": {
    "total": "entered",
    "supply": "entered",
    "vat": "entered"
  }
}
```

- 빈 값과 명시적 `0`을 구분합니다.
- 세액 구성이 확인되고 한 항목만 비어 있으면 계산 후보를 반환합니다.
- 네 값이 독립 입력이고 합계가 같으면 `MATCHED`입니다. 계산값이 포함되면 `MATCHED`로 보지 않습니다.
- 합계 불일치는 `MISMATCH`, 잘못된 금액은 `INVALID`입니다.
- 부가세 제외 금액과 비용처리 금액은 `총 결제금액 - 부가세`입니다.

## 영수증 제출

### `POST /api/receipts`

비용처리 금액은 서버가 `총 결제금액 - 부가세`로 다시 계산합니다. 둘 중 하나라도 없으면 `null`입니다. `INVALID` 또는 `MISMATCH`이면 제출을 거절합니다.

요청: `multipart/form-data`

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| `payload` | JSON string | 아래 제출 본문 |
| `receipt` | file | 영수증 원본 |
| `evidence` | file[] | 추가 증빙. 이미지 또는 PDF |

`payload`:

```json
{
  "doc": "카드매출전표",
  "tax": "taxable",
  "values": {
    "biz": "312-00-04175",
    "merchant": "가람한식당",
    "date": "2026-12-16",
    "approval": "30418826",
    "total": "66000",
    "supply": "60000",
    "exempt": "0",
    "vat": "6000"
  },
  "states": {
    "biz": "entered",
    "merchant": "entered",
    "date": "entered",
    "approval": "entered",
    "total": "entered",
    "supply": "entered",
    "exempt": "zero",
    "vat": "entered"
  },
  "account": "(판)복리후생비",
  "sub": "중식대",
  "project": "공통 업무",
  "people": [
    {
      "name": "김민수",
      "type": "사내",
      "detail": "기술팀"
    }
  ],
  "note": "",
  "evidenceChoice": "no"
}
```

`people.type`은 `사내` 또는 `외부`입니다.

응답:

```json
{
  "id": "rcpt_001",
  "status": "검증 대기",
  "issues": [],
  "netAmount": 60000,
  "submittedAt": "2026-12-19T06:00:00.000Z"
}
```

상태 규칙:

- 미확인 값, 금액 합계 불일치, 추가 증빙 첨부처럼 재무 확인이 필요한 항목이 있으면 `확인 요청`
- 그 외에는 `검증 대기`

## 내 영수증

### `GET /api/receipts?status=`

`status`는 `all`, `검증 대기`, `확인 요청`입니다. 생략하면 전체입니다. 로그인한 사용자가 제출한 영수증만 반환합니다.

응답:

```json
{
  "items": [
    {
      "id": "rcpt_001",
      "merchant": "가람한식당",
      "date": "2026-12-16",
      "sub": "중식대",
      "total": 66000,
      "status": "검증 대기",
      "submittedAt": "2026-12-19T06:00:00.000Z"
    }
  ]
}
```

## 화면과 API 대응

| 화면 | 호출 |
| --- | --- |
| 회원가입 부서 선택 | `GET /api/departments` |
| 회원가입 | `POST /api/auth/signup` |
| 로그인 | `POST /api/auth/login` |
| 로그아웃 | `POST /api/auth/logout` |
| 앱 셸 | `GET /api/me` |
| 내 영수증 | `GET /api/receipts` |
| 촬영 화면 모델 선택 | `GET /api/ocr/models` |
| 촬영 후 항목 확인 | `POST /api/receipts/recognize` |
| 항목 확인 금액 검산 | `POST /api/receipts/validate-amounts` |
| 동반 인원 검색 | `GET /api/employees` |
| 프로젝트 선택 | `GET /api/projects` |
| 계정 선택 | `GET /api/expense-categories` |
| 제출 | `POST /api/receipts` |

## 프론트 연동

- 앱의 인증, 기준정보, 영수증 API는 이 서버를 사용합니다.
- 로그인·회원가입 성공 시 앱은 응답의 JWT를 브라우저에 보관하고, 이후 요청에 `Authorization: Bearer`를 붙입니다.
- Next.js 프록시가 `Set-Cookie`를 앱 origin으로 전달하므로 화면 진입 확인용 `yeongsujjak_token` 쿠키도 유지됩니다.
- 프론트와 백엔드의 `JWT_SECRET`은 같아야 합니다.

## 아직 연결하지 않는 것

- ERP 전표 등록과 전표 수정
- 재무팀 확인 `PATCH`
- 카드번호 비교
