<?php
// Docker checks Apache and the same private database account used by the app.
$password = trim(file_get_contents('/run/competition/app/password'));
$db = new mysqli('db', 'bcoem', $password, 'bcoem');
if (!$db->query('SELECT 1')) exit(1);
$h = curl_init('http://127.0.0.1/favicon.ico');
curl_setopt_array($h, [CURLOPT_HTTPHEADER => ['Host: '.getenv('BCOEM_HOST')],
    CURLOPT_TIMEOUT => 3, CURLOPT_RETURNTRANSFER => true, CURLOPT_NOBODY => true]);
exit(curl_exec($h) !== false && curl_getinfo($h, CURLINFO_RESPONSE_CODE) === 200 ? 0 : 1);
