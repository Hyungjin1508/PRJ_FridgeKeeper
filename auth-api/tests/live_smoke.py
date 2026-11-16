"""FridgeKeeper 실서버 인증 스모크 테스트. Python 표준 라이브러리만 사용한다.

Ubuntu에서 직접 실행:
    python3 -B auth-api/tests/live_smoke.py
    python3 -B auth-api/tests/live_smoke.py --base-url http://127.0.0.1:8015

실행하면 테스트 계정이 DB에 추가될 수 있으며 계정은 자동 삭제하지 않는다.
비밀번호/쿠키는 메모리에서만 사용한다. main.py를 import하거나 DB에 직접 접속하지 않는다.
"""

import argparse
from copy import copy
from dataclasses import dataclass
import getpass
from http.client import HTTPException
from http.cookiejar import CookieJar
import json
import math
import socket
import ssl
import sys
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import (
    HTTPRedirectHandler, HTTPCookieProcessor, ProxyHandler, Request, build_opener,
)
import warnings


COOKIE_NAME = "GCTASKID"
MAX_RESPONSE_BYTES = 64 * 1024
STAGES = (
    "테스트 사용자 회원가입", "이메일·비밀번호 로그인", "세션 쿠키 확인",
    "로그인 상태 확인", "로그아웃", "로그아웃 이후 인증 거부 확인",
)


