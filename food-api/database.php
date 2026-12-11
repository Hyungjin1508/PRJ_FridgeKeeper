<?php
declare(strict_types=1);

// [REPORT-CAPTURE-04 START] 환경변수 기반 MySQL 연결 및 SQL 파라미터 바인딩
function fk_db_connect(): mysqli
{
    // 접속값은 실행 시 주입한다. 예외 메시지에 실제 설정값을 넣지 않는다.
    $host = fk_env('MYSQL_HOST');
    $port = fk_port('MYSQL_PORT');
    $database = fk_env('MYSQL_DATABASE');
    $user = fk_env('MYSQL_USER');
    $password = fk_env('MYSQL_PASSWORD');
    mysqli_report(MYSQLI_REPORT_ERROR | MYSQLI_REPORT_STRICT);
    try {
        $connection = mysqli_init();
        $connection->options(MYSQLI_OPT_CONNECT_TIMEOUT, 5);
        $connection->options(MYSQLI_OPT_READ_TIMEOUT, 5);
        $connection->real_connect($host, $user, $password, $database, $port);
        $connection->autocommit(true);
        $connection->set_charset('utf8mb4');
        // 사용자 입력이 없는 고정된 연결 설정이다. 데이터 쿼리는 모두 바인딩한다.
        $connection->query("SET time_zone = '+00:00'");
        $connection->query('SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ');
        return $connection;
    } catch (mysqli_sql_exception $error) {
        throw new FoodApiError(503, 'SERVICE_UNAVAILABLE', '데이터 서비스를 잠시 사용할 수 없습니다.');
    }
}

function fk_statement(mysqli $connection, string $sql, array $params = []): mysqli_stmt
{
    // 05번 CRUD가 전달한 SQL과 입력값을 분리해 SQL Injection을 방지한다.
    $statement = $connection->prepare($sql);
    try {
        if ($params) {
            // 수량은 s로 바인딩하여 DECIMAL 정밀도를 보존하고 LIMIT/idx는 i로 바인딩한다.
            $types = '';
            foreach ($params as $value) {
                $types .= is_int($value) ? 'i' : 's';
            }
            $statement->bind_param($types, ...$params);
        }
        $statement->execute();
        return $statement;
    } catch (Throwable $error) {
        $statement->close();
        throw $error;
    }
}
// [REPORT-CAPTURE-04 END]

function fk_rows(mysqli $connection, string $sql, array $params = []): array
{
    $statement = fk_statement($connection, $sql, $params);
    try {
        return $statement->get_result()->fetch_all(MYSQLI_ASSOC);
    } finally {
        $statement->close();
    }
}

function fk_transaction(mysqli $connection, callable $work, bool $readOnly = false): mixed
{
    $flags = $readOnly ? MYSQLI_TRANS_START_READ_ONLY | MYSQLI_TRANS_START_WITH_CONSISTENT_SNAPSHOT : 0;
    $connection->begin_transaction($flags);
    try {
        $result = $work();
        $connection->commit();
        return $result;
    } catch (Throwable $error) {
        try {
            $connection->rollback();
        } catch (Throwable $ignored) {
            // 최초 오류를 유지하며 드라이버 상세 정보는 출력하지 않는다.
        }
        throw $error;
    }
}
