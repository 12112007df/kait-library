<?php
require_once dirname(__DIR__, 2) . '/src/Validator.php';
$cases = [
    ['valid', ['email'=>'reader@example.org'], false],
    ['empty', ['email'=>''], true],
    ['invalid', ['email'=>'not-an-email'], true],
    ['missing', [], true],
    ['spaces', ['email'=>'   '], true],
];
$failed = 0;
foreach ($cases as [$name,$data,$expected]) {
    $v = new Validator($data);
    $v->required('email')->email('email');
    $ok = $v->fails() === $expected;
    printf("%s %s\n", $name, $ok ? 'PASS' : 'FAIL');
    if (!$ok) $failed++;
}
exit($failed ? 1 : 0);
