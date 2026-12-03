<?php
/**
 * Test-only PDO-compatible adapter for an environment without PDO SQLite.
 * Injects an object into the original Database::$pdo; never replaces project files.
 * All SQL is executed by Python sqlite3 against the isolated fixture database.
 */
require_once __DIR__ . '/../../src/Database.php';

final class M08Statement
{
    private $sql;
    private $rows = [];
    public function __construct($sql) { $this->sql = $sql; }
    public function execute($params = []) {
        $p = proc_open([getenv('M08_PYTHON'), __DIR__ . '/sqlite-bridge.py'],
            [0 => ['pipe','r'], 1 => ['pipe','w'], 2 => ['pipe','w']], $pipes);
        if (!is_resource($p)) { throw new RuntimeException('Cannot start SQLite adapter'); }
        fwrite($pipes[0], json_encode(['sql'=>$this->sql,'params'=>$params], JSON_THROW_ON_ERROR));
        fclose($pipes[0]);
        $out = stream_get_contents($pipes[1]); fclose($pipes[1]);
        $err = stream_get_contents($pipes[2]); fclose($pipes[2]);
        if (proc_close($p) !== 0) { throw new RuntimeException($err); }
        $this->rows = json_decode($out, true, 512, JSON_THROW_ON_ERROR);
        return true;
    }
    public function fetchAll() { return $this->rows; }
    public function fetch() { return array_shift($this->rows) ?? false; }
}
final class M08Connection {
    public function prepare($sql) { return new M08Statement($sql); }
}
$r = new ReflectionProperty(Database::class, 'pdo');
$r->setValue(null, new M08Connection());
