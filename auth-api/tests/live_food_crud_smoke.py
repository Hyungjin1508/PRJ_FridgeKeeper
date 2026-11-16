"""기존 계정으로 실행하는 PHP 식재료 CRUD 수동 통합 테스트.

프로젝트 루트에서 직접 실행:
    python3 -B auth-api/tests/live_food_crud_smoke.py

Python 표준 라이브러리와 같은 폴더의 live_session_bridge_smoke.py만 사용한다.
기존 테스트의 HTTP 클라이언트(리디렉션/환경 프록시 차단, JSON 크기 제한,
안전한 통신 오류 처리)와 메모리 쿠키 검사를 재사용한다. 서비스 코드는 import하지
않으며 DB/Redis/Docker에 직접 접근하지 않는다. import만으로 요청을 실행하지 않는다.

이 실행에서 UUID 이름으로 생성한 식재료 한 개만 수정·삭제한다. 실패/취소 시
로그아웃 전에 정리를 시도한다. 등록 응답 유실 시에는 같은 이름으로 검색하고,
ID와 정확한 이름을 재확인한 항목만 삭제한다. 등록 POST는 재시도하지 않는다.
서버 지연 처리나 강제 종료 시에는 자동 정리가 보장되지 않는다. 출력된 테스트
이름과 ID로 같은 계정의 화면에서 확인하고 정리한다. 비밀번호/쿠키는 저장하지 않는다.
종료 코드: 성공 0, 실패 1, 입력/실행 취소 130.
"""

import argparse
from copy import copy
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
import getpass
from http.cookiejar import CookieJar
import math
import re
import sys
from urllib.parse import urlencode, urlsplit
from uuid import uuid4
import warnings
from zoneinfo import ZoneInfo

from live_session_bridge_smoke import (
    COOKIE_NAME, Client as BridgeClient, Reply, SmokeFailure, error_code,
    require_cookie_sent, require_ok, session_cookie,
)


FOOD_ROOT = "/food/"
LIST_PATH = FOOD_ROOT + "foods-list.php"
SEARCH_PATH = FOOD_ROOT + "food-search.php"
STAGES = (
    "로그인 정보 입력", "FastAPI 로그인", "GCTASKID 세션 쿠키 유지 확인",
    "PHP 식재료 목록 조회", "고유한 테스트 식재료 등록", "등록 식재료 단건 조회",
    "테스트 식재료 이름 검색", "테스트 식재료 수정", "수정 내용 재조회 확인",
    "테스트 식재료 삭제", "삭제 후 식재료 부재 확인", "FastAPI 로그아웃",
    "로그아웃 후 PHP 접근 거부 확인",
)


class Client(BridgeClient):
    def __init__(self, label, base_url, timeout, cookies, origin):
        super().__init__(label, base_url, timeout, cookies)
        self.origin = origin
        # 로그인·로그아웃을 포함한 요청에 해당 서버가 허용하는 Origin을 전달한다.
        # urllib는 CORS 사전 요청을 하지 않는다. PHP Origin은 APP_ORIGIN과 맞춘다.
        self.opener.addheaders.append(("Origin", origin))


@dataclass
class TestFood:
    name: str
    idx: int | None = None
    creation_attempted: bool = False
    absent_confirmed: bool = False


def valid_idx(value) -> bool:
    # bool도 int의 하위형이므로 type으로 검사한다.
    return type(value) is int and 1 <= value <= 4294967295


def safe_reason(reply: Reply) -> str:
    # 서버 msg/필드 값/예외 원문을 출력하지 않는다. 아래 문구는 모두 고정 문자열이다.
    reasons = {
        "INVALID_CREDENTIALS": "기존 계정의 이메일과 비밀번호를 확인하세요.",
        "AUTH_REQUIRED": "세션 인증이 거부됐습니다. Redis 공유 및 쿠키 설정을 확인하세요.",
        "ORIGIN_FORBIDDEN": "Origin이 거부됐습니다. PHP APP_ORIGIN 및 --origin을 확인하세요.",
        "VALIDATION_ERROR": "요청의 필수 필드·수량 문자열·날짜 형식을 확인하세요.",
        "FOOD_NOT_FOUND": "소유자 범위에서 식재료를 찾지 못했습니다.",
        "SERVICE_UNAVAILABLE": "MySQL 또는 Redis 연결 상태를 확인하세요.",
        "INTERNAL_ERROR": "서버 내부 오류입니다. 서버 로그는 민감정보를 가려 확인하세요.",
    }
    fallback = "예상하지 못한 응답입니다. API 경로·메서드·서버 설정을 확인하세요."
    return f"HTTP {reply.status}: {reasons.get(error_code(reply), fallback)}"


