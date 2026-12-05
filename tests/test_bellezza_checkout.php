<?php
declare(strict_types=1);

require __DIR__ . '/../pilot/yookassa-mcp-lab/site/checkout/payment.php';
require __DIR__ . '/../pilot/yookassa-mcp-lab/site/checkout/mcp.php';
require __DIR__ . '/../pilot/yookassa-mcp-lab/site/checkout/orders.php';

function check(bool $ok, string $message): void
{
    if (!$ok) {
        throw new RuntimeException($message);
    }
}

umask(0077);
$directory = sys_get_temp_dir() . '/bellezza-checkout-' . bin2hex(random_bytes(8));
mkdir($directory, 0700);
$file = $directory . '/orders.json';
$id = 'TEST-1234567890abcdef';
$draft = ['id' => $id, 'items' => [['name' => 'Пальто Nuit', 'size' => 'M', 'quantity' => 1]]];
$paymentId = '00000000-0000-0000-0000-000000000001';
$basePayment = [
    'id' => $paymentId,
    'test' => true,
    'amount' => ['value' => '10.00', 'currency' => 'RUB'],
    'metadata' => ['order_id' => $id],
];
$pending = $basePayment + [
    'status' => 'pending',
    'confirmation' => ['confirmation_url' => 'https://yoomoney.ru/confirm/example'],
];
$base = 'https://shop.example/checkout/';
$calls = [];
$api = static function (string $method, string $path, ?array $payload, ?string $key) use (
    &$calls, $pending, $basePayment, $base, $id, $paymentId
): array {
    $calls[] = [$method, $key];
    if ($method === 'GET') {
        check($path === '/payments/' . $paymentId, 'GET must read the linked payment');
        return $basePayment + ['status' => 'succeeded', 'paid' => true];
    }
    check($method === 'POST' && $path === '/payments' && $key !== null, 'Expected one test creation');
    check($payload['confirmation']['return_url'] === $base . '?order=' . $id, 'Incorrect return URL');
    check($payload['metadata']['order_id'] === $id && $payload['amount']['value'] === '10.00', 'Wrong payment data');
    if (count($calls) === 1) {
        throw new RuntimeException('Simulated lost API response');
    }
    return $pending;
};

