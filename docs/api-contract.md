# FridgeKeeper 식재료 API 계약

## 문서 상태와 적용 범위

이 문서는 향후 PHP API와 JavaScript를 구현할 때 따를 설계 계약이다. 아래 경로는 아직 구현되지 않았다. 이번 단계에서는 `db/schema.sql`과 이 문서만 작성하며 실제 DB, 인증 코드, 기존 Task API와 화면은 변경하지 않는다.

기존 PHP 파일별 호출 방식을 재활용한다. Nginx Proxy Manager가 `/food/` 요청을 PHP 서비스의 해당 파일로 전달하도록 추후 설정해야 한다. 실제 서버·네트워크·포트는 배포 시 확정하며 이 문서에서 임의로 지정하지 않는다.

## 공통 요청·인증 규칙

- 기준 경로는 `/food/`이며 모든 응답의 Content-Type은 `application/json; charset=utf-8`이다.
- GET은 쿼리 문자열, POST는 `Content-Type: application/json`인 JSON 객체를 사용한다. 폼 인코딩 POST는 지원하지 않는다.
- jQuery POST 구현 시 `JSON.stringify(...)`, `contentType: 'application/json; charset=utf-8'`, `dataType: 'json'`을 사용한다. 기존 `$.post`의 폼 전송과는 다르다.
- 모든 API는 로그인 세션이 필요하다. 브라우저가 동일 출처의 `GCTASKID` 쿠키를 자동 전송하며 JavaScript가 쿠키 값을 읽거나 JSON에 넣지 않는다.
- PHP는 기존 Redis 세션 핸들러와 `session_start()`를 사용하여 `$_SESSION['useremail']`을 확인한다. 쿠키 이름 `GCTASKID`, Redis 키 `session:<세션 ID>`, PHP 직렬화 형식과 3,600초 저장 TTL은 유지한다. TTL 갱신 시점은 기존 핸들러 흐름을 따르며 별도로 바꾸지 않는다.
- 인증은 세션의 이메일에 대응하는 사용자가 `user`에 존재하는지도 확인한다. 세션 누락·만료·필수 항목 누락·사용자 부재는 모두 401이다. Redis 장애는 세션 만료로 취급하지 않고 503을 반환한다.
- 소유자 이메일은 오직 서버 세션에서 결정한다. 모든 조회·검색·수정·삭제 SQL에 소유자 이메일 조건을 포함하고, 등록 시에도 세션 이메일을 저장한다.
- 클라이언트의 `email`, `useremail`, `username`, `created_at`, `updated_at`, `d_day`, `expiration_status` 입력은 허용하지 않는다. 요청별 허용 목록에 없는 필드는 422로 거부한다.
- POST는 동일 출처만 허용한다. 구현 시 Origin을 허용된 서비스 출처와 비교하고, Origin이 없으면 Referer의 출처를 비교한다. 둘 다 없거나 출처가 다르면 403으로 거부한다. 임의 출처 CORS는 열지 않는다. 허용 출처는 실제 배포 설정과 맞춘다.
- SQL에는 준비된 문장과 바인딩을 사용한다. 입력을 HTML로 저장·렌더링하지 않으며 화면에서는 `.text()` 등으로 안전하게 출력한다.
- 응답과 로그에 비밀번호, 비밀번호 해시, 세션 식별자, SQL 원문·드라이버 오류 상세를 포함하지 않는다. 소유자 이메일도 식재료 응답에서 생략한다.

## 엔드포인트

| 기능 | 메서드 | 경로 | 허용 입력 | 성공 상태 |
|---|---|---|---|---|
| 목록 조회 | GET | `/food/foods-list.php` | `page`, `page_size` | 200 |
| 등록 | POST | `/food/food-add.php` | 식재료 입력 5개 필드 | 201 |
| 단건 조회 | GET | `/food/food-single.php` | `idx` | 200 |
| 수정 | POST | `/food/food-edit.php` | `idx`와 식재료 입력 5개 필드 | 200 |
| 삭제 | POST | `/food/food-delete.php` | `idx` | 200 |
| 검색 | GET | `/food/food-search.php` | `q`, `page`, `page_size` | 200 |