def require_success(reply: Reply, status=200) -> dict:
    if reply.status != status or reply.data.get("result") != "ok":
        raise SmokeFailure(safe_reason(reply))
    if (not isinstance(reply.data.get("msg"), str)
            or "error" not in reply.data or reply.data["error"] is not None
            or not isinstance(reply.data.get("data"), dict)):
        raise SmokeFailure("PHP 성공 응답의 result/msg/data/error 형식이 계약과 다릅니다.")
    return reply.data["data"]


def require_error(reply: Reply, status: int, code: str) -> None:
    if (reply.status != status or reply.data.get("result") != "no"
            or error_code(reply) != code):
        raise SmokeFailure(f"예상한 HTTP {status} / {code} 응답이 아닙니다. " + safe_reason(reply))
    error = reply.data["error"]
    if (not isinstance(reply.data.get("msg"), str)
            or "data" not in reply.data or reply.data["data"] is not None
            or not isinstance(error.get("fields"), dict) or error["fields"] != {}):
        raise SmokeFailure("PHP 오류 응답의 msg/data/error.fields 형식이 계약과 다릅니다.")


def require_date(value, label: str) -> date:
    try:
        if isinstance(value, str) and date.fromisoformat(value).isoformat() == value:
            return date.fromisoformat(value)
    except ValueError:
        pass
    raise SmokeFailure(f"PHP {label}가 유효한 YYYY-MM-DD 날짜가 아닙니다.")


def require_collection(reply: Reply) -> dict:
    data = require_success(reply)
    foods, pagination = data.get("foods"), data.get("pagination")
    keys = ("page", "page_size", "total", "total_pages")
    if not isinstance(foods, list) or not all(isinstance(item, dict) for item in foods):
        raise SmokeFailure("PHP data.foods가 식재료 객체 배열이 아닙니다.")
    if not isinstance(pagination, dict) or any(type(pagination.get(key)) is not int for key in keys):
        raise SmokeFailure("PHP pagination의 필수 정수 필드가 계약과 다릅니다.")
    # 이 테스트의 목록·검색은 모두 기본 첫 페이지(20개)를 사용한다.
    total = pagination["total"]
    if (pagination["page"] != 1 or pagination["page_size"] != 20 or total < 0
            or pagination["total_pages"] != (total + 19) // 20
            or len(foods) != min(total, 20)):
        raise SmokeFailure("PHP 목록 건수와 기본 페이지 정보가 일치하지 않습니다.")
    require_date(data.get("as_of_date"), "as_of_date")
    return data


def require_marker(food, test: TestFood) -> None:
    # 수정·삭제 직전에는 ID와 이번 실행의 전체 UUID 이름이 모두 일치해야 한다.
    # 이름의 접두어나 목록에서 우연히 발견한 ID만으로 기존 항목을 변경하지 않는다.
    if (not isinstance(food, dict) or not valid_idx(food.get("idx"))
            or test.idx is None or food["idx"] != test.idx
            or food.get("food_name") != test.name):
        raise SmokeFailure("이번 실행에서 생성한 식재료의 ID·고유 이름을 확인할 수 없어 변경을 중단합니다.")


