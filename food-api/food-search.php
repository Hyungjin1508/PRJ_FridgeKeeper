<?php
declare(strict_types=1);

// 저장소에서는 같은 디렉터리, 배포 이미지에서는 공개 경로 밖의 공통 코드를 사용한다.
require_once (is_file(__DIR__ . '/api.php') ? __DIR__ . '/api.php' : '/var/www/app/api.php');
fk_run('search');
