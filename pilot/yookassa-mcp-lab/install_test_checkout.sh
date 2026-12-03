#!/usr/bin/env bash
# Install the pinned Bellezza test checkout on Reg.ru.
set -e
if [[ $# != 2 || ! -x "$1" || ! "$2" =~ ^[0-9a-f]{40}$ ]]; then
  printf '%s\n' 'Передай путь к PHP и полный SHA версии Bellezza.'
  exit 2
fi
php=$1
revision=$2
umask 077
web="$HOME/www/yukassagent.ru"
private="$HOME/.bellezza-checkout"
work=$(mktemp -d "$HOME/bellezza-install.XXXXXXXX")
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
if [ -f "$src/assistant.php" ]; then
  "$php" -l "$src/assistant.php"
fi
if [ ! -e "$private/config.json" ]; then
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
' "$private/config.json"

unset shop key operator_password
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
if [ -f "$src/discovery.js" ]; then
  files=(discovery.js "${files[@]}")
fi
if [ -f "$src/assistant.php" ]; then
  files=(assistant.php "${files[@]}")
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
trap 'if [ -n "${staged-}" ]; then rm -f -- "$staged"; fi' EXIT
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
      --data '{"query":"женственный образ для вечера"}' 'https://yukassagent.ru/assistant.php')
    printf 'Проверка GigaChat через сайт: HTTP %s\n' "$model_status"
  fi
fi