def require_resource(data: dict, fields: dict, test: TestFood) -> dict:
    food = data.get("food")
    require_marker(food, test)
    expected = dict(fields, quantity=format(Decimal(fields["quantity"]), ".3f"))
    if any(food.get(key) != value for key, value in expected.items()):
        raise SmokeFailure("PHP 식재료 응답이 요청한 이름·수량·단위·보관 위치·소비기한과 다릅니다.")
    if {"email", "useremail", "username", "password", "pass", "session_id", COOKIE_NAME} & food.keys():
        raise SmokeFailure("PHP 식재료 응답에 계약에서 허용하지 않은 사용자·인증 필드가 포함됐습니다.")
    for key in ("created_at", "updated_at"):
        value = food.get(key)
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value):
            raise SmokeFailure("PHP 생성·수정 시각이 계약의 UTC 형식과 다릅니다.")
        try:
            datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            raise SmokeFailure("PHP 생성·수정 시각이 유효하지 않습니다.") from None
    as_of = require_date(data.get("as_of_date"), "as_of_date")
    expiration = require_date(food.get("expiration_date"), "expiration_date")
    d_day = (expiration - as_of).days
    expected_status = "expired" if d_day < 0 else "soon" if d_day <= 3 else "normal"
    if (type(food.get("d_day")) is not int or food["d_day"] != d_day
            or food.get("expiration_status") != expected_status):
        raise SmokeFailure("PHP D-Day·소비기한 상태가 응답의 기준 날짜와 일치하지 않습니다.")
    return food


def single_path(idx: int) -> str:
    return FOOD_ROOT + "food-single.php?" + urlencode({"idx": idx})


def search_path(name: str) -> str:
    # 한글과 밑줄도 표준 URL 인코딩으로 전송한다. 검색은 계약대로 이름 접두어이다.
    return SEARCH_PATH + "?" + urlencode({"q": name})


def require_deleted(reply: Reply, test: TestFood) -> None:
    data = require_success(reply)
    if not valid_idx(data.get("idx")) or data["idx"] != test.idx:
        raise SmokeFailure("PHP 삭제 응답의 idx가 테스트 식재료 ID와 다릅니다.")


def report(stage: int, detail: str) -> None:
    print(f"[{stage}/{len(STAGES)} 성공] {STAGES[stage - 1]}: {detail}")


def report_failure(stage: int, reason: str) -> None:
    print(f"[{stage}/{len(STAGES)} 실패] {STAGES[stage - 1]}: {reason}")
    for pending in range(stage + 1, len(STAGES) + 1):
        print(f"[{pending}/{len(STAGES)} 미실행] {STAGES[pending - 1]}: 이전 단계 실패 또는 중단")


def cleanup_food(client: Client, test: TestFood) -> None:
    if not test.creation_attempted or test.absent_confirmed:
        return
    try:
        if test.idx is None:
            # 등록 성공 후 응답만 유실됐을 수 있다. POST 재시도로 중복 생성하지 않는다.
            data = require_collection(client.request("GET", search_path(test.name)))
            matches = [item for item in data["foods"] if item.get("food_name") == test.name]
            if len(matches) != 1 or data["pagination"]["total"] != 1 or not valid_idx(matches[0].get("idx")):
                raise SmokeFailure("고유 이름으로 생성 항목을 확정하지 못했습니다. 등록 요청의 지연 처리 여부도 미확인입니다.")
            test.idx = matches[0]["idx"]

        reply = client.request("GET", single_path(test.idx))
        if reply.status == 404:
            require_error(reply, 404, "FOOD_NOT_FOUND")
        else:
            require_marker(require_success(reply).get("food"), test)
            try:
                require_deleted(client.request("POST", FOOD_ROOT + "food-delete.php", {"idx": test.idx}), test)
            except Exception:
                # 삭제 응답이 유실돼도 실제 반영됐을 수 있으므로 GET으로 판단한다.
                pass
            require_error(client.request("GET", single_path(test.idx)), 404, "FOOD_NOT_FOUND")
        test.absent_confirmed = True
        print(f"[정리 성공] 테스트 식재료 ID={test.idx}: 재조회 HTTP 404 / FOOD_NOT_FOUND")
    except (Exception, KeyboardInterrupt) as error:
        reason = str(error) if isinstance(error, SmokeFailure) else "정리 요청이 중단됐거나 결과를 확인하지 못했습니다."
        print(f"[정리 미확인] {reason}")
        print(f"[수동 정리 필요] 테스트 식재료 ID={test.idx if test.idx is not None else '미확인'}, 이름={test.name}")
        print("같은 계정으로 로그인해 이 전체 이름으로 검색하고, ID·이름이 일치하는 테스트 항목만 삭제하세요.")
        print("등록 응답이 유실된 경우 서버 처리가 끝난 뒤 다시 확인하세요. 다른 항목은 삭제하지 마세요.")


