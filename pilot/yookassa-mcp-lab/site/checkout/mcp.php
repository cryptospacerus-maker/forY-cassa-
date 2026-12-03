<?php
declare(strict_types=1);

function checkoutTransport(string $ledger): string
{
    $manifest = dirname($ledger) . '/mcp-runtime.json';
    if (!is_file($manifest)) {
        return 'rest';
    }
    $runtime = json_decode((string) file_get_contents($manifest), true);
    return ($runtime['transport'] ?? null) === 'return_mcp' ? 'return_mcp' : 'mcp';
}

function checkoutMcp(array $config): Closure
{
    $private = dirname($config['ledger']);
    return static function (string $operation, string $value = '') use ($private): array {
        $manifest = $private . '/mcp-runtime.json';
        $token = $private . '/mcp-token';
        foreach ([$manifest, $token] as $path) {
            if (!is_file($path) || is_link($path) || (fileperms($path) & 0077) !== 0) {
                throw new RuntimeException('Private test MCP configuration unavailable');
            }
        }
        $runtime = json_decode((string) file_get_contents($manifest), true, flags: JSON_THROW_ON_ERROR);
        $python = $runtime['python'] ?? '';
        $source = realpath($runtime['source'] ?? '');
        if (!function_exists('proc_open') || !is_string($python) || !str_starts_with($python, '/')
            || !is_executable($python) || $source === false || !str_starts_with($source, $private . '/')) {
            throw new RuntimeException('Private test MCP runtime unavailable');
        }
        $pipes = [];
        $process = proc_open([
            $python, '-m', 'pilot.yookassa-mcp-lab.web_checkout_mcp', $token,
        ], [['pipe', 'r'], ['pipe', 'w'], ['file', '/dev/null', 'a']], $pipes, $source,
            ['PATH' => '/usr/bin:/bin', 'PYTHONNOUSERSITE' => '1']);
        if (!is_resource($process)) {
            throw new RuntimeException('Unable to start test MCP');
        }
        try {
            fwrite($pipes[0], json_encode(['operation' => $operation, 'value' => $value], JSON_THROW_ON_ERROR));
            fclose($pipes[0]);
            stream_set_timeout($pipes[1], 70);
            $result = stream_get_contents($pipes[1], 262145);
            if ($result === false || strlen($result) > 262144 || !feof($pipes[1])) {
                proc_terminate($process);
                throw new RuntimeException('Test MCP response limit exceeded');
            }
            $data = json_decode($result, true, flags: JSON_THROW_ON_ERROR);
            if (!is_array($data)) {
                throw new RuntimeException('Invalid test MCP response');
            }
            return $data;
        } finally {
            if (is_resource($pipes[0])) {
                fclose($pipes[0]);
            }
            fclose($pipes[1]);
            proc_close($process);
        }
    };
}
