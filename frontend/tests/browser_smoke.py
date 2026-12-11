"""선택적 로컬 Firefox UI 검사. 실제 백엔드에 접속하지 않는 독립 모의 서버를 사용한다.

Python 표준 라이브러리만 필요하다. --driver, --firefox로 설치된 실행 파일을 지정한다.
기존 사용자 Firefox 프로필을 쓰지 않는다. 모의 데이터/쿠키는 검사 메모리에만 있다.
테스트/이미지/프로필은 Docker 컨텍스트에서 제외된다. 실제 통합 검증을 대체하지 않는다.
"""
import argparse
import base64
from datetime import datetime, timedelta
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import ProxyHandler, Request, build_opener
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
TODAY = datetime.now(ZoneInfo("Asia/Seoul")).date()
IDENTITY = {"email": "fixture@example.com", "username": "화면 검증"}
STATIC_FILES = {"/", "/index.html", "/login.html", "/register.html", "/styles.css", "/api.js", "/auth.js", "/app.js",
                "/assets/icons.svg", "/assets/favicon.svg", "/assets/fridge-illustration.svg"}


def food(idx, name, days=10):
    return {"idx": idx, "food_name": name, "quantity": "1.000", "unit": "개", "storage_location": "냉장",
            "expiration_date": (TODAY + timedelta(days=days)).isoformat(),
            "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z",
            "d_day": days, "expiration_status": "expired" if days < 0 else "soon" if days <= 3 else "normal"}


class Fixture:
    def __init__(self):
        self.foods = [food(i, f"검증 식재료 {i:03}", [-2, -1, 0, 1, 2, 3][i - 1] if i <= 6 else 10) for i in range(1, 106)]
        self.foods[0]["food_name"] = '<img src=x onerror="window.__xss=1">'
        self.logged_in = False
        self.error = False
        self.bad_write_reply = False
        self.requests = []