def run_smoke(auth: Client, food: Client, email: str, password: str) -> int:
    stage = 2
    login_attempted = False
    logged_out = False
    original_cookie = None
    test = TestFood("FK_TEST_우유_" + uuid4().hex)
    replay_jar = CookieJar()
    try:
        login_attempted = True
        reply = auth.request("POST", "/login", {"email": email, "password": password})
        password = ""  # 이후 요청과 정리에는 비밀번호를 사용하지 않는다.
        require_ok(reply)
        report(2, "HTTP 200 / result=ok (기존 계정)")

        stage = 3
        original_cookie = copy(session_cookie(auth.cookies))
        if (original_cookie.path != "/" or not original_cookie.has_nonstandard_attr("HttpOnly")
                or str(original_cookie.get_nonstandard_attr("SameSite", "")).lower() != "lax"):
            raise SmokeFailure("GCTASKID의 Path=/·HttpOnly·SameSite=Lax 속성을 확인하세요.")
        require_cookie_sent(auth.cookies, auth.base_url + "/logout", original_cookie)
        require_cookie_sent(food.cookies, food.base_url + LIST_PATH, original_cookie)
        report(3, "공유 CookieJar 및 두 서비스 전송 가능 확인 (값 숨김)")

        stage = 4
        require_collection(food.request("GET", LIST_PATH))
        if session_cookie(food.cookies).value != original_cookie.value:
            raise SmokeFailure("PHP 목록 조회 후 GCTASKID가 변경됐습니다.")
        report(4, "HTTP 200 / 목록·페이지 정보·기준 날짜 계약 확인 (빈 목록 허용)")

        stage = 5
        # 소비기한은 실행 호스트의 시간대가 아닌 Asia/Seoul 달력 날짜로 만든다.
        expiration = (datetime.now(ZoneInfo("Asia/Seoul")).date() + timedelta(days=7)).isoformat()
        fields = {"food_name": test.name, "quantity": "2", "unit": "개",
                  "storage_location": "냉장", "expiration_date": expiration}
        print(f"[5/{len(STAGES)} 진행] 테스트 이름={test.name}, 소비기한={expiration} (Asia/Seoul 오늘 + 7일)")
        test.creation_attempted = True
        reply = food.request("POST", FOOD_ROOT + "food-add.php", fields)
        # 다른 응답 필드의 계약 검증이 실패해도 안전한 정리에 쓸 ID를 먼저 확보한다.
        data = reply.data.get("data")
        candidate = data.get("food") if isinstance(data, dict) else None
        if (reply.status == 201 and isinstance(candidate, dict)
                and valid_idx(candidate.get("idx")) and candidate.get("food_name") == test.name):
            test.idx = candidate["idx"]
        created = require_resource(require_success(reply, 201), fields, test)
        created_at = created["created_at"]
        report(5, f"HTTP 201 / ID={test.idx} / quantity=2.000 / D-Day·상태 계약 확인")

        stage = 6
        require_resource(require_success(food.request("GET", single_path(test.idx))), fields, test)
        report(6, "HTTP 200 / 등록한 ID와 입력 필드 5개 일치")

        stage = 7
        data = require_collection(food.request("GET", search_path(test.name)))
        if data["pagination"]["total"] != 1 or len(data["foods"]) != 1:
            raise SmokeFailure("전체 고유 이름 검색 결과가 테스트 식재료 한 개와 일치하지 않습니다.")
        require_resource({"food": data["foods"][0], "as_of_date": data["as_of_date"]}, fields, test)
        report(7, "HTTP 200 / 전체 고유 이름으로 검색한 ID·필드 일치")

        stage = 8
        require_marker(require_success(food.request("GET", single_path(test.idx))).get("food"), test)
        updated_fields = dict(fields, quantity="3", storage_location="냉동")
        # 수정은 부분 변경이 아니다. idx와 허용된 식재료 필드 5개만 보낸다.
        data = require_success(food.request("POST", FOOD_ROOT + "food-edit.php", dict(updated_fields, idx=test.idx)))
        updated = require_resource(data, updated_fields, test)
        if updated["created_at"] != created_at:
            raise SmokeFailure("수정 시 created_at이 변경됐습니다.")
        report(8, "HTTP 200 / 수량 2→3, 보관 위치 냉장→냉동")

        stage = 9
        updated = require_resource(require_success(food.request("GET", single_path(test.idx))), updated_fields, test)
        if updated["created_at"] != created_at:
            raise SmokeFailure("재조회한 created_at이 등록 시각과 다릅니다.")
        # 같은 초의 수정은 updated_at이 같을 수 있으므로 증가를 요구하지 않는다.
        report(9, "HTTP 200 / quantity=3.000·storage_location=냉동 실제 저장 확인")

        stage = 10
        require_marker(require_success(food.request("GET", single_path(test.idx))).get("food"), test)
        require_deleted(food.request("POST", FOOD_ROOT + "food-delete.php", {"idx": test.idx}), test)
        report(10, f"HTTP 200 / 삭제 응답 ID={test.idx} 일치")

        stage = 11
        require_error(food.request("GET", single_path(test.idx)), 404, "FOOD_NOT_FOUND")
        test.absent_confirmed = True
        report(11, "HTTP 404 / FOOD_NOT_FOUND / 공통 오류 계약 확인")

        stage = 12
        require_cookie_sent(auth.cookies, auth.base_url + "/logout", original_cookie)
        require_ok(auth.request("POST", "/logout", {}))
        logged_out = True
        if any(item.name == COOKIE_NAME and not item.is_expired() for item in auth.cookies):
            raise SmokeFailure("로그아웃 후에도 공유 CookieJar에 GCTASKID가 남아 있습니다.")
        report(12, "HTTP 200 / result=ok / 공유 쿠키 삭제 확인")

        stage = 13
        require_error(food.request("GET", LIST_PATH), 401, "AUTH_REQUIRED")
        # 쿠키 삭제만으로 401이 된 경우와 Redis 세션 폐기를 구분한다.
        replay_jar.set_cookie(copy(original_cookie))
        replay = Client("PHP 이전 쿠키 재사용", food.base_url, food.timeout, replay_jar, food.origin)
        require_cookie_sent(replay_jar, replay.base_url + LIST_PATH, original_cookie)
        require_error(replay.request("GET", LIST_PATH), 401, "AUTH_REQUIRED")
        report(13, "쿠키 없는 요청·이전 쿠키 재사용 요청 모두 HTTP 401 / AUTH_REQUIRED")
        print(f"검증 완료: {len(STAGES)}개 단계 모두 통과했습니다. 생성한 테스트 식재료의 삭제도 확인했습니다.")
        return 0
    except SmokeFailure as error:
        report_failure(stage, str(error))
        return 1
    except KeyboardInterrupt:
        report_failure(stage, "사용자가 실행을 중단했습니다. 가능한 범위에서 정리합니다.")
        return 130
    except Exception:
        report_failure(stage, "예상하지 못한 오류입니다. 비밀값 보호를 위해 예외 원문은 출력하지 않습니다.")
        return 1
    finally:
        # 인증이 살아 있을 때 먼저 이 실행의 식재료를 정리하고, 그 뒤 로그아웃한다.
        # 로그아웃 503 응답도 쿠키를 지울 수 있다. 그때는 메모리에 보관한 원래
        # 쿠키로 재시도하여, 무쿠키 로그아웃 200을 세션 정리 성공으로 오인하지 않는다.
        if not logged_out and original_cookie is not None:
            auth.cookies.clear()
            auth.cookies.set_cookie(copy(original_cookie))
        cleanup_food(food, test)
        if login_attempted and not logged_out:
            try:
                require_ok(auth.request("POST", "/logout", {}))
                print("[세션 정리 성공] 테스트 세션 로그아웃 응답을 확인했습니다.")
            except (Exception, KeyboardInterrupt):
                print("[세션 정리 미확인] 로그아웃 완료를 확인하지 못했습니다. 서버 세션 TTL은 3600초입니다.")
        auth.cookies.clear()
        replay_jar.clear()