명시한 메서드 외에는 405를 반환하고 `Allow` 헤더로 해당 경로의 메서드를 안내한다. 기존 Task 파일을 실제로 이름 변경하거나 수정하는 작업은 다음 구현 단계에서 진행한다.

## 공통 JSON 형식

모든 성공·실패 응답은 `result`, `msg`, `data`, `error` 네 키를 포함한다. 프론트엔드는 HTTP 상태와 `result`, 기계 판독 가능한 `error.code`를 기준으로 처리하고 메시지 문자열로 분기하지 않는다.

성공은 `result: "ok"`, 객체형 `data`, `error: null`을 사용한다. 빈 목록은 `null` 대신 빈 배열을 반환한다.

```json
{
  "result": "ok",
  "msg": "식재료 목록을 조회했습니다.",
  "data": {
    "foods": [],
    "pagination": {"page": 1, "page_size": 20, "total": 0, "total_pages": 0},
    "as_of_date": "2026-11-14"
  },
  "error": null
}
```

실패는 `result: "no"`, `data: null`, 객체형 `error`를 사용한다. `error.fields`는 항상 객체이며, 필드별 오류가 없으면 `{}`이다.

```json
{
  "result": "no",
  "msg": "입력값을 확인해 주세요.",
  "data": null,
  "error": {
    "code": "VALIDATION_ERROR",
    "fields": {"quantity": ["0.001 이상의 수량을 입력해 주세요."]}
  }
}
```

## 식재료 필드와 검증

등록·수정의 식재료 입력 5개 필드는 모두 필수이며 `null`, 빈 문자열을 허용하지 않는다. 수정은 부분 변경이 아닌 전체 입력 교체이다. 문자열의 글자 수는 UTF-8 바이트 수가 아닌 Unicode 문자 수로 검사한다.

| 필드 | 요청 형식과 제약 | 응답 형식 |
|---|---|---|
| `idx` | 조회 쿼리에서는 10진 정수 문자열, 수정·삭제 JSON에서는 정수. 1~4294967295 | JSON 정수 |
| `food_name` | 문자열. 앞뒤 공백 제거 후 1~100자 | 정규화한 문자열 |
| `quantity` | 10진수 문자열. 0.001~9999999.999, 소수부 최대 3자리 | 항상 소수부 3자리인 문자열 |
| `unit` | `개`, `g`, `kg`, `ml`, `L` 중 하나. 대소문자 구분 | 같은 문자열 |
| `storage_location` | `냉장`, `냉동`, `실온` 중 하나 | 같은 문자열 |
| `expiration_date` | 실제 존재하는 `YYYY-MM-DD` 날짜. 1000-01-01~9999-12-31, 과거 날짜 허용 | 같은 날짜 문자열 |
| `created_at` | 입력 금지. DB에서 UTC로 생성 | `YYYY-MM-DDTHH:mm:ssZ` |
| `updated_at` | 입력 금지. DB에서 UTC로 관리 | `YYYY-MM-DDTHH:mm:ssZ` |
| `d_day` | 입력 금지. 서버 파생값 | 부호 있는 JSON 정수 |
| `expiration_status` | 입력 금지. 서버 파생값 | `normal`, `soon`, `expired` |

`quantity`는 MySQL DECIMAL과 JavaScript 부동소수점의 차이를 피하기 위해 요청·응답 모두 문자열로 통일한다. 입력은 `^(0|[1-9][0-9]{0,6})(\.[0-9]{1,3})?$` 형식에 맞아야 하며, 범위 검증을 추가한다. JSON 숫자, 지수 표기, 음수, 0, 콤마, 공백, 4자리 이상 소수는 422로 거부하고 반올림하지 않는다. 단위와 보관 위치는 자동 치환하지 않는다.

날짜는 포맷뿐 아니라 윤년·월별 일수도 검사하여 자동 보정되는 잘못된 날짜를 거부한다. `idx`는 소수·불리언·지수 표기·음수·범위 초과를 거부한다. GET 쿼리의 숫자와 페이지 값은 ASCII 숫자만 허용한다. 중복 쿼리 키와 배열형 입력도 422로 거부한다.

### D-Day·상태와 시각

