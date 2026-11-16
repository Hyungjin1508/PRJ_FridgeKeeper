<?php
declare(strict_types=1);

// 문자열 길이는 UTF-8 바이트 수가 아닌 Unicode 문자 수로 검사한다.
function fk_text_length(string $value): int
{
    $count = preg_match_all('/./us', $value);
    if ($count === false) {
        throw new FoodApiError(422, 'VALIDATION_ERROR', '문자열 형식을 확인해 주세요.', ['request' => ['유효한 UTF-8 문자열이 필요합니다.']]);
    }
    return $count;
}

function fk_trim(string $value): string
{
    $trimmed = preg_replace('/\A[\s\p{Z}]+|[\s\p{Z}]+\z/u', '', $value);
    if ($trimmed === null) {
        throw new FoodApiError(422, 'VALIDATION_ERROR', '문자열 형식을 확인해 주세요.', ['request' => ['유효한 UTF-8 문자열이 필요합니다.']]);
    }
    return $trimmed;
}

function fk_invalid(array $fields): never
{
    throw new FoodApiError(422, 'VALIDATION_ERROR', '입력값을 확인해 주세요.', $fields);
}

function fk_check_keys(array $input, array $allowed): void
{
    if (array_diff(array_keys($input), $allowed)) {
        fk_invalid(['request' => ['허용되지 않은 입력 항목이 있습니다.']]);
    }
}

function fk_query_input(string $query, array $allowed): array
{
    $input = [];
    if ($query === '') {
        return $input;
    }
    foreach (explode('&', $query) as $part) {
        if ($part === '' || preg_match('/%(?![0-9A-Fa-f]{2})/', $part)) {
            fk_invalid(['request' => ['올바른 쿼리 문자열이 필요합니다.']]);
        }
        $pair = explode('=', $part, 2);
        $key = urldecode($pair[0]);
        $value = urldecode($pair[1] ?? '');
        if (!in_array($key, $allowed, true) || array_key_exists($key, $input)
            || preg_match('//u', $value) !== 1) {
            fk_invalid(['request' => ['중복 키, 배열형 또는 허용되지 않은 쿼리 입력입니다.']]);
        }
        $input[$key] = $value;
    }
    return $input;
}

function fk_query_integer(mixed $value, int $maximum, string $field): int
{
    if (!is_string($value) || preg_match('/\A[0-9]+\z/', $value) !== 1) {
        fk_invalid([$field => ['범위 내의 양의 정수가 필요합니다.']]);
    }
    $digits = ltrim($value, '0');
    $limit = (string) $maximum;
    if ($digits === '' || strlen($digits) > strlen($limit)
        || (strlen($digits) === strlen($limit) && strcmp($digits, $limit) > 0)) {
        fk_invalid([$field => ['범위 내의 양의 정수가 필요합니다.']]);
    }
    return (int) $digits;
}

function fk_json_idx(mixed $value): int
{
    if (!is_int($value) || $value < 1 || $value > 4294967295) {
        fk_invalid(['idx' => ['idx는 1~4294967295 범위의 JSON 정수여야 합니다.']]);
    }
    return $value;
}

function fk_quantity(mixed $value): ?string
{
    if (!is_string($value) || preg_match('/\A(0|[1-9][0-9]{0,6})(\.[0-9]{1,3})?\z/', $value) !== 1
        || str_replace(['0', '.'], '', $value) === '') {
        return null;
    }
    $parts = explode('.', $value, 2);
    return $parts[0] . '.' . str_pad($parts[1] ?? '', 3, '0');
}

function fk_date(mixed $value): ?DateTimeImmutable
{
    if (!is_string($value) || preg_match('/\A[1-9][0-9]{3}-[0-9]{2}-[0-9]{2}\z/', $value) !== 1) {
        return null;
    }
    $date = DateTimeImmutable::createFromFormat('!Y-m-d', $value, new DateTimeZone('Asia/Seoul'));
    $errors = DateTimeImmutable::getLastErrors();
    if ($date === false || ($errors !== false && ($errors['warning_count'] || $errors['error_count']))
        || $date->format('Y-m-d') !== $value) {
        return null;
    }
    return $date;
}

