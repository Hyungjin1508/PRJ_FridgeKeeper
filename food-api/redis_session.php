<?php
declare(strict_types=1);

// [REPORT-CAPTURE-03 START] FastAPI와 PHP의 Redis 세션 공유 및 사용자 복원
final class FoodRedisSessionHandler implements SessionHandlerInterface
{
    public function __construct(private Redis $redis) {}

    public function open(string $path, string $name): bool { return true; }
    public function close(): bool { return true; }

    public function read(string $id): string|false
    {
        // FastAPI가 저장한 PHP 세션 문자열을 동일한 session:<ID> 키에서 읽는다.
        $data = $this->redis->get('session:' . $id);
        if ($data === false) {
            return '';
        }
        if (!is_string($data)) {
            throw new FoodApiError(401, 'AUTH_REQUIRED', '로그인이 필요합니다.');
        }
        fk_decode_session_strings($data);
        return $data;
    }

    public function write(string $id, string $data): bool
    {
        // 기존 TTL 3600초 갱신은 유지한다. XX를 사용하여 동시 로그아웃/만료로
        // 삭제된 키를 늦은 PHP 요청이 SETEX로 다시 생성하는 것을 방지한다.
        if (!$this->redis->set('session:' . $id, $data, ['xx', 'ex' => 3600])) {
            throw new FoodApiError(401, 'AUTH_REQUIRED', '로그인이 필요합니다.');
        }
        return true;
    }

    public function destroy(string $id): bool
    {
        $this->redis->del('session:' . $id);
        return true;
    }

    public function gc(int $max_lifetime): int|false { return 0; }
}

function fk_session_identity(): array
{
    // 별도 PHP 로그인을 만들지 않고 FastAPI가 발급한 동일 GCTASKID를 사용한다.
    $id = $_COOKIE['GCTASKID'] ?? null;
    if (!is_string($id) || preg_match('/\A[A-Za-z0-9,-]{22,128}\z/', $id) !== 1) {
        throw new FoodApiError(401, 'AUTH_REQUIRED', '로그인이 필요합니다.');
    }
    $redis = new Redis();
    if (!$redis->connect(fk_env('REDIS_HOST'), fk_port('REDIS_PORT'), 3.0, null, 0, 3.0)) {
        throw new FoodApiError(503, 'SERVICE_UNAVAILABLE', '세션 서비스를 잠시 사용할 수 없습니다.');
    }
    $redis->setOption(Redis::OPT_SERIALIZER, Redis::SERIALIZER_NONE);
    $redis->select(0); // FastAPI의 기존 Redis 기본 DB와 동일하다.
    // Redis의 원문을 PHP 'php' 형식으로 복원한다. 01번 인코딩 형식과 대응한다.
    ini_set('session.serialize_handler', 'php');
    ini_set('session.use_only_cookies', '1');
    ini_set('session.use_trans_sid', '0');
    ini_set('session.lazy_write', '0');
    ini_set('session.gc_probability', '0');
    session_name('GCTASKID');
    session_set_cookie_params(['path' => '/', 'httponly' => true, 'samesite' => 'Lax',
                              'secure' => fk_cookie_secure()]);
    session_set_save_handler(new FoodRedisSessionHandler($redis), false);
    session_id($id);
    // session_start()가 위 read()를 호출하고 결과를 $_SESSION으로 복원한다.
    if (!@session_start()) {
        throw new FoodApiError(401, 'AUTH_REQUIRED', '로그인이 필요합니다.');
    }
    // CRUD 소유자는 클라이언트 입력이 아닌 이 공유 세션의 useremail로 결정한다.
    $email = $_SESSION['useremail'] ?? null;
    $name = $_SESSION['username'] ?? null;
    if (!is_string($email) || !is_string($name) || preg_match('//u', $email . $name) !== 1
        || fk_trim($email) === '' || fk_trim($name) === ''
        || fk_text_length($email) > 254 || fk_text_length($name) > 100
        || preg_match('/[\p{Cc}\p{Cs}]/u', $email . $name) !== 0) {
        session_abort();
        throw new FoodApiError(401, 'AUTH_REQUIRED', '로그인이 필요합니다.');
    }
    $identity = ['email' => $email, 'username' => $name];
    // JSON 출력 전에 쓰기를 종료한다. 종료 시점 Redis 장애도 정상적인 JSON 503으로 처리한다.
    if (!session_write_close()) {
        throw new FoodApiError(503, 'SERVICE_UNAVAILABLE', '세션 서비스를 잠시 사용할 수 없습니다.');
    }
    return $identity;
}
// [REPORT-CAPTURE-03 END]