- 요청당 한 번 구한 Asia/Seoul의 오늘 날짜를 `as_of_date`로 사용한다.
- `d_day = expiration_date - as_of_date`의 달력 날짜 차이이다. 초 단위를 86,400으로 나누거나 브라우저 시간대로 재계산하지 않는다.
- `d_day < 0`은 `expired`, `0 <= d_day <= 3`은 `soon`, `d_day > 3`은 `normal`이다.
- 화면 표시는 양수 3이면 `D-3`, 0이면 `D-Day`, 음수 -1이면 `D+1`로 한다.
- `expiration_date`는 시간대 변환 없는 DATE이고, 등록·수정 시각은 UTC이다. 향후 Python/PHP DB 연결마다 UTC와 utf8mb4를 설정하고 반환할 때 UTC 시각에만 `Z`를 붙인다.
- D-Day와 상태는 매 요청마다 계산하며 DB에 저장하지 않는다. 자정 이후 화면은 다시 조회해야 한다.

다음은 아래 등록·조회·수정 예시에서 공통으로 사용하는 식재료 리소스이다. 날짜와 식재료는 설명용 가상 데이터이다.

```json
{
  "idx": 1,
  "food_name": "달걀",
  "quantity": "6.000",
  "unit": "개",
  "storage_location": "냉장",
  "expiration_date": "2026-11-17",
  "created_at": "2026-11-14T00:00:00Z",
  "updated_at": "2026-11-14T00:00:00Z",
  "d_day": 3,
  "expiration_status": "soon"
}
```

## 기능별 요청·응답

### 목록 조회

`GET /food/foods-list.php?page=1&page_size=20`

`page` 기본값은 1, 범위는 1~1000000이다. `page_size` 기본값은 20, 범위는 1~100이다. 범위를 넘으면 잘라내지 않고 422를 반환한다. 별도 정렬 입력은 받지 않으며 `expiration_date ASC, idx ASC`로 정렬한다.

200 응답의 `data`는 `foods` 리소스 배열, `pagination`, `as_of_date`를 포함한다. `pagination.total`은 해당 사용자의 전체 건수이며 `total_pages = ceil(total / page_size)`이다. 데이터가 없으면 0이다. 범위 내의 페이지에 결과가 없으면 200과 빈 배열을 반환한다. 응답 형식은 위 공통 성공 예시를 따른다. 목록과 총건수는 같은 조건·일관된 읽기 스냅샷으로 조회한다.

### 등록

`POST /food/food-add.php`

```json
{
  "food_name": "달걀",
  "quantity": "6",
  "unit": "개",
  "storage_location": "냉장",
  "expiration_date": "2026-11-17"
}
```

식재료 입력 필드는 `food_name`, `quantity`, `unit`, `storage_location`, `expiration_date`의 5개이다.

201 응답은 다음 형식이며 `food`에는 앞서 정의한 전체 리소스를 반환한다.

```json
{
  "result": "ok",
  "msg": "식재료를 등록했습니다.",
  "data": {
    "food": {
      "idx": 1,
      "food_name": "달걀",
      "quantity": "6.000",
      "unit": "개",
      "storage_location": "냉장",
      "expiration_date": "2026-11-17",
      "created_at": "2026-11-14T00:00:00Z",
      "updated_at": "2026-11-14T00:00:00Z",
      "d_day": 3,
      "expiration_status": "soon"
    },
    "as_of_date": "2026-11-14"
  },
  "error": null
}
```

등록 성공 후 Location 헤더는 `/food/food-single.php?idx=1` 형식으로 반환한다.

### 단건 조회

`GET /food/food-single.php?idx=1`

`idx`는 필수이다. 성공 상태는 200이고, 등록 응답과 동일한 `data.food`, `data.as_of_date`를 반환하며 메시지는 `식재료를 조회했습니다.`이다. 존재하지 않거나 다른 사용자의 식재료라면 구분 없이 404를 반환한다.

### 수정

`POST /food/food-edit.php`

```json
{
  "idx": 1,
  "food_name": "달걀",
  "quantity": "4.000",
  "unit": "개",
  "storage_location": "냉장",
  "expiration_date": "2026-11-17"
}
```

`idx`와 식재료 입력 5개를 모두 받는다. 소유자와 `created_at`은 변경하지 않는다. 200 응답은 등록 응답과 같은 구조로 저장 후의 전체 `food`를 반환하며 메시지는 `식재료를 수정했습니다.`이다. 존재하지 않거나 다른 사용자의 항목은 404이다.

