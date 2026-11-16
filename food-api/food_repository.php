<?php
declare(strict_types=1);

const FK_FOOD_COLUMNS = '`idx`, `food_name`, `quantity`, `unit`, `storage_location`, `expiration_date`, `created_at`, `updated_at`';

function fk_find_food(mysqli $connection, string $email, int $idx, bool $lock = false): array
{
    $rows = fk_rows($connection, 'SELECT ' . FK_FOOD_COLUMNS . ' FROM `food` WHERE `idx` = ? AND `email` = ?'
                    . ($lock ? ' FOR UPDATE' : ''), [$idx, $email]);
    if (!$rows) {
        // 다른 사용자 항목의 존재 여부도 노출하지 않는다.
        throw new FoodApiError(404, 'FOOD_NOT_FOUND', '식재료를 찾을 수 없습니다.');
    }
    return $rows[0];
}

function fk_single_data(array $row, DateTimeImmutable $today): array
{
    return ['food' => fk_food_resource($row, $today), 'as_of_date' => $today->format('Y-m-d')];
}

function fk_list_foods(mysqli $connection, string $email, array $input, DateTimeImmutable $today, bool $search): array
{
    $page = fk_query_integer($input['page'] ?? '1', 1000000, 'page');
    $size = fk_query_integer($input['page_size'] ?? '20', 100, 'page_size');
    $where = ' WHERE `email` = ?';
    $params = [$email];
    if ($search) {
        $query = fk_trim($input['q'] ?? '');
        if ($query === '' || fk_text_length($query) > 100) {
            fk_invalid(['q' => ['검색어는 1~100자로 입력해 주세요.']]);
        }
        $where .= " AND `food_name` LIKE ? ESCAPE '!'";
        $params[] = fk_search_prefix($query);
    }
    // 총건수와 페이지 데이터는 같은 REPEATABLE READ 스냅샷에서 읽는다.
    return fk_transaction($connection, function () use ($connection, $where, $params, $page, $size, $today) {
        $count = fk_rows($connection, 'SELECT COUNT(*) AS total FROM `food`' . $where, $params);
        $total = (int) $count[0]['total'];
        $rows = fk_rows($connection, 'SELECT ' . FK_FOOD_COLUMNS . ' FROM `food`' . $where
                        . ' ORDER BY `expiration_date` ASC, `idx` ASC LIMIT ? OFFSET ?',
                        [...$params, $size, ($page - 1) * $size]);
        return ['foods' => array_map(fn(array $row) => fk_food_resource($row, $today), $rows),
                'pagination' => ['page' => $page, 'page_size' => $size, 'total' => $total,
                                 'total_pages' => (int) ceil($total / $size)],
                'as_of_date' => $today->format('Y-m-d')];
    }, true);
}

function fk_add_food(mysqli $connection, string $email, array $input, DateTimeImmutable $today): array
{
    return fk_transaction($connection, function () use ($connection, $email, $input, $today) {
        $statement = fk_statement($connection,
            'INSERT INTO `food` (`email`, `food_name`, `quantity`, `unit`, `storage_location`, `expiration_date`) VALUES (?, ?, ?, ?, ?, ?)',
            [$email, $input['food_name'], $input['quantity'], $input['unit'], $input['storage_location'], $input['expiration_date']]);
        $idx = (int) $connection->insert_id;
        $statement->close();
        return fk_single_data(fk_find_food($connection, $email, $idx), $today);
    });
}

function fk_edit_food(mysqli $connection, string $email, array $input, DateTimeImmutable $today): array
{
    return fk_transaction($connection, function () use ($connection, $email, $input, $today) {
        // 먼저 소유자 범위의 행을 잠근다. 같은 값을 저장하여 affected_rows=0이어도 성공이다.
        fk_find_food($connection, $email, $input['idx'], true);
        $statement = fk_statement($connection,
            'UPDATE `food` SET `food_name` = ?, `quantity` = ?, `unit` = ?, `storage_location` = ?, `expiration_date` = ? WHERE `idx` = ? AND `email` = ?',
            [$input['food_name'], $input['quantity'], $input['unit'], $input['storage_location'], $input['expiration_date'], $input['idx'], $email]);
        $statement->close();
        return fk_single_data(fk_find_food($connection, $email, $input['idx']), $today);
    });
}

function fk_delete_food(mysqli $connection, string $email, int $idx): array
{
    return fk_transaction($connection, function () use ($connection, $email, $idx) {
        $statement = fk_statement($connection, 'DELETE FROM `food` WHERE `idx` = ? AND `email` = ?', [$idx, $email]);
        $deleted = $statement->affected_rows;
        $statement->close();
        if ($deleted !== 1) {
            throw new FoodApiError(404, 'FOOD_NOT_FOUND', '식재료를 찾을 수 없습니다.');
        }
        return ['idx' => $idx];
    });
}
