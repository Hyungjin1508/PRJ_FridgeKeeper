<?php
include_once("./database.php");
session_start();

// 로그인 여부 확인
if (!isset($_SESSION['useremail']) || $_SESSION['useremail'] == "") {
    http_response_code(401);
    echo json_encode([]);
    exit;
}

// 검색어 가져오기
$search = $_POST['search'] ?? '';

if (!empty($search)) {
    $email = mysqli_real_escape_string(
        $connection, $_SESSION['useremail']
    );

    $search = mysqli_real_escape_string(
        $connection, $search
    );

    // 현재 사용자의 Task 이름 검색
    $query = "SELECT * FROM task
              WHERE email = '$email'
              AND task_name LIKE '{$search}%'";

    $result = mysqli_query($connection, $query);

    if (!$result) {
        die('Query Error: ' . mysqli_error($connection));
    }

    $json = array();

    while ($row = mysqli_fetch_assoc($result)) {
        $json[] = array(
            'idx' => $row['idx'],
            'task_name' => $row['task_name'],
            'task_description' => $row['task_description'],
            'task_datetime' => $row['task_datetime']
        );
    }

    echo json_encode($json, JSON_UNESCAPED_UNICODE);
} else {
    echo json_encode([]);
}