class SmokeFailure(Exception):
    """서버 원문이나 입력값 대신 안전하게 작성한 메시지만 담는다."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, msg, headers, newurl):
        # 인증 본문과 쿠키를 다른 주소에 전달하지 않는다.
        return None


@dataclass
class Reply:
    status: int
    data: dict


class AuthClient:
    def __init__(self, base_url: str, timeout: float, cookie_jar=None):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.cookies = cookie_jar if cookie_jar is not None else CookieJar()
        # 로컬 요청이 환경변수의 HTTP 프록시로 전달되지 않게 한다.
        self.opener = build_opener(
            ProxyHandler({}), NoRedirect(), HTTPCookieProcessor(self.cookies),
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
                # 401/409도 테스트할 정상적인 HTTP 응답이다. 쿠키/본문은 출력하지 않는다.
                response = error
            with response:
                status = response.code
                if 300 <= status < 400:
                    raise SmokeFailure("리디렉션을 거부했습니다. 접속 주소와 프록시 경로를 확인하세요.")
                raw = response.read(MAX_RESPONSE_BYTES + 1)
                if len(raw) > MAX_RESPONSE_BYTES:
                    raise SmokeFailure("서버 응답이 허용 크기를 초과했습니다.")
        except (TimeoutError, socket.timeout):
            raise SmokeFailure("응답 시간이 초과됐습니다. 요청이 서버에서 처리됐을 수 있으므로 재실행 시 중복 가입 응답을 확인하세요.") from None
        except URLError as error:
            if isinstance(error.reason, ssl.SSLError):
                raise SmokeFailure("HTTPS 인증서 또는 TLS 연결을 확인하세요.") from None
            raise SmokeFailure("서버에 연결하지 못했습니다. fk-auth 실행 상태와 8015 포트 또는 지정한 주소를 확인하세요.") from None
        except (OSError, HTTPException):
            raise SmokeFailure("HTTP 통신이 중단됐습니다. 서버 상태와 접속 설정을 확인하세요.") from None
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeError, RecursionError):
            raise SmokeFailure(f"HTTP {status}: JSON 응답이 아닙니다. 접속 주소·프록시·서버 상태를 확인하세요.") from None
        if not isinstance(data, dict):
            raise SmokeFailure(f"HTTP {status}: 응답이 예상한 JSON 객체 형식이 아닙니다.")
        return Reply(status, data)


def error_code(reply: Reply) -> str:
    error = reply.data.get("error")
    code = error.get("code", "") if isinstance(error, dict) else ""
    return code if isinstance(code, str) else ""


def safe_reason(reply: Reply) -> str:
    # 서버의 msg/본문/예외 문자열은 비밀값을 포함할 수 있으므로 그대로 출력하지 않는다.
    reasons = {
        "EMAIL_EXISTS": "이미 가입된 이메일입니다.",
        "INVALID_CREDENTIALS": "이메일 또는 비밀번호가 맞지 않습니다. 기존 계정은 그 계정의 비밀번호를 사용하세요.",
        "AUTH_REQUIRED": "세션이 없거나 만료됐습니다. 쿠키 설정과 Redis 연결을 확인하세요.",
        "ORIGIN_FORBIDDEN": "요청 출처가 거부됐습니다. 프록시와 접속 주소를 확인하세요.",
        "INVALID_BODY": "서버가 JSON 요청을 해석하지 못했습니다.",
        "UNSUPPORTED_MEDIA_TYPE": "서버가 JSON 요청 형식을 지원하지 않습니다.",
        "SERVICE_UNAVAILABLE": "MySQL 또는 Redis 연결을 확인하세요.",
        "INTERNAL_ERROR": "서버 내부 처리에 실패했습니다. 서버 설정과 로그를 안전하게 확인하세요.",
    }
    code = error_code(reply)
    if code == "VALIDATION_ERROR":
        error = reply.data.get("error", {})
        fields = error.get("fields", {})
        hints = []
        if isinstance(fields, dict):
            if "name" in fields:
                hints.append("이름은 제어문자 없이 1~100자")
            if "email" in fields:
                hints.append("유효한 이메일 형식")
            if "password" in fields:
                hints.append("비밀번호는 가입 시 8~128자")
        detail = ", ".join(hints) or "필수 입력값과 형식"
        return f"HTTP {reply.status}: {detail}를 확인하세요."
    fallback = {
        401: "인증되지 않은 요청입니다.", 403: "요청이 거부됐습니다.",
        404: "API 경로를 찾지 못했습니다. /register 등 직접 경로를 확인하세요.",
        405: "서버의 HTTP 메서드 설정을 확인하세요.",
        422: "필수 입력값과 형식을 확인하세요.",
        500: "서버 내부 오류입니다. 서버 설정과 로그를 안전하게 확인하세요.",
        503: "MySQL 또는 Redis 연결을 확인하세요.",
    }
    return f"HTTP {reply.status}: {reasons.get(code, fallback.get(reply.status, '예상하지 못한 응답입니다.'))}"


def require_success(reply: Reply, expected_status: int) -> None:
    if reply.status != expected_status or reply.data.get("result") != "ok":
        raise SmokeFailure(safe_reason(reply))


def identity(reply: Reply) -> tuple[str, str]:
    email, name = reply.data.get("email"), reply.data.get("username")
    if not isinstance(email, str) or not email or not isinstance(name, str) or not name:
        raise SmokeFailure("응답에 로그인 사용자 이메일과 이름이 올바르게 포함되지 않았습니다.")
    return email, name


def require_unauthenticated(reply: Reply) -> None:
    if (reply.status != 401 or reply.data.get("result") != "no"
            or error_code(reply) != "AUTH_REQUIRED"):
        if reply.status == 200:
            raise SmokeFailure("로그아웃 뒤 HTTP 200을 반환했습니다. 인증 거부 상태(401)와 서버의 세션 삭제 처리를 확인하세요.")
        raise SmokeFailure("예상한 HTTP 401 / AUTH_REQUIRED가 아닙니다. " + safe_reason(reply))


def run_smoke(client: AuthClient, name: str, email: str, password: str) -> int:
    stage = 1
    logged_in = False
    logged_out = False
    duplicate = False
    try:
        reply = client.request("POST", "/register", {"name": name, "email": email, "password": password})
        registered_identity = None
        if (reply.status == 409 and reply.data.get("result") == "no"
                and error_code(reply) == "EMAIL_EXISTS"):
            duplicate = True
            print("[1/6 확인] 이메일 중복 가입 응답을 확인했습니다. 기존 계정으로 로그인을 계속합니다.")
        else:
            require_success(reply, 201)
            registered_identity = identity(reply)
            print("[1/6 성공] 테스트 사용자 회원가입: HTTP 201")

        stage = 2
        reply = client.request("POST", "/login", {"email": email, "password": password})
        require_success(reply, 200)
        logged_in = True
        logged_in_identity = identity(reply)
        if registered_identity is not None and logged_in_identity != registered_identity:
            raise SmokeFailure("가입 응답과 로그인 응답의 사용자 정보가 다릅니다.")
        print("[2/6 성공] 로그인: HTTP 200 / result=ok")

        stage = 3
        cookies = [cookie for cookie in client.cookies if cookie.name == COOKIE_NAME and not cookie.is_expired()]
        if len(cookies) != 1 or not cookies[0].value:
            raise SmokeFailure("유효한 GCTASKID 쿠키가 정확히 하나 저장되지 않았습니다.")
        session_cookie = copy(cookies[0])
        if session_cookie.secure and urlsplit(client.base_url).scheme == "http":
            raise SmokeFailure("HTTP 주소에 Secure 쿠키가 발급됐습니다. 로컬 HTTP에서는 SESSION_COOKIE_SECURE=false가 필요합니다.")
        if not session_cookie.has_nonstandard_attr("HttpOnly"):
            raise SmokeFailure("GCTASKID 쿠키의 HttpOnly 속성을 확인하지 못했습니다.")
        if str(session_cookie.get_nonstandard_attr("SameSite", "")).lower() != "lax":
            raise SmokeFailure("GCTASKID 쿠키의 SameSite=Lax 속성을 확인하지 못했습니다.")
        if session_cookie.path != "/":
            raise SmokeFailure("GCTASKID 쿠키의 Path=/ 설정을 확인하지 못했습니다.")
        print("[3/6 성공] GCTASKID 및 HttpOnly·SameSite·Path 속성 확인 (쿠키 값 숨김)")

        stage = 4
        reply = client.request("GET", "/check")
        require_success(reply, 200)
        if identity(reply) != logged_in_identity:
            raise SmokeFailure("로그인 응답과 세션 확인 응답의 사용자 정보가 다릅니다.")
        print("[4/6 성공] 로그인 상태와 사용자 이름·이메일 일치 확인")

        stage = 5
        reply = client.request("POST", "/logout", {})
        require_success(reply, 200)
        logged_out = True
        if any(cookie.name == COOKIE_NAME and not cookie.is_expired() for cookie in client.cookies):
            raise SmokeFailure("로그아웃 응답 이후에도 GCTASKID 쿠키가 남아 있습니다.")
        print("[5/6 성공] 로그아웃: HTTP 200 / 쿠키 삭제 확인")

        stage = 6
        require_unauthenticated(client.request("GET", "/check"))
        # 쿠키 삭제만으로 401이 된 것과 Redis 세션 폐기를 구분하기 위해,
        # 이전 쿠키를 메모리에서만 재사용하여 서버가 이를 거부하는지도 확인한다.
        old_jar = CookieJar()
        old_jar.set_cookie(session_cookie)
        old_client = AuthClient(client.base_url, client.timeout, old_jar)
        try:
            require_unauthenticated(old_client.request("GET", "/check"))
        finally:
            old_jar.clear()
        print("[6/6 성공] 쿠키 없는 요청과 이전 쿠키 재사용 요청 모두 HTTP 401 / AUTH_REQUIRED")
        if duplicate:
            print("검증 완료: 회원가입은 중복 응답으로 확인했고 로그인·세션·로그아웃 검증은 모두 통과했습니다.")
        else:
            print("검증 완료: 회원가입부터 로그아웃 이후 인증 거부까지 모두 통과했습니다.")
        return 0
    except SmokeFailure as error:
        print(f"[{stage}/6 실패] {STAGES[stage - 1]}: {error}")
        for pending in range(stage + 1, 7):
            print(f"[{pending}/6 미실행] {STAGES[pending - 1]}: 이전 단계 실패")
        return 1
    finally:
        if logged_in and not logged_out:
            # 중간 실패 시에도 가능한 범위에서 이 테스트의 로그인 세션만 정리한다.
            try:
                reply = client.request("POST", "/logout", {})
                require_success(reply, 200)
                print("[정리] 중간 실패 후 테스트 세션 로그아웃 요청을 완료했습니다.")
            except SmokeFailure:
                print("[정리 미확인] 서버 세션 종료를 확인하지 못했습니다. 세션 TTL은 3600초입니다.")
        client.cookies.clear()


def main() -> int:
    parser = argparse.ArgumentParser(description="FridgeKeeper 실서버 인증 테스트 (실행 시 회원가입 요청 발생)")
    parser.add_argument("--base-url", default="http://127.0.0.1:8015", help="인증 API 기준 주소")
    parser.add_argument("--timeout", type=float, default=15.0, help="요청 제한 시간(초), 기본 15")
    args = parser.parse_args()
    try:
        parsed = urlsplit(args.base_url)
        valid_url = (parsed.scheme in {"http", "https"} and parsed.hostname
                     and parsed.username is None and parsed.password is None
                     and not parsed.query and not parsed.fragment
                     and not any(char.isspace() for char in args.base_url))
        parsed.port  # 잘못된 포트 표기도 요청 전에 거부한다.
    except ValueError:
        valid_url = False
    if not valid_url:
        parser.error("인증정보·쿼리·fragment 없는 올바른 HTTP(S) 주소를 지정하세요.")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("timeout은 유한한 양수여야 합니다.")
    print("실서버 테스트입니다. 새 테스트 계정은 MySQL에 저장되며 자동 삭제하지 않습니다.")
    print("비밀번호·세션 ID·쿠키 원문은 출력하거나 파일로 저장하지 않습니다.")
    try:
        name = input("테스트 사용자 이름: ").strip()
        email = input("테스트 사용자 이메일: ").strip()
        if (not 1 <= len(name) <= 100
                or any(unicodedata.category(char) in {"Cc", "Cs"} for char in name)):
            raise SmokeFailure("사용자 이름은 제어문자 없이 1~100자로 입력하세요.")
        if not email or len(email) > 254 or "@" not in email:
            raise SmokeFailure("유효한 이메일을 입력하세요. 자세한 문법 검증은 서버에서 수행합니다.")
        # getpass가 터미널 부재 시 일반 입력으로 폴백하여 비밀번호를 표시하지 않게 한다.
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("테스트 비밀번호 (표시되지 않음): ")
        if not 8 <= len(password) <= 128 or not password.strip():
            raise SmokeFailure("회원가입용 비밀번호는 공백만으로 구성되지 않은 8~128자여야 합니다.")
        return run_smoke(AuthClient(args.base_url, args.timeout), name, email, password)
    except getpass.GetPassWarning:
        print("[실패] 비밀번호를 숨겨 입력할 수 있는 대화형 터미널에서 실행하세요.")
        return 1
    except (EOFError, KeyboardInterrupt):
        print("\n[중단] 입력 또는 실행이 취소됐습니다.")
        return 130
    except SmokeFailure as error:
        print(f"[실패] {error}")
        return 1
    except Exception:
        # 예상 밖 예외도 traceback, 요청 본문 또는 쿠키를 콘솔에 노출하지 않는다.
        print("[실패] 예상하지 못한 오류로 테스트를 중단했습니다. 응답·비밀값은 출력하지 않습니다.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
