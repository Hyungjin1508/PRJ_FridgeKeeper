<?php
include_once("./database.php");
session_start();

// 로그인 확인
if (!isset($_SESSION['useremail']) || $_SESSION['useremail'] == "") {
    http_response_code(401);
    exit("로그인이 필요합니다.");
}

if (isset($_POST['idx'], $_POST['task_name'], $_POST['task_description'])) {

    $task_name = mysqli_real_escape_string(
        $connection, $_POST['task_name']
    );

    $task_description = mysqli_real_escape_string(
        $connection, $_POST['task_description']
    );

    $idx = (int) $_POST['idx'];

    $email = mysqli_real_escape_string(
        $connection, $_SESSION['useremail']
    );

    $query = "UPDATE task
              SET task_name = '$task_name',
                  task_description = '$task_description'
              WHERE idx = $idx AND email = '$email'";

    $result = mysqli_query($connection, $query);

    if (!$result) {
        die('Query Failed: ' . mysqli_error($connection));
    }

    echo "Task Updated Successfully";
}
