# FridgeKeeper PHP Food API

`../docs/api-contract.md`의 6개 엔드포인트를 구현한다. 이미지 내 공개 경로는 `/food/foods-list.php`, `/food/food-add.php`, `/food/food-single.php`, `/food/food-edit.php`, `/food/food-delete.php`, `/food/food-search.php`이다. 컨테이너 내부 HTTP 포트는 80이다.

## 실행 시 설정

필수 환경변수는 기존과 같은 `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_DATABASE`, `MYSQL_USER`, `MYSQL_PASSWORD`, `REDIS_HOST`, `REDIS_PORT`이다. 현재 예정 값은 각각 `fk-mysql`, `3306`, `fridgekeeper`, `fridgeapp`, 실행 시 주입하는 비밀값, `fk-redis`, `6379`이다. 실제 환경 파일은 이미지/Git/명령어 출력에 넣지 않는다.

- `APP_ORIGIN`(선택): 실제 브라우저 서비스 출처를 `https://서비스호스트`처럼 지정한다. Nginx Proxy Manager가 HTTPS를 종료할 때는 반드시 외부 출처를 지정한다. 미설정 시 요청의 HTTP Host와 직접 접속 스킴을 사용한다. 임의의 X-Forwarded 헤더는 신뢰하지 않는다.
- `SESSION_COOKIE_SECURE`(선택): FastAPI와 동일하게 HTTP 실습은 `false`(기본), HTTPS는 `true`이다.
- 계약에 따라 POST는 Origin 또는 Referer가 반드시 필요하며 출처가 일치해야 한다. curl 등으로 직접 테스트할 때도 Origin 헤더를 전달한다.
- 세션 쿠키는 `GCTASKID`, Redis 기본 DB는 0, 키는 `session:<ID>`, 직렬화는 PHP `php` 형식이다. 서버가 쿠키를 전달받아 사용자 정보를 읽고 DB의 사용자 존재도 확인한다.
- 기존 PHP 쓰기 시의 3600초 TTL 갱신을 유지하되 `SET XX EX`로 기존 키만 갱신한다. 동시 로그아웃으로 사라진 키를 다시 생성하지 않는다. 세션 쓰기는 JSON 응답 전에 닫으므로 종료 시점 오류가 응답에 섞이지 않는다.
- 프록시는 `/food/` 접두어를 보존하여 이 Apache 서비스에 전달해야 한다. 인증 API와 브라우저에서 동일한 출처로 서비스하여 호스트 전용 쿠키를 공유한다.
- 실행 컨테이너를 기존 `fk-net`에 연결해야 한다. 호스트 공개 포트와 이미지 태그는 아직 확정하지 않았으며 문서·실행·시연에서 같은 값을 사용해야 한다.
- 운영 시 프로젝트 전체를 웹 공개 디렉터리에 마운트하지 않는다. 진단용 `redis_session_get.php`와 기존 `task-*.php`는 이미지에 포함하지 않는다. 공통 PHP 구현은 웹 루트 밖에 둔다.

## 데이터 처리

식재료 데이터 SQL은 모두 mysqli prepared statement로 바인딩한다. 이메일은 입력에서 받지 않고 세션에서 확인한 DB 사용자 이메일을 사용한다. 다른 사용자의 단건 조회·수정·삭제는 없는 항목과 동일한 404이다.

수량은 DECIMAL 정밀도 보존을 위해 JSON 문자열로 받고 소수부 3자리 문자열로 반환한다. 입력 검증·페이지 범위·리터럴 접두어 검색·응답 봉투·오류 상태는 API 계약을 따른다. 등록/수정/삭제는 트랜잭션, 목록/총건수는 REPEATABLE READ의 일관된 스냅샷으로 처리한다. 같은 값으로 수정해도 200이다.

D-Day는 요청당 한 번 정한 Asia/Seoul의 오늘과 소비기한의 달력 날짜 차이이다. 음수는 expired, 0~3은 soon, 4 이상은 normal이다. DB 연결과 등록·수정 시각은 UTC로 관리하며 응답 시 Z를 붙인다.

## 이미지 선택과 저장공간

공식 `php:8.4-apache-bookworm`을 선택했다. Apache, mysqli, Redis 확장이 필요하므로 이 조합을 명시하고 Redis 확장 버전은 6.3.0으로 고정했다. 두 확장만 설치하며 소스/PEAR 캐시를 같은 레이어에서 삭제하고 컴파일 병렬도를 2로 제한한다. 빌드 도구가 포함된 베이스 자체의 크기까지 줄이는 설정은 아니다.

기존 `myphpimage`는 로컬 레이어가 이미 있으면 추가 다운로드/빌드를 줄일 가능성이 있다. 하지만 빌드 이력·PHP 버전·확장·캐시·기존 실습 파일 포함 여부를 확인하지 않았으므로 이미지 자체나 재현성을 검증할 수 없다. 공식 베이스는 처음 다운로드할 공간이 필요하지만 구성과 배포 파일을 Dockerfile로 재현할 수 있다. 실제 두 이미지의 MB 크기나 최종 사용 공간은 측정하지 않았다. 최초 빌드에는 베이스·중간 레이어·컴파일 임시 공간도 필요하다.

베이스 태그는 보안 업데이트에 따라 바뀔 수 있다. 재현성을 더 강화하려면 실제 빌드 전 검증한 베이스 digest를 고정한다. AMD64를 대상으로 빌드할 때는 플랫폼을 linux/amd64로 지정하고 빌드 컨텍스트는 food-api로 사용한다. Docker Hub에 올릴 최종 이미지는 공통 코드와 두 확장을 자체 포함하며 로컬 myphpimage나 외부 실습 폴더에 의존하지 않는다.

## 검증

`tests/test_food.php`는 DB/Redis 연결 없이 입력 검증, D-Day 경계, JSON 오류 구조, PHP 세션 문자열 파싱과 검색 이스케이프를 검사한다. PHP 8.4 CLI에서 다음과 같이 실행할 수 있다. 아래 명령어는 실행 예시이며 실제 실행 기록이 아니다.

```sh
php food-api/tests/test_food.php
find food-api -name '*.php' -not -path '*/.venv/*' -exec php -l {} \;
```

PHP CLI가 없는 환경에서는 위 검사와 실제 mysqli/Redis 연동은 미검증이다. Docker 빌드·컨테이너 실행 및 실제 데이터 변경은 이번 단계에서 수행하지 않는다. 이후 승인된 통합 테스트에서 두 사용자 간 격리, 날짜·수량 경계, 중복/배열 쿼리, 다른 출처 POST 차단, 인증 서버 로그아웃 이후 거부를 확인해야 한다.
