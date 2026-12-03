<?php
/**
 * М09: повторная проверка сценария должников после рефакторинга.
 *
 * Запуск из корня проекта:
 *   php practice/m09/regression-harness.php
 *
 * Это тест уровня метода с тестовой заменой Database, а не интеграционный
 * тест с MySQL/MariaDB. Рабочие данные проекта не читаются и не изменяются.
 */
class Database
{
    public static $calls = 0;
    public static $users = [];
    public static $loans = [];
    public static $copies = [];
    public static $books = [];

    public static function fetchAll($sql, $params = [])
    {
        self::$calls++;
        if (strpos($sql, 'FROM users') !== false) {
            return self::$users;
        }
        if (strpos($sql, 'FROM loans') !== false) {
            $userId = $params[0];
            $rows = array_values(array_filter(self::$loans, function ($loan) use ($userId) {
                return $loan['user_id'] == $userId && $loan['returned_at'] === null;
            }));
            if (strpos($sql, 'JOIN copies') !== false) {
                foreach ($rows as &$row) {
                    $copy = self::$copies[$row['copy_id']];
                    $row['inventory_number'] = $copy['inventory_number'];
                    $row['title'] = self::$books[$copy['book_id']]['title'];
                }
                unset($row);
            }
            return $rows;
        }
        return [];
    }

    public static function fetchOne($sql, $params = [])
    {
        self::$calls++;
        if (strpos($sql, 'FROM copies') !== false) {
            return self::$copies[$params[0]] ?? null;
        }
        if (strpos($sql, 'FROM books') !== false) {
            return self::$books[$params[0]] ?? null;
        }
        return null;
    }
}

require_once dirname(__DIR__, 2) . '/config/config.php';
require_once ($argv[1] ?? dirname(__DIR__, 2) . '/src/ReportService.php');
$baseline = in_array('--baseline', $argv, true);
$rate = $baseline ? 15 : FINE_PER_DAY;

$today = new DateTimeImmutable(date('Y-m-d'));
$cases = [
    ['T1', 'Студент, просрочка 3 дня', 'student', [-3], [false], 1, 3 * $rate],
    ['T2', 'Срок возврата сегодня', 'student', [0], [false], 0, 0],
    ['T3', 'Преподаватель, просрочка 3 дня', 'teacher', [-3], [false], 1, 0],
    ['T4', 'Просроченная выдача уже закрыта', 'student', [-3], [true], 0, 0],
    ['T5', 'Две открытые выдачи: просрочка 3 и 1 день', 'student', [-3, -1], [false, false], 2, 4 * $rate],
    ['T6', 'Срок возврата завтра', 'student', [1], [false], 0, 0],
];

$passed = 0;
foreach ($cases as $case) {
    list($id, $description, $category, $offsets, $closed, $expectedRows, $expectedFine) = $case;

    Database::$users = [[
        'id' => 1,
        'role' => 'reader',
        'category' => $category,
        'full_name' => 'Тестовый читатель',
        'email' => 'reader@example.invalid',
        'group_name' => 'TEST',
    ]];
    Database::$loans = [];
    Database::$copies = [];
    Database::$books = [];

    foreach ($offsets as $index => $offset) {
        $copyId = $index + 1;
        $dueAt = $today->modify(($offset >= 0 ? '+' : '') . $offset . ' days')->format('Y-m-d');
        Database::$loans[] = [
            'user_id' => 1,
            'copy_id' => $copyId,
            'due_at' => $dueAt,
            'returned_at' => $closed[$index] ? date('Y-m-d') : null,
        ];
        Database::$copies[$copyId] = [
            'id' => $copyId,
            'book_id' => $copyId,
            'inventory_number' => 'M09-INV-' . $copyId,
        ];
        Database::$books[$copyId] = [
            'id' => $copyId,
            'title' => 'Тестовая книга ' . $copyId,
        ];
    }

    Database::$calls = 0;
    $debtors = ReportService::debtors();
    $calls = Database::$calls;
    $expectedCalls = $baseline ? 2 + 2 * $expectedRows : 2;
    $actualRows = 0;
    $actualFine = 0;
    foreach ($debtors as $debtor) {
        $actualRows += count($debtor['books']);
        $actualFine += $debtor['total_fine'];
    }

    $ok = ($actualRows === $expectedRows && $actualFine == $expectedFine && $calls === $expectedCalls);
    printf("%s: queries=%d expected=%d\n", $id, $calls, $expectedCalls);
    printf(
        "%s %s — строк: %d (ожидалось %d), штраф: %s руб. (ожидалось %d руб.)\n",
        $id,
        $ok ? 'PASS' : 'FAIL',
        $actualRows,
        $expectedRows,
        $actualFine,
        $expectedFine
    );
    if ($ok) {
        $passed++;
    }
}

printf("ИТОГО: %d/%d проверок пройдено\n", $passed, count($cases));
exit($passed === count($cases) ? 0 : 1);
