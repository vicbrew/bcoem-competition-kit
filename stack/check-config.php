<?php
// Fails the build if a new BCOE&M release adds a setting that our config.php does not define.
function assigned($file) {
    $names = array();
    $tokens = array_values(array_filter(token_get_all(file_get_contents($file)),
        fn($t) => !is_array($t) || !in_array($t[0], array(T_WHITESPACE, T_COMMENT, T_DOC_COMMENT))));
    foreach ($tokens as $i => $t) {
        if (is_array($t) && ($t[0] === T_VARIABLE) && (($tokens[$i + 1] ?? '') === '=')) $names[] = $t[1];
    }
    return array_unique($names);
}
// Used only by the sample's HOSTED block, which does not apply here.
$ignored = array('$path', '$path_parts', '$install_folder', '$subdomain', '$redirect', '$redirect_go_to');
$missing = array_diff(assigned($argv[1]), assigned($argv[2]), $ignored);
if ($missing) {
    fwrite(STDERR, "This release has new settings: ".implode(', ', $missing)."\nAdd them to stack/config.php, using the release's site/config.sample.php as a guide.\n");
    exit(1);
}
echo "config.php covers every setting in this release.\n";
