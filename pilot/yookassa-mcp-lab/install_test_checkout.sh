#!/usr/bin/env bash
# Install the pinned Bellezza test checkout on Reg.ru.
set -e
if [[ $# < 2 || $# > 4 || ! -x "$1" || ! "$2" =~ ^[0-9a-f]{40}$ ]]; then
  printf '%s\n' 'Передай путь к PHP и полный SHA.'
  exit 2
fi
php=$1
revision=$2
mode=${3-}
issued_shop=
case "$mode:$#" in
  :2|--mcp:3|--mcp-return:3) ;;
  --issued-mcp:4|--issued-mcp-return:4)
    if [[ ! "$4" =~ ^[0-9]{1,12}$ ]]; then
      printf '%s\n' 'Укажи ShopID выданного тестового магазина.'
      exit 2
    fi
    issued_shop=$4
    ;;
  *)
    printf '%s\n' 'Допустимы --mcp, --mcp-return, --issued-mcp SHOPID или --issued-mcp-return SHOPID.'
    exit 2
    ;;
esac
umask 077
web="$HOME/www/yukassagent.ru"
private="$HOME/.bellezza-checkout"
work=$(mktemp -d "$HOME/bellezza-install.XXXXXXXX")
trap 'if [ -n "${staged-}" ]; then rm -f -- "$staged"; fi; rm -f -- "$work/mcp-token" "$work/test-api-key" "$work/test-receipt.json"' EXIT
test -f "$web/index.html" && test -f "$web/app.js" || { echo 'Папка витрины не найдена.'; exit 1; }
test ! -L "$private" || { echo 'Приватная папка оказалась ссылкой.'; exit 1; }
for directory in "$web/checkout" "$web/assets"; do
  test ! -L "$directory" || { echo 'Папка сайта оказалась ссылкой.'; exit 1; }
done
install -d -m 700 "$private"

curl -fsSL --max-time 30 \
  "https://codeload.github.com/cryptospacerus-maker/forY-cassa-/tar.gz/$revision" \
  -o "$work/source.tar.gz"
tar -xzf "$work/source.tar.gz" -C "$work" --strip-components=1
src="$work/pilot/yookassa-mcp-lab/site"
"$php" -l "$src/checkout/index.php"
"$php" -l "$src/checkout/payment.php"
if [ -f "$src/checkout/mcp.php" ]; then
  "$php" -l "$src/checkout/mcp.php"
fi
if [ -f "$src/checkout/orders.php" ]; then
  "$php" -l "$src/checkout/orders.php"
fi
if [ -f "$src/assistant.php" ]; then
  "$php" -l "$src/assistant.php"
fi
if [ -f "$src/browse.php" ]; then
  "$php" -l "$src/browse.php"
fi
if [ ! -e "$private/config.json" ]; then
  if [ -n "$issued_shop" ]; then
    printf '%s\n' 'Для подключения выданного магазина нужна работающая Bellezza с настроенным входом оператора.' >&2
    exit 1
  fi
  IFS= read -r -p 'ShopID тестового магазина: ' shop
  IFS= read -r -s -p 'Новый секретный API-ключ тестового магазина: ' key
  printf '\n'
  IFS= read -r -s -p 'Отдельный пароль оператора, от 16 символов: ' operator_password
  printf '\n'
