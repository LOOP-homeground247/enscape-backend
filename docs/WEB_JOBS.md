# 영수짝 검증 작업 API

재무회계 관리자 화면이 호출하는 검증 작업 API입니다. 기존 `/api/web` 인증을 사용하며, 관리자만 호출할 수 있습니다.

## 저장 구조

작업 → 원본 파일 → 증빙·ERP 행 → 거래 연결 → 항목별 판정 → 조치 이력 순으로 저장합니다. 재실행할 때마다 실행 버전을 새로 만들고, 현재 버전의 결과만 화면에 반환합니다.

모바일 `receipts`와 웹 시드 영수증을 제출 완료 증빙으로 조회합니다. 정산월이 영수증에 없으면 사용일 월을 조회 범위로 사용합니다. 임시 저장 상태는 없고, 제출된 영수증만 대상입니다.

모바일 저장 필드는 웹 스키마로 맞춰 스냅샷합니다. `merchant`→`shop`, `exempt`→`ex`, 과세 코드→한글 표시값입니다. 핵심 5항목 비교는 그대로 두고, 상세 응답에는 사업자번호, 승인번호, 계정과목, 동반 인원, 추가 증빙처럼 제출 시 저장된 나머지 항목도 포함합니다.

## 판정

핵심 5항목은 결제일, 거래처, 결제금액, 과세 공급가액, 부가세입니다.

| 판정 | 조건 | 처리 상태 |
| --- | --- | --- |
| 일치 | 거래가 특정되고 5항목이 모두 같음 | 검증 대기 |
| 불일치 | 거래가 특정되고 확인된 값 중 차이가 있음 | 확인 필요 |
| 확인 필요 | 미매칭, 중복 후보, 미인식, 누락 | 확인 필요 |

ERP 총액은 비용 행과 부가세 행 차변의 합입니다. 과세 공급가액은 부가세 행의 관리항목값2입니다. 읽지 못한 값은 `null`입니다.

## API

### `GET /api/web/jobs/catalog`

신규 작업의 정산월·부서 콤보에 쓰는 제출 증빙 범위를 반환합니다.

### `GET /api/web/jobs/preview?month=&dept=`

선택한 정산월·부서의 제출 영수증 건수를 반환합니다. 0건과 조회 실패를 구분합니다.

### `GET /api/web/jobs?page=&size=`

작업 목록입니다. 기본 20건입니다.

### `POST /api/web/jobs`

`multipart/form-data`: `name`, `month`, `dept`, `sample`, `file`

`sample=true`이면 등록된 샘플 전표를 사용합니다. 그 외에는 `.xlsx`가 필요합니다.

### `GET /api/web/jobs/:id`
### `POST /api/web/jobs/:id/rerun`
### `GET /api/web/jobs/:id/progress`
### `GET /api/web/jobs/:id/dashboard?dept=`
### `GET /api/web/jobs/:id/transactions?view=&dept=&filter=&q=&page=&size=&cursor=`
### `GET /api/web/jobs/:id/transactions/:txId`
### `PATCH /api/web/jobs/:id/transactions/:txId`
### `POST /api/web/jobs/:id/transactions/:txId/apply-recommended`
### `POST /api/web/jobs/:id/transactions/:txId/approve`
### `POST /api/web/jobs/:id/transactions/approve-bulk`
### `POST /api/web/jobs/:id/transactions/:txId/request-edit`
### `POST /api/web/jobs/:id/transactions/:txId/link`
### `GET /api/web/jobs/:id/export`

화면 대응:

| 화면 | 호출 |
| --- | --- |
| 대시보드 | `GET /jobs/:id/dashboard` |
| 검증 작업 관리 | `GET/POST /jobs`, preview, rerun, export |
| AI 분석 결과 | `GET /jobs/:id/transactions?view=analysis` |
| 전표 비교 | `GET /jobs/:id/transactions?view=erp` |
| 검증 확인 | `GET /jobs/:id/transactions?view=verify` |
