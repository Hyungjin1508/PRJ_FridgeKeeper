from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
import redis
import uuid
import pymysql
import re
import os

app = FastAPI()

# 필수 설정은 프로세스 환경변수로 주입한다. 값은 오류에 출력하지 않는다.
def required_env(name: str) -> str:
    value = os.environ.get(name)
    if value is None or not value.strip():
        raise RuntimeError(f"Required environment variable missing: {name}")
    return value


def required_port(name: str) -> int:
    value = required_env(name)
    if not re.fullmatch(r"[0-9]+", value) or len(value) > 5:
        raise RuntimeError(f"Invalid port environment variable: {name}")
    port = int(value)
    if not 1 <= port <= 65535:
        raise RuntimeError(f"Invalid port environment variable: {name}")
    return port


# 시작 시 MySQL과 Redis 필수 설정을 모두 검증한다. 실제 연결은 기존 흐름을 따른다.
MYSQL_HOST = required_env("MYSQL_HOST")
MYSQL_PORT = required_port("MYSQL_PORT")
MYSQL_USER = required_env("MYSQL_USER")
MYSQL_PASSWORD = required_env("MYSQL_PASSWORD")
MYSQL_DATABASE = required_env("MYSQL_DATABASE")
REDIS_HOST = required_env("REDIS_HOST")
REDIS_PORT = required_port("REDIS_PORT")

# 1. Redis 연결: 기존 기본 DB와 세션 저장 규칙을 유지한다.
r = redis.Redis(
    host=REDIS_HOST,
    port=REDIS_PORT,
    decode_responses=True
)

# 2. MySQL 연결: 드라이버 오류의 접속 정보를 외부로 노출하지 않는다.
def get_db():
    try:
        return pymysql.connect(
            host=MYSQL_HOST,
            port=MYSQL_PORT,
            user=MYSQL_USER,
            password=MYSQL_PASSWORD,
            database=MYSQL_DATABASE,
            cursorclass=pymysql.cursors.DictCursor
        )
    except pymysql.MySQLError:
        raise RuntimeError("MySQL connection failed; check configuration and server availability") from None

# 3. Python 데이터를 PHP 세션 형식으로 변환
def php_session_encode(session_dict: dict) -> str:
    session_str = ""

    for key, value in session_dict.items():
        value = str(value)
        byte_len = len(value.encode("utf-8"))
        session_str += f'{key}|s:{byte_len}:"{value}";'

    return session_str

# 4. PHP 세션 문자열을 Python dict로 변환
def php_session_decode(session_data: str) -> dict:
    if not session_data:
        return {}

    return dict(
        re.findall(r'(\w+)\|s:\d+:"([^"]*)"', session_data)
    )

# 5. PHP와 공유할 쿠키 이름
COOKIE_NAME = "GCTASKID"


# ----------------------------------
# 로그인 API
# POST /login
# ----------------------------------
@app.post("/login")
async def login(request: Request, response: Response):

    # 브라우저에서 이메일과 비밀번호 받기
    content_type = request.headers.get("content-type", "")

    if "application/json" in content_type:
        form = await request.json()
    else:
        form = await request.form()

    email = form.get("email")
    password = form.get("password")

    if not email or not password:
        return JSONResponse(
            status_code=400,
            content={
                "result": "no",
                "msg": "이메일 또는 비밀번호 누락"
            }
        )

    # MySQL에서 사용자 확인
    conn = get_db()

    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM user WHERE email=%s AND pass=%s",
                (email, password)
            )
            user = cur.fetchone()
    finally:
        conn.close()

    if not user:
        return JSONResponse(
            status_code=401,
            content={
                "result": "no",
                "msg": "로그인 정보가 틀립니다."
            }
        )

    # 세션 ID 생성
    session_id = uuid.uuid4().hex

    # PHP와 호환되는 세션 데이터 생성
    session_data = php_session_encode({
        "useremail": email,
        "username": user["name"]
    })

    # Redis에 1시간 동안 저장
    r.setex(f"session:{session_id}", 3600, session_data)

    # 브라우저에 쿠키 전달
    response.set_cookie(
        key=COOKIE_NAME,
        value=session_id,
        httponly=True,
        samesite="lax",
        path="/"
    )

    return {
        "result": "ok",
        "msg": "정상 로그인이 되었습니다.",
        "email": email,
        "username": user["name"]
    }


# ----------------------------------
# 로그인 세션 확인 API
# GET /check
# ----------------------------------
@app.get("/check")
async def check_session(request: Request):

    session_id = request.cookies.get(COOKIE_NAME)

    if not session_id:
        return {"result": "no", "msg": "세션 없음"}

    data = r.get(f"session:{session_id}")

    if not data:
        return {"result": "no", "msg": "세션 만료"}

    session_vars = php_session_decode(data)

    if "useremail" not in session_vars or "username" not in session_vars:
        return {"result": "no", "msg": "세션 파싱 실패"}

    return {
        "result": "ok",
        "msg": "세션 유지 중",
        "email": session_vars["useremail"],
        "username": session_vars["username"]
    }


# ----------------------------------
# 로그아웃 API
# POST /logout
# ----------------------------------
@app.post("/logout")
async def logout(request: Request, response: Response):

    session_id = request.cookies.get(COOKIE_NAME)

    if session_id:
        r.delete(f"session:{session_id}")

    response.delete_cookie(COOKIE_NAME, path="/")

    return {
        "result": "ok",
        "msg": "로그아웃 완료"
    }