function fk_food_input(array $input, bool $editing = false): array
{
    $keys = ['food_name', 'quantity', 'unit', 'storage_location', 'expiration_date'];
    fk_check_keys($input, $editing ? [...$keys, 'idx'] : $keys);
    $errors = [];
    $name = is_string($input['food_name'] ?? null) ? fk_trim($input['food_name']) : '';
    if ($name === '' || fk_text_length($name) > 100) {
        $errors['food_name'] = ['식재료명은 1~100자로 입력해 주세요.'];
    }
    $quantity = fk_quantity($input['quantity'] ?? null);
    if ($quantity === null) {
        $errors['quantity'] = ['수량은 0.001~9999999.999 범위의 소수점 이하 3자리 이내 문자열이어야 합니다.'];
    }
    if (!in_array($input['unit'] ?? null, ['개', 'g', 'kg', 'ml', 'L'], true)) {
        $errors['unit'] = ['개, g, kg, ml, L 중 하나를 입력해 주세요.'];
    }
    if (!in_array($input['storage_location'] ?? null, ['냉장', '냉동', '실온'], true)) {
        $errors['storage_location'] = ['냉장, 냉동, 실온 중 하나를 입력해 주세요.'];
    }
    if (fk_date($input['expiration_date'] ?? null) === null) {
        $errors['expiration_date'] = ['실제 존재하는 YYYY-MM-DD 날짜를 입력해 주세요.'];
    }
    if ($editing && (!is_int($input['idx'] ?? null) || $input['idx'] < 1 || $input['idx'] > 4294967295)) {
        $errors['idx'] = ['idx는 1~4294967295 범위의 JSON 정수여야 합니다.'];
    }
    if ($errors) {
        fk_invalid($errors);
    }
    $validated = ['food_name' => $name, 'quantity' => $quantity, 'unit' => $input['unit'],
                  'storage_location' => $input['storage_location'], 'expiration_date' => $input['expiration_date']];
    if ($editing) {
        $validated['idx'] = $input['idx'];
    }
    return $validated;
}

function fk_search_prefix(string $value): string
{
    return strtr($value, ['!' => '!!', '%' => '!%', '_' => '!_']) . '%';
}

function fk_utc_time(string $value): string
{
    $date = DateTimeImmutable::createFromFormat('!Y-m-d H:i:s', $value, new DateTimeZone('UTC'));
    if ($date === false || $date->format('Y-m-d H:i:s') !== $value) {
        throw new RuntimeException('Invalid stored timestamp');
    }
    return $date->format('Y-m-d\TH:i:s\Z');
}

function fk_food_resource(array $row, DateTimeImmutable $today): array
{
    $expiration = fk_date($row['expiration_date']);
    $quantity = fk_quantity((string) $row['quantity']);
    if ($expiration === null || $quantity === null) {
        throw new RuntimeException('Invalid stored food');
    }
    // 날짜의 달력 차이를 사용한다. 86400초로 나누거나 브라우저 시간대를 사용하지 않는다.
    $days = (int) $today->diff($expiration)->format('%r%a');
    return [
        'idx' => (int) $row['idx'], 'food_name' => $row['food_name'], 'quantity' => $quantity,
        'unit' => $row['unit'], 'storage_location' => $row['storage_location'],
        'expiration_date' => $row['expiration_date'], 'created_at' => fk_utc_time($row['created_at']),
        'updated_at' => fk_utc_time($row['updated_at']), 'd_day' => $days,
        'expiration_status' => $days < 0 ? 'expired' : ($days <= 3 ? 'soon' : 'normal'),
    ];
}

function fk_decode_session_strings(string $raw): array
{
    // PHP 객체/배열 역직렬화를 막고 FastAPI가 쓰는 문자열 세션만 받는다.
    if (strlen($raw) > 8192) {
        throw new FoodApiError(401, 'AUTH_REQUIRED', '로그인이 필요합니다.');
    }
    $result = [];
    $position = 0;
    while ($position < strlen($raw)) {
        if (preg_match('/\G([A-Za-z_][A-Za-z0-9_]*)\|s:([0-9]{1,5}):"/', $raw, $match, 0, $position) !== 1) {
            throw new FoodApiError(401, 'AUTH_REQUIRED', '로그인이 필요합니다.');
        }
        $start = $position + strlen($match[0]);
        $length = (int) $match[2];
        $end = $start + $length;
        if (array_key_exists($match[1], $result) || substr($raw, $end, 2) !== '";') {
            throw new FoodApiError(401, 'AUTH_REQUIRED', '로그인이 필요합니다.');
        }
        $result[$match[1]] = substr($raw, $start, $length);
        $position = $end + 2;
    }
    return $result;
}
