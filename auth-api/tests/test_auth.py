"""DB/Redis 모의 객체와 실제 Argon2id를 사용하는 인증 회귀 테스트.

auth-api 디렉터리에서 실행:
    python -m pip install -r tests/requirements.txt
    python -B -m unittest discover -s tests -v
실제 DB/Redis 연결과 테이블 변경은 수행하지 않는다.
"""

from contextlib import ExitStack
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import socket
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import pymysql
import redis


class FakeRedis:
    def __init__(self):
        self.values = {}
        self.writes = []
        self.reads = []
        self.deleted = []
        self.failure = False

    def ensure_available(self):
        if self.failure:
            raise redis.ConnectionError("mock internal Redis detail")

    def setex(self, key, ttl, value):
        self.ensure_available()
        self.values[key] = value
        self.writes.append((key, ttl, value))
        return True

    def get(self, key):
        self.ensure_available()
        self.reads.append(key)
        return self.values.get(key)

    def delete(self, key):
        self.ensure_available()
        self.deleted.append(key)
        return int(self.values.pop(key, None) is not None)


class FakeDatabase:
    def __init__(self, users=None):
        self.users = users or {}
        self.executed = []
        self.commits = 0
        self.rollbacks = 0
        self.closes = 0
        self.failure = None

    def connect(self):
        if self.failure:
            raise self.failure
        return FakeConnection(self)


class FakeConnection:
    def __init__(self, store):
        self.store = store
        self.pending = None

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.store.commits += 1
        if self.pending:
            self.store.users[self.pending['email'].lower()] = self.pending

    def rollback(self):
        self.store.rollbacks += 1
        self.pending = None

    def close(self):
        self.store.closes += 1


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.result = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params):
        store = self.connection.store
        store.executed.append((sql, params))
        if sql.startswith('INSERT INTO `user`'):
            name, email, encoded_hash = params
            if email.lower() in store.users:
                raise pymysql.IntegrityError(1062, 'mock duplicate detail')
            self.connection.pending = {'idx': len(store.users) + 1, 'name': name,
                                       'email': email, 'pass': encoded_hash}
        elif sql.startswith('SELECT'):
            self.result = store.users.get(params[0].lower())
        else:
            raise AssertionError('Unexpected SQL statement')

    def fetchone(self):
        return self.result


class AuthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.password = secrets.token_urlsafe(20)
        cls.email = 'member@example.com'
        cls.name = '테스트 "사용자";|😀'
        environment = {
            'MYSQL_HOST': 'unused.invalid', 'MYSQL_PORT': '3306',
            'MYSQL_DATABASE': 'fridgekeeper', 'MYSQL_USER': 'unused',
            'MYSQL_PASSWORD': secrets.token_urlsafe(20),
            'REDIS_HOST': 'unused.invalid', 'REDIS_PORT': '6379',
        }
        spec = importlib.util.spec_from_file_location('fridgekeeper_auth_under_test',
                                                     Path(__file__).resolve().parents[1] / 'main.py')
        cls.auth = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, environment, clear=True):
            spec.loader.exec_module(cls.auth)
        cls.encoded_hash = cls.auth.password_hasher.hash(cls.password)

    def setUp(self):
        self.db = FakeDatabase({self.email: {'idx': 1, 'name': self.name,
                                           'email': self.email, 'pass': self.encoded_hash}})
        self.cache = FakeRedis()
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(self.auth, 'get_db', self.db.connect))
        self.stack.enter_context(patch.object(self.auth, 'r', self.cache))
        # 모의 객체 누락이 있더라도 테스트가 네트워크에 접속하는 것을 막는다.
        self.stack.enter_context(patch.object(socket.socket, 'connect',
                                             side_effect=AssertionError('Network is disabled in tests')))
        self.client = self.stack.enter_context(TestClient(self.auth.app))

    def credentials(self):
        return {'email': self.email, 'password': self.password}

    def registration(self, **changes):
        result = {'name': self.name, 'email': 'new@example.com', 'password': self.password}
        result.update(changes)
        return result

    def login(self):
        response = self.client.post('/login', json=self.credentials())
        self.assertEqual(response.status_code, 200)
        return response

    def test_register_stores_only_argon2id_with_bound_parameters(self):
        response = self.client.post('/register', json=self.registration())
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()['result'], 'ok')
        user = self.db.users['new@example.com']
        self.assertTrue(user['pass'].startswith('$argon2id$'))
        self.assertTrue(user['pass'] != self.password)
        self.assertTrue(self.auth.password_hasher.verify(user['pass'], self.password))
        sql, params = self.db.executed[-1]
        self.assertIn('VALUES (%s, %s, %s)', sql)
        self.assertNotIn(self.name, sql)
        self.assertEqual(params[:2], (self.name, 'new@example.com'))
        self.assertEqual(self.db.commits, 1)
        self.assertEqual(self.cache.writes, [])
        self.assertNotIn('pass', response.json())
        self.assertNotIn('set-cookie', response.headers)

    def test_register_same_password_uses_random_salts(self):
        self.client.post('/register', json=self.registration(email='one@example.com'))
        self.client.post('/register', json=self.registration(email='two@example.com'))
        self.assertTrue(self.db.users['one@example.com']['pass'] != self.db.users['two@example.com']['pass'])

    def test_register_duplicate_is_409_and_rolls_back(self):
        response = self.client.post('/register', json=self.registration(email=self.email.upper()))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['error']['code'], 'EMAIL_EXISTS')
        self.assertNotIn('mock duplicate detail', response.text)
        self.assertEqual(self.db.commits, 0)
        self.assertEqual(self.db.rollbacks, 1)

    def test_register_form_is_supported(self):
        response = self.client.post('/register', data=self.registration())
        self.assertEqual(response.status_code, 201)

    def test_registration_validation(self):
        cases = [({'name': ''}, 'name'), ({'name': 'x' * 101}, 'name'),
                 ({'name': 'bad\nname'}, 'name'), ({'name': 5}, 'name'),
                 ({'email': 'invalid'}, 'email'), ({'email': ['x']}, 'email'),
                 ({'email': '\ud800@example.com'}, 'email'),
                 ({'password': 'x' * 7}, 'password'), ({'password': 'x' * 129}, 'password'),
                 ({'password': ' ' * 8}, 'password'), ({'password': None}, 'password'),
                 ({'extra': 'ignored'}, 'request')]
        for changes, field in cases:
            with self.subTest(field=field):
                response = self.client.post('/register', content=json.dumps(self.registration(**changes)),
                                            headers={'Content-Type': 'application/json'})
                self.assertEqual(response.status_code, 422)
                self.assertIn(field, response.json()['error']['fields'])
                self.assertTrue(self.password not in response.text)
        self.assertEqual(self.db.executed, [])

    def test_password_spaces_are_preserved(self):
        spaced = ' ' + self.password + ' '
        self.client.post('/register', json=self.registration(password=spaced))
        response = self.client.post('/login', json={'email': 'new@example.com', 'password': spaced})
        self.assertEqual(response.status_code, 200)
        response = self.client.post('/login', json={'email': 'new@example.com', 'password': self.password})
        self.assertEqual(response.status_code, 401)

    def test_login_json_uses_email_only_and_php_session(self):
        response = self.login()
        self.assertEqual(set(response.json()), {'result', 'msg', 'email', 'username'})
        self.assertEqual(response.json()['username'], self.name)
        sql, params = self.db.executed[-1]
        self.assertEqual(params, (self.email,))
        self.assertNotIn('AND', sql)
        key, ttl, stored = self.cache.writes[-1]
        self.assertTrue(re.fullmatch(r'session:[a-f0-9]{32}', key) is not None)
        self.assertEqual(ttl, 3600)
        self.assertEqual(self.auth.php_session_decode(stored),
                         {'useremail': self.email, 'username': self.name})
        cookie = response.headers['set-cookie'].lower()
        self.assertIn('httponly', cookie)
        self.assertIn('samesite=lax', cookie)
        self.assertIn('path=/', cookie)
        self.assertNotIn('; secure', cookie)
        self.assertEqual(response.headers['cache-control'], 'no-store')

    def test_login_urlencoded_form_is_supported(self):
        response = self.client.post('/login', data=self.credentials())
        self.assertEqual(response.status_code, 200)

    def test_login_multipart_form_is_supported(self):
        response = self.client.post('/login', files={k: (None, v) for k, v in self.credentials().items()})
        self.assertEqual(response.status_code, 200)

    def test_login_wrong_password_and_missing_user_have_same_response(self):
        wrong = self.client.post('/login', json={**self.credentials(), 'password': secrets.token_urlsafe(20)})
        missing = self.client.post('/login', json={**self.credentials(), 'email': 'missing@example.com'})
        self.assertEqual(wrong.status_code, 401)
        self.assertEqual(wrong.json(), missing.json())
        self.assertEqual(self.cache.writes, [])

    def test_plaintext_and_invalid_hash_are_not_accepted(self):
        for kind, invalid in [('plaintext', self.password), ('malformed', '$argon2id$invalid'),
                              ('unsupported', '$2b$not-supported')]:
            with self.subTest(kind=kind):
                self.db.users[self.email]['pass'] = invalid
                response = self.client.post('/login', json=self.credentials())
                self.assertEqual(response.status_code, 401)
        self.assertEqual(self.cache.writes, [])

    def test_login_uses_database_email_for_shared_session(self):
        self.db.users[self.email]['email'] = 'Member@Example.com'
        response = self.login()
        self.assertEqual(response.json()['email'], 'Member@Example.com')
        values = self.auth.php_session_decode(self.cache.writes[-1][2])
        self.assertEqual(values['useremail'], 'Member@Example.com')

    def test_successful_login_rotates_previous_session(self):
        previous = secrets.token_hex(16)
        self.cache.values['session:' + previous] = 'old'
        self.client.cookies.set('GCTASKID', previous, domain='testserver.local', path='/')
        self.login()
        self.assertNotIn('session:' + previous, self.cache.values)
        self.assertTrue(self.client.cookies.get('GCTASKID') != previous)

    def test_check_returns_existing_database_user(self):
        self.login()
        response = self.client.get('/check')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['username'], self.name)
        self.assertEqual(response.json()['email'], self.email)
        self.assertEqual(len(self.cache.writes), 1)  # check 요청이 TTL을 갱신하지 않음

    def test_check_missing_expired_and_malformed_sessions(self):
        self.assertEqual(self.client.get('/check').status_code, 401)
        session_id = secrets.token_hex(16)
        self.client.cookies.set('GCTASKID', session_id)
        self.assertEqual(self.client.get('/check').status_code, 401)
        self.cache.values['session:' + session_id] = 'username|s:999:"bad";'
        self.assertEqual(self.client.get('/check').status_code, 401)
        self.assertEqual(self.db.executed, [])

    def test_check_rejects_deleted_user(self):
        self.login()
        self.db.users.clear()
        self.assertEqual(self.client.get('/check').status_code, 401)

    def test_check_rejects_invalid_cookie_before_redis(self):
        self.client.cookies.set('GCTASKID', 'session:unexpected')
        self.assertEqual(self.client.get('/check').status_code, 401)
        self.assertEqual(self.cache.reads, [])

    def test_logout_revokes_session_and_deletes_cookie(self):
        self.login()
        response = self.client.post('/logout')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.cache.values, {})
        self.assertIn('max-age=0', response.headers['set-cookie'].lower())
        self.assertEqual(self.client.get('/check').status_code, 401)
        self.assertEqual(self.client.post('/logout').status_code, 200)

    def test_secure_cookie_flag_is_explicit_and_symmetric(self):
        with patch.object(self.auth, 'COOKIE_SECURE', True):
            response = self.login()
            self.assertIn('; Secure', response.headers['set-cookie'])
            # HTTP 테스트에서는 Secure 쿠키를 자동 재전송하지 않으므로 헤더 속성만 확인한다.
            response = self.client.post('/logout')
            self.assertIn('; Secure', response.headers['set-cookie'])
            self.assertIn('Max-Age=0', response.headers['set-cookie'])

    def test_mysql_failure_is_sanitized_and_503(self):
        self.db.failure = pymysql.OperationalError(2003, 'mock internal database detail')
        response = self.client.post('/login', json=self.credentials())
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('mock internal database detail', response.text)
        self.assertNotIn('unused.invalid', response.text)

    def test_redis_failure_at_login_does_not_issue_cookie(self):
        self.cache.failure = True
        response = self.client.post('/login', json=self.credentials())
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('set-cookie', response.headers)
        self.assertNotIn('mock internal Redis detail', response.text)

    def test_redis_failure_at_check_is_not_an_expired_session(self):
        self.login()
        self.cache.failure = True
        response = self.client.get('/check')
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()['error']['code'], 'SERVICE_UNAVAILABLE')

    def test_redis_failure_at_logout_is_reported_and_cookie_cleared(self):
        self.login()
        self.cache.failure = True
        response = self.client.post('/logout')
        self.assertEqual(response.status_code, 503)
        self.assertIn('Max-Age=0', response.headers['set-cookie'])

    def test_request_body_errors_are_sanitized(self):
        cases = [('{', 'application/json', 400), ('[]', 'application/json', 400),
                 ('{"email":"a","email":"b"}', 'application/json', 400),
                 ('email=a&email=b', 'application/x-www-form-urlencoded', 400),
                 ('hello', 'text/plain', 415), ('x' * 17000, 'application/json', 413)]
        for body, content_type, status in cases:
            with self.subTest(status=status):
                response = self.client.post('/login', content=body, headers={'content-type': content_type})
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json()['result'], 'no')
        self.assertEqual(self.db.executed, [])

    def test_multipart_upload_is_not_accepted(self):
        response = self.client.post('/login', files={'upload': ('file.txt', b'example')})
        self.assertEqual(response.status_code, 400)

    def test_cross_origin_posts_are_rejected(self):
        for endpoint in ['/login', '/register', '/logout']:
            response = self.client.post(endpoint, json={}, headers={'Origin': 'https://untrusted.invalid'})
            self.assertEqual(response.status_code, 403)
        response = self.client.post('/login', json=self.credentials(), headers={'Origin': 'http://testserver'})
        self.assertEqual(response.status_code, 200)

    def test_php_serialization_matches_fixed_php_string_format(self):
        # PHP session.serialize_handler=php에서 두 문자열을 저장한 형식이다.
        sample = 'username|s:6:"한글";useremail|s:18:"member@example.com";'
        data = {'username': '한글', 'useremail': 'member@example.com'}
        self.assertEqual(self.auth.php_session_encode(data), sample)
        self.assertEqual(self.auth.php_session_decode(sample.encode('utf-8')), data)
        self.assertEqual(self.auth.php_session_decode(self.auth.php_session_encode(
            {'username': self.name, 'useremail': self.email})),
            {'username': self.name, 'useremail': self.email})

    def test_php_decoder_rejects_corrupt_lengths_types_and_duplicate_keys(self):
        invalid = ['username|s:2:"한글";', 'username|s:1:"a";username|s:1:"b";',
                   'username|i:1;', 'username|s:1:"a";garbage', 'x' * 9000]
        for value in invalid:
            with self.subTest(size=len(value)):
                with self.assertRaises(ValueError):
                    self.auth.php_session_decode(value)

    def test_environment_validation_does_not_echo_values(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, '^Required environment variable missing: MYSQL_HOST$'):
                self.auth.required_env('MYSQL_HOST')
        for value in ['0', '65536', '-1', 'abc', '3306\n']:
            with patch.dict(os.environ, {'MYSQL_PORT': value}, clear=True):
                with self.assertRaisesRegex(RuntimeError, '^Invalid port environment variable: MYSQL_PORT$'):
                    self.auth.required_port('MYSQL_PORT')
        for value, expected in [('true', True), ('1', True), ('false', False), ('0', False)]:
            with patch.dict(os.environ, {'SESSION_COOKIE_SECURE': value}, clear=True):
                self.assertEqual(self.auth.cookie_secure_setting(), expected)
        with patch.dict(os.environ, {'SESSION_COOKIE_SECURE': 'unexpected'}, clear=True):
            with self.assertRaises(RuntimeError):
                self.auth.cookie_secure_setting()


if __name__ == '__main__':
    unittest.main()