fi
printf '%s\n' "${shop-}" "${key-}" "${operator_password-}" | "$php" -r '
$file = $argv[1];
$new = !file_exists($file);
if (is_link($file)) { fwrite(STDERR, "Укажи обычный файл config.json.\n"); exit(1); }
if ($new) {
  [$shop, $key, $password] = array_map(fn() => rtrim((string) fgets(STDIN), "\r\n"), range(1, 3));
  if (!preg_match("/\\A[0-9]+\\z/", $shop) || !preg_match("/\\Atest_[A-Za-z0-9_-]+\\z/", $key)
      || strlen($password) < 16 || strlen($password) > 72) {
      fwrite(STDERR, "Проверь ShopID, префикс test_ и длину пароля (16–72 байта).\n");
      exit(1);
  }
  $config = ["shop_id" => $shop, "test_api_key" => $key,
             "password_hash" => password_hash($password, PASSWORD_DEFAULT),
             "return_url" => "https://yukassagent.ru/checkout/"];
} else {
  $config = json_decode((string) file_get_contents($file), true);
  if ((fileperms($file) & 0077) !== 0 || !is_array($config)
      || !preg_match("/\\Atest_[A-Za-z0-9_-]+\\z/", $config["test_api_key"] ?? "")
      || !preg_match("/\\A[0-9]+\\z/", $config["shop_id"] ?? "")
      || ($config["return_url"] ?? "") !== "https://yukassagent.ru/checkout/"
      || empty($config["password_hash"])) {
      fwrite(STDERR, "Проверь существующий приватный config.json.\n");
      exit(1);
  }
}
if ($argv[2] !== "") {
  printf("Проверена приватная конфигурация входа оператора.\n");
  exit;
}
$req = curl_init("https://api.yookassa.ru/v3/payments?limit=1");
curl_setopt_array($req, [
  CURLOPT_USERPWD => $config["shop_id"] . ":" . $config["test_api_key"],
  CURLOPT_CONNECTTIMEOUT => 5, CURLOPT_TIMEOUT => 12,
  CURLOPT_WRITEFUNCTION => static fn($handle, string $body): int => strlen($body),
]);
$ok = curl_exec($req) !== false;
$status = curl_getinfo($req, CURLINFO_RESPONSE_CODE);
printf("Проверка API через GET: HTTP %d\n", $status);
if (!$ok || $status !== 200) exit(1);
if ($new) {
  $json = json_encode($config, JSON_THROW_ON_ERROR);
  $tmp = tempnam(dirname($file), ".config-");
  if ($tmp === false) exit(1);
  try {
      if (!chmod($tmp, 0600) || file_put_contents($tmp, $json) !== strlen($json)
          || !link($tmp, $file)) exit(1);
  } finally {
      unlink($tmp);
  }
}
' "$private/config.json" "$issued_shop"

