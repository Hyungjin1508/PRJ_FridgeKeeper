<?php
declare(strict_types=1);

final class FoodApiError extends RuntimeException
{
    public function __construct(
        public readonly int $status,
        public readonly string $apiCode,
        string $message,
        public readonly array $fields = [],
    ) {
        parent::__construct($message);
    }
}

function fk_env(string $name): string
{
    $value = getenv($name);
    if ($value === false || trim($value) === '') {
        error_log('FridgeKeeper missing environment variable: ' . $name);
        throw new FoodApiError(500, 'INTERNAL_ERROR', '서버 설정을 확인해 주세요.');
    }
    return $value;
}

function fk_port(string $name): int
{
    $value = fk_env($name);
    if (preg_match('/\A[0-9]{1,5}\z/', $value) !== 1 || (int) $value < 1 || (int) $value > 65535) {
        throw new FoodApiError(500, 'INTERNAL_ERROR', '서버 설정을 확인해 주세요.');
    }
    return (int) $value;
}

function fk_cookie_secure(): bool
{
    $raw = getenv('SESSION_COOKIE_SECURE');
    $value = $raw === false ? 'false' : strtolower($raw);
    if (!in_array($value, ['true', 'false', '1', '0'], true)) {
        throw new FoodApiError(500, 'INTERNAL_ERROR', '서버 설정을 확인해 주세요.');
    }
    return $value === 'true' || $value === '1';
}

function fk_origin(string $url): ?array
{
    if ($url === '' || preg_match('/[\x00-\x20\x7F]/', $url)) {
        return null;
    }
    try {
        $parts = parse_url($url);
    } catch (ValueError $error) {
        return null;
    }
    if ($parts === false || !isset($parts['scheme'], $parts['host'])
        || !in_array(strtolower($parts['scheme']), ['http', 'https'], true)
        || isset($parts['user']) || isset($parts['pass'])) {
        return null;
    }
    $scheme = strtolower($parts['scheme']);
    return [$scheme, strtolower($parts['host']), $parts['port'] ?? ($scheme === 'https' ? 443 : 80)];
}

function fk_check_post_origin(): void
{
    // NPM의 HTTPS 종료 환경에서는 APP_ORIGIN에 실제 브라우저 출처를 지정한다.
    // 임의의 X-Forwarded-* 헤더는 신뢰하지 않는다. 직접 HTTP 접속은 현재 Host를 사용한다.
    $configured = getenv('APP_ORIGIN');
    if ($configured !== false && $configured !== '') {
        $allowed = fk_origin($configured);
        $parts = parse_url($configured);
        if ($allowed === null || !in_array($parts['path'] ?? '', ['', '/'], true)
            || isset($parts['query']) || isset($parts['fragment'])) {
            throw new FoodApiError(500, 'INTERNAL_ERROR', '서버 설정을 확인해 주세요.');
        }
    } else {
        $scheme = (($_SERVER['HTTPS'] ?? '') === 'on') ? 'https' : 'http';
        $allowed = fk_origin($scheme . '://' . ($_SERVER['HTTP_HOST'] ?? ''));
    }
    $source = $_SERVER['HTTP_ORIGIN'] ?? $_SERVER['HTTP_REFERER'] ?? '';
    if ($allowed === null || fk_origin($source) !== $allowed) {
        throw new FoodApiError(403, 'ORIGIN_FORBIDDEN', '허용되지 않은 요청 출처입니다.');
    }
}

function fk_json_input(): array
{
    $contentType = strtolower(trim(explode(';', $_SERVER['CONTENT_TYPE'] ?? '', 2)[0]));
    if ($contentType !== 'application/json') {
        throw new FoodApiError(415, 'UNSUPPORTED_MEDIA_TYPE', 'application/json 형식으로 요청해 주세요.');
    }
    $stream = fopen('php://input', 'rb');
    if ($stream === false) {
        throw new RuntimeException('Input unavailable');
    }
    try {
        $raw = stream_get_contents($stream, 16385);
    } finally {
        fclose($stream);
    }
    if ($raw === false) {
        throw new RuntimeException('Input unavailable');
    }
    if (strlen($raw) > 16384) {
        fk_invalid(['request' => ['요청 본문은 16 KiB 이하여야 합니다.']]);
    }
    try {
        $object = json_decode($raw, false, 64, JSON_THROW_ON_ERROR);
    } catch (JsonException $error) {
        throw new FoodApiError(400, 'INVALID_JSON', '올바른 JSON 객체가 필요합니다.');
    }
    if (!$object instanceof stdClass) {
        throw new FoodApiError(400, 'INVALID_JSON', '올바른 JSON 객체가 필요합니다.');
    }
    return (array) $object;
}

function fk_error_payload(FoodApiError $error): array
{
    return ['result' => 'no', 'msg' => $error->getMessage(), 'data' => null,
            'error' => ['code' => $error->apiCode,
                        'fields' => (object) ($error->status === 422 ? $error->fields : [])]];
}

function fk_emit(array $payload, int $status): void
{
    // 먼저 인코딩에 성공한 뒤 본문을 출력하여 오류 JSON에 PHP 경고가 섞이지 않게 한다.
    $json = json_encode($payload, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES | JSON_THROW_ON_ERROR);
    http_response_code($status);
    echo $json;
}

