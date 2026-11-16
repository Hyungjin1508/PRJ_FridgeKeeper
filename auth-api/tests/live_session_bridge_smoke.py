"""FastAPI와 PHP의 실제 Redis 세션 공유를 확인하는 수동 실행 테스트.

프로젝트 루트에서 실행:
    python3 -B auth-api/tests/live_session_bridge_smoke.py

기존 계정만 사용한다. 회원가입이나 식재료 등록·수정·삭제 요청은 하지 않는다.
쿠키와 응답은 메모리에서만 다루며 서비스 코드나 DB에 직접 접근하지 않는다.
PHP 목록에는 사용자 정보가 없으므로 동일 쿠키의 인증 성공을 검증한다.
다른 사용자 데이터와의 격리 검증은 이 테스트의 범위에 포함하지 않는다.
종료 코드: 성공 0, 실패 1, 입력/실행 취소 130.
"""

import argparse
from copy import copy
from dataclasses import dataclass
from datetime import date
import getpass
from http.client import HTTPException
from http.cookiejar import CookieJar
from http.cookies import SimpleCookie
import json
import math
import socket
import ssl
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import (
    HTTPRedirectHandler, HTTPCookieProcessor, ProxyHandler, Request, build_opener,
)
import warnings


COOKIE_NAME = "GCTASKID"
FOOD_PATH = "/food/foods-list.php"
MAX_RESPONSE_BYTES = 64 * 1024
STAGES = (
    "로그인 정보 입력", "FastAPI 로그인", "세션 쿠키 확인",
    "FastAPI 로그인 상태 확인", "동일 쿠키로 PHP 목록 조회",
    "PHP 인증 및 JSON 계약 확인", "FastAPI 로그아웃",
    "로그아웃 이후 PHP 인증 거부 확인",
)