class Handler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def log_message(self, *args):
        pass

    def reply(self, status, data, cookie=None):
        raw = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(raw)

    def failure(self, status, code):
        self.reply(status, {"result": "no", "msg": "검사 응답", "data": None, "error": {"code": code, "fields": {}}})

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in STATIC_FILES:
            return super().do_GET()
        self.handle_api("GET")

    def do_POST(self):
        self.handle_api("POST")

    def handle_api(self, method):
        fixture = self.server.fixture
        parsed = urlsplit(self.path)
        path = parsed.path
        params = parse_qs(parsed.query)
        fixture.requests.append((method, path))
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}") if method == "POST" else {}
        if method == "POST":
            if self.headers.get("Origin") != self.server.origin:
                return self.failure(403, "ORIGIN_FORBIDDEN")
            if not self.headers.get("Content-Type", "").startswith("application/json"):
                return self.failure(415, "UNSUPPORTED_MEDIA_TYPE")
        if path == "/user/register":
            assert set(body) == {"name", "email", "password"}
            return self.reply(201, dict(result="ok", msg="가입 완료", **IDENTITY))
        if path == "/user/login":
            assert set(body) == {"email", "password"}
            if body["password"] == "WrongOnlyFixture!":
                return self.failure(401, "INVALID_CREDENTIALS")
            fixture.logged_in = True
            return self.reply(200, dict(result="ok", msg="로그인", **IDENTITY), "GCTASKID=fixture-cookie-memory-only; Path=/; HttpOnly; SameSite=Lax")
        if path == "/user/logout":
            fixture.logged_in = False
            return self.reply(200, {"result": "ok", "msg": "로그아웃"}, "GCTASKID=; Max-Age=0; Path=/; HttpOnly; SameSite=Lax")
        if not fixture.logged_in or "GCTASKID=" not in self.headers.get("Cookie", ""):
            return self.failure(401, "AUTH_REQUIRED")
        if path == "/user/check":
            return self.reply(200, dict(result="ok", msg="세션", **IDENTITY))
        if fixture.error:
            return self.failure(503, "SERVICE_UNAVAILABLE")
        data = None
        status = 200
        if path in {"/food/foods-list.php", "/food/food-search.php"}:
            result = sorted(fixture.foods, key=lambda item: (item["expiration_date"], item["idx"]))
            if path.endswith("food-search.php"):
                result = [item for item in result if item["food_name"].startswith(params["q"][0])]
            page, size = int(params["page"][0]), int(params["page_size"][0])
            data = {"foods": result[(page - 1) * size:page * size], "pagination": {"page": page, "page_size": size, "total": len(result), "total_pages": (len(result) + size - 1) // size}, "as_of_date": TODAY.isoformat()}
        elif path == "/food/food-add.php":
            assert set(body) == {"food_name", "quantity", "unit", "storage_location", "expiration_date"}
            assert isinstance(body["quantity"], str)
            idx = max((item["idx"] for item in fixture.foods), default=0) + 1
            item = food(idx, body["food_name"])
            fixture.foods.append(item)
            item.update(body)
            item["quantity"] = format(float(body["quantity"]), ".3f")
            item["d_day"] = (datetime.strptime(item["expiration_date"], "%Y-%m-%d").date() - TODAY).days
            item["expiration_status"] = "expired" if item["d_day"] < 0 else "soon" if item["d_day"] <= 3 else "normal"
            data, status = {"food": item, "as_of_date": TODAY.isoformat()}, 201
        else:
            idx = body.get("idx") if method == "POST" else int(params.get("idx", [0])[0])
            item = next((item for item in fixture.foods if item["idx"] == idx), None)
            if not item:
                return self.failure(404, "FOOD_NOT_FOUND")
            if path == "/food/food-single.php":
                data = {"food": item, "as_of_date": TODAY.isoformat()}
            elif path == "/food/food-edit.php":
                assert set(body) == {"idx", "food_name", "quantity", "unit", "storage_location", "expiration_date"}
                assert isinstance(body["idx"], int) and isinstance(body["quantity"], str)
                item.update(body)
                item["quantity"] = format(float(body["quantity"]), ".3f")
                item["d_day"] = (datetime.strptime(item["expiration_date"], "%Y-%m-%d").date() - TODAY).days
                item["expiration_status"] = "expired" if item["d_day"] < 0 else "soon" if item["d_day"] <= 3 else "normal"
                data = {"food": item, "as_of_date": TODAY.isoformat()}
            elif path == "/food/food-delete.php":
                assert set(body) == {"idx"} and isinstance(body["idx"], int)
                fixture.foods.remove(item)
                data = {"idx": idx}
        if data is None:
            return self.failure(404, "NOT_FOUND")
        if method == "POST" and fixture.bad_write_reply:
            return self.reply(status, {"result": "ok", "msg": "불완전한 응답", "data": {}, "error": None})
        self.reply(status, {"result": "ok", "msg": "검사 응답", "data": data, "error": None})


class Browser:
    def __init__(self, port):
        self.url = f"http://127.0.0.1:{port}"
        self.opener = build_opener(ProxyHandler({}))
        self.session = None

    def command(self, method, path, data=None):
        request = Request(self.url + path, data=None if data is None else json.dumps(data).encode(), headers={"Content-Type": "application/json"}, method=method)
        try:
            response = self.opener.open(request, timeout=45)
        except HTTPError as error:
            response = error
        with response:
            value = json.load(response).get("value")
        if isinstance(value, dict) and "error" in value:
            raise RuntimeError("브라우저 작업 오류: " + value["error"])
        return value

    def js(self, script):
        return self.command("POST", f"/session/{self.session}/execute/sync", {"script": script, "args": []})

    def wait(self, expression, seconds=20):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if self.js("return Boolean(" + expression + ");"):
                return
            time.sleep(.1)
        raise AssertionError("화면 대기 시간 초과: " + expression)

    def visit(self, url):
        self.command("POST", f"/session/{self.session}/url", {"url": url})

    def screenshot(self, name):
        data = self.command("GET", f"/session/{self.session}/screenshot")
        target = ROOT / "tests/.artifacts" / name
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(base64.b64decode(data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--driver", default="geckodriver")
    parser.add_argument("--firefox", default="firefox")
    args = parser.parse_args()
    fixture = Fixture()
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(ROOT)))
    server.fixture = fixture
    server.origin = f"http://127.0.0.1:{server.server_port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    runtime = ROOT / "tests/.runtime"
    runtime.mkdir(exist_ok=True)
    profile = Path(tempfile.mkdtemp(prefix="firefox-", dir=runtime))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        driver_port = sock.getsockname()[1]
    env = dict(os.environ, TMPDIR=str(runtime), XDG_CACHE_HOME=str(runtime / "cache"), MOZ_HEADLESS="1")
    browser = Browser(driver_port)
    process = subprocess.Popen([args.driver, "--host", "127.0.0.1", "--port", str(driver_port), "--log", "fatal"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                if browser.command("GET", "/status").get("ready"):
                    break
            except OSError:
                time.sleep(.1)
        prefs = {"app.update.auto": False, "toolkit.telemetry.enabled": False, "datareporting.healthreport.uploadEnabled": False,
                 "browser.newtabpage.enabled": False, "browser.startup.page": 0, "network.prefetch-next": False}
        result = browser.command("POST", "/session", {"capabilities": {"alwaysMatch": {"browserName": "firefox", "moz:firefoxOptions": {"binary": args.firefox, "args": ["-headless", "-profile", str(profile)], "prefs": prefs}}}})
        browser.session = result["sessionId"]
        browser.command("POST", f"/session/{browser.session}/window/rect", {"width": 1366, "height": 1000})
        browser.visit(server.origin + "/register.html")
        browser.wait("document.querySelector('#auth-form')")
        browser.js("document.querySelector('#auth-name').value='화면 검증'; document.querySelector('#auth-email').value='fixture@example.com'; document.querySelector('#auth-password').value='OnlyForFixture123!'; document.querySelector('#auth-form').requestSubmit();")
        browser.wait("!document.querySelector('#register-success').hidden")
        print("통과: 회원가입 화면과 성공 안내", flush=True)
        browser.visit(server.origin + "/login.html")
        browser.screenshot("login-desktop.png")
        browser.js("document.querySelector('#auth-email').value='fixture@example.com'; document.querySelector('#auth-password').value='WrongOnlyFixture!'; document.querySelector('#auth-form').requestSubmit();")
        browser.wait("!document.querySelector('#auth-message').hidden && !document.querySelector('#auth-submit').disabled")
        assert browser.js("return document.querySelector('#auth-password').value === '' && location.pathname === '/login.html'")
        print("통과: 로그인 실패 안내·비밀번호 입력값 정리", flush=True)
        browser.js("document.querySelector('#auth-email').value='fixture@example.com'; document.querySelector('#auth-password').value='OnlyForFixture123!'; document.querySelector('#auth-form').requestSubmit();")
        browser.wait("document.querySelector('#total-count')?.textContent === '105'")
        assert browser.js("return document.querySelector('#soon-count').textContent === '4' && document.querySelector('#expired-count').textContent === '2'")
        assert browser.js("return document.querySelector('#food-rows').textContent.includes('<img') && !document.querySelector('#food-rows img') && !window.__xss")
        assert browser.js("return document.documentElement.scrollWidth <= window.innerWidth")
        browser.screenshot("dashboard-desktop.png")
        print("통과: 로그인·2페이지 전체 집계·D-Day·XSS 텍스트 출력·데스크톱 폭", flush=True)
        browser.js("document.querySelector('[data-open-add]').click(); document.querySelector('#food-name').value='화면검증우유'; document.querySelector('#food-quantity').value='0'; document.querySelector('#food-expiration').value=" + json.dumps((TODAY + timedelta(days=7)).isoformat()) + "; document.querySelector('#food-form').requestSubmit();")
        browser.wait("document.querySelector('#food-quantity').getAttribute('aria-invalid') === 'true'")
        assert not any(path == "/food/food-add.php" for _, path in fixture.requests)
        browser.js("document.querySelector('#food-quantity').value='1.5'; document.querySelector('#food-unit').value='L'; document.querySelector('#food-form').requestSubmit();")
        browser.wait("!document.querySelector('#food-dialog').open && document.querySelector('#total-count').textContent === '106'")
        browser.js("document.querySelector('#search-input').value='화면검증'; document.querySelector('#search-form').requestSubmit();")
        browser.wait("document.querySelector('#list-count').textContent === '1'")
        assert browser.js("return document.querySelector('#total-count').textContent === '106'")
        browser.js("document.querySelector('[data-action=edit]').click();")
        browser.wait("document.querySelector('#food-name').value === '화면검증우유' && !document.querySelector('#food-fields').disabled")
        browser.js("document.querySelector('#food-quantity').value='3'; document.querySelector('#food-storage').value='냉동'; document.querySelector('#food-form').requestSubmit();")
        browser.wait("!document.querySelector('#food-dialog').open && document.querySelector('#food-rows').textContent.includes('3 L')")
        browser.js("document.querySelector('[data-action=delete]').click(); document.querySelector('#cancel-delete-dialog').click();")
        assert len(fixture.foods) == 106
        browser.js("document.querySelector('[data-action=delete]').click(); document.querySelector('#confirm-delete').click();")
        browser.wait("document.querySelector('#total-count').textContent === '105' && document.querySelector('#state-title').textContent === '검색 결과가 없어요'")
        print("통과: 0 수량 차단·등록·검색·전체 현황 유지·단건 수정·삭제 취소/확인·빈 검색", flush=True)
        list_requests_before_clear = sum(path == "/food/foods-list.php" for _, path in fixture.requests)
        browser.js("document.querySelector('#clear-search').click();")
        browser.wait("document.querySelector('#food-rows').children.length === 8")
        assert sum(path == "/food/foods-list.php" for _, path in fixture.requests) > list_requests_before_clear
        fixture.bad_write_reply = True
        browser.js("document.querySelector('[data-open-add]').click(); document.querySelector('#food-name').value='불명확응답검사'; document.querySelector('#food-expiration').value=" + json.dumps((TODAY + timedelta(days=7)).isoformat()) + "; document.querySelector('#food-form').requestSubmit();")
        browser.wait("!document.querySelector('#food-reconcile').hidden && document.querySelector('#save-food').disabled")
        count = sum(path == "/food/food-add.php" for _, path in fixture.requests)
        browser.js("document.querySelector('#food-form').requestSubmit();")
        assert sum(path == "/food/food-add.php" for _, path in fixture.requests) == count
        fixture.bad_write_reply = False
        browser.js("document.querySelector('#food-reconcile').click();")
        browser.wait("!document.querySelector('#food-dialog').open && document.querySelector('#total-count').textContent === '106'")
        print("통과: 불명확한 저장 응답·중복 등록 차단·목록으로 결과 확인", flush=True)
        browser.command("POST", f"/session/{browser.session}/window/rect", {"width": 390, "height": 844})
        assert browser.js("return document.documentElement.scrollWidth <= window.innerWidth")
        browser.screenshot("dashboard-mobile.png")
        print("통과: 모바일 카드 전환·가로 넘침 없음", flush=True)
        fixture.error = True
        browser.js("document.querySelector('#refresh-button').click();")
        browser.wait("document.querySelector('#state-title').textContent === '식재료를 불러오지 못했어요'")
        assert browser.js("return document.querySelector('#total-count').textContent === '—'")
        fixture.error = False
        fixture.foods.clear()
        browser.js("document.querySelector('#state-action').click();")
        browser.wait("document.querySelector('#total-count').textContent === '0'")
        assert browser.js("return document.querySelector('#state-title').textContent === '아직 보관 중인 식재료가 없어요'")
        print("통과: API 503 오류·오류 시 통계 숨김·재시도·실제 빈 목록", flush=True)
        browser.js("document.querySelector('#logout-button').click();")
        browser.wait("location.pathname === '/login.html' && document.querySelector('#auth-form')")
        browser.screenshot("login-mobile.png")
        browser.visit(server.origin + "/")
        browser.wait("location.pathname === '/login.html'")
        print("통과: 로그아웃·미인증 대시보드 접근 시 로그인 이동", flush=True)
        print("모의 API 브라우저 검사 완료. 실제 백엔드/DB/Redis 접속 없음.", flush=True)
    finally:
        if browser.session:
            try:
                browser.command("DELETE", f"/session/{browser.session}")
            except Exception:
                pass
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        server.shutdown()
        server.server_close()
        shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    main()
