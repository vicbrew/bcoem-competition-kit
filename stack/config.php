<?php
/**
 * BCOE&M site configuration, shared by every release and every competition.
 *
 * This file lives OUTSIDE the BCOE&M download, so upgrading never replaces it.
 * Values that differ between competitions arrive as environment variables from
 * competitions/<name>.json. Do not put passwords in this file.
 *
 * BCOE&M loads this file several times per request, sometimes inside functions.
 */

// Database. The password is generated for each competition and kept in its own volume.
$hostname = getenv('BCOEM_DB_HOST') ?: 'db';
$username = 'bcoem';
$password = trim((string) @file_get_contents('/run/competition/app/password'));
if ($password === '') throw new RuntimeException('Missing database credential');
$database = 'bcoem';
$database_port = 3306;

if ((isset($GLOBALS['connection'])) && ($GLOBALS['connection'] instanceof mysqli) && (@$GLOBALS['connection']->ping())) {
    $connection = $GLOBALS['connection'];
}
else {
    $connection = new mysqli($hostname, $username, $password, $database, $database_port);
    mysqli_set_charset($connection, 'utf8mb4');
    mysqli_query($connection, "SET NAMES 'utf8mb4';");
    mysqli_query($connection, "SET CHARACTER SET 'utf8mb4';");
    mysqli_query($connection, "SET COLLATION_CONNECTION = 'utf8mb4_unicode_ci';");
    mysqli_query($connection, "SET sql_mode = '';");
    $GLOBALS['connection'] = $connection;
}
$brewing = $connection;

// Per-competition settings.
$prefix = getenv('BCOEM_PREFIX') ?: '';
$installation_id = getenv('BCOEM_INSTALLATION') ?: '';
$session_expire_after = (int) (getenv('BCOEM_SESSION_MINUTES') ?: 30);

// The installer opens only on this computer, for an empty database or an unfinished setup.
$setup_free_access = FALSE;
if (str_starts_with(getenv('BCOEM_BASE_URL') ?: '', 'http://127.0.0.1:')) {
    $setup_tables = $connection->query('SHOW TABLES');
    if (($setup_tables !== false) && ($setup_tables->num_rows === 0)) $setup_free_access = TRUE;
    else {
        $setup_state = $connection->query('SELECT setup FROM `'.$prefix.'bcoem_sys` WHERE id = 1');
        if (($setup_state) && ($setup_row = $setup_state->fetch_assoc())) $setup_free_access = ((string) $setup_row['setup'] === '0');
    }
}

// Address. Set by the manager.
$sub_directory = '';
$base_url = rtrim(getenv('BCOEM_BASE_URL') ?: 'http://127.0.0.1:18101', '/').'/';
$server_root = $_SERVER['DOCUMENT_ROOT'];
