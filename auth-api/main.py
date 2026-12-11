"""FridgeKeeper 인증 API. PHP와 GCTASKID/Redis 세션을 공유한다."""

import asyncio
from contextlib import contextmanager, suppress
import json
import os
import re
import secrets
import unicodedata
from urllib.parse import parse_qsl, urlsplit

from argon2 import PasswordHasher, Type
from argon2.exceptions import HashingError, InvalidHashError, VerificationError
from email_validator import EmailNotValidError, validate_email
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
import pymysql
import redis
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException


def required_env(name: str) -> str:
    """누락된 변수 이름만 표시하고 실제 접속 정보는 출력하지 않는다."""
    value = os.environ.get(name)
    if value is None or not value.strip():
        raise RuntimeError(f"Required environment variable missing: {name}")
    return value


def required_port(name: str) -> int:
    value = required_env(name)
    if not re.fullmatch(r"[0-9]{1,5}", value) or not 1 <= int(value) <= 65535:
        raise RuntimeError(f"Invalid port environment variable: {name}")
    return int(value)


def cookie_secure_setting() -> bool:
    # 기존 접속 변수는 유지한다. HTTPS에서는 이 선택 설정을 true로 지정한다.
    value = os.environ.get("SESSION_COOKIE_SECURE", "false").lower()
    if value not in {"true", "false", "1", "0"}:
        raise RuntimeError("Invalid boolean environment variable: SESSION_COOKIE_SECURE")
    return value in {"true", "1"}


MYSQL_HOST = required_env("MYSQL_HOST")
MYSQL_PORT = required_port("MYSQL_PORT")
MYSQL_DATABASE = required_env("MYSQL_DATABASE")
MYSQL_USER = required_env("MYSQL_USER")
MYSQL_PASSWORD = required_env("MYSQL_PASSWORD")
REDIS_HOST = required_env("REDIS_HOST")
REDIS_PORT = required_port("REDIS_PORT")
COOKIE_SECURE = cookie_secure_setting()
COOKIE_NAME = "GCTASKID"
SESSION_TTL = 3600
MAX_BODY_BYTES = 16 * 1024
MAX_SESSION_BYTES = 8 * 1024
# PHP 세션 ID의 문자 집합도 허용하되 Redis 키 구분 문자는 허용하지 않는다.
SESSION_ID_PATTERN = re.compile(r"[A-Za-z0-9,-]{22,128}\Z")

app = FastAPI(title="FridgeKeeper Auth API", version="1.0.0")
r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True,
                socket_connect_timeout=5, socket_timeout=5)
password_hasher = PasswordHasher(type=Type.ID)
# 사용자 부재 시에도 해시 검증을 수행하여 단순한 시간 차이를 줄인다.
DUMMY_HASH = password_hasher.hash(secrets.token_urlsafe(32))
# 동기 DB/Redis/Argon2 작업은 별도 스레드에서 실행한다. 프로세스당 동시 인증
# 작업을 4개로 제한하여 Argon2 메모리 사용량이 무제한 증가하지 않도록 한다.
auth_slots = asyncio.Semaphore(4)


class AuthError(Exception):
    def __init__(self, status: int, code: str, msg: str, fields: dict | None = None):
        self.status, self.code, self.msg = status, code, msg
        self.fields = fields or {}
        super().__init__(code)


def json_response(content: dict, status: int = 200) -> JSONResponse:
    return JSONResponse(content=content, status_code=status,
                        headers={"Cache-Control": "no-store", "Pragma": "no-cache"})


def error_response(error: AuthError) -> JSONResponse:
    # 기존 프런트엔드가 읽는 result/msg를 최상위에 유지한다.
    return json_response({"result": "no", "msg": error.msg,
                          "error": {"code": error.code, "fields": error.fields}}, error.status)


@app.exception_handler(AuthError)
async def handle_auth_error(request: Request, error: AuthError):
    return error_response(error)


@app.exception_handler(RequestValidationError)
async def handle_validation_error(request: Request, error: RequestValidationError):
    # 기본 검증 응답의 input에 비밀번호가 포함되는 것을 방지한다.
    return error_response(AuthError(422, "VALIDATION_ERROR", "입력값을 확인해 주세요."))


@app.exception_handler(StarletteHTTPException)
async def handle_http_error(request: Request, error: StarletteHTTPException):
    response = error_response(AuthError(error.status_code, "HTTP_ERROR", "요청을 처리할 수 없습니다."))
    if error.headers:
        response.headers.update(error.headers)
    return response


