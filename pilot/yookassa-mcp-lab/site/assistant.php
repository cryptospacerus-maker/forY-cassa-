<?php
declare(strict_types=1);

header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');
header('X-Content-Type-Options: nosniff');

function reply(int $status, array $response = []): never
{
    http_response_code($status);
    echo json_encode($response, JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR);
    exit;
}

function gigachatPost(string $url, string $body, array $headers): array
{
    $handle = curl_init($url);
    $response = '';
    curl_setopt_array($handle, [
        CURLOPT_POSTFIELDS => $body,
        CURLOPT_HTTPHEADER => $headers,
        CURLOPT_CONNECTTIMEOUT => 3,
        CURLOPT_TIMEOUT => 7,
        CURLOPT_FOLLOWLOCATION => false,
        CURLOPT_WRITEFUNCTION => static function ($handle, string $chunk) use (&$response): int {
            if (strlen($response) + strlen($chunk) > 32768) {
                return 0;
            }
            $response .= $chunk;
            return strlen($chunk);
        },
    ]);
    if (curl_exec($handle) !== true || curl_getinfo($handle, CURLINFO_RESPONSE_CODE) !== 200) {
        throw new RuntimeException('GigaChat request failed');
    }
    $data = json_decode($response, true, flags: JSON_THROW_ON_ERROR);
    if (!is_array($data)) {
        throw new RuntimeException('Invalid GigaChat response');
    }
    return $data;
}

function takeModelSlot(string $private): bool
{
    $file = fopen($private . '/assistant-quota', 'c+');
    if ($file === false) {
        return false;
    }
    try {
        if (!flock($file, LOCK_EX)) {
            return false;
        }
        chmod($private . '/assistant-quota', 0600);
        $quota = json_decode((string) stream_get_contents($file, 128), true);
        $hour = intdiv(time(), 3600);
        $count = ($quota['hour'] ?? null) === $hour ? (int) $quota['count'] : 0;
        if ($count >= 30) {
            return false;
        }
        $next = json_encode(['hour' => $hour, 'count' => $count + 1], JSON_THROW_ON_ERROR);
        rewind($file);
        return ftruncate($file, 0) && fwrite($file, $next) === strlen($next) && fflush($file);
    } finally {
        fclose($file);
    }
}

function modelFilters(mixed $content, array $allowed): array
{
    if (!is_string($content) || trim($content) === '') {
        return ['empty_response', []];
    }
    $result = json_decode(trim($content), true);
    if (!is_array($result) && preg_match_all('/\{[^{}]*\}/s', $content, $matches) === 1) {
        $result = json_decode($matches[0][0], true);
    }
    if (!is_array($result)) {
        return ['invalid_format', []];
    }
    $aliases = [
        'платье' => 'dresses', 'платья' => 'dresses', 'сумки' => 'bags', 'сумка' => 'bags',
        'пальто' => 'outerwear', 'верхняя одежда' => 'outerwear', 'брюки' => 'trousers',
        'жакет' => 'jackets', 'жакеты' => 'jackets', 'пиджак' => 'jackets',
        'блуза' => 'blouses', 'блузы' => 'blouses', 'блузка' => 'blouses',
        'парфюм' => 'perfume', 'духи' => 'perfume',
    ];
    $filters = [];
    foreach ($allowed as $field => $values) {
        $input = $result[$field] ?? null;
        if (!is_string($input)) {
            continue;
        }
        $input = str_replace(['ё', 'Ё'], ['е', 'Е'], trim($input));
        $valuesByAlias = $field === 'category' ? $aliases : [];
        foreach ($values as $value) {
            $valuesByAlias[$value] = $value;
        }
        foreach ($valuesByAlias as $alias => $value) {
            $alias = str_replace(['ё', 'Ё'], ['е', 'Е'], $alias);
            if (preg_match('/\A' . preg_quote($alias, '/') . '\z/iu', $input)) {
                $filters[$field] = $value;
                break;
            }
        }
    }
    return [$filters !== [] ? 'matched' : ($result === [] ? 'no_filters' : 'unsupported_filters'), $filters];
}

if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') {
    reply(405);
}
if (($_SERVER['HTTPS'] ?? '') !== 'on' || ($_SERVER['HTTP_ORIGIN'] ?? '') !== 'https://yukassagent.ru') {
    reply(403);
}
if (($_SERVER['CONTENT_TYPE'] ?? '') !== 'application/json') {
    reply(415);
}

