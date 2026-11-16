-- FridgeKeeper 신규 설치용 스키마. MySQL 8.0.16 이상을 대상으로 한다.
-- 8.0.16 미만은 CHECK 제약을 강제하지 않으므로 사용하지 않는다.
-- 이 파일은 설계 산출물이며 이번 작업에서 실제 DB에 실행하지 않았다.
-- 기존 테이블을 변경하는 마이그레이션이 아니다. 같은 이름의 테이블이 있으면
-- CREATE TABLE이 실패하도록 하여, 구조 불일치를 조용히 건너뛰지 않는다.
-- 사용자 생성, 권한 부여, 실제 사용자 데이터 및 비밀번호는 포함하지 않는다.

CREATE DATABASE IF NOT EXISTS `fridgekeeper`
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_0900_ai_ci;

USE `fridgekeeper`;

-- 아래 기본 시각과 API의 시각 표현을 맞추기 위해 이 실행 세션은 UTC를 사용한다.
-- 향후 Python/PHP의 각 DB 연결에도 UTC 및 utf8mb4 설정이 별도로 필요하다.
SET SESSION time_zone = '+00:00';
SET NAMES utf8mb4 COLLATE utf8mb4_0900_ai_ci;

CREATE TABLE `user` (
    `idx` INT UNSIGNED NOT NULL AUTO_INCREMENT,
    `name` VARCHAR(100) NOT NULL COMMENT '사용자 이름; 애플리케이션에서 앞뒤 공백 제거',
    -- 이메일은 대소문자를 구분하지 않되 악센트는 구분한다. food와 정의를 일치시킨다.
    `email` VARCHAR(254) COLLATE utf8mb4_0900_as_ci NOT NULL,
    -- Argon2id 등의 알고리즘/파라미터/솔트를 포함한 인코딩된 해시 문자열을 저장한다.
    -- 평문 비밀번호를 저장하거나 SQL 비교로 비밀번호를 검증해서는 안 된다.
    `pass` VARCHAR(255) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,

    PRIMARY KEY (`idx`),
    UNIQUE KEY `uq_user_email` (`email`),
    CONSTRAINT `chk_user_name_nonempty` CHECK (CHAR_LENGTH(TRIM(`name`)) > 0),
    CONSTRAINT `chk_user_email_nonempty` CHECK (CHAR_LENGTH(TRIM(`email`)) > 0),
    CONSTRAINT `chk_user_email_trimmed`
        CHECK (CHAR_LENGTH(`email`) = CHAR_LENGTH(TRIM(`email`))),
    CONSTRAINT `chk_user_pass_nonempty` CHECK (CHAR_LENGTH(TRIM(`pass`)) > 0)
) ENGINE = InnoDB
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci;

CREATE TABLE `food` (
    `idx` INT UNSIGNED NOT NULL AUTO_INCREMENT,
    -- 서버가 Redis 세션의 useremail에서 결정한다. 클라이언트 입력을 사용하지 않는다.
    `email` VARCHAR(254) COLLATE utf8mb4_0900_as_ci NOT NULL,
    `food_name` VARCHAR(100) NOT NULL,
    -- 정수부 7자리, 소수부 3자리. 0.001 ~ 9999999.999 범위의 양수만 허용한다.
    `quantity` DECIMAL(10, 3) NOT NULL,
    -- L의 대소문자를 구분하여 API의 허용값을 정확히 검사한다.
    `unit` VARCHAR(2) COLLATE utf8mb4_0900_as_cs NOT NULL,
    `storage_location` VARCHAR(2) NOT NULL,
    -- 과거 날짜도 허용하여 이미 만료된 식재료를 표시할 수 있게 한다.
    `expiration_date` DATE NOT NULL,
    -- UTC 시각으로 관리한다. 실제 값 변경이 없는 UPDATE에서는 updated_at이 유지될 수 있다.
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,

    PRIMARY KEY (`idx`),
    -- 사용자별 소비기한 정렬, D-Day 범위 조회 및 상태별 집계에 사용한다.
    KEY `ix_food_email_expiration_idx` (`email`, `expiration_date`, `idx`),
    -- 사용자별 이름 접두어 검색에 사용한다. 선행 %를 붙이는 검색은 계약에 포함하지 않는다.
    KEY `ix_food_email_name_idx` (`email`, `food_name`, `idx`),
    CONSTRAINT `fk_food_user_email`
        FOREIGN KEY (`email`) REFERENCES `user` (`email`)
        ON UPDATE RESTRICT ON DELETE RESTRICT,
    CONSTRAINT `chk_food_name_nonempty` CHECK (CHAR_LENGTH(TRIM(`food_name`)) > 0),
    CONSTRAINT `chk_food_quantity_positive` CHECK (`quantity` > 0),
    CONSTRAINT `chk_food_unit` CHECK (`unit` IN ('개', 'g', 'kg', 'ml', 'L')),
    CONSTRAINT `chk_food_storage_location`
        CHECK (`storage_location` IN ('냉장', '냉동', '실온')),
    CONSTRAINT `chk_food_expiration_date`
        CHECK (`expiration_date` BETWEEN '1000-01-01' AND '9999-12-31')
) ENGINE = InnoDB
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci;

-- D-Day와 임박/만료 상태는 Asia/Seoul의 오늘 날짜를 기준으로 API에서 계산한다.
-- 날짜가 바뀌면 값도 바뀌므로 해당 파생값을 테이블 컬럼에 저장하지 않는다.
