<?php
declare(strict_types=1);

const CUSTOMER_ORDERS_COOKIE = 'BELLEZZA_ORDERS';
const CUSTOMER_ORDER_AGE = 30 * 86400;
const FULFILLMENT_STEPS = ['paid', 'packed', 'shipping', 'pickup'];

function isCheckoutOrderId(mixed $id): bool
{
    return is_string($id) && preg_match('/\ATEST-(?:[0-9]{1,12}-)?[0-9a-f]{16}\z/', $id) === 1;
}

function customerOrderGrants(string $secret, string $cookie): array
{
    $orders = [];
    foreach (array_slice(explode(',', $cookie), 0, 8) as $grant) {
        [$id, $expires, $signature] = array_pad(explode('.', $grant, 3), 3, '');
        if (isCheckoutOrderId($id) && preg_match('/\A[0-9]{1,12}\z/', $expires) && (int) $expires > time()
            && hash_equals(hash_hmac('sha256', "bellezza-order:$id.$expires", $secret), $signature)) {
            $orders[$id] = $grant;
        }
    }
    return $orders;
}

function rememberCustomerOrder(string $id, string $secret, array $grants): void
{
    $expires = time() + CUSTOMER_ORDER_AGE;
    $signature = hash_hmac('sha256', "bellezza-order:$id.$expires", $secret);
    $grants = [$id => "$id.$expires.$signature"] + $grants;
    setcookie(CUSTOMER_ORDERS_COOKIE, implode(',', array_slice($grants, 0, 8)), [
        'expires' => $expires, 'path' => '/checkout/', 'secure' => true, 'httponly' => true, 'samesite' => 'Lax',
    ]);
}

function readOrderEntry(string $file, string $id): ?array
{
    $directory = dirname($file);
    if (realpath($directory) !== $directory || (fileperms($directory) & 0077) !== 0
        || !is_file($file) || is_link($file) || (fileperms($file) & 0077) !== 0) {
        return null;
    }
    $data = json_decode((string) file_get_contents($file), true);
    return ($data['schema'] ?? null) === CHECKOUT_SCHEMA ? ($data['checkouts'][$id] ?? null) : null;
}

function customerOrder(array $entry): ?array
{
    $order = $entry['order'];
    if ($order['status'] !== 'paid' || empty($order['payment_id'])) {
        return null;
    }
    return [
        'id' => $order['id'], 'items' => $entry['items'], 'created' => $entry['created'],
        'stage' => $entry['fulfillment']['stage'] ?? 'paid',
        'pickup_until' => $entry['fulfillment']['pickup_until'] ?? null,
        'cart' => $entry['cart'] ?? [],
    ];
}

function updateFulfillment(string $file, string $id, string $stage, string $until): void
{
    checkoutTransaction($file, static function (array $all, callable $save) use ($id, $stage, $until): array {
        $entry = $all[$id] ?? null;
        $order = $entry === null ? null : customerOrder($entry);
        $next = array_search($stage, FULFILLMENT_STEPS, true);
        if ($order === null || $next === false || $next < array_search($order['stage'], FULFILLMENT_STEPS, true)) {
            throw new InvalidArgumentException('Заказ должен быть оплачен. Выберите текущий или следующий этап.');
        }
        if ($until !== '') {
            $date = DateTimeImmutable::createFromFormat('!Y-m-d', $until, new DateTimeZone('Europe/Moscow'));
            if ($stage !== 'pickup' || $date === false || $date->format('Y-m-d') !== $until) {
                throw new InvalidArgumentException('Укажите корректную дату для пункта получения.');
            }
        }
        $all[$id]['fulfillment'] = ['stage' => $stage, 'pickup_until' => $until ?: null];
        $save($all);
        return [];
    });
}