def check_origin(request: Request) -> None:
    """브라우저가 보낸 타 출처 POST를 차단한다. 기존 CLI 요청도 허용한다."""
    source = request.headers.get("origin") or request.headers.get("referer")
    if source is None:
        return
    try:
        parsed = urlsplit(source)
        allowed = (parsed.scheme in {"http", "https"}
                   and (parsed.scheme.lower(), parsed.netloc.lower())
                   == (request.url.scheme.lower(), request.url.netloc.lower()))
    except ValueError:
        allowed = False
    if not allowed:
        raise AuthError(403, "ORIGIN_FORBIDDEN", "허용되지 않은 요청 출처입니다.")


def unique_object(pairs: list) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate input field")
        result[key] = value
    return result


async def read_input(request: Request) -> dict:
    """JSON, URL 인코딩 폼, 파일 없는 multipart 폼을 지원한다."""
    check_origin(request)
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type not in {"application/json", "application/x-www-form-urlencoded", "multipart/form-data"}:
        raise AuthError(415, "UNSUPPORTED_MEDIA_TYPE", "JSON 또는 폼 형식으로 요청해 주세요.")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_BODY_BYTES:
            raise AuthError(413, "PAYLOAD_TOO_LARGE", "요청 본문이 너무 큽니다.")
    try:
        if content_type == "application/json":
            data = json.loads(bytes(body).decode("utf-8"), object_pairs_hook=unique_object)
            if not isinstance(data, dict):
                raise ValueError("JSON object required")
            return data
        if content_type == "application/x-www-form-urlencoded":
            return unique_object(parse_qsl(bytes(body).decode("utf-8"), keep_blank_values=True,
                                          strict_parsing=True, max_num_fields=3, errors="strict"))
        # 크기 검사로 소비한 스트림 대신 제한된 바이트만 새 Request에 전달한다.
        async def receive():
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        form_request = Request(request.scope, receive=receive)
        async with form_request.form(max_files=0, max_fields=3) as form:
            return unique_object(form.multi_items())
    except (ValueError, UnicodeError, RecursionError, StarletteHTTPException):
        raise AuthError(400, "INVALID_BODY", "요청 본문 형식을 확인해 주세요.") from None


