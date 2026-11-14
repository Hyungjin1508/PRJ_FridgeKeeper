<?php
include_once("./database.php");
session_start();

// 로그인 확인
if (!isset($_SESSION['useremail']) || $_SESSION['useremail'] == "") {
    http_response_code(401);
    exit("로그인이 필요합니다.");
}

if (isset($_POST['idx'])) {

    $idx = (int) $_POST['idx'];

    $email = mysqli_real_escape_string(
        $connection, $_SESSION['useremail']
    );

    // 로그인한 사용자의 Task만 삭제
    $query = "DELETE FROM task
              WHERE idx = $idx AND email = '$email'";

    $result = mysqli_query($connection, $query);

    if (!$result) {
        die('Query Failed: ' . mysqli_error($connection));
    }

    echo "Task Deleted Successfully";
}
