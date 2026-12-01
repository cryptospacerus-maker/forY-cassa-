<?php
declare(strict_types=1);

require __DIR__ . '/payment.php';

header('Cache-Control: no-store');
header('Referrer-Policy: no-referrer');
header('X-Content-Type-Options: nosniff');
header("Content-Security-Policy: default-src 'none'; style-src 'self'; font-src 'self'; form-action 'self' https://yoomoney.ru https://yookassa.ru; frame-ancestors 'none'; base-uri 'none'");
umask(0077);

function html(string $value): string
{
    return htmlspecialchars($value, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
}

function renderCheckout(string $content, int $status = 200): never
{
    http_response_code($status);
    echo <<<HTML
<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Тестовая оплата | Bellezza</title>
  <link rel="stylesheet" href="../style.css">
</head>
<body>
  <main class="shell content-view">
    <a class="text-link" href="../?checkout=test#catalog">Вернуться в Bellezza</a>
    <div class="section-heading"><h1>Тестовая оплата</h1></div>
    <section class="lookup glass">$content</section>
  </main>
</body>
</html>
HTML;
    exit;
}

function checkoutConfig(): ?array
{
    $root = realpath($_SERVER['DOCUMENT_ROOT']);
    if ($root === false) {
        return null;
    }
    $dir = realpath(getenv('BELLEZZA_CHECKOUT_DIR') ?: dirname($root, 2) . '/.bellezza-checkout');
    $www = dirname($root);
    if ($dir === false || $dir === $root || str_starts_with($dir, $root . '/')
        || (basename($www) === 'www' && ($dir === $www || str_starts_with($dir, $www . '/')))
        || (fileperms($dir) & 0077) !== 0) {
        return null;
    }
    $file = $dir . '/config.json';
    if (!is_file($file) || is_link($file) || (fileperms($file) & 0077) !== 0) {
        return null;
    }
    $config = json_decode((string) file_get_contents($file), true);
    if (!is_array($config) || !is_string($config['test_api_key'] ?? null)
        || !preg_match('/\Atest_[A-Za-z0-9_-]+\z/', $config['test_api_key'])
        || !is_string($config['shop_id'] ?? null) || !preg_match('/\A[0-9]+\z/', $config['shop_id'])
        || !is_string($config['password_hash'] ?? null)
        || !is_string($config['return_url'] ?? null)
        || !preg_match('~\Ahttps://[a-z0-9.-]+/checkout/\z~', $config['return_url'])) {
        return null;
    }
    $config['origin'] = substr($config['return_url'], 0, -strlen('/checkout/'));
    $config['ledger'] = $dir . '/orders.json';
    return $config;
}

function cartItems(mixed $raw): array
{
    $products = ['coat' => 'Пальто Nuit', 'jacket' => 'Жакет Ligne', 'shirt' => 'Блуза Voile'];
    $items = is_string($raw) && strlen($raw) <= 1024 ? json_decode($raw, true) : null;
    if (!is_array($items) || $items === [] || count($items) > 12) {
        throw new InvalidArgumentException();
    }
    $normalized = [];
    foreach ($items as $item => $quantity) {
        if (!is_string($item) || !preg_match('~\A(coat|jacket|shirt)/(XS|S|M|L)\z~', $item, $parts)
            || !is_int($quantity) || $quantity < 1 || $quantity > 20) {
            throw new InvalidArgumentException();
        }
        $normalized[] = ['name' => $products[$parts[1]], 'size' => $parts[2], 'quantity' => $quantity];
    }
    return $normalized;
}

function confirmationForm(array $draft, string $csrf, string $warning = ''): string
{
    $lines = '';
    foreach ($draft['items'] as $item) {
        $lines .= '<li>' . html($item['name']) . ', ' . html($item['size']) . ', ' . $item['quantity'] . ' шт.</li>';
    }
    $id = html($draft['id']);
    $csrf = html($csrf);
    $notice = $warning === '' ? '' : '<p role="alert">' . html($warning) . '</p>';
    return <<<HTML
<h2>Заказ $id</h2>
<ul>$lines</ul>
<p>К оплате в тестовой ЮКассе 10,00 ₽. Это фиксированная сумма для проверки.</p>
$notice
<form method="post" action="./">
  <input type="hidden" name="step" value="confirm">
  <input type="hidden" name="csrf" value="$csrf">
  <input type="hidden" name="order" value="$id">
  <button class="button button-dark" type="submit">Подтвердить тестовый платёж на 10 ₽</button>
</form>
HTML;
}

$config = checkoutConfig();
if ($config === null || !function_exists('curl_init')) {
    renderCheckout('<p>Тестовая оплата сейчас недоступна.</p>', 503);
}

if (($_SERVER['HTTPS'] ?? '') !== 'on') {
    renderCheckout('<p>Откройте страницу по HTTPS.</p>', 400);
}
if (($_SERVER['PHP_AUTH_USER'] ?? '') !== 'operator'
    || !password_verify($_SERVER['PHP_AUTH_PW'] ?? '', $config['password_hash'])) {
    header('WWW-Authenticate: Basic realm="Bellezza test checkout"');
    renderCheckout('<p>Войдите как оператор тестового магазина.</p>', 401);
}

session_name('BELLEZZA_TEST');
session_save_path(dirname($config['ledger']));
session_start([
    'cookie_path' => '/checkout/',
    'cookie_secure' => ($_SERVER['HTTPS'] ?? '') === 'on',
    'cookie_httponly' => true,
    'cookie_samesite' => 'Lax',
    'use_only_cookies' => true,
    'use_strict_mode' => true,
    'cache_limiter' => '',
]);
$_SESSION['csrf'] ??= bin2hex(random_bytes(32));
$api = yookassaTestApi($config);
$method = $_SERVER['REQUEST_METHOD'];
if ($method === 'POST' && ($_POST['step'] ?? '') === 'prepare') {
    if (($_SERVER['HTTP_ORIGIN'] ?? '') !== $config['origin']
       ) {
        renderCheckout('<p>Откройте тестовую корзину и попробуйте снова.</p>', 403);
    }
    try {
        $items = cartItems($_POST['cart'] ?? null);
    } catch (InvalidArgumentException) {
        renderCheckout('<p>Проверьте товары и размеры в корзине.</p>', 400);
    }
    $draft = ['id' => 'TEST-' . bin2hex(random_bytes(8)), 'items' => $items];
    $_SESSION['draft'] = $draft;
    renderCheckout(confirmationForm($draft, $_SESSION['csrf']));
}
if ($method === 'POST' && ($_POST['step'] ?? '') === 'confirm') {
    $draft = $_SESSION['draft'] ?? null;
    $csrf = $_POST['csrf'] ?? null;
    if (!is_array($draft) || ($_POST['order'] ?? '') !== $draft['id']
        || !is_string($csrf) || !hash_equals($_SESSION['csrf'], $csrf)) {
        renderCheckout('<p>Откройте тестовую корзину, чтобы подтвердить платёж.</p>', 403);
    }
    session_write_close();
    try {
        $entry = createCheckout($config['ledger'], $draft, $config['return_url'], $api);
    } catch (CheckoutExpired) {
        renderCheckout('<p>Срок повтора истёк. Проверьте этот заказ в кабинете ЮКассы перед новой попыткой.</p>', 409);
    } catch (RuntimeException | JsonException) {
        renderCheckout(confirmationForm($draft, $csrf, 'ЮКасса не подтвердила платёж. Повтор сохранит номер заказа.'), 502);
    }
    $location = $entry['confirmation_url'] ?? ('./?order=' . rawurlencode($draft['id']));
    header('Location: ' . $location, true, 303);
    exit;
}
if ($method === 'GET') {
    $id = $_GET['order'] ?? null;
    if (!is_string($id) || !preg_match('/\ATEST-[0-9a-f]{16}\z/', $id)) {
        renderCheckout('<p>Начните тестовую оплату из корзины Bellezza.</p>');
    }
    session_write_close();
    try {
        $report = refreshCheckout($config['ledger'], $id, $api);
    } catch (OutOfBoundsException) {
        renderCheckout('<p>Тестовый заказ не найден.</p>', 404);
    } catch (RuntimeException | JsonException) {
        renderCheckout('<p>ЮКасса пока не ответила. Обновите страницу для повторной проверки.</p>', 502);
    }
    $status = match ($report['payment_status']) {
        'succeeded' => 'Тестовый платёж успешен.',
        'canceled' => 'Тестовый платёж отменён.',
        default => 'ЮКасса ещё не подтвердила оплату. Обновите страницу позже.',
    };
    renderCheckout('<h2>Заказ ' . html($id) . '</h2><p>' . $status . '</p>');
}
header('Allow: GET, POST');
renderCheckout('<p>Запрос не поддерживается.</p>', 405);