def checked_url(parser, value: str) -> str:
    try:
        parsed = urlsplit(value)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or parsed.path not in {"", "/"} or parsed.query or parsed.fragment
                or any(ord(char) <= 32 or ord(char) == 127 for char in value)
                or (parsed.port is not None and not 1 <= parsed.port <= 65535)):
            raise ValueError
    except ValueError:
        parser.error("인증정보·추가 경로·쿼리·제어문자 없는 HTTP(S) 기준 주소/Origin을 지정하세요.")
    return value.rstrip("/")


def main() -> int:
    parser = argparse.ArgumentParser(description="PHP 실제 식재료 CRUD 수동 테스트 (기존 계정, 테스트 항목 한 개)")
    parser.add_argument("--auth-url", default="http://127.0.0.1:8015", help="FastAPI 기준 주소")
    parser.add_argument("--food-url", default="http://127.0.0.1:8016", help="PHP 기준 주소 (/food/ 제외)")
    parser.add_argument("--origin", default=None, help="PHP APP_ORIGIN과 같은 출처 (기본: food-url)")
    parser.add_argument("--timeout", type=float, default=15.0, help="요청 제한 시간(초), 기본 15")
    args = parser.parse_args()
    auth_url = checked_url(parser, args.auth_url)
    food_url = checked_url(parser, args.food_url)
    origin = checked_url(parser, args.origin if args.origin is not None else food_url)
    if urlsplit(auth_url).hostname != urlsplit(food_url).hostname:
        parser.error("GCTASKID 공유를 위해 두 주소의 호스트를 맞추세요. localhost와 127.0.0.1을 혼용하지 마세요.")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("timeout은 유한한 양수여야 합니다.")
    print("기존 계정으로 로그인하여 이번 실행의 고유한 테스트 식재료 한 개를 등록·조회·검색·수정·삭제합니다.")
    print("실패/취소 시 테스트 식재료 정리를 시도한 뒤 로그아웃합니다. 비밀번호·쿠키·세션 ID는 출력하거나 저장하지 않습니다.")
    try:
        email = input("기존 사용자 이메일: ").strip()
        if not email or len(email) > 254 or "@" not in email:
            raise SmokeFailure("유효한 이메일을 입력하세요. 상세 형식 검증은 서버에서 수행합니다.")
        # 비밀번호가 보이는 일반 입력으로 자동 전환되지 않도록 경고를 오류로 바꾼다.
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("비밀번호 (표시되지 않음): ")
        if not 1 <= len(password) <= 128 or not password.strip():
            raise SmokeFailure("비밀번호는 공백만으로 구성되지 않은 1~128자로 입력하세요.")
        report(1, "입력 완료 (비밀번호 숨김)")
        shared_jar = CookieJar()
        # FastAPI는 자신의 요청 주소와 Origin을 비교한다. PHP에는 APP_ORIGIN을 쓴다.
        auth = Client("FastAPI", auth_url, args.timeout, shared_jar, auth_url)
        food = Client("PHP", food_url, args.timeout, shared_jar, origin)
        return run_smoke(auth, food, email, password)
    except getpass.GetPassWarning:
        report_failure(1, "비밀번호를 숨겨 입력할 수 있는 대화형 터미널에서 실행하세요.")
        return 1
    except (EOFError, KeyboardInterrupt):
        report_failure(1, "입력 또는 실행이 취소됐습니다.")
        return 130
    except SmokeFailure as error:
        report_failure(1, str(error))
        return 1
    except Exception:
        report_failure(1, "예상하지 못한 오류로 중단했습니다. 예외 원문·비밀값은 출력하지 않습니다.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
