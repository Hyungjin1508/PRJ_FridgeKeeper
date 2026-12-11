# FridgeKeeper

**사용자별 식재료와 소비기한을 관리하는 웹서비스**

[서비스 시연 영상](https://youtu.be/nedAQl9kIp4) · [GitHub 저장소](https://github.com/Hyungjin1508/PRJ_FridgeKeeper)

<!-- 대표 이미지 삽입 위치: 실제 서비스의 대시보드 캡처가 준비되면 이곳에 추가합니다. -->

## 프로젝트 소개

냉장고의 식재료를 등록하고 소비기한이 가까운 항목을 먼저 확인해 식재료 낭비를 줄이는 것을 목표로 합니다. 클라우드네이티브 수업의 기말 대체 과제로, 기존 실습 코드를 확장해 **FastAPI 인증 서버와 PHP 식재료 서버가 Redis 세션을 공유하는 6개 컨테이너 구성**을 구현했습니다.

실행 환경은 **Ubuntu 가상머신 기반의 HTTP 시연 환경**입니다. 인터넷에 공개 운영 중인 서비스는 아닙니다.

| 항목 | 내용 |
|---|---|
| 개발 기간 | **2026.11** |
| 프로젝트 형태 | 대학교 클라우드네이티브 과목 개인 프로젝트 (1인) |
| 담당 역할 | **Full Stack Development** |
| 담당 범위 | 서비스·아키텍처 설계, 프런트엔드, 인증·식재료 API, DB·세션 공유, Nginx·Docker 구성, 통합 검증, Docker Hub 이미지 업로드 |
| 최종 보고서 | 2026.11.23 작성 완료 |
| 실행 방식 | Ubuntu VM, Docker CLI, `fk-net` 네트워크. Docker Compose 미사용 |

개발 과정에서 AI 코딩 도구를 활용했습니다.

## 주요 기능

- **회원가입·로그인·로그아웃:** 이메일 중복 가입 방지, Argon2id 비밀번호 해시, 쿠키·Redis 기반 인증.
- **사용자별 식재료 CRUD:** 이름, 소수 수량, 단위, 보관 위치, 소비기한 등록·조회·수정·삭제.
- **소비기한 관리:** `Asia/Seoul`의 오늘 날짜를 기준으로 D-Day 계산. 오늘부터 3일 이내는 임박, 지난 날짜는 만료, 그 외는 여유로 표시.
- **검색·대시보드:** 이름 접두어 검색, 상태 필터, 전체·임박·만료 항목 수, 페이지 이동.
- **반응형 화면:** 데스크톱 표·모바일 카드, 입력 검증, 로딩·오류·빈 목록 안내, 삭제 확인.

## 기술 스택

| 기술 | 사용 목적 |
|---|---|
| HTML, CSS, Vanilla JavaScript | 빌드 프레임워크·CDN 없이 정적 화면과 `fetch` 기반 API 연동 |
| Python 3.11, FastAPI, Uvicorn | 회원가입·로그인·세션 확인·로그아웃 API |
| argon2-cffi, PyMySQL | Argon2id 해시 저장·검증, MySQL 파라미터 바인딩 |
| PHP 8.4, Apache, mysqli | 식재료 CRUD·검색·입력 검증·사용자별 접근 제어 |
| MySQL 8.0.16 이상 | 사용자·식재료 저장, 외래키·CHECK·복합 인덱스 |
| Redis, redis-py, phpredis | Python/PHP 공통 세션 저장소, 3600초 TTL 관리 |
| Nginx, Nginx Proxy Manager | 정적 파일 제공, 동일 출처의 경로별 리버스 프록시 |
| Docker, Named Volume | 서비스 분리, 내부 DNS 통신, DB 저장소 분리 |

Python 의존성은 [requirements.txt](auth-api/requirements.txt)에 버전을 고정했습니다. PHP는 `php:8.4-apache-bookworm`과 phpredis `6.3.0`, 프런트엔드는 `nginx:alpine`을 사용합니다.

## 아키텍처

```mermaid
flowchart LR
    B["브라우저"] -->|"VM HTTP 포트 8088"| P
    subgraph VM["Ubuntu 가상머신"]
        subgraph NET["Docker 네트워크: fk-net"]
            P["fk-proxy<br/>Nginx Proxy Manager"]
            F["fk-front<br/>Nginx / 정적 프런트엔드"]
            A["fk-auth<br/>FastAPI / 인증"]
            Q["fk-food<br/>Apache + PHP / 식재료 CRUD"]
            M[("fk-mysql<br/>MySQL 8 / fridgekeeper")]
            R[("fk-redis<br/>공유 세션 / DB 0")]
            P -->|"/"| F
            P -->|"/user/ 접두어 제거"| A
            P -->|"/food/ 접두어 유지"| Q
            A -->|"사용자 조회·저장"| M
            Q -->|"사용자별 식재료 CRUD"| M
            A <-->|"세션 생성·조회·삭제"| R
            Q <-->|"동일 세션 조회·TTL 갱신"| R
        end
        V[("Named Volume<br/>fk-mysql-data")] ---|"/var/lib/mysql"| M
        PV[("fk-proxy-data<br/>fk-proxy-certs")] --- P
    end
```

### 컨테이너와 포트

| 컨테이너 | 이미지 | 역할 | 호스트 바인딩 → 컨테이너 포트 |
|---|---|---|---|
| `fk-proxy` | `jc21/nginx-proxy-manager:latest` | 단일 진입점, 경로별 요청 분기 | HTTP `8088→80`, 관리 `8181→81`, HTTPS용 `8443→443` |
| `fk-front` | `fk-front:v1` | 정적 HTML/CSS/JavaScript | `127.0.0.1:8017→80` |
| `fk-auth` | `fk-auth:v1` | 인증 API, Redis 세션 발급 | `127.0.0.1:8015→80` |
| `fk-food` | `fk-food:v1` | 식재료 CRUD API | `127.0.0.1:8016→80` |
| `fk-mysql` | `mysql:8.0` | 사용자·식재료 데이터 | `127.0.0.1:33307→3306` |
| `fk-redis` | `redis:latest` | 공유 세션 | 내부 `6379`, 호스트 포트 공개 없음 |

직접 확인용 포트와 MySQL 개발용 포트는 Ubuntu VM의 localhost에만 바인딩합니다. 브라우저의 서비스 진입점은 NPM의 `8088`이며, 컨테이너 간에는 `fk-auth:80`, `fk-food:80`, `fk-mysql:3306`, `fk-redis:6379`로 통신합니다. `8443`은 HTTPS 전환을 위한 포트이며 현재 시연은 HTTP를 사용합니다.

### 디렉터리 구조

```text
fridgekeeper/
├── auth-api/
│   ├── main.py                 # 인증·비밀번호 해시·Redis 세션
│   ├── requirements.txt / Dockerfile
│   └── tests/                  # 회귀 테스트·실서버 통합 테스트
├── food-api/
│   ├── api.php                 # 인증·입력 처리·CRUD 분기
│   ├── redis_session.php       # PHP 공유 세션 핸들러
│   ├── database.php / food_repository.php
│   ├── validation.php          # 입력 검증·D-Day·응답 리소스
│   ├── foods-list.php / food-*.php
│   ├── Dockerfile / apache-food.conf / php-food.ini
│   └── tests/
├── frontend/
│   ├── index.html / login.html / register.html
│   ├── api.js / auth.js / app.js
│   ├── styles.css / assets/
│   ├── Dockerfile / nginx.conf
│   └── tests/                  # 정적 검사·모의 API 화면 검사
├── db/schema.sql
├── docs/api-contract.md
├── docs/command-log.md
├── .env.example
├── .gitignore / .gitattributes
├── AGENTS.md
└── README.md
```

## 핵심 구현

### 1. FastAPI와 PHP의 Redis 세션 공유

서로 다른 언어의 서버가 하나의 로그인 상태를 사용하도록 쿠키·키·직렬화 형식·만료 정책을 통일했습니다.

1. FastAPI가 이메일로 사용자를 조회하고 Argon2id 해시로 비밀번호를 검증합니다.
2. 새 세션 ID를 생성하고 `username`·`useremail`을 **PHP의 `php` 세션 직렬화 형식**으로 변환합니다. 문자열 길이는 UTF-8 바이트 수로 계산해 한글 이름도 복원합니다.
3. Redis DB 0의 `session:<세션ID>` 키에 TTL 3600초로 저장하고 `GCTASKID` 쿠키를 발급합니다.
4. PHP의 사용자 정의 세션 핸들러가 같은 키를 읽고 `session_start()`로 `$_SESSION`을 복원합니다. 세션 이메일과 DB 사용자 존재를 확인해 CRUD 소유자를 결정합니다.
5. PHP는 `SET XX EX`로 기존 키에 세션 데이터를 쓰고 TTL을 갱신합니다. 로그아웃·만료로 삭제된 키를 늦은 요청이 다시 생성하지 않도록 합니다.
6. 로그아웃 시 FastAPI가 Redis 키와 쿠키를 삭제합니다. 이전 쿠키를 재사용하는 PHP 요청도 인증을 거부합니다.

쿠키는 HttpOnly·SameSite=Lax·Path=/를 사용합니다. HTTP 환경은 `SESSION_COOKIE_SECURE=false`로 설정하며, JavaScript는 비밀번호·세션 토큰을 localStorage에 저장하지 않습니다.

구현: [auth-api/main.py](auth-api/main.py), [food-api/redis_session.php](food-api/redis_session.php), [food-api/api.php](food-api/api.php).

### 2. 동일 출처 프록시와 Docker DNS

프런트엔드는 `/user/`·`/food/` 상대 경로로 API를 호출하고 브라우저 쿠키를 전달합니다. NPM이 요청을 분기하므로 프런트엔드에 백엔드 IP나 직접 확인용 포트를 넣지 않습니다.

| 브라우저 요청 | 전달 대상 | 경로 처리 |
|---|---|---|
| `/`, 로그인·회원가입 화면, 정적 자산 | `fk-front:80` | 유지 |
| `/user/register`, `/user/login`, `/user/check`, `/user/logout` | `fk-auth:80` | `/user/` 제거 |
| `/food/foods-list.php` 등 | `fk-food:80` | `/food/`와 쿼리 문자열 유지 |

- **컨테이너 주소 변경 대응:** 고정 IP 대신 `fk-net`의 컨테이너 이름을 사용합니다. 인증 프록시는 변수형 `proxy_pass`와 Docker 내부 DNS `127.0.0.11`을 사용하고, `valid=10s`로 DNS 캐시 유효기간을 지정합니다. [Docker DNS 문서](https://docs.docker.com/engine/network/#dns-services)
- **Nginx 실행 순서:** `set $auth_upstream fk-auth;`를 `rewrite ... break;` 앞에 배치해 upstream 변수를 먼저 초기화합니다. `break`는 현재 rewrite 모듈의 후속 처리를 종료하므로 이 순서가 중요합니다. [Nginx rewrite 문서](https://nginx.org/en/docs/http/ngx_http_rewrite_module.html)
- **출처 검증:** 인증 경로의 `Host $http_host`로 외부 포트를 보존합니다. PHP POST는 `Origin` 또는 `Referer`를 `APP_ORIGIN`과 비교하므로 브라우저 주소의 스킴·호스트·포트를 일치시킵니다.

### 3. 사용자별 데이터 접근과 API 계약

소유자 이메일은 요청 본문이 아닌 Redis 세션에서 결정합니다. 조회·검색·수정·삭제 SQL에 소유자 조건을 포함하고 prepared statement를 사용합니다. DB 오류의 내부 정보나 인증정보는 응답에 노출하지 않습니다.

[db/schema.sql](db/schema.sql)은 신규 설치용 DDL입니다. `user`의 이메일은 중복 불가이며 비밀번호는 해시로 저장합니다. `food.email`은 `user.email`을 참조하고, 소유자+소비기한·소유자+이름 복합 인덱스를 사용합니다.

수량은 `DECIMAL(10,3)`의 양수, 단위는 `개/g/kg/ml/L`, 보관 위치는 `냉장/냉동/실온`으로 제한합니다. 등록·수정 시각은 UTC로 관리하고, D-Day와 상태는 API에서 계산합니다.

| 기능 | 메서드 | 경로 |
|---|---|---|
| 목록 | GET | `/food/foods-list.php` |
| 이름 접두어 검색 | GET | `/food/food-search.php` |
| 단건 조회 | GET | `/food/food-single.php` |
| 등록 | POST | `/food/food-add.php` |
| 수정 | POST | `/food/food-edit.php` |
| 삭제 | POST | `/food/food-delete.php` |

Food API는 POST의 JSON 본문과 GET의 쿼리 문자열을 사용하며 `result/msg/data/error` 형식으로 응답합니다. 수량은 소수 정밀도를 보존하는 문자열입니다. 회원가입·식재료 등록은 201, 그 외 정상 응답은 200을 반환합니다. 상세 형식은 [API 계약](docs/api-contract.md)과 각 API 소스에서 확인할 수 있습니다.

### 4. API 응답 기반 화면 구성

사용자 입력은 `textContent`로 출력해 HTML 실행을 방지합니다. 목록을 100개씩 마지막 페이지까지 조회해 대시보드를 집계하고, 화면 목록은 8개씩 표시합니다. 통계는 등록 레코드 수이며 검색 결과와 전체 현황을 분리합니다. D-Day는 서버 응답을 사용합니다.

### 5. 컨테이너 구성과 데이터 영속성

MySQL은 Named Volume **`fk-mysql-data:/var/lib/mysql`**로 DB 저장소를 컨테이너와 분리합니다. NPM 설정과 인증서는 `fk-proxy-data:/data`, `fk-proxy-certs:/etc/letsencrypt`에 보관합니다.

서비스 이미지는 필요한 파일만 복사합니다. 기존 Task API, 진단용 `redis_session_get.php`, 실습 백업, 가상환경과 테스트 결과물은 배포 대상에서 제외합니다. 실제 비밀값은 환경변수로 전달하고 `.env`·백업 파일은 Git 추적에서 제외합니다. SQL 스키마는 추적하되 DB 덤프는 `db/backups/` 또는 `db/dumps/`에 보관합니다.

## 트러블슈팅

### CRLF와 줄 끝 공백으로 Git 검사 실패

- **문제:** 첫 커밋 준비 중 `git diff --cached --check`가 종료 코드 2로 실패했습니다. PHP 6개 파일의 CRLF 260건과 HTML 공백 3건, 총 263건이 지적됐습니다.
- **해결:** 실행 로직을 유지하며 LF로 정규화하고 불필요한 공백을 제거했습니다. `.gitattributes`에 LF 규칙을 추가했습니다.
- **결과:** 재스테이징 후 동일 검사가 종료 코드 0으로 통과했습니다.

근거: [명령어 기록](docs/command-log.md)의 23번·정규화 검증·28~30번, [.gitattributes](.gitattributes).

## 실행 방법

Ubuntu VM·Docker Engine·브라우저와 이미지 다운로드가 가능한 네트워크를 준비합니다. 아래 명령은 **동명 컨테이너·볼륨이 없는 신규 환경용 예시**입니다. 기존 VM에 그대로 적용하지 않습니다. 저장소가 Private인 경우 복제 권한이 필요하며, 최종 프런트엔드 파일까지 포함된 소스를 사용합니다.

### 1. 소스와 환경변수

```sh
git clone --branch main https://github.com/Hyungjin1508/PRJ_FridgeKeeper.git
cd PRJ_FridgeKeeper
cp .env.example .env
```

편집기에서 `.env`를 아래와 같이 설정하고 비밀번호를 로컬에서 입력합니다. 빈 비밀번호로는 실행할 수 없습니다.

```dotenv
MYSQL_HOST=fk-mysql
MYSQL_PORT=3306
MYSQL_DATABASE=fridgekeeper
MYSQL_USER=fridgeapp
MYSQL_PASSWORD=
REDIS_HOST=fk-redis
REDIS_PORT=6379
SESSION_COOKIE_SECURE=false
```

MySQL 초기화 전용 `.env.mysql`도 준비합니다. 앱 비밀번호는 `.env`와 같게, root 비밀번호는 별도로 설정합니다. root 비밀번호는 백엔드에 전달하지 않으며 두 파일 모두 Git 제외 대상입니다.

```dotenv
MYSQL_DATABASE=fridgekeeper
MYSQL_USER=fridgeapp
MYSQL_PASSWORD=
MYSQL_ROOT_PASSWORD=
```

`FK_VM_HOST`는 브라우저가 접속할 Ubuntu VM의 IP 또는 매핑된 호스트명으로 바꿉니다.

```sh
export FK_VM_HOST='<Ubuntu_VM_IP_또는_호스트명>'
```

### 2. 네트워크·볼륨·이미지

```sh
docker network create fk-net
docker volume create fk-mysql-data
docker volume create fk-proxy-data
docker volume create fk-proxy-certs

docker build --platform linux/amd64 -t fk-auth:v1 ./auth-api
docker build --platform linux/amd64 -t fk-food:v1 ./food-api
docker build --platform linux/amd64 -t fk-front:v1 ./frontend
```

### 3. DB·Redis·애플리케이션

```sh
docker run -d --name fk-mysql --network fk-net \
  --env-file .env.mysql -p 127.0.0.1:33307:3306 \
  --mount type=volume,source=fk-mysql-data,target=/var/lib/mysql \
  --mount "type=bind,source=$(pwd)/db/schema.sql,target=/docker-entrypoint-initdb.d/10-schema.sql,readonly" \
  mysql:8.0

docker run -d --name fk-redis --network fk-net redis:latest
```

초기화 SQL은 **빈 MySQL 볼륨의 최초 초기화 때만** 실행됩니다. 초기화가 끝나면 비밀번호를 대화형으로 입력해 테이블을 확인합니다.

```sh
docker exec -it fk-mysql mysql -u fridgeapp -p fridgekeeper -e 'SHOW TABLES;'
```

DB가 준비되면 나머지 컨테이너를 실행합니다.

```sh
docker run -d --name fk-auth --network fk-net \
  --env-file .env -p 127.0.0.1:8015:80 fk-auth:v1

docker run -d --name fk-food --network fk-net \
  --env-file .env -e "APP_ORIGIN=http://${FK_VM_HOST}:8088" \
  -p 127.0.0.1:8016:80 fk-food:v1

docker run -d --name fk-front --network fk-net \
  -p 127.0.0.1:8017:80 fk-front:v1

docker run -d --name fk-proxy --network fk-net \
  -p 8088:80 -p 8181:81 -p 8443:443 \
  --mount type=volume,source=fk-proxy-data,target=/data \
  --mount type=volume,source=fk-proxy-certs,target=/etc/letsencrypt \
  jc21/nginx-proxy-manager:latest
```

### 4. Nginx Proxy Manager

1. `http://<VM_HOST>:8181`에서 관리자 계정을 설정합니다.
2. Proxy Host의 호스트를 `FK_VM_HOST`와 맞추고 기본 전달을 `http`·`fk-front`·`80`으로 설정합니다.
3. Custom Location `/food/`를 `http`·`fk-food`·`80`으로 전달하고 접두어를 유지합니다.
4. Advanced에 아래 인증 경로를 추가합니다. `/user/`를 다른 Custom Location에 중복 등록하지 않습니다.

```nginx
location ^~ /user/ {
    resolver 127.0.0.11 valid=10s ipv6=off;
    set $auth_upstream fk-auth;
    rewrite ^/user/(.*)$ /$1 break;
    proxy_pass http://$auth_upstream:80;
    proxy_set_header Host $http_host;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

서비스 주소는 **`http://<VM_HOST>:8088`**입니다. `APP_ORIGIN`의 스킴·호스트·포트와 일치시킵니다. 직접 포트 `8017`은 정적 파일 확인용이며 API 프록시를 제공하지 않습니다. 인증·식재료 응답은 프록시에서 캐시하지 않습니다.

NPM 관리 포트는 신뢰하는 VM 실습 네트워크에서만 접근하도록 관리합니다. HTTPS 전환 시 인증서·외부 Origin·두 API의 Secure 쿠키·FastAPI의 신뢰 프록시 설정을 함께 조정합니다.

### 5. 동작 확인

NPM 주소에서 회원가입 → 로그인 → 식재료 등록·검색·수정·삭제 → 로그아웃을 확인합니다. 직접 API 테스트는 localhost 포트가 열린 Ubuntu VM 안에서 실행합니다.

```sh
python3 -B auth-api/tests/live_smoke.py
python3 -B auth-api/tests/live_session_bridge_smoke.py
python3 -B auth-api/tests/live_food_crud_smoke.py --origin "http://${FK_VM_HOST}:8088"
```

스크립트의 기본 주소는 인증 `127.0.0.1:8015`, PHP `127.0.0.1:8016`입니다. `--origin`은 PHP의 `APP_ORIGIN`과 일치시킵니다. 비밀번호는 숨김 입력하며, 회원가입 테스트는 계정을 생성하고 CRUD 테스트는 식재료를 생성·수정·삭제합니다.

## 검증 결과

| 항목 | 결과와 범위 |
|---|---|
| 인증 통합 테스트 | **6/6 통과** — 회원가입·로그인·쿠키·인증 확인·로그아웃 |
| FastAPI ↔ PHP 세션 공유 | **8/8 통과** — 동일 쿠키의 PHP 접근, 로그아웃 후 이전 쿠키 거부 |
| Food CRUD 통합 테스트 | **13/13 통과** — 등록·조회·검색·수정·삭제, 삭제 후 부재·로그아웃 |
| 프런트엔드 | HTML/CSS/SVG 정적 검사, JavaScript 공통 로직 63건, Firefox 모의 API 화면 검사 통과 |
| MySQL 영속성 | Named Volume 마운트 구성 확인. 컨테이너 재생성 전후 데이터 비교는 미검증 |

통합 테스트는 실제 백엔드를, 프런트엔드 화면 검사는 모의 API를 대상으로 합니다. 테스트 코드는 [auth-api/tests](auth-api/tests)와 [frontend/tests](frontend/tests)에 있습니다.

추가 검증 범위는 두 사용자 간 격리 전체 시나리오, 공개 HTTPS 환경, 부하·성능입니다. 이미지 digest 고정과 컨테이너 재생성 전후 데이터 비교도 후속 과제입니다.
