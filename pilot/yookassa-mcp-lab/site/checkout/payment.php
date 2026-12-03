<?php
declare(strict_types=1);

const TEST_AMOUNT_MINOR = 1000;
const CHECKOUT_SCHEMA = 'bellezza-test-checkout-v1';

final class CheckoutExpired extends RuntimeException {}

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

function checkPayment(array $payment, array $order): void
{
    $paymentId = $payment['id'] ?? '';
    $status = $payment['status'] ?? '';
    if (!is_string($paymentId) || !preg_match('/\A[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\z/', $paymentId)
        || ($order['payment_id'] !== null && $order['payment_id'] !== $paymentId)
        || ($payment['test'] ?? null) !== true
        || ($payment['amount']['value'] ?? null) !== '10.00'
        || ($payment['amount']['currency'] ?? null) !== 'RUB'
        || ($payment['metadata']['order_id'] ?? null) !== $order['id']
        || !in_array($status, ['pending', 'waiting_for_capture', 'succeeded', 'canceled'], true)
        || ($status === 'succeeded' && ($payment['paid'] ?? null) !== true)) {
        throw new RuntimeException('Invalid test payment');
    }
}

function confirmationUrl(array $payment): string
{
    $url = $payment['confirmation']['confirmation_url'] ?? '';
    $parts = is_string($url) ? parse_url($url) : false;
    if (($parts['scheme'] ?? null) !== 'https'
        || !in_array($parts['host'] ?? '', ['yoomoney.ru', 'yookassa.ru'], true)
        || isset($parts['user']) || isset($parts['pass']) || isset($parts['port'])
        || preg_match('/[[:cntrl:]\\\\]/', $url)) {
        throw new RuntimeException('Invalid payment confirmation URL');
    }
    return $url;
}

function createCheckout(string $file, array $draft, string $returnBase, callable $api): array
{
    return checkoutTransaction($file, static function (array $all, callable $save) use ($draft, $returnBase, $api): array {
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
        ];
        if ($entry['order']['payment_id'] !== null) {
            return $entry;
        }
        if (time() - $entry['created'] >= 3600) {
            throw new CheckoutExpired();
        }
        $all[$id] = $entry;
        $save($all);

        $payment = $api('POST', '/payments', [
            'amount' => ['value' => '10.00', 'currency' => 'RUB'],
            'capture' => true,
            'confirmation' => ['type' => 'redirect', 'return_url' => $entry['return_url']],
            'description' => 'Bellezza test ' . $id,
            'metadata' => ['order_id' => $id],
        ], $entry['key']);
        checkPayment($payment, $entry['order']);
        $entry['confirmation_url'] = $payment['status'] === 'pending' ? confirmationUrl($payment) : null;
        $entry['order']['payment_id'] = $payment['id'];
        if ($payment['status'] === 'succeeded') {
            $entry['order']['status'] = 'paid';
        }
        $all[$id] = $entry;
        $save($all);
        return $entry;
    });
}

function refreshCheckout(string $file, string $id, callable $api): array
{
    return checkoutTransaction($file, static function (array $all, callable $save) use ($id, $api): array {
        $entry = $all[$id] ?? null;
        if ($entry === null || $entry['order']['payment_id'] === null) {
            throw new OutOfBoundsException();
        }
        $payment = $api('GET', '/payments/' . $entry['order']['payment_id'], null, null);
        checkPayment($payment, $entry['order']);
        if ($payment['status'] === 'succeeded') {
            $entry['order']['status'] = 'paid';
            $all[$id] = $entry;
            $save($all);
        }
        return ['order' => $entry['order'], 'payment_status' => $payment['status']];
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