def normalized_email(value) -> str:
    if (not isinstance(value, str) or not value.strip() or len(value) > 254
            or any(unicodedata.category(char) in {"Cc", "Cs"} for char in value)):
        raise ValueError("Invalid email")
    try:
        # DNS/메일 서버에 접속하지 않고 문법을 검사한다.
        email = validate_email(value.strip(), check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        raise ValueError("Invalid email") from None
    if len(email) > 254:
        raise ValueError("Invalid email")
    return email


def valid_name(value) -> bool:
    return (isinstance(value, str) and 1 <= len(value.strip()) <= 100
            and not any(unicodedata.category(char) in {"Cc", "Cs"} for char in value))


def validated_input(data: dict, registering: bool = False) -> dict:
    required = {"email", "password", "name"} if registering else {"email", "password"}
    fields = {}
    if set(data) - required:
        fields["request"] = ["허용되지 않은 입력 항목이 있습니다."]
    try:
        email = normalized_email(data.get("email"))
    except ValueError:
        email = ""
        fields["email"] = ["유효한 이메일을 입력해 주세요."]
    password = data.get("password")
    minimum = 8 if registering else 1
    if (not isinstance(password, str) or not minimum <= len(password) <= 128
            or not password.strip() or any(unicodedata.category(char) == "Cs" for char in password)):
        fields["password"] = [f"비밀번호는 {minimum}~128자로 입력해 주세요."]
    if registering and not valid_name(data.get("name")):
        fields["name"] = ["이름은 제어문자 없이 1~100자로 입력해 주세요."]
    if fields:
        raise AuthError(422, "VALIDATION_ERROR", "입력값을 확인해 주세요.", fields)
    result = {"email": email, "password": password}
    if registering:
        result["name"] = data["name"].strip()
    return result


def get_db():
    return pymysql.connect(
        host=MYSQL_HOST, port=MYSQL_PORT, database=MYSQL_DATABASE,
        user=MYSQL_USER, password=MYSQL_PASSWORD, charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor, init_command="SET time_zone = '+00:00'",
        connect_timeout=5, read_timeout=5, write_timeout=5, autocommit=False,
    )


@contextmanager
def db_connection(write: bool = False):
    """트랜잭션을 종료하고 드라이버의 접속 정보/SQL 오류를 외부로 보내지 않는다."""
    conn = None
    try:
        conn = get_db()
        yield conn
        if write:
            conn.commit()
    except pymysql.IntegrityError as error:
        if conn is not None:
            with suppress(pymysql.MySQLError):
                conn.rollback()
        if error.args and error.args[0] == 1062:
            raise AuthError(409, "EMAIL_EXISTS", "이미 가입된 이메일입니다.") from None
        raise AuthError(500, "INTERNAL_ERROR", "요청을 처리할 수 없습니다.") from None
    except pymysql.MySQLError:
        if conn is not None:
            with suppress(pymysql.MySQLError):
                conn.rollback()
        raise AuthError(503, "SERVICE_UNAVAILABLE", "인증 서비스를 잠시 사용할 수 없습니다.") from None
    finally:
        if conn is not None:
            with suppress(pymysql.MySQLError):
                conn.close()


def php_session_encode(session_dict: dict) -> str:
    # PHP php 직렬화: key|s:<UTF-8 바이트 수>:"value";
    return "".join(f'{key}|s:{len(value.encode("utf-8"))}:"{value}";'
                   for key, value in session_dict.items())


def php_session_decode(session_data: str | bytes) -> dict:
    """바이트 길이로 파싱하여 한글/따옴표가 포함된 PHP 세션도 보존한다."""
    raw = session_data.encode("utf-8") if isinstance(session_data, str) else session_data
    if not isinstance(raw, bytes) or len(raw) > MAX_SESSION_BYTES:
        raise ValueError("Invalid session format")
    values = {}
    position = 0
    while position < len(raw):
        match = re.match(rb'([A-Za-z_][A-Za-z0-9_]*)\|s:([0-9]{1,5}):"', raw[position:])
        if match is None:
            raise ValueError("Invalid session format")
        key = match[1].decode("ascii")
        start = position + match.end()
        end = start + int(match[2])
        if key in values or raw[end:end + 2] != b'";':
            raise ValueError("Invalid session format")
        values[key] = raw[start:end].decode("utf-8")
        position = end + 2
    return values


def session_id_from(request: Request) -> str | None:
    value = request.cookies.get(COOKIE_NAME)
    return value if value and SESSION_ID_PATTERN.fullmatch(value) else None


def verify_password(stored_hash, password: str) -> bool:
    # 평문/다른 해시 형식으로의 폴백을 하지 않는다. 기존 값은 별도 전환해야 한다.
    usable = isinstance(stored_hash, str) and stored_hash.startswith("$argon2id$")
    try:
        verified = password_hasher.verify(stored_hash if usable else DUMMY_HASH, password)
        return bool(usable and verified)
    except (VerificationError, InvalidHashError):
        return False


def register_user(data: dict) -> dict:
    try:
        encoded_hash = password_hasher.hash(data["password"])
    except HashingError:
        raise AuthError(500, "INTERNAL_ERROR", "요청을 처리할 수 없습니다.") from None
    with db_connection(write=True) as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO `user` (`name`, `email`, `pass`) VALUES (%s, %s, %s)",
                        (data["name"], data["email"], encoded_hash))
    return {"result": "ok", "msg": "회원가입이 완료되었습니다.",
            "email": data["email"], "username": data["name"]}


# [REPORT-CAPTURE-01 START] 인증 API 로그인 및 Redis 세션 생성·인증 확인
def login_user(data: dict, previous_session_id: str | None) -> tuple[dict, str]:
    # POST /login: 이메일을 바인딩해 사용자를 조회한 뒤 Argon2id 해시를 검증한다.
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT `idx`, `name`, `email`, `pass` FROM `user` WHERE `email`=%s LIMIT 1",
                        (data["email"],))
            user = cur.fetchone()
    if not verify_password(user.get("pass") if user else None, data["password"]):
        raise AuthError(401, "INVALID_CREDENTIALS", "로그인 정보가 틀립니다.")
    # 전달받은 ID를 재사용하지 않고 새 ID로 교체하여 세션 고정 공격을 방지한다.
    session_id = secrets.token_hex(16)
    # PHP와 공유할 useremail/username을 PHP 세션 문자열로 만든다.
    # php_session_encode()는 한글도 복원되도록 문자열 길이를 UTF-8 바이트 수로 기록한다.
    session_data = php_session_encode({"useremail": user["email"], "username": user["name"]})
    try:
        # PHP도 같은 session:<ID> 키를 읽는다. SESSION_TTL은 3600초이다.
        r.setex(f"session:{session_id}", SESSION_TTL, session_data)
        if previous_session_id:
            r.delete(f"session:{previous_session_id}")
    except redis.RedisError:
        with suppress(redis.RedisError):
            r.delete(f"session:{session_id}")
        raise AuthError(503, "SERVICE_UNAVAILABLE", "인증 서비스를 잠시 사용할 수 없습니다.") from None
    return ({"result": "ok", "msg": "정상 로그인이 되었습니다.",
             "email": user["email"], "username": user["name"]}, session_id)


