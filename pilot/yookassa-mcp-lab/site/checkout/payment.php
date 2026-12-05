<?php
declare(strict_types=1);

const TEST_AMOUNT_MINOR = 1000;
const CHECKOUT_SCHEMA = 'bellezza-test-checkout-v1';

final class CheckoutExpired extends RuntimeException {}
final class CheckoutUncertain extends RuntimeException {}

function saveCheckouts(string $file, array $checkouts): void
{
    $temporary = tempnam(dirname($file), '.checkout-');
    if ($temporary === false) {
        throw new RuntimeException('Cannot create checkout file');
    }
    try {
        $json = json_encode(['schema' => CHECKOUT_SCHEMA, 'checkouts' => $checkouts], JSON_THROW_ON_ERROR);
        if (!chmod($temporary, 0600) || file_put_contents($temporary, $json) !== strlen($json)
            || !rename($temporary, $file)) {
            throw new RuntimeException('Cannot store checkouts');
        }
    } finally {
        if (is_file($temporary)) {
            unlink($temporary);
        }
    }
}

function checkoutTransaction(string $file, callable $work): array
{
    $lock = fopen($file . '.lock', 'c');
    if ($lock === false) {
        throw new RuntimeException('Cannot open checkout lock');
    }
    try {
        if (!flock($lock, LOCK_EX)) {
            throw new RuntimeException('Cannot lock checkout file');
        }
        $checkouts = [];
        if (is_file($file)) {
            $data = json_decode((string) file_get_contents($file), true, flags: JSON_THROW_ON_ERROR);
            if (($data['schema'] ?? null) !== CHECKOUT_SCHEMA || !is_array($data['checkouts'] ?? null)) {
                throw new RuntimeException('Invalid checkout file');
            }
            $checkouts = $data['checkouts'];
        }
        return $work($checkouts, static function (array $updated) use ($file): void {
            saveCheckouts($file, $updated);
        });
    } finally {
        fclose($lock);
    }
}

function checkPayment(array $payment, array $order, bool $mcp = false): void
{
    $paymentId = $payment['id'] ?? '';
    $status = $payment['status'] ?? '';
    if (!is_string($paymentId) || !preg_match('/\A[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\z/', $paymentId)
        || ($order['payment_id'] !== null && $order['payment_id'] !== $paymentId)
        || ($mcp ? ($payment['test'] ?? true) !== true : ($payment['test'] ?? null) !== true)
        || ($payment['amount']['value'] ?? null) !== '10.00'
        || ($payment['amount']['currency'] ?? null) !== 'RUB'
        || (!$mcp && ($payment['metadata']['order_id'] ?? null) !== $order['id'])
        || !in_array($status, ['pending', 'waiting_for_capture', 'succeeded', 'canceled'], true)
        || ($status === 'succeeded' && ($payment['paid'] ?? $mcp) !== true)) {
        throw new RuntimeException('Invalid test payment');
    }
}

function confirmationUrl(array $payment): string
{
    $url = $payment['confirmation']['confirmation_url'] ?? $payment['confirmation_url'] ?? '';
    $parts = is_string($url) ? parse_url($url) : false;
    if (($parts['scheme'] ?? null) !== 'https'
        || !in_array($parts['host'] ?? '', ['yoomoney.ru', 'yookassa.ru'], true)
        || isset($parts['user']) || isset($parts['pass']) || isset($parts['port'])
        || preg_match('/[[:cntrl:]\\\\]/', $url)) {
        throw new RuntimeException('Invalid payment confirmation URL');
    }
    return $url;
}

function checkoutReceiptEmail(mixed $email): string
{
    $email = is_string($email) ? preg_replace('/\A[\s\p{Z}]+|[\s\p{Z}]+\z/u', '', $email) : null;
    if ($email === null || strlen($email) > 254 || !filter_var($email, FILTER_VALIDATE_EMAIL)) {
        throw new RuntimeException('Invalid test receipt email');
    }
    return $email;
}

function checkoutTestReceipt(mixed $email, mixed $vat, mixed $taxSystem): array
{
    if (!is_int($vat) || $vat < 1 || $vat > 12
        || ($taxSystem !== null && (!is_int($taxSystem) || $taxSystem < 1 || $taxSystem > 6))) {
        throw new RuntimeException('Invalid test receipt settings');
    }
    $receipt = [
        'customer' => ['email' => checkoutReceiptEmail($email)],
        'items' => [[
            'description' => 'Тестовый заказ Bellezza',
            'quantity' => 1,
            'amount' => ['value' => '10.00', 'currency' => 'RUB'],
            'vat_code' => $vat,
            'payment_mode' => 'full_payment',
            'payment_subject' => 'commodity',
            'measure' => 'piece',
        ]],
        'internet' => true,
    ];
    if ($taxSystem !== null) {
        $receipt['tax_system_code'] = $taxSystem;
    }
    return $receipt;
}

