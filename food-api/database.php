<?php

// 필수 값과 포트를 검증하며 설정값 자체는 응답이나 로그에 남기지 않는다.
$mysqlRequiredEnv = function ($name) {
    $value = getenv($name);
    if ($value === false || trim($value) === '') {
        $message = "Required environment variable missing: " . $name;
        error_log($message);
        http_response_code(500);
        exit($message);
    }
    return $value;
};

$mysqlRequiredPort = function ($name) use ($mysqlRequiredEnv) {
    $value = $mysqlRequiredEnv($name);
    if (!preg_match('/^[0-9]+$/D', $value) || strlen($value) > 5
        || (int) $value < 1 || (int) $value > 65535) {
        $message = "Invalid port environment variable: " . $name;
        error_log($message);
        http_response_code(500);
        exit($message);
    }
    return (int) $value;
};

$mysql_host = $mysqlRequiredEnv('MYSQL_HOST');
$mysql_port = $mysqlRequiredPort('MYSQL_PORT');
$mysql_user = $mysqlRequiredEnv('MYSQL_USER');
$mysql_password = $mysqlRequiredEnv('MYSQL_PASSWORD');
$mysql_db = $mysqlRequiredEnv('MYSQL_DATABASE');

// 기존 API의 $connection 변수를 유지하고 연결 오류의 상세 정보는 공개하지 않는다.
try {
    $connection = @mysqli_connect(
        $mysql_host, $mysql_user, $mysql_password, $mysql_db, $mysql_port
    );
    if ($connection === false) {
        throw new RuntimeException('MySQL connection failed');
    }
} catch (Throwable $error) {
    error_log('MySQL connection failed; check configuration and server availability');
    http_response_code(500);
    exit('Database connection unavailable');
}

include_once("./redis_session.php");

// for testing connection
#if($connection) {
#  echo 'database is connected';
#}

/*
CREATE TABLE task (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    description TEXT,
    due_datetime DATETIME
);
*/
?>