unset shop key operator_password
if [[ -n "$mode" ]]; then
  mcp_private="$private"
  mcp_merchant=()
  if [ -n "$issued_shop" ]; then
    mcp_private="$private/issued-$issued_shop"
    if [ -L "$mcp_private" ] || [ -L "$private/issued-shop" ]; then
      printf '%s\n' 'Путь выданного магазина оказался ссылкой.' >&2
      exit 1
    fi
    install -d -m 700 "$mcp_private"
    mcp_merchant=("$issued_shop")
    printf '%s\n' "$issued_shop" > "$work/issued-shop"
  fi
  if [[ "$mode" == --issued-mcp-return ]]; then
    if [ -L "$mcp_private/test-api-key" ] || [ -L "$mcp_private/test-receipt.json" ]; then
      printf '%s\n' 'Путь API-ключа или настроек чека оказался ссылкой.' >&2
      exit 1
    fi
    IFS= read -r -s -p "Секретный API-ключ тестового магазина $issued_shop: " issued_key
    printf '\n'
    if [[ ! "$issued_key" =~ ^test_[A-Za-z0-9_-]+$ || "${#issued_key}" -gt 1023 ]]; then
      printf '%s\n' 'Проверьте, что ключ тестовый и начинается с test_.' >&2
      exit 1
    fi
    printf '%s\n' "$issued_key" > "$work/test-api-key"
    unset issued_key
    "$php" -r '
      $request = curl_init("https://api.yookassa.ru/v3/payments?limit=1");
      curl_setopt_array($request, [
        CURLOPT_USERPWD => $argv[1] . ":" . trim((string) fgets(STDIN)),
        CURLOPT_CONNECTTIMEOUT => 5, CURLOPT_TIMEOUT => 12,
        CURLOPT_WRITEFUNCTION => static fn($handle, string $body): int => strlen($body),
      ]);
      $ok = curl_exec($request) !== false;
      $status = curl_getinfo($request, CURLINFO_RESPONSE_CODE);
      printf("Проверка API магазина %s через GET: HTTP %d\n", $argv[1], $status);
      exit($ok && $status === 200 ? 0 : 1);
    ' "$issued_shop" < "$work/test-api-key"
    while true; do
      IFS= read -r -s -p 'Email для тестового чека (Enter, чтобы пропустить настройку): ' receipt_email
      printf '\n'
      [[ -n "$receipt_email" ]] || break
      if normalized_email=$(printf '%s\n' "$receipt_email" | "$php" -r '
        require $argv[1];
        try {
            echo checkoutReceiptEmail((string) fgets(STDIN));
        } catch (RuntimeException) {
            exit(1);
        }
      ' "$src/checkout/payment.php"); then
        receipt_email=$normalized_email
        unset normalized_email
        break
      fi
      printf '%s\n' 'Проверьте email: введите только адрес вида name@example.com.' >&2
    done
    if [[ -n "$receipt_email" ]]; then
      IFS= read -r -p 'Код ставки НДС тестового чека (1–12, по настройкам магазина): ' receipt_vat
      IFS= read -r -p 'Код системы налогообложения (1–6, Enter для настроек кассы): ' receipt_tax
      if [[ ! "$receipt_vat" =~ ^([1-9]|1[0-2])$ || ! "$receipt_tax" =~ ^[1-6]?$ ]]; then
        printf '%s\n' 'Проверьте код ставки НДС и код системы налогообложения.' >&2
        exit 1
      fi
      printf '%s\n' "$receipt_email" | "$php" -r '
        require $argv[1];
        $email = rtrim((string) fgets(STDIN), "\r\n");
        $vat = (int) $argv[2];
        $tax = $argv[3] === "" ? null : (int) $argv[3];
        try {
            checkoutTestReceipt($email, $vat, $tax);
        } catch (RuntimeException) {
            fwrite(STDERR, "Проверьте код НДС и настройки тестового чека.\n");
            exit(1);
        }
        echo json_encode(["email" => $email, "vat" => $vat, "tax_system" => $tax], JSON_THROW_ON_ERROR);
      ' "$src/checkout/payment.php" "$receipt_vat" "$receipt_tax" > "$work/test-receipt.json"
      unset receipt_email receipt_vat receipt_tax
    fi
  fi
  test -f "$src/checkout/mcp.php"
  mcp_python=$(command -v python3.10 || true)
  if [[ "$mcp_python" != /* || ! -x "$mcp_python" ]]; then
    for candidate in /opt/python/python-3.10*/bin/python3.10; do
      if [ -x "$candidate" ]; then mcp_python=$candidate; break; fi
    done
  fi
  if [[ "$mcp_python" != /* || ! -x "$mcp_python" ]]; then
    printf '%s\n' 'Не найден Python 3.10 на Рег.ру.' >&2
    exit 1
  fi
  "$php" -r 'exit(function_exists("proc_open") ? 0 : 1);'
  mcp_token_file="$mcp_private/mcp-token"
  if [ -L "$mcp_token_file" ] || [ -L "$mcp_private/mcp-runtime.json" ]; then
    printf '%s\n' 'Путь конфигурации MCP оказался ссылкой.' >&2
    exit 1
  fi
  mcp_token_candidate="$mcp_token_file"
  if [ ! -f "$mcp_token_file" ]; then
    IFS= read -r -s -p 'Токен MCP выбранного тестового магазина: ' mcp_token
    printf '\n'
    [ -n "$mcp_token" ]
    mcp_token_candidate="$work/mcp-token"
    printf '%s\n' "$mcp_token" > "$mcp_token_candidate"
    unset mcp_token
  fi
  mcp_source=$(mktemp -d "$mcp_private/mcp-release.XXXXXXXX")
  install -D -m 600 "$work/pilot/yookassa-mcp-lab/web_checkout_mcp.py" "$mcp_source/pilot/yookassa-mcp-lab/web_checkout_mcp.py"
  for module in bellezza_b2 bellezza_b2_live; do
    install -D -m 600 "$work/docs/hackathon/rehearsal/$module.py" "$mcp_source/docs/hackathon/rehearsal/$module.py"
  done
  for module in order_payment mcp_payment yookassa_mcp; do
    install -D -m 600 "$work/business_agent/$module.py" "$mcp_source/business_agent/$module.py"
  done
  if ! (cd "$mcp_source" && printf '%s\n' '{"operation":"preflight"}' |
    "$mcp_python" -m pilot.yookassa-mcp-lab.web_checkout_mcp "$mcp_token_candidate" "${mcp_merchant[@]}"); then
    printf '%s\n' 'Предварительная проверка MCP завершилась ошибкой. Витрина не изменена.' >&2
    exit 1
  fi
  if [ "$mcp_token_candidate" != "$mcp_token_file" ]; then
    ln "$mcp_token_candidate" "$mcp_token_file"
    rm -- "$mcp_token_candidate"
  fi
  mcp_transport=mcp
  if [[ "$mode" == --mcp-return || "$mode" == --issued-mcp-return ]]; then mcp_transport=return_mcp; fi
  "$php" -r 'echo json_encode(["python" => $argv[1], "source" => $argv[2], "transport" => $argv[3]], JSON_THROW_ON_ERROR);' \
    "$mcp_python" "$mcp_source" "$mcp_transport" > "$work/mcp-runtime.json"
fi
if [ -f "$src/assistant.php" ]; then
  assistant_key_file="$private/assistant-key"
  if [ -L "$assistant_key_file" ]; then
    printf '%s\n' 'Путь ключа GigaChat оказался ссылкой.' >&2
    exit 1
  fi
  if [ ! -e "$assistant_key_file" ] && [ -t 0 ]; then
    IFS= read -r -s -p 'Ключ авторизации GigaChat (Enter для ответов по каталогу без модели): ' assistant_key
    printf '\n'
    if [ -n "$assistant_key" ]; then
      if [[ ! "$assistant_key" =~ ^[A-Za-z0-9+/_=-]{8,1800}$ ]]; then
        printf '%s\n' 'Проверьте формат ключа авторизации GigaChat.' >&2
        exit 1
      fi
      (set -o noclobber; printf '%s\n' "$assistant_key" > "$assistant_key_file")
    fi
    unset assistant_key
  fi
fi
mkdir -p "$work/backup"
files=(catalog.json style.css reconciliation-data.js checkout/payment.php checkout/index.php app.js)
if [ -f "$src/checkout/mcp.php" ]; then
  files=(checkout/mcp.php "${files[@]}")
fi
if [ -f "$src/checkout/orders.php" ]; then
  files=(checkout/orders.php "${files[@]}")
fi
if [ -f "$src/checkout/status.js" ]; then
  files=(checkout/status.js "${files[@]}")
fi
if [ -f "$src/discovery.js" ]; then
  files=(discovery.js "${files[@]}")
fi
if [ -f "$src/assistant.php" ]; then
  files=(assistant.php "${files[@]}")
fi
if [ -f "$src/browse.php" ]; then
  files=(browse.php robots.txt "${files[@]}")
fi
for asset in "$src"/assets/*; do
  files+=("assets/${asset##*/}")
done
files+=(index.html)
for site_file in "${files[@]}"; do
  test -f "$src/$site_file"
  if [ -e "$web/$site_file" ]; then
    mkdir -p "$work/backup/$(dirname "$site_file")"
    cp -p "$web/$site_file" "$work/backup/$site_file"
  fi
done
mkdir -p -m 755 "$web/checkout" "$web/assets"
printf 'Резервная копия: %s\n' "$work/backup"
for site_file in "${files[@]}"; do
  destination="$web/$site_file"
  if [[ "$site_file" == *.php ]]; then
    staged=$(mktemp "$(dirname "$destination")/.deploy.XXXXXXXX.php")
  else
    staged=$(mktemp "$destination.deploy.XXXXXXXX")
  fi
  install -m 644 "$src/$site_file" "$staged"
  mv -f -- "$staged" "$destination"
done
if ! curl -fsS --max-time 15 'https://yukassagent.ru/checkout/' -o "$work/login.html" \
  || ! grep -q 'Вход оператора' "$work/login.html"; then
  printf 'Форма входа не найдена. Резервная копия: %s\n' "$work/backup" >&2
  exit 1
fi
printf 'Форма входа работает. Резервная копия: %s\n' "$work/backup"
if [ -f "$src/browse.php" ]; then
  if ! curl -fsS --max-time 15 'https://yukassagent.ru/browse.php?product=dress' -o "$work/product.html" \
    || ! grep -Fq '<h1>Платье Nuit</h1>' "$work/product.html" \
    || ! curl -fsS --max-time 15 'https://yukassagent.ru/browse.php?sitemap=1' -o "$work/sitemap.xml" \
    || ! grep -Fq 'sitemaps.org/schemas/sitemap/0.9' "$work/sitemap.xml"; then
    printf '%s\n' 'Не прошла проверка карточки или карты сайта.' >&2
    exit 1
  fi
  printf '%s\n' 'Прямая карточка товара и карта сайта доступны.'
fi
if [ -f "$src/assistant.php" ]; then
  curl -fsS --max-time 15 "https://yukassagent.ru/?build=$revision" -o "$work/home.html"
  if ! cmp -s "$src/index.html" "$work/home.html"; then
    printf 'Публичная главная страница пока отличается от сборки %s.\n' "$revision" >&2
    exit 1
  fi
  printf 'Главная страница обновлена: %s\n' "$revision"
  if [ -s "$assistant_key_file" ]; then
    model_status=$(curl -sS --max-time 18 -o "$work/model-check.json" -w '%{http_code}' \
      -H 'Origin: https://yukassagent.ru' -H 'Content-Type: application/json' \
      --data '{"query":"А какие варианты есть?","dialogue":{"card":"coat-belt","previous":"Нужно белого цвета","filters":{"category":"outerwear","color":"Белый"}}}' 'https://yukassagent.ru/assistant.php')
    interpretation=$("$php" -r '$reply=json_decode(file_get_contents($argv[1]), true); echo $reply["intent"] ?? $reply["interpretation"] ?? "unavailable";' "$work/model-check.json")
    printf 'Проверка диалога GigaChat через сайт: HTTP %s · %s\n' "$model_status" "$interpretation"
  fi
fi
if [[ -n "$mode" ]]; then
  if [[ "$mode" == --issued-mcp-return ]]; then
    mv -fT -- "$work/test-api-key" "$mcp_private/test-api-key"
    if [ -s "$work/test-receipt.json" ]; then
      mv -fT -- "$work/test-receipt.json" "$mcp_private/test-receipt.json"
      printf '%s\n' 'Настройки тестового чека сохранены.'
    fi
  fi
  mv -f -- "$work/mcp-runtime.json" "$mcp_private/mcp-runtime.json"
  if [ -n "$issued_shop" ]; then
    mv -f -- "$work/issued-shop" "$private/issued-shop"
    if [[ "$mode" == --issued-mcp-return ]]; then
      printf 'Магазин %s: создание тестовых платежей через API, сверка через MCP.\n' "$issued_shop"
    else
      printf 'Новые тестовые заказы используют MCP магазина %s. Проверьте один заказ в его кабинете.\n' "$issued_shop"
    fi
  elif [[ "$mode" == --mcp-return ]]; then
    printf '%s\n' 'Новые тестовые заказы возвращаются в Bellezza. Статус сверяется через MCP.'
  else
    printf '%s\n' 'MCP включён для новых тестовых заказов. Вход оператора и подтверждение 10 ₽ обязательны.'
  fi
fi