try {
    try {
        createCheckout($file, $draft, $base, $api);
        check(false, 'Expected transient failure');
    } catch (RuntimeException $error) {
        check($error->getMessage() === 'Simulated lost API response', 'Unexpected transient failure');
    }
    $stored = json_decode((string) file_get_contents($file), true, flags: JSON_THROW_ON_ERROR);
    check($stored['checkouts'][$id]['order']['payment_id'] === null, 'No payment accepted yet');
    $created = createCheckout($file, $draft, $base, $api);
    check($calls[0] === $calls[1], 'Retry must use the same idempotency key');
    check($created['order']['payment_id'] === $paymentId, 'Missing persisted payment link');
    check($created['order']['status'] === 'awaiting_payment', 'Pending payment cannot mark order paid');
    check(createCheckout($file, $draft, $base, $api) === $created && count($calls) === 2, 'Duplicate API create');
    $result = refreshCheckout($file, $id, $api);
    check($result['order']['status'] === 'paid' && $result['payment_status'] === 'succeeded', 'Verified payment not applied');
    clearstatcache(true, $file);
    check((fileperms($file) & 0777) === 0600, 'Checkout ledger permissions');

    foreach ([
        ['test' => false],
        ['metadata' => ['order_id' => 'other']],
        ['id' => '00000000-0000-0000-0000-000000000002'],
        ['amount' => ['value' => '9.00', 'currency' => 'RUB']],
    ] as $invalid) {
        try {
            checkPayment($invalid + $pending, $result['order']);
            throw new LogicException('Invalid payment accepted');
        } catch (RuntimeException $error) {
            check($error->getMessage() === 'Invalid test payment', 'Unexpected validation error');
        }
    }
    try {
        confirmationUrl(['confirmation' => ['confirmation_url' => 'https://outside.example/']]);
        throw new LogicException('Untrusted URL accepted');
    } catch (RuntimeException $error) {
        check($error->getMessage() === 'Invalid payment confirmation URL', 'Unexpected redirect error');
    }
    $final = ['id' => $paymentId, 'amount' => ['value' => '10.00', 'currency' => 'RUB'], 'status' => 'succeeded'];
    $mcpCalls = [];
    $mcp = static function (string $operation, string $value) use (&$mcpCalls, $final): array {
        $mcpCalls[] = [$operation, $value];
        return $operation === 'create'
            ? ['status' => 'pending', 'confirmation_url' => 'https://yoomoney.ru/confirm/example'] + $final
            : $final;
    };
    $mcpDraft = ['id' => 'TEST-abcdef1234567890', 'transport' => 'mcp', 'items' => $draft['items']];
    $mcpOrder = createCheckout($file, $mcpDraft, $base, $api, $mcp);
    check(createCheckout($file, $mcpDraft, $base, $api, $mcp) === $mcpOrder, 'MCP repeated confirmation must reuse the payment');
    $mcpResult = refreshCheckout($file, $mcpDraft['id'], $api, $mcp);
    check($mcpResult['order']['status'] === 'paid' && $mcpResult['transport'] === 'mcp', 'Verified MCP payment not applied');
    check($mcpCalls === [['create', $mcpDraft['id']], ['read', $paymentId]], 'MCP must only create and read the linked payment');
    check(count($calls) === 3, 'MCP used the REST transport');

    $mcpDraft['id'] = 'TEST-abcdef1234567891';
    try {
        createCheckout($file, $mcpDraft, $base, $api, static function (): never {
            throw new RuntimeException('Lost MCP response');
        });
        throw new LogicException('Expected an ambiguous result');
    } catch (RuntimeException $error) {
        check($error->getMessage() === 'Lost MCP response', 'Expected a lost response');
    }
    try {
        $changedDraft = array_replace($mcpDraft, ['transport' => 'return_mcp']);
        createCheckout($file, $changedDraft, $base, $api, $mcp);
        throw new LogicException('Retry attempted an ambiguous MCP creation');
    } catch (CheckoutUncertain) {
        check(count($mcpCalls) === 2, 'Ambiguous creation was sent again');
    }
    $issuedFile = issuedCheckoutLedger($file, '1550264');
    $issuedDirectory = dirname($issuedFile);
    check(checkoutTransport($issuedFile, 'mcp') === 'mcp', 'Issued checkout must default to MCP');
    mkdir($issuedDirectory, 0700);
    file_put_contents($issuedDirectory . '/mcp-runtime.json', '{"transport":"return_mcp"}');
    $returnDraft = ['id' => 'TEST-1550264-abcdef1234567892', 'items' => $draft['items'],
        'transport' => checkoutTransport($issuedFile, 'mcp'),
        'receipt' => checkoutTestReceipt(" \u{00a0}receipt@example.com \r\n", 1, null)];
    check($returnDraft['receipt']['customer']['email'] === 'receipt@example.com', 'Trim pasted receipt email');
    $receiptCalls = [];
    $returnApi = static function (string $method, string $path, ?array $payload, ?string $key) use (
        $returnDraft, $base, $pending, &$receiptCalls
    ): array {
        check($method === 'POST' && $path === '/payments', 'Redirect mode must only create via REST');
        check($payload['confirmation']['return_url'] === $base . '?order=' . $returnDraft['id'], 'Missing store return URL');
        check($payload['receipt'] === $returnDraft['receipt'], 'Retry must use the original receipt');
        check($payload['receipt']['items'][0]['amount'] === $payload['amount'], 'Receipt amount must match the test payment');
        $receiptCalls[] = $key;
        if (count($receiptCalls) === 1) {
            throw new RuntimeException('Simulated lost response with receipt');
        }
        return ['metadata' => ['order_id' => $returnDraft['id']]] + $pending;
    };
    try {
        createCheckout($issuedFile, $returnDraft, $base, $returnApi, $mcp);
        throw new LogicException('Expected an ambiguous response with a receipt');
    } catch (RuntimeException $error) {
        check($error->getMessage() === 'Simulated lost response with receipt', 'Unexpected checkout error');
    }
    $updatedDraft = array_replace($returnDraft, ['receipt' => checkoutTestReceipt('new@example.com', 2, 1)]);
    $returnOrder = createCheckout($issuedFile, $updatedDraft, $base, $returnApi, $mcp);
    check($receiptCalls[0] === $receiptCalls[1], 'Receipt retry must preserve the idempotency key');
    check($returnOrder['transport'] === 'return_mcp', 'Wrong transport stored');
    check(customerOrder($returnOrder) === null, 'Pending payment must not be visible as a completed order');
    $returnResult = refreshCheckout($issuedFile, $returnDraft['id'], $returnApi, $mcp);
    check($returnResult['payment_status'] === 'succeeded' && $mcpCalls[2] === ['read', $paymentId],
        'Returned checkout must read the linked payment through MCP');
    $customerId = $returnDraft['id'];
    $paid = customerOrder(readOrderEntry($issuedFile, $customerId));
    check($paid['stage'] === 'paid' && !isset($paid['payment_id']) && !isset($paid['receipt']), 'Legacy paid order must be public-safe');
    updateFulfillment($issuedFile, $customerId, 'packed', '');
    updateFulfillment($issuedFile, $customerId, 'shipping', '');
    updateFulfillment($issuedFile, $customerId, 'pickup', '2026-12-10');
    refreshCheckout($issuedFile, $customerId, $returnApi, $mcp);
    $pickup = customerOrder(readOrderEntry($issuedFile, $customerId));
    check($pickup['stage'] === 'pickup' && $pickup['pickup_until'] === '2026-12-10', 'Payment refresh lost fulfillment state');
    try {
        updateFulfillment($issuedFile, $customerId, 'packed', '');
        throw new LogicException('Fulfillment regressed');
    } catch (InvalidArgumentException) {
    }
    $stamp = $customerId . '.' . (time() + 60);
    $signature = hash_hmac('sha256', 'bellezza-order:' . $stamp, 'private-test-secret');
    check(array_keys(customerOrderGrants('private-test-secret', "$stamp.$signature")) === [$customerId], 'Valid browser grant failed');
    check(customerOrderGrants('private-test-secret', "$stamp.invalid") === [], 'Tampered browser grant was accepted');
    echo "Bellezza checkout: retry, persisted link, status and response validation passed.\n";
} finally {
    if (isset($issuedDirectory) && is_dir($issuedDirectory)) {
        foreach (glob($issuedDirectory . '/*') as $entry) {
            unlink($entry);
        }
        rmdir($issuedDirectory);
    }
    foreach (glob($directory . '/*') as $entry) {
        unlink($entry);
    }
    rmdir($directory);
}
