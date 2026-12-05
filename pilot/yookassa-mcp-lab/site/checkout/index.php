<?php
declare(strict_types=1);

require __DIR__ . '/payment.php';
require __DIR__ . '/mcp.php';
require __DIR__ . '/orders.php';

header('Cache-Control: no-store');
header('Referrer-Policy: same-origin');
header('X-Content-Type-Options: nosniff');
header("Content-Security-Policy: default-src 'none'; style-src 'self'; font-src 'self'; script-src 'self'; connect-src 'self'; form-action 'self' https://yoomoney.ru https://yookassa.ru; frame-ancestors 'none'; base-uri 'none'");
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
  <link rel="stylesheet" href="../style.css?v=2">
</head>
<body>
  <main class="shell content-view">
    <a class="text-link" href="../#catalog">Вернуться в Bellezza</a>
    <div class="section-heading"><h1>Тестовая оплата</h1></div>
    <section class="lookup glass">$content</section>
  </main>
  <script src="status.js?v=10" defer></script>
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
    $catalog = json_decode((string) file_get_contents(__DIR__ . '/../catalog.json'), true, flags: JSON_THROW_ON_ERROR);
    $items = is_string($raw) && strlen($raw) <= 2048 ? json_decode($raw, true) : null;
    if (!is_array($items) || $items === [] || count($items) > 24) {
        throw new InvalidArgumentException();
    }
    $normalized = [];
    foreach ($items as $item => $quantity) {
        [$slug, $variant] = array_pad(explode('/', (string) $item, 2), 2, '');
        $product = $catalog[$slug] ?? null;
        if ($product === null || !isset($product['variants'][$variant])
            || !is_int($quantity) || $quantity < 1 || $quantity > 20) {
            throw new InvalidArgumentException();
        }
        $normalized[] = [
            'key' => $slug . '/' . $variant,
            'name' => $product['name'],
            'size' => $product['variants'][$variant],
            'quantity' => $quantity,
        ];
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

function checkoutPage(?string $orderId, bool $manage = false): string
{
    $query = array_filter(['order' => $orderId, 'manage' => $manage ? '1' : null]);
    return './' . ($query === [] ? '' : '?' . http_build_query($query));
}

function loginForm(string $csrf, ?string $orderId, string $warning = '', bool $manage = false): string
{
    $csrf = html($csrf);
    $target = html(checkoutPage($orderId, $manage));
    $notice = $warning === '' ? '' : '<p role="alert">' . html($warning) . '</p>';
    return <<<HTML
<h2>Вход оператора</h2>
$notice
<form method="post" action="$target">
  <input type="hidden" name="step" value="login">
  <input type="hidden" name="csrf" value="$csrf">
  <label for="checkout-password">Пароль оператора</label>
  <div class="lookup-controls">
    <input id="checkout-password" type="password" name="password" required maxlength="72" autocomplete="current-password">
    <button class="button button-dark" type="submit">Войти</button>
  </div>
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
$method = $_SERVER['REQUEST_METHOD'];
$secret = $config['password_hash'];
$cookie = $_COOKIE[CUSTOMER_ORDERS_COOKIE] ?? '';
$grants = customerOrderGrants($secret, is_string($cookie) ? $cookie : '');
if ($method === 'GET' && ($_GET['format'] ?? '') === 'orders') {
    $orders = [];
    foreach (array_keys($grants) as $id) {
        $shop = checkoutShopFromOrder($id);
        $file = $shop === null ? $config['ledger'] : issuedCheckoutLedger($config['ledger'], $shop);
        $entry = readOrderEntry($file, $id);
        $order = $entry === null ? null : customerOrder($entry);
        if ($order !== null) {
            $orders[] = $order;
        }
    }
    usort($orders, static fn(array $a, array $b): int => $b['created'] <=> $a['created']);
    header('Content-Type: application/json; charset=utf-8');
    echo json_encode(['orders' => $orders], JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR);
    exit;
}
session_name('BELLEZZA_TEST');
session_save_path(dirname($config['ledger']));
if (!session_start([
    'cookie_path' => '/checkout/',
    'cookie_secure' => true,
    'cookie_httponly' => true,
    'cookie_samesite' => 'Lax',
    'use_only_cookies' => true,
    'use_strict_mode' => true,
    'cache_limiter' => '',
])) {
    renderCheckout('<p>Вход оператора сейчас недоступен.</p>', 503);
}
$_SESSION['csrf'] ??= bin2hex(random_bytes(32));
$step = $_POST['step'] ?? '';
$orderId = $_GET['order'] ?? null;
if (!isCheckoutOrderId($orderId)) {
    $orderId = null;
}
$loggedIn = ($_SESSION['operator_until'] ?? 0) > time();
$manage = ($_GET['manage'] ?? '') === '1';

if ($method === 'POST' && ($_SERVER['HTTP_ORIGIN'] ?? '') !== $config['origin']) {
    renderCheckout('<p>Откройте тестовую корзину и попробуйте снова.</p>', 403);
}
if ($method === 'POST' && $step === 'login') {
    $csrf = $_POST['csrf'] ?? null;
    if (!is_string($csrf) || !hash_equals($_SESSION['csrf'], $csrf)) {
        renderCheckout(loginForm($_SESSION['csrf'], $orderId, 'Обновите страницу и повторите вход.', $manage), 403);
    }
    $password = $_POST['password'] ?? null;
    if (!is_string($password) || strlen($password) > 72
        || !password_verify($password, $config['password_hash'])) {
        renderCheckout(loginForm($_SESSION['csrf'], $orderId, 'Пароль не подошёл.', $manage), 401);
    }
    if (!session_regenerate_id(true)) {
        renderCheckout('<p>Вход оператора сейчас недоступен.</p>', 503);
    }
    $_SESSION['csrf'] = bin2hex(random_bytes(32));
    $_SESSION['operator_until'] = time() + 1800;
    header('Location: ' . checkoutPage($orderId, $manage), true, 303);
    exit;
}
if ($method === 'POST' && $step === 'prepare') {
    try {
        $items = cartItems($_POST['cart'] ?? null);
    } catch (InvalidArgumentException) {
        renderCheckout('<p>Проверьте товары и размеры в корзине.</p>', 400);
    }
    try {
        $shop = issuedCheckoutShop($config['ledger']);
    } catch (RuntimeException) {
        renderCheckout('<p>Тестовая оплата сейчас недоступна.</p>', 503);
    }
    $prefix = $shop === null ? 'TEST-' : "TEST-$shop-";
    $draft = [
        'id' => $prefix . bin2hex(random_bytes(8)),
        'items' => $items,
        'transport' => $shop === null ? checkoutTransport($config['ledger'])
            : checkoutTransport(issuedCheckoutLedger($config['ledger'], $shop), 'mcp'),
    ];
    if (($_POST['source'] ?? '') === 'cart') {
        $draft['cart'] = array_column($items, 'quantity', 'key');
    }
    $_SESSION['draft'] = $draft;
    renderCheckout($loggedIn ? confirmationForm($draft, $_SESSION['csrf']) : loginForm($_SESSION['csrf'], null));
}
if (!$loggedIn && !($method === 'GET' && !$manage && $orderId !== null && isset($grants[$orderId]))) {
    renderCheckout(loginForm($_SESSION['csrf'], $orderId, '', $manage), $method === 'GET' ? 200 : 403);
}

$activeOrder = $step === 'confirm' && is_string($_POST['order'] ?? null) ? $_POST['order'] : $orderId;
$shop = $activeOrder === null ? null : checkoutShopFromOrder($activeOrder);
$api = yookassaTestApi($config);
if ($shop !== null) {
    $config['ledger'] = issuedCheckoutLedger($config['ledger'], $shop);
    $config['issued_shop'] = $shop;
    $directory = dirname($config['ledger']);
    if (realpath($directory) !== $directory || (fileperms($directory) & 0077) !== 0) {
        renderCheckout('<p>Тестовый магазин для этого заказа недоступен.</p>', 404);
    }
    $api = static function (string $method, string $path, ?array $payload, ?string $key) use ($directory, $shop): array {
        $file = $directory . '/test-api-key';
        if ($method !== 'POST' || $path !== '/payments' || !is_file($file) || is_link($file)
            || (fileperms($file) & 0077) !== 0) {
            throw new RuntimeException('Issued test payment API unavailable');
        }
        $secret = trim((string) file_get_contents($file, length: 1024));
        if (!preg_match('/\Atest_[A-Za-z0-9_-]+\z/', $secret)) {
            throw new RuntimeException('Invalid issued test payment API key');
        }
        return yookassaTestApi(['shop_id' => $shop, 'test_api_key' => $secret])($method, $path, $payload, $key);
    };
}
$mcp = checkoutMcp($config);
if ($manage && $loggedIn) {
    if ($orderId === null) {
        renderCheckout('<h2>Статус заказа</h2><form method="get" class="lookup-form">'
            . '<input type="hidden" name="manage" value="1"><label>Номер заказа <input name="order" required></label> '
            . '<button class="button button-dark">Открыть заказ</button></form>');
    }
    $entry = readOrderEntry($config['ledger'], $orderId);
    $order = $entry === null ? null : customerOrder($entry);
    if ($order === null) {
        renderCheckout('<p>Оплаченный заказ не найден. <a href="./?manage=1">Выбрать другой заказ</a></p>', 404);
    }
    if ($method === 'POST' && $step === 'fulfillment') {
        $csrf = $_POST['csrf'] ?? null;
        $stage = $_POST['stage'] ?? null;
        $until = $_POST['until'] ?? '';
        if (!is_string($csrf) || !hash_equals($_SESSION['csrf'], $csrf)
            || !is_string($stage) || !is_string($until)) {
            renderCheckout('<p>Обновите страницу управления заказом.</p>', 403);
        }
        try {
            updateFulfillment($config['ledger'], $orderId, $stage, $until);
        } catch (InvalidArgumentException $e) {
            renderCheckout('<p>' . html($e->getMessage()) . '</p>', 422);
        }
        header('Location: ./?manage=1&saved=1&order=' . rawurlencode($orderId), true, 303);
        exit;
    }
    $options = '';
    $labels = ['paid' => 'Оплачен', 'packed' => 'Собран', 'shipping' => 'В доставке', 'pickup' => 'В пункте получения Bellezza'];
    foreach ($labels as $stage => $label) {
        $selected = $stage === $order['stage'] ? ' selected' : '';
        $options .= '<option value="' . $stage . '"' . $selected . '>' . $label . '</option>';
    }
    renderCheckout('<h2>Заказ ' . html($orderId) . '</h2>'
        . (($_GET['saved'] ?? '') === '1' ? '<p role="status">Статус сохранён.</p>' : '')
        . '<form method="post" class="lookup-form"><input type="hidden" name="step" value="fulfillment">'
        . '<input type="hidden" name="csrf" value="' . html($_SESSION['csrf']) . '">'
        . '<label>Статус <select name="stage">' . $options . '</select></label> '
        . '<label>Забрать до <input name="until" type="date" value="' . html($order['pickup_until'] ?? '') . '"></label> '
        . '<button class="button button-dark">Сохранить</button></form>');
}
if ($method === 'POST' && $step === 'confirm') {
    $draft = $_SESSION['draft'] ?? null;
    $csrf = $_POST['csrf'] ?? null;
    if (!is_array($draft) || ($_POST['order'] ?? '') !== $draft['id']
        || !is_string($csrf) || !hash_equals($_SESSION['csrf'], $csrf)) {
        renderCheckout('<p>Откройте тестовую корзину, чтобы подтвердить платёж.</p>', 403);
    }
    session_write_close();
    try {
        if ($shop !== null && ($draft['transport'] ?? '') === 'return_mcp') {
            $receiptFile = dirname($config['ledger']) . '/test-receipt.json';
            if (file_exists($receiptFile) || is_link($receiptFile)) {
                if (!is_file($receiptFile) || is_link($receiptFile) || (fileperms($receiptFile) & 0077) !== 0) {
                    throw new RuntimeException('Invalid private test receipt file');
                }
                $receipt = json_decode((string) file_get_contents($receiptFile), true, flags: JSON_THROW_ON_ERROR);
                $draft['receipt'] = checkoutTestReceipt($receipt['email'] ?? null, $receipt['vat'] ?? null,
                    $receipt['tax_system'] ?? null);
            }
        }
        $entry = createCheckout($config['ledger'], $draft, $config['return_url'], $api, $mcp);
    } catch (CheckoutExpired | CheckoutUncertain) {
        renderCheckout('<p>Проверьте заказ ' . html($draft['id']) . ' в кабинете ЮКассы перед новой попыткой.</p>', 409);
    } catch (RuntimeException | JsonException) {
        if (($draft['transport'] ?? 'rest') === 'mcp') {
            renderCheckout('<p>Тестовая оплата не подтверждена. Сверьте заказ '
                . html($draft['id']) . ' в кабинете ЮКассы перед новой попыткой.</p>', 502);
        }
        renderCheckout(confirmationForm($draft, $csrf, 'ЮКасса не подтвердила платёж. Повтор сохранит номер заказа.'), 502);
    }
    rememberCustomerOrder($draft['id'], $secret, $grants);
    $statusUrl = './?order=' . rawurlencode($draft['id']);
    $location = ($entry['transport'] ?? 'rest') === 'mcp' ? $statusUrl : ($entry['confirmation_url'] ?? $statusUrl);
    header('Location: ' . $location, true, 303);
    exit;
}
if ($method === 'GET') {
    if ($orderId === null) {
        $draft = $_SESSION['draft'] ?? null;
        renderCheckout(is_array($draft) ? confirmationForm($draft, $_SESSION['csrf'])
            : '<p>Начните тестовую оплату из корзины Bellezza.</p><a href="./?manage=1">Управление заказами</a>');
    }
    session_write_close();
    try {
        $report = refreshCheckout($config['ledger'], $orderId, $api, $mcp);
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
    $returnToCart = $report['payment_status'] === 'succeeded'
        ? '../?purchase=' . rawurlencode($orderId) . '#cart' : null;
    if ($returnToCart !== null && !isset($grants[$orderId])) {
        rememberCustomerOrder($orderId, $secret, $grants);
    }
    if (($_GET['format'] ?? '') === 'status') {
        header('Content-Type: application/json; charset=utf-8');
        echo json_encode(['status' => $report['payment_status'], 'message' => $status, 'return_to_cart' => $returnToCart], JSON_THROW_ON_ERROR);
        exit;
    }
    if ($returnToCart !== null) {
        header('Location: ' . $returnToCart, true, 303);
        exit;
    }
    $actions = '';
    if (in_array($report['transport'], ['mcp', 'return_mcp'], true)) {
        $actions = '<p>Статус получен через MCP ЮКассы.</p>';
        if ($report['transport'] === 'mcp' && $report['payment_status'] === 'pending' && is_string($report['confirmation_url'])) {
            $actions .= '<div id="mcp-pending"><p><a class="button button-dark" id="mcp-pay" target="_blank" rel="noopener" href="'
                . html($report['confirmation_url']) . '">Открыть тестовую страницу ЮКассы</a></p>';
            $actions .= '<p>После оплаты вернитесь к этой вкладке Bellezza. Статус обновится автоматически.</p>';
            $actions .= '<p><a class="text-link" href="./?order=' . html($orderId)
                . '">Проверить оплату</a></p></div>';
        }
        if ($report['transport'] === 'return_mcp' && $report['payment_status'] === 'pending') {
            $actions .= '<div id="mcp-pending"><p><a class="text-link" href="./?order=' . html($orderId)
                . '">Проверить оплату</a></p></div>';
        }
    }
    renderCheckout('<h2>Заказ ' . html($orderId) . '</h2><p id="checkout-status" role="status">' . $status . '</p>' . $actions);
}
header('Allow: GET, POST');
renderCheckout('<p>Запрос не поддерживается.</p>', 405);
