<?php
include_once("./database.php");
session_start();

// 로그인 여부 확인
if (!isset($_SESSION['useremail']) || $_SESSION['useremail'] == "") {
    http_response_code(401);
    echo "로그인이 필요합니다.";
    exit;
}

if (isset($_POST['task_name']) && isset($_POST['task_description'])) {

    $task_name = mysqli_real_escape_string(
        $connection, $_POST['task_name']
    );

    $task_description = mysqli_real_escape_string(
        $connection, $_POST['task_description']
    );

    // Redis 세션에서 로그인한 사용자 이메일 가져오기
    $email = mysqli_real_escape_string(
        $connection, $_SESSION['useremail']
    );

    // 사용자 이메일과 함께 할 일 저장
    $query = "INSERT INTO task
              (email, task_name, task_description, task_datetime)
              VALUES
              ('$email', '$task_name', '$task_description', NOW())";

    $result = mysqli_query($connection, $query);

    if (!$result) {
        die('Query Failed: ' . mysqli_error($connection));
    }

    echo "Task Added Successfully";
}