같은 값으로 수정해도 200을 반환한다. `affected_rows = 0`만으로 404를 결정하지 않고, 트랜잭션에서 소유자 조건을 포함한 대상 존재 확인과 변경·재조회를 처리한다. 실제 값이 달라지지 않거나 같은 초에 수정하면 `updated_at`이 유지될 수 있다. 동시 수정은 마지막 저장 우선이며 이 계약에는 버전 충돌 검사가 없다.

### 삭제

`POST /food/food-delete.php`

```json
{"idx": 1}
```

`idx`만 받는다. 삭제 SQL은 `idx`와 세션 이메일을 함께 조건으로 사용한다. 실제로 삭제한 경우에만 다음 200 응답을 반환한다. 없는 항목·다른 사용자 항목·이미 삭제된 항목에 대한 재요청은 404이다.

```json
{
  "result": "ok",
  "msg": "식재료를 삭제했습니다.",
  "data": {"idx": 1},
  "error": null
}
```

### 검색

`GET /food/food-search.php?q=%EB%8B%AC&page=1&page_size=20`

`q`는 검색어 `달`을 URL 인코딩한 예이다. 필수 문자열이며 앞뒤 공백 제거 후 1~100자이다. 빈 검색어는 422이고, 검색창을 비운 경우 프론트엔드가 목록 API를 호출한다. `page`, `page_size` 규칙과 정렬은 목록과 같다.

검색은 현재 사용자의 `food_name` **접두어** 검색이다. DB의 `utf8mb4_0900_ai_ci` 비교 규칙을 따른다. `%`, `_`는 사용자가 지정하는 와일드카드가 아닌 일반 문자로 취급한다. 구현 시 `!`, `%`, `_`를 각각 `!!`, `!%`, `!_`로 변환한 뒤 접미 `%`를 붙여 바인딩하고 `LIKE ? ESCAPE '!'`을 사용한다.

200 응답은 목록과 같은 구조이다. `pagination.total`은 현재 사용자와 검색 조건에 맞는 전체 건수이다. 결과가 없어도 200과 빈 `foods` 배열을 반환한다. `(email, food_name, idx)` 인덱스는 접두어 검색에 사용 가능하지만 소비기한 정렬에는 추가 정렬이 필요할 수 있다.

## 공통 오류

| HTTP | `error.code` | 조건 |
|---|---|---|
| 400 | `INVALID_JSON` | JSON 파싱 실패 또는 최상위 값이 객체가 아님 |
| 401 | `AUTH_REQUIRED` | 세션 누락·만료·필수 항목 누락 또는 세션 사용자가 DB에 없음 |
| 403 | `ORIGIN_FORBIDDEN` | POST 출처 검증 실패 |
| 404 | `FOOD_NOT_FOUND` | 소유자 조건을 포함한 대상이 없음 |
| 405 | `METHOD_NOT_ALLOWED` | 경로에 맞지 않는 메서드 |
| 415 | `UNSUPPORTED_MEDIA_TYPE` | POST 요청이 application/json이 아님 |
| 422 | `VALIDATION_ERROR` | 필수값 누락, 형식·범위·허용값 오류, 허용되지 않은 필드 |
| 500 | `INTERNAL_ERROR` | 예기치 않은 서버 오류, 무결성 제약 오류 등 |
| 503 | `SERVICE_UNAVAILABLE` | DB 또는 Redis 연결 불가·일시 장애 |

422 외의 오류는 `fields: {}`를 사용한다. 오류가 여러 개면 서버는 메서드 → 세션 → POST 출처 → 본문 형식 → 필드 검증 → 소유자 범위 내 대상 처리 순서로 판단한다. 의존 서비스 장애는 확인된 시점에 503으로 처리한다. 모든 오류는 위 공통 실패 봉투를 따르며 HTML·PHP 경고·일반 문자열을 섞지 않는다.

## DB 설계 및 기존 코드 호환성