function fk_abort_session(): void
{
    if (session_status() === PHP_SESSION_ACTIVE) {
        @session_abort();
    }
}

function fk_run(string $action): void
{
    ini_set('display_errors', '0');
    ini_set('log_errors', '0');
    error_reporting(E_ALL);
    set_error_handler(static function (int $severity): bool {
        if (!(error_reporting() & $severity)) {
            return false;
        }
        // 원래 경고 문자열에는 접속 정보나 세션 ID가 들어갈 수 있다.
        throw new ErrorException('PHP runtime failure', 0, $severity);
    });
    header('Content-Type: application/json; charset=utf-8');
    header('Cache-Control: no-store');
    header('X-Content-Type-Options: nosniff');
    $connection = null;
    try {
        $methods = ['list' => 'GET', 'search' => 'GET', 'single' => 'GET',
                    'add' => 'POST', 'edit' => 'POST', 'delete' => 'POST'];
        if (!isset($methods[$action])) {
            throw new RuntimeException('Unknown operation');
        }
        $method = $methods[$action];
        if (($_SERVER['REQUEST_METHOD'] ?? '') !== $method) {
            header('Allow: ' . $method);
            throw new FoodApiError(405, 'METHOD_NOT_ALLOWED', '허용되지 않은 HTTP 메서드입니다.');
        }
        if (PHP_INT_SIZE < 8) {
            throw new RuntimeException('64-bit PHP required');
        }
        $identity = fk_session_identity();
        $connection = fk_db_connect();
        $users = fk_rows($connection, 'SELECT `email` FROM `user` WHERE `email` = ? LIMIT 1', [$identity['email']]);
        if (!$users) {
            throw new FoodApiError(401, 'AUTH_REQUIRED', '로그인이 필요합니다.');
        }
        // 이후 SQL 소유자는 세션과 DB에서 확인한 값만 사용한다.
        $email = $users[0]['email'];
        $query = $_SERVER['QUERY_STRING'] ?? '';
        if ($method === 'POST') {
            fk_check_post_origin();
            $input = fk_json_input();
            fk_query_input($query, []);
        } else {
            $allowed = match ($action) {
                'list' => ['page', 'page_size'],
                'search' => ['q', 'page', 'page_size'],
                default => ['idx'],
            };
            $input = fk_query_input($query, $allowed);
        }
        $today = new DateTimeImmutable('today', new DateTimeZone('Asia/Seoul'));
        $status = 200;
        switch ($action) {
            case 'list':
            case 'search':
                $data = fk_list_foods($connection, $email, $input, $today, $action === 'search');
                $message = $action === 'search' ? '식재료를 검색했습니다.' : '식재료 목록을 조회했습니다.';
                break;
            case 'single':
                $idx = fk_query_integer($input['idx'] ?? null, 4294967295, 'idx');
                $data = fk_single_data(fk_find_food($connection, $email, $idx), $today);
                $message = '식재료를 조회했습니다.';
                break;
            case 'add':
                $data = fk_add_food($connection, $email, fk_food_input($input), $today);
                $status = 201;
                header('Location: /food/food-single.php?idx=' . $data['food']['idx']);
                $message = '식재료를 등록했습니다.';
                break;
            case 'edit':
                $data = fk_edit_food($connection, $email, fk_food_input($input, true), $today);
                $message = '식재료를 수정했습니다.';
                break;
            case 'delete':
                fk_check_keys($input, ['idx']);
                $data = fk_delete_food($connection, $email, fk_json_idx($input['idx'] ?? null));
                $message = '식재료를 삭제했습니다.';
                break;
        }
        fk_emit(['result' => 'ok', 'msg' => $message, 'data' => $data, 'error' => null], $status);
    } catch (FoodApiError $error) {
        fk_emit(fk_error_payload($error), $error->status);
    } catch (RedisException $error) {
        $safe = new FoodApiError(503, 'SERVICE_UNAVAILABLE', '세션 서비스를 잠시 사용할 수 없습니다.');
        fk_emit(fk_error_payload($safe), $safe->status);
    } catch (mysqli_sql_exception $error) {
        $temporary = in_array((int) $error->getCode(), [1040, 1205, 1213, 2002, 2003, 2005, 2006, 2013], true);
        $safe = new FoodApiError($temporary ? 503 : 500,
            $temporary ? 'SERVICE_UNAVAILABLE' : 'INTERNAL_ERROR', '요청을 처리할 수 없습니다.');
        error_log('FridgeKeeper database operation failed');
        fk_emit(fk_error_payload($safe), $safe->status);
    } catch (Throwable $error) {
        error_log('FridgeKeeper API internal failure');
        $safe = new FoodApiError(500, 'INTERNAL_ERROR', '요청을 처리할 수 없습니다.');
        fk_emit(fk_error_payload($safe), 500);
    } finally {
        try {
            fk_abort_session();
            if ($connection instanceof mysqli) {
                $connection->close();
            }
        } catch (Throwable $ignored) {
            // 종료 단계의 예외가 이미 출력한 JSON을 훼손하지 않게 한다.
        }
        restore_error_handler();
    }
}

require_once __DIR__ . '/validation.php';
require_once __DIR__ . '/database.php';
require_once __DIR__ . '/redis_session.php';
require_once __DIR__ . '/food_repository.php';