class SmokeFailure(Exception):
    """입력값·서버 원문 대신 안전한 진단 문장만 담는다."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, msg, headers, newurl):
        # 로그인 본문이나 쿠키가 다른 주소에 전달되지 않도록 한다.
        return None


@dataclass
class Reply:
    status: int
    data: dict


class Client:
    def __init__(self, label: str, base_url: str, timeout: float, cookies: CookieJar):
        self.label = label
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.cookies = cookies
        # 두 서비스가 같은 메모리 CookieJar를 사용한다. 환경 프록시는 사용하지 않는다.
        self.opener = build_opener(
            ProxyHandler({}), NoRedirect(), HTTPCookieProcessor(cookies),
        )

    def request(self, method: str, path: str, payload=None) -> Reply:
        body = None if payload is None else json.dumps(payload, ensure_ascii=True).encode("utf-8")
        headers = {"Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json; charset=utf-8"
        request = Request(self.base_url + path, data=body, headers=headers, method=method)
        try:
            try:
                response = self.opener.open(request, timeout=self.timeout)
            except HTTPError as error:
                # 401도 검증 대상이다. 예외·응답 본문을 그대로 출력하지 않는다.
                response = error
            with response:
                status = response.code
                if 300 <= status < 400:
                    raise SmokeFailure(f"{self.label}: 리디렉션을 거부했습니다. 주소와 프록시 경로를 확인하세요.")
                if response.headers.get_content_type() != "application/json":
                    raise SmokeFailure(f"{self.label}: HTTP {status}, JSON Content-Type이 아닙니다. API 경로와 서버 상태를 확인하세요.")
                raw = response.read(MAX_RESPONSE_BYTES + 1)
                if len(raw) > MAX_RESPONSE_BYTES:
                    raise SmokeFailure(f"{self.label}: 응답이 허용 크기를 초과했습니다.")
        except (TimeoutError, socket.timeout):
            raise SmokeFailure(f"{self.label}: 응답 시간이 초과됐습니다. 요청 처리 여부는 미확인입니다.") from None
        except URLError as error:
            if isinstance(error.reason, ssl.SSLError):
                raise SmokeFailure(f"{self.label}: HTTPS 인증서와 TLS 설정을 확인하세요.") from None
            raise SmokeFailure(f"{self.label}: 연결할 수 없습니다. 지정한 주소·공개 포트·컨테이너 상태를 확인하세요.") from None
        except (OSError, HTTPException):
            raise SmokeFailure(f"{self.label}: HTTP 통신이 중단됐습니다. 접속 설정과 서버 상태를 확인하세요.") from None
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeError, RecursionError):
            raise SmokeFailure(f"{self.label}: HTTP {status}, 유효한 UTF-8 JSON 응답이 아닙니다.") from None
        if not isinstance(data, dict):
            raise SmokeFailure(f"{self.label}: HTTP {status}, JSON 객체 응답이 아닙니다.")
        return Reply(status, data)


def error_code(reply: Reply) -> str:
    error = reply.data.get("error")
    code = error.get("code") if isinstance(error, dict) else None
    return code if isinstance(code, str) else ""


def safe_reason(reply: Reply) -> str:
    # 서버 msg, error.fields, 본문, 예외 문자열은 비밀값이 섞일 수 있어 출력하지 않는다.
    reasons = {
        "INVALID_CREDENTIALS": "이메일 또는 비밀번호가 올바르지 않습니다.",
        "VALIDATION_ERROR": "입력 형식이 거부됐습니다. 이메일·비밀번호 형식을 확인하세요.",
        "AUTH_REQUIRED": "인증되지 않았습니다. 양쪽 Redis 서버·DB 번호·세션 형식과 쿠키 설정을 확인하세요.",
        "SERVICE_UNAVAILABLE": "MySQL 또는 Redis 연결과 환경변수 설정을 확인하세요.",
        "INTERNAL_ERROR": "서버 내부 오류입니다. 민감정보를 노출하지 않는 범위에서 서버 로그를 확인하세요.",
        "ORIGIN_FORBIDDEN": "요청 출처가 거부됐습니다. 프록시와 출처 설정을 확인하세요.",
    }
    fallback = {
        401: "인증이 거부됐습니다.", 403: "접근이 거부됐습니다.",
        404: "API 경로와 PHP의 /food/ 공개 경로 설정을 확인하세요.",
        405: "API의 HTTP 메서드 설정을 확인하세요.",
        500: "서버 내부 오류입니다.", 503: "MySQL 또는 Redis 연결을 확인하세요.",
    }
    reason = reasons.get(error_code(reply), fallback.get(reply.status, "예상하지 못한 응답입니다."))
    return f"HTTP {reply.status}: {reason}"


def require_ok(reply: Reply) -> None:
    if reply.status != 200 or reply.data.get("result") != "ok":
        raise SmokeFailure(safe_reason(reply))


def identity(reply: Reply) -> tuple[str, str]:
    email, name = reply.data.get("email"), reply.data.get("username")
    if not isinstance(email, str) or not email or not isinstance(name, str) or not name:
        raise SmokeFailure("FastAPI 응답에 사용자 이메일과 이름이 올바르게 포함되지 않았습니다.")
    return email, name


def session_cookie(cookies: CookieJar):
    matches = [item for item in cookies if item.name == COOKIE_NAME and not item.is_expired()]
    if len(matches) != 1 or not matches[0].value:
        raise SmokeFailure("유효한 GCTASKID 쿠키가 정확히 하나 저장되지 않았습니다.")
    return matches[0]


def require_cookie_sent(cookies: CookieJar, url: str, expected) -> None:
    # 네트워크 전송 없이 CookieJar가 실제 요청에 붙일 헤더를 메모리에서 검사한다.
    # 이전 쿠키가 전송되지 않아 생긴 401을 세션 폐기 성공으로 오인하지 않게 한다.
    probe = Request(url)
    cookies.add_cookie_header(probe)
    outgoing = SimpleCookie()
    outgoing.load(probe.get_header("Cookie", ""))
    if COOKIE_NAME not in outgoing or outgoing[COOKIE_NAME].value != expected.value:
        raise SmokeFailure("GCTASKID를 대상 주소에 전송할 수 없습니다. 호스트·Path·Secure·만료 설정을 확인하세요.")


def require_food_list(reply: Reply) -> None:
    require_ok(reply)
    data = reply.data.get("data")
    if (not isinstance(reply.data.get("msg"), str)
            or "error" not in reply.data or reply.data["error"] is not None
            or not isinstance(data, dict) or not isinstance(data.get("foods"), list)
            or not all(isinstance(item, dict) for item in data["foods"])):
        raise SmokeFailure("PHP 목록 JSON의 result/msg/data.foods/error 형식이 계약과 다릅니다.")
    pagination = data.get("pagination")
    keys = ("page", "page_size", "total", "total_pages")
    if not isinstance(pagination, dict) or any(type(pagination.get(key)) is not int for key in keys):
        raise SmokeFailure("PHP pagination의 필수 정수 필드가 계약과 다릅니다.")
    total = pagination["total"]
    if (pagination["page"] != 1 or pagination["page_size"] != 20 or total < 0
            or pagination["total_pages"] != (total + 19) // 20
            or len(data["foods"]) != min(total, 20)):
        raise SmokeFailure("PHP 기본 페이지 또는 목록 건수와 pagination이 일치하지 않습니다.")
    as_of = data.get("as_of_date")
    try:
        valid_date = isinstance(as_of, str) and date.fromisoformat(as_of).isoformat() == as_of
    except ValueError:
        valid_date = False
    if not valid_date:
        raise SmokeFailure("PHP as_of_date가 유효한 YYYY-MM-DD 날짜가 아닙니다.")


def require_php_unauthenticated(reply: Reply) -> None:
    if (reply.status != 401 or reply.data.get("result") != "no"
            or error_code(reply) != "AUTH_REQUIRED"):
        if reply.status == 200:
            raise SmokeFailure("로그아웃 후 PHP가 HTTP 200을 반환했습니다. Redis 세션 삭제와 공유 설정을 확인하세요.")
        raise SmokeFailure("PHP가 예상한 HTTP 401 / AUTH_REQUIRED를 반환하지 않았습니다. " + safe_reason(reply))
    error = reply.data["error"]
    if ("data" not in reply.data or reply.data["data"] is not None
            or not isinstance(reply.data.get("msg"), str) or not isinstance(error.get("fields"), dict)):
        raise SmokeFailure("PHP 401 JSON이 공통 오류 응답 계약과 다릅니다.")


def report_failure(stage: int, reason: str) -> None:
    print(f"[{stage}/8 실패] {STAGES[stage - 1]}: {reason}")
    for pending in range(stage + 1, 9):
        print(f"[{pending}/8 미실행] {STAGES[pending - 1]}: 이전 단계 실패")


def run_smoke(auth: Client, food: Client, email: str, password: str) -> int:
    stage = 2
    logged_in = False
    logged_out = False
    replay_jar = CookieJar()
    try:
        reply = auth.request("POST", "/login", {"email": email, "password": password})
        require_ok(reply)
        logged_in = True
        logged_in_identity = identity(reply)
        print("[2/8 성공] FastAPI 로그인: HTTP 200 / result=ok")

        stage = 3
        original_cookie = copy(session_cookie(auth.cookies))
        if (not original_cookie.has_nonstandard_attr("HttpOnly")
                or str(original_cookie.get_nonstandard_attr("SameSite", "")).lower() != "lax"
                or original_cookie.path != "/"):
            raise SmokeFailure("GCTASKID의 HttpOnly·SameSite=Lax·Path=/ 속성을 확인하세요.")
        if original_cookie.secure and any(urlsplit(client.base_url).scheme != "https" for client in (auth, food)):
            raise SmokeFailure("Secure 쿠키는 HTTP로 전송되지 않습니다. 로컬 HTTP의 SESSION_COOKIE_SECURE 또는 양쪽 HTTPS 주소를 확인하세요.")
        require_cookie_sent(auth.cookies, auth.base_url + "/check", original_cookie)
        require_cookie_sent(food.cookies, food.base_url + FOOD_PATH, original_cookie)
        print("[3/8 성공] GCTASKID 발급·보안 속성·양쪽 주소 전송 가능 확인 (값 숨김)")

        stage = 4
        reply = auth.request("GET", "/check")
        require_ok(reply)
        if identity(reply) != logged_in_identity:
            raise SmokeFailure("FastAPI 로그인과 /check 응답의 사용자 정보가 일치하지 않습니다.")
        print("[4/8 성공] FastAPI /check: HTTP 200 / 사용자 이름·이메일 일치")

        stage = 5
        require_cookie_sent(food.cookies, food.base_url + FOOD_PATH, original_cookie)
        reply = food.request("GET", FOOD_PATH)
        require_ok(reply)
        if session_cookie(food.cookies).value != original_cookie.value:
            raise SmokeFailure("PHP 요청 이후 GCTASKID가 변경됐습니다. 세션 공유 설정을 확인하세요.")
        print("[5/8 성공] 동일한 GCTASKID로 PHP 목록 조회: HTTP 200 / result=ok")

        stage = 6
        require_food_list(reply)
        # PHP는 소유자 이메일을 반환하지 않는다. 사용자 식별은 세션에 위임하며,
        # 목록 내용이나 개인 사용자 정보는 출력하지 않는다. 빈 목록도 정상이다.
        print("[6/8 성공] PHP 인증 및 목록·페이지 정보·기준 날짜 JSON 계약 확인")

        stage = 7
        reply = auth.request("POST", "/logout", {})
        require_ok(reply)
        logged_out = True
        if any(item.name == COOKIE_NAME and not item.is_expired() for item in auth.cookies):
            raise SmokeFailure("로그아웃 후에도 공유 CookieJar에 GCTASKID가 남아 있습니다.")
        print("[7/8 성공] FastAPI 로그아웃: HTTP 200 / 세션 쿠키 삭제 확인")

        stage = 8
        require_php_unauthenticated(food.request("GET", FOOD_PATH))
        # 브라우저 쿠키 삭제와 Redis 세션 폐기를 구분한다. 로그인 때 보관한 쿠키를
        # 별도 CookieJar에서 실제 전송해 PHP에서도 이전 세션을 거부하는지 확인한다.
        replay_jar.set_cookie(copy(original_cookie))
        replay = Client("PHP 이전 쿠키 재사용", food.base_url, food.timeout, replay_jar)
        require_cookie_sent(replay_jar, replay.base_url + FOOD_PATH, original_cookie)
        require_php_unauthenticated(replay.request("GET", FOOD_PATH))
        print("[8/8 성공] 쿠키 없는 요청·이전 쿠키 재사용 요청 모두 PHP HTTP 401 / AUTH_REQUIRED")
        print("검증 완료: FastAPI → PHP 세션 공유와 로그아웃 후 PHP 접근 거부를 확인했습니다.")
        return 0
    except SmokeFailure as error:
        report_failure(stage, str(error))
        return 1
    except Exception:
        report_failure(stage, "예상하지 못한 오류입니다. 비밀값 보호를 위해 예외 원문은 출력하지 않습니다.")
        return 1
    finally:
        if logged_in and not logged_out:
            # 중간 실패/취소 시 이 테스트의 로그인 세션만 가능한 범위에서 종료한다.
            try:
                require_ok(auth.request("POST", "/logout", {}))
                print("[정리] 중간 종료 후 테스트 세션 로그아웃 요청을 완료했습니다.")
            except Exception:
                print("[정리 미확인] 서버 세션 종료를 확인하지 못했습니다. 세션 TTL은 3600초입니다.")
        auth.cookies.clear()
        replay_jar.clear()


def main() -> int:
    parser = argparse.ArgumentParser(description="FastAPI/PHP 실제 Redis 세션 공유 테스트 (기존 계정 사용)")
    parser.add_argument("--auth-url", default="http://127.0.0.1:8015", help="FastAPI 기준 주소")
    parser.add_argument("--food-url", default="http://127.0.0.1:8016", help="PHP 기준 주소 (/food/ 제외)")
    parser.add_argument("--timeout", type=float, default=15.0, help="요청 제한 시간(초), 기본 15")
    args = parser.parse_args()
    hosts = []
    try:
        for value in (args.auth_url, args.food_url):
            parsed = urlsplit(value)
            if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                    or parsed.username is not None or parsed.password is not None
                    or parsed.path not in {"", "/"} or parsed.query or parsed.fragment
                    or any(char.isspace() for char in value)):
                raise ValueError
            parsed.port  # 잘못된 포트 표기도 요청 전에 거부한다.
            hosts.append(parsed.hostname)
    except ValueError:
        parser.error("인증정보·추가 경로·쿼리가 없는 HTTP(S) 기준 주소를 지정하세요.")
    if hosts[0] != hosts[1]:
        parser.error("쿠키 공유를 위해 같은 호스트를 사용하세요. localhost와 127.0.0.1을 혼용하지 마세요.")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("timeout은 유한한 양수여야 합니다.")
    print("기존 계정으로 로그인·목록 조회·로그아웃을 요청합니다. 식재료 데이터는 변경하지 않습니다.")
    print("비밀번호·쿠키·세션 ID는 출력하거나 파일로 저장하지 않습니다.")
    try:
        email = input("사용자 이메일: ").strip()
        if not email or len(email) > 254 or "@" not in email:
            raise SmokeFailure("유효한 이메일을 입력하세요. 상세 형식 검증은 서버에서 수행합니다.")
        # 터미널 부재 시 비밀번호가 보이는 일반 입력으로 폴백하지 않게 한다.
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("비밀번호 (표시되지 않음): ")
        if not 1 <= len(password) <= 128 or not password.strip():
            raise SmokeFailure("비밀번호는 공백만으로 구성되지 않은 1~128자로 입력하세요.")
        print("[1/8 성공] 로그인 정보 입력 완료 (비밀번호 숨김)")
        shared_jar = CookieJar()
        auth = Client("FastAPI", args.auth_url, args.timeout, shared_jar)
        food = Client("PHP", args.food_url, args.timeout, shared_jar)
        return run_smoke(auth, food, email, password)
    except getpass.GetPassWarning:
        report_failure(1, "비밀번호를 숨겨 입력할 수 있는 대화형 터미널에서 실행하세요.")
        return 1
    except (EOFError, KeyboardInterrupt):
        print("\n[중단] 입력 또는 실행이 취소됐습니다.")
        return 130
    except SmokeFailure as error:
        report_failure(1, str(error))
        return 1
    except Exception:
        print("[실패] 예상하지 못한 오류로 중단했습니다. 예외 원문·비밀값은 출력하지 않습니다.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