function createCheckout(string $file, array $draft, string $returnBase, callable $api, ?callable $mcp = null): array
{
    return checkoutTransaction($file, static function (array $all, callable $save) use ($draft, $returnBase, $api, $mcp): array {
        $id = $draft['id'];
        $entry = $all[$id] ?? [
            'order' => [
                'id' => $id,
                'status' => 'awaiting_payment',
                'amount_minor' => TEST_AMOUNT_MINOR,
                'currency' => 'RUB',
                'payment_id' => null,
            ],
            'items' => $draft['items'],
            'key' => bin2hex(random_bytes(16)),
            'created' => time(),
            'return_url' => $returnBase . '?order=' . rawurlencode($id),
            'transport' => $draft['transport'] ?? 'rest',
            'receipt' => $draft['receipt'] ?? null,
            'cart' => $draft['cart'] ?? [],
        ];
        if ($entry['order']['payment_id'] !== null) {
            return $entry;
        }
        if (time() - $entry['created'] >= 3600) {
            throw new CheckoutExpired();
        }
        $usesMcp = ($entry['transport'] ?? 'rest') === 'mcp';
        if ($usesMcp && ($entry['sending'] ?? false)) {
            throw new CheckoutUncertain();
        }
        if ($usesMcp) {
            if ($mcp === null) {
                throw new RuntimeException('Test MCP unavailable');
            }
            $entry['sending'] = true;
        }
        $all[$id] = $entry;
        $save($all);

        $payment = $usesMcp ? $mcp('create', $id) : $api('POST', '/payments', [
            'amount' => ['value' => '10.00', 'currency' => 'RUB'],
            'capture' => true,
            'confirmation' => ['type' => 'redirect', 'return_url' => $entry['return_url']],
            'description' => 'Bellezza test ' . $id,
            'metadata' => ['order_id' => $id],
            ...(!empty($entry['receipt']) ? ['receipt' => $entry['receipt']] : []),
        ], $entry['key']);
        checkPayment($payment, $entry['order'], $usesMcp);
        $entry['confirmation_url'] = $payment['status'] === 'pending' ? confirmationUrl($payment) : null;
        $entry['order']['payment_id'] = $payment['id'];
        unset($entry['sending']);
        if ($payment['status'] === 'succeeded' && ($entry['transport'] ?? 'rest') !== 'return_mcp') {
            $entry['order']['status'] = 'paid';
        }
        $all[$id] = $entry;
        $save($all);
        return $entry;
    });
}

function refreshCheckout(string $file, string $id, callable $api, ?callable $mcp = null): array
{
    return checkoutTransaction($file, static function (array $all, callable $save) use ($id, $api, $mcp): array {
        $entry = $all[$id] ?? null;
        if ($entry === null || $entry['order']['payment_id'] === null) {
            throw new OutOfBoundsException();
        }
        $transport = $entry['transport'] ?? 'rest';
        $usesMcp = in_array($transport, ['mcp', 'return_mcp'], true);
        if ($usesMcp && $mcp === null) {
            throw new RuntimeException('Test MCP unavailable');
        }
        $payment = $usesMcp ? $mcp('read', $entry['order']['payment_id'])
            : $api('GET', '/payments/' . $entry['order']['payment_id'], null, null);
        checkPayment($payment, $entry['order'], $usesMcp);
        if ($payment['status'] === 'succeeded') {
            $entry['order']['status'] = 'paid';
            $all[$id] = $entry;
            $save($all);
        }
        return [
            'order' => $entry['order'],
            'payment_status' => $payment['status'],
            'transport' => $transport,
            'confirmation_url' => $entry['confirmation_url'] ?? null,
        ];
    });
}

function yookassaTestApi(array $config): Closure
{
    return static function (string $method, string $path, ?array $payload, ?string $key) use ($config): array {
        $curl = curl_init('https://api.yookassa.ru/v3' . $path);
        $headers = ['Accept: application/json'];
        $options = [
            CURLOPT_RETURNTRANSFER => true,
            CURLOPT_CUSTOMREQUEST => $method,
            CURLOPT_USERPWD => $config['shop_id'] . ':' . $config['test_api_key'],
            CURLOPT_CONNECTTIMEOUT => 5,
            CURLOPT_TIMEOUT => 15,
        ];
        if ($payload !== null) {
            $headers[] = 'Content-Type: application/json';
            $headers[] = 'Idempotence-Key: ' . $key;
            $options[CURLOPT_POSTFIELDS] = json_encode($payload, JSON_THROW_ON_ERROR);
        }
        curl_setopt_array($curl, $options + [CURLOPT_HTTPHEADER => $headers]);
        $body = curl_exec($curl);
        $status = curl_getinfo($curl, CURLINFO_RESPONSE_CODE);
        if (!is_string($body) || $status < 200 || $status >= 300) {
            throw new RuntimeException('Test payment API unavailable');
        }
        $payment = json_decode($body, true, flags: JSON_THROW_ON_ERROR);
        if (!is_array($payment)) {
            throw new RuntimeException('Invalid test payment response');
        }
        return $payment;
    };
}
