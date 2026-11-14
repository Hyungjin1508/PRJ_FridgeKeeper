<?php
include_once("./database.php");
session_start();

// 로그인 여부 확인
if (!isset($_SESSION['useremail']) || $_SESSION['useremail'] == "") {
    http_response_code(401);
    echo json_encode(null);
    exit;
}

if (isset($_POST['idx'])) {
    $idx = (int) $_POST['idx'];

    $email = mysqli_real_escape_string(
        $connection, $_SESSION['useremail']
    );

    // 자신의 Task 한 개만 조회
    $query = "SELECT * FROM task
              WHERE idx = $idx
              AND email = '$email'";

    $result = mysqli_query($connection, $query);

    if (!$result) {
        die('Query Failed: ' . mysqli_error($connection));
    }

    $row = mysqli_fetch_assoc($result);

    // 해당 Task가 없으면 null 반환
    if (!$row) {
        echo json_encode(null);
        exit;
    }

    $json = array(
        'idx' => $row['idx'],
        'email' => $row['email'],
        'task_name' => $row['task_name'],
        'task_description' => $row['task_description'],
        'task_datetime' => $row['task_datetime']
    );

    echo json_encode($json, JSON_UNESCAPED_UNICODE);
}