def check_user(session_id: str | None) -> dict:
    # GET /check: 쿠키에서 얻은 ID로 Redis를 조회하며, 없거나 만료된 세션은 401이다.
    if session_id is None:
        raise AuthError(401, "AUTH_REQUIRED", "로그인이 필요합니다.")
    try:
        stored = r.get(f"session:{session_id}")
    except redis.RedisError:
        raise AuthError(503, "SERVICE_UNAVAILABLE", "인증 서비스를 잠시 사용할 수 없습니다.") from None
    except UnicodeError:
        raise AuthError(401, "AUTH_REQUIRED", "로그인이 필요합니다.") from None
    if not stored:
        raise AuthError(401, "AUTH_REQUIRED", "로그인이 필요합니다.")
    try:
        values = php_session_decode(stored)
        # 공유 세션의 사용자 필드를 검증하고 아래에서 DB 사용자 존재도 확인한다.
        email = normalized_email(values.get("useremail"))
        if not valid_name(values.get("username")):
            raise ValueError("Invalid session user")
    except (ValueError, UnicodeError):
        raise AuthError(401, "AUTH_REQUIRED", "로그인이 필요합니다.") from None
    # 오래된 세션에 사용자 정보가 있어도 삭제된 DB 사용자로 인증하지 않는다.
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT `name`, `email` FROM `user` WHERE `email`=%s LIMIT 1", (email,))
            user = cur.fetchone()
    if user is None:
        raise AuthError(401, "AUTH_REQUIRED", "로그인이 필요합니다.")
    return {"result": "ok", "msg": "세션 유지 중", "email": user["email"], "username": user["name"]}
# [REPORT-CAPTURE-01 END]


async def run_auth(function, *args):
    async with auth_slots:
        return await run_in_threadpool(function, *args)


# [REPORT-CAPTURE-02 START] GCTASKID 쿠키 보안 및 인증 요청 처리
def set_session_cookie(response: JSONResponse, session_id: str) -> None:
    # COOKIE_NAME은 GCTASKID이다. HttpOnly로 JS 접근을 막고 Secure는 환경 설정을 따른다.
    response.set_cookie(COOKIE_NAME, session_id, httponly=True, secure=COOKIE_SECURE,
                        samesite="lax", path="/")


def delete_session_cookie(response: JSONResponse) -> None:
    response.delete_cookie(COOKIE_NAME, path="/", httponly=True,
                           secure=COOKIE_SECURE, samesite="lax")


@app.post("/register")
async def register(request: Request):
    """name/email/password JSON 또는 폼 입력. 회원가입 후 로그인은 별도로 한다."""
    data = validated_input(await read_input(request), registering=True)
    return json_response(await run_auth(register_user, data), status=201)


@app.post("/login")
async def login(request: Request):
    # JSON/폼 입력 검증 → 01번 로그인·Redis 저장 → 쿠키를 포함한 JSON 응답 순서이다.
    data = validated_input(await read_input(request))
    content, session_id = await run_auth(login_user, data, session_id_from(request))
    response = json_response(content)
    set_session_cookie(response, session_id)
    return response


@app.get("/check")
async def check_session(request: Request):
    # 동일 쿠키의 ID 형식을 검사하고 01번 check_user()로 로그인 상태를 확인한다.
    return json_response(await run_auth(check_user, session_id_from(request)))
# [REPORT-CAPTURE-02 END]


@app.post("/logout")
async def logout(request: Request):
    check_origin(request)
    session_id = session_id_from(request)
    try:
        if session_id:
            await run_auth(r.delete, f"session:{session_id}")
        response = json_response({"result": "ok", "msg": "로그아웃 완료"})
    except redis.RedisError:
        # 서버 세션 삭제가 확인되지 않으면 성공이라고 응답하지 않는다.
        response = error_response(AuthError(503, "SERVICE_UNAVAILABLE", "로그아웃 처리에 실패했습니다."))
    delete_session_cookie(response)
    return response