- `db/schema.sql`은 MySQL **8.0.16 이상**, InnoDB, utf8mb4를 전제로 하는 신규 설치용 DDL이다. CHECK가 강제되는 버전을 사용하고, 잘못된 값의 묵시적 변환을 막도록 실제 환경의 strict SQL mode도 확인해야 한다.
- `user.idx`, `food.idx`는 INT UNSIGNED 자동 증가 기본키이다. `user.email`은 UNIQUE이고 `food.email`이 이를 참조하므로 사용자 1명이 식재료 여러 개를 소유한다. 두 이메일 컬럼의 길이·문자셋·콜레이션을 일치시켰다.
- 이메일은 대소문자를 구분하지 않고 악센트는 구분한다. 향후 사용자 입력 시 앞뒤 공백을 제거하고 이메일 형식을 검사한다. 이메일 정규화 정책을 인증·가입·세션 생성에서 통일해야 하며 기존 세션과 데이터는 실제 값과 비교 규칙을 확인해야 한다.
- 외래키는 ON UPDATE/DELETE RESTRICT이다. 식재료가 있는 사용자의 이메일 변경·삭제를 자동 전파하거나 식재료를 연쇄 삭제하지 않는다. 이메일 변경·탈퇴 기능은 별도 설계와 승인 대상이다.
- `(email, expiration_date, idx)`는 사용자별 소비기한 조회·정렬과 임박/만료 집계용, `(email, food_name, idx)`는 사용자별 이름 접두어 검색용이다. 상태는 DATE 범위 조건으로 집계할 수 있으며 향후 대시보드 API는 별도 정의한다.
- 인증 코드의 `name`, `email`, `pass` 컬럼명은 유지했다. `pass`는 해시 저장을 고려한 ASCII 대소문자 구분 VARCHAR(255)이다. 컬럼 크기는 인코딩된 해시에 맞지만, DB 제약 자체가 값이 안전한 해시인지 보증하지는 않는다.
- 현재 FastAPI는 `SELECT * FROM user WHERE email=%s AND pass=%s`로 입력 비밀번호를 직접 비교한다. **스키마의 컬럼명은 호환되지만, 해시를 저장하면 현재 로그인 코드는 정상 검증할 수 없다.** SQL 비교 방식 자체도 해시 검증 방식으로 사용해서는 안 된다.
- 향후에는 이메일만 바인딩하여 사용자를 조회한 뒤 검증된 라이브러리로 Argon2id 해시를 검증한다. 가입·비밀번호 설정 시 라이브러리가 생성한 솔트와 파라미터를 포함하는 해시 문자열을 저장한다. 단순 SHA-256이나 클라이언트 해시의 동일값 비교로 대체하지 않는다. 라이브러리 의존성과 재해시 정책도 함께 추가한다.
- 현재 저장된 비밀번호의 형식은 실제 DB를 조회하지 않았으므로 미확인이다. 기존 평문 데이터가 있다면 승인된 일회성 해시 변환 또는 비밀번호 재설정 절차가 필요하다. 실제 값을 SQL·보고서·로그에 기록하거나 평문/해시를 무기한 병행 검증하지 않는다. 이번 단계에는 사용자 데이터나 테스트 비밀번호를 넣지 않는다.
- DB 이름은 `fridgekeeper`로 설계했다. 두 백엔드의 `MYSQL_DATABASE`를 실제 적용 단계에서 함께 변경하고 해당 DB에 대한 최소 권한을 별도로 부여해야 한다. 이번에는 환경 파일이나 DB 권한을 변경하지 않는다.
- Python은 현재 DB 연결에 문자셋·시간대를 명시하지 않으며 PHP도 `mysqli_set_charset`·UTC 설정을 하지 않는다. 향후 구현 단계에서 두 연결을 utf8mb4/UTC로 맞춘다.
- 기존 PHP는 `task` 테이블과 `task_name`, `task_description`, `task_datetime`을 사용하고 JavaScript는 `/task/`와 폼 전송을 사용한다. 새 스키마만으로 기존 CRUD가 식재료 API로 전환되지는 않는다. PHP 쿼리·JSON 처리·공통 응답, JavaScript 필드·경로·오류 처리, 프록시 경로를 다음 단계에서 함께 변경해야 한다.
- 같은 이름의 기존 테이블이 있으면 CREATE TABLE이 실패하도록 작성했다. 기존 DB 구조와 데이터는 확인하지 않았으며 이 SQL은 마이그레이션이나 자동 변환 스크립트가 아니다. 실제 적용 전 구조·버전·기존 데이터·권한을 확인하고 사용자 승인을 받아야 한다.