$body = file_get_contents('php://input', length: 2049);
if ($body === false || strlen($body) > 2048) {
    reply(413);
}
$query = json_decode($body, true)['query'] ?? null;
if (!is_string($query) || !preg_match('/\A[^\p{C}]{1,160}\z/u', trim($query))) {
    reply(400);
}
if (str_contains($query, '@') || preg_match('/(?:\d[ -]*){7,}/u', $query)) {
    reply(400);
}

$privateDirectory = dirname(__DIR__, 2) . '/.bellezza-checkout';
$private = realpath($privateDirectory);
if ($private === false || $private !== $privateDirectory || (fileperms($private) & 0077) !== 0) {
    reply(503);
}
$file = $private . '/assistant-key';
if (!function_exists('curl_init') || !is_file($file) || is_link($file)
    || (fileperms($file) & 0077) !== 0) {
    reply(503);
}
$key = trim((string) file_get_contents($file, length: 2048));
if ($key === '' || !takeModelSlot($private)) {
    reply($key === '' ? 503 : 429);
}

try {
    $uuid = random_bytes(16);
    $uuid[6] = chr((ord($uuid[6]) & 0x0f) | 0x40);
    $uuid[8] = chr((ord($uuid[8]) & 0x3f) | 0x80);
    $requestId = vsprintf('%s%s-%s-%s-%s-%s%s%s', str_split(bin2hex($uuid), 4));
    $auth = gigachatPost(
        'https://ngw.devices.sberbank.ru:9443/api/v2/oauth',
        'scope=GIGACHAT_API_PERS',
        ['Authorization: Basic ' . $key, 'RqUID: ' . $requestId, 'Content-Type: application/x-www-form-urlencoded']
    );
    $token = $auth['access_token'] ?? null;
    if (!is_string($token) || !preg_match('/\A[A-Za-z0-9._~+\/=\-]+\z/', $token)) {
        reply(502);
    }
    $allowed = [
        'category' => ['outerwear', 'dresses', 'jackets', 'trousers', 'blouses', 'bags', 'perfume'],
        'color' => ['Чёрный', 'Бордовый', 'Графитовый', 'Молочный', 'Янтарный', 'Бежевый', 'Оливковый',
            'Зелёный', 'Тёмно-синий', 'Голубой', 'Коричневый', 'Серый', 'Розовый', 'Сливовый'],
        'line' => ['nuit', 'ligne', 'voile', 'atelier', 'rive'],
        'material' => ['Шерсть', 'Шёлк', 'Лён', 'Хлопок', 'Кожа', 'Замша', 'Бархат', 'Сатин', 'Вискоза'],
        'length' => ['Миди', 'Мини', 'Макси'],
        'sleeve' => ['Без рукавов', 'Длинный рукав'],
        'occasion' => ['Вечер', 'Офис', 'На каждый день'],
    ];
    $prompt = 'Выдели условия поиска по каталогу одежды. Верни JSON-объект без Markdown. '
        . 'Используй только значения из схемы: ' . json_encode($allowed, JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR)
        . '. Если часть условий понятна, заполни эти поля. Необязательные поля пропускай. '
        . 'Поля category, color, line, material, length, sleeve, occasion заполняй значениями из схемы. '
        . 'Размер и бюджет проверяются приложением. Явные отрицания пропускай. '
        . 'Примеры: «пиджак из шерсти» → {"category":"jackets","material":"Шерсть"}. '
        . '«Что надеть на деловую встречу?» → {"occasion":"Офис"}. '
        . '«Компактная вещь для телефона и ключей» → {"category":"bags"}.';
    $model = gigachatPost(
        'https://api.giga.chat/v1/chat/completions',
        json_encode([
            'model' => 'GigaChat-2',
            'temperature' => 0.1,
            'max_tokens' => 256,
            'messages' => [
                ['role' => 'system', 'content' => $prompt],
                ['role' => 'user', 'content' => $query],
            ],
        ], JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR),
        ['Authorization: Bearer ' . $token, 'Content-Type: application/json']
    );
    [$status, $filters] = modelFilters($model['choices'][0]['message']['content'] ?? null, $allowed);
    if ($status === 'invalid_format' || $status === 'empty_response') {
        reply(502, ['interpretation' => $status]);
    }
    reply(200, ['filters' => (object) $filters, 'interpretation' => $status]);
} catch (RuntimeException | JsonException) {
    reply(502);
}
