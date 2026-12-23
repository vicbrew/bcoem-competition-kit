# One image per BCOE&M release: untouched upstream source + patches + our config.php.
# Built by manager.py, which chooses RELEASE and PHP_VERSION from releases/<version>/release.json.
ARG PHP_VERSION=8.3

FROM php:${PHP_VERSION}-apache-bookworm AS source
ARG RELEASE
RUN apt-get update && apt-get install -y --no-install-recommends patch
COPY releases/${RELEASE}/ /release/
COPY config.php check-config.php /settings/
RUN set -eu; mkdir /app; cd /app; \
    tar -xzf /release/upstream.tar.gz --strip-components=1; \
    for p in /release/patches/*.patch; do \
      [ -f "$p" ] || continue; \
      if patch --binary --batch --forward --fuzz=0 --dry-run -p1 < "$p" > /tmp/patch.log 2>&1; then \
        echo "Applying ${p##*/}"; patch --binary --batch --forward --fuzz=0 --no-backup-if-mismatch -p1 < "$p"; \
      elif patch --binary --force --reverse --fuzz=0 --dry-run -p1 < "$p" > /dev/null 2>&1; then \
        echo "Already included: ${p##*/}"; \
      else cat /tmp/patch.log; echo "This version does not fit the fix ${p##*/}"; exit 1; fi; \
    done; \
    if [ -f /release/changed.txt ]; then \
      while IFS= read -r f; do php -l "$f" > /tmp/lint.log 2>&1 || { cat /tmp/lint.log; echo "PHP mistake in $f"; exit 1; }; done < /release/changed.txt; \
    fi; \
    php /settings/check-config.php site/config.sample.php /settings/config.php; \
    cp /settings/config.php site/config.php; \
    php -l site/config.php; php -l paths.php; php -l index.php

FROM php:${PHP_VERSION}-apache-bookworm
RUN apt-get update \
 && apt-get install -y --no-install-recommends libfreetype6-dev libjpeg62-turbo-dev libpng-dev libwebp-dev libzip-dev libicu-dev \
 && docker-php-ext-configure gd --with-freetype --with-jpeg --with-webp \
 && docker-php-ext-install -j2 mysqli gd zip intl \
 && a2enmod rewrite headers \
 && cp "$PHP_INI_DIR/php.ini-production" "$PHP_INI_DIR/php.ini" \
 && rm -rf /var/lib/apt/lists/*

COPY app.ini /usr/local/etc/php/conf.d/competition.ini
COPY app.conf /etc/apache2/conf-enabled/competition.conf
COPY health.php /usr/local/bin/
COPY --from=source /app/ /var/www/html/
RUN set -eu; cd /var/www/html; \
    mkdir -p user_docs user_images user_temp; \
    chown -R www-data:www-data user_docs user_images user_temp; \
    cache=classes/htmlpurifier/standalone/HTMLPurifier/DefinitionCache/Serializer; \
    if [ -d "$cache" ]; then chown www-data:www-data "$cache"; fi; \
    php -r 'foreach (["mbstring","mysqli","gd","intl","zip","curl","openssl","xml"] as $module) if (!extension_loaded($module)) exit(1);'; \
    BCOEM_HOST=127.0.0.1:18101 apache2ctl -t
