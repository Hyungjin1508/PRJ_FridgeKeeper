# 공식 Apache/PHP 기반. 빌드 컨텍스트는 food-api 디렉터리이다.
FROM php:8.4-apache-bookworm

ARG PHPREDIS_VERSION=6.3.0

# 필요한 확장만 빌드하고 같은 레이어에서 소스/PEAR 캐시를 정리한다.
# -j2로 빌드 시 CPU/메모리 사용을 제한한다. 추가 apt 패키지는 설치하지 않는다.
RUN set -eux; \
    docker-php-ext-install -j2 mysqli; \
    pecl install "redis-${PHPREDIS_VERSION}"; \
    docker-php-ext-enable redis; \
    docker-php-source delete; \
    rm -rf /tmp/pear /root/.cache /var/lib/apt/lists/*; \
    php -r 'foreach (["mysqli", "redis"] as $ext) { if (!extension_loaded($ext)) { exit(1); } }'

# DB/Redis 값은 --env-file 등으로 주입한다. 실제 비밀 파일은 COPY하지 않는다.
COPY api.php validation.php database.php redis_session.php food_repository.php /var/www/app/
COPY foods-list.php food-add.php food-single.php food-edit.php food-delete.php food-search.php /var/www/html/food/
COPY apache-food.conf /etc/apache2/sites-available/000-default.conf
COPY php-food.ini /usr/local/etc/php/conf.d/fridgekeeper.ini

WORKDIR /var/www/html
EXPOSE 80
CMD ["apache2-foreground"]
