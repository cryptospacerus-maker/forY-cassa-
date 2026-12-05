<?php
declare(strict_types=1);

const BELLEZZA_URL = 'https://yukassagent.ru/';
$catalog = json_decode((string) file_get_contents(__DIR__ . '/catalog.json'), true, flags: JSON_THROW_ON_ERROR);
$collections = [
    'all' => 'Каталог', 'nuit' => 'Nuit', 'ligne' => 'Ligne', 'voile' => 'Voile',
    'atelier' => 'Atelier', 'rive' => 'Rive',
];

function escape(string $value): string
{
    return htmlspecialchars($value, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
}

function productLink(string $sku): string
{
    return 'browse.php?product=' . rawurlencode($sku);
}

function collectionLink(string $collection): string
{
    return 'browse.php?collection=' . rawurlencode($collection);
}

function cover(string $sku, array $product): string
{
    $angle = in_array('front', $product['frames'], true) ? 'front' : 'model';
    return 'assets/' . rawurlencode($sku) . '-' . $angle . '.webp?v=7';
}

function itemCard(string $sku, array $product): string
{
    $href = escape(productLink($sku));
    $image = escape(cover($sku, $product));
    $name = escape($product['name']);
    $price = escape(number_format($product['minor'] / 100, 0, ',', ' ') . ' ₽');
    return "<a class=\"product-card\" href=\"$href\"><div class=\"card-photo\"><img src=\"$image\" alt=\"\" loading=\"lazy\" width=\"700\" height=\"700\"></div>"
        . "<div class=\"product-content\"><h2>$name</h2><strong>$price</strong></div></a>";
}

if (($_GET['sitemap'] ?? '') === '1') {
    header('Content-Type: application/xml; charset=utf-8');
    echo '<?xml version="1.0" encoding="UTF-8"?>', "\n",
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">';
    $urls = ['', ...array_map('collectionLink', array_keys($collections)), ...array_map('productLink', array_keys($catalog))];
    foreach ($urls as $url) {
        echo '<url><loc>', escape(BELLEZZA_URL . $url), '</loc></url>';
    }
    echo '</urlset>';
    exit;
}

$sku = $_GET['product'] ?? null;
$collection = $_GET['collection'] ?? 'all';
if (($sku !== null && (!is_string($sku) || !isset($catalog[$sku])))
    || !is_string($collection) || !isset($collections[$collection])) {
    http_response_code(404);
    header('Content-Type: text/html; charset=utf-8');
    echo '<!doctype html><html lang="ru"><meta charset="utf-8"><title>Страница не найдена | Bellezza</title>'
        . '<main><h1>Страница не найдена</h1><a href="browse.php?collection=all">Открыть каталог</a></main>';
    exit;
}

if ($sku !== null) {
    $product = $catalog[$sku];
    $collection = $product['line'];
    $collectionName = escape($collections[$collection]);
    $title = $product['name'];
    $description = $product['description'] . ' ' . $product['material'];
    $route = 'piece/' . $sku;
    $canonical = BELLEZZA_URL . productLink($sku);
    $brandLink = escape(collectionLink($collection));
    $image = escape(cover($sku, $product));
    $name = escape($title);
    $price = escape(number_format($product['minor'] / 100, 0, ',', ' ') . ' ₽');
    $material = escape($product['material']);
    $descriptionHtml = escape($product['description']);
    $content = "<p><a href=\"$brandLink\">Коллекция $collectionName</a></p><div class=\"product-layout\">"
        . "<img src=\"$image\" alt=\"$name\" width=\"700\" height=\"700\">"
        . "<div><h1>$name</h1><p>$price</p><p>$descriptionHtml</p><p>$material</p></div></div>";
    $similar = array_filter($catalog, static fn(array $item, string $key) => $key !== $sku
        && $item['category'] === $product['category'], ARRAY_FILTER_USE_BOTH);
    $content .= '<h2>Похожие товары</h2><div class="product-grid">';
    foreach (array_slice($similar, 0, 4, true) as $key => $item) {
        $content .= itemCard($key, $item);
    }
    $content .= '</div>';
    $structuredData = [
        '@context' => 'https://schema.org', '@type' => 'Product',
        'url' => $canonical, 'name' => $title, 'description' => $description, 'sku' => $sku,
        'color' => $product['color'], 'brand' => ['@type' => 'Brand', 'name' => 'Bellezza'],
        'image' => array_map(static fn(string $angle) => BELLEZZA_URL . 'assets/' . $sku . '-' . $angle . '.webp', $product['frames']),
    ];
} else {
    $title = $collection === 'all' ? 'Каталог' : 'Коллекция ' . $collections[$collection];
    $description = $title . ' Bellezza — одежда, сумки и парфюм. Фотографии и характеристики товаров.';
    $route = $collection === 'all' ? 'catalog' : 'line/' . $collection;
    $canonical = BELLEZZA_URL . collectionLink($collection);
    $content = '<h1>' . escape($title) . '</h1><p>' . escape($description) . '</p><div class="product-grid">';
    $list = [];
    foreach ($catalog as $key => $item) {
        if ($collection === 'all' || $item['line'] === $collection) {
            $content .= itemCard($key, $item);
            $list[] = ['@type' => 'ListItem', 'position' => count($list) + 1, 'url' => BELLEZZA_URL . productLink($key)];
        }
    }
    $content .= '</div>';
    $structuredData = ['@context' => 'https://schema.org', '@type' => 'ItemList', 'itemListElement' => $list];
}

$layout = (string) file_get_contents(__DIR__ . '/index.html');
$canonicalHtml = escape($canonical);
$titleHtml = escape($title . ' | Bellezza');
$descHtml = escape($description);
$preview = $sku !== null ? escape(BELLEZZA_URL . cover($sku, $catalog[$sku])) : escape(BELLEZZA_URL . 'assets/hero.webp');
$data = json_encode($structuredData, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES | JSON_HEX_TAG | JSON_THROW_ON_ERROR);
$layout = preg_replace_callback('~<title>[^<]+</title>|<meta name="description"[^>]+>|<link rel="canonical"[^>]+>|<body>|<main>~',
    static function (array $tag) use ($canonicalHtml, $titleHtml, $descHtml, $preview, $data, $route, $content): string {
        return match (true) {
            str_starts_with($tag[0], '<title>') => '<title>' . $titleHtml . '</title>',
            str_starts_with($tag[0], '<meta') => '<meta name="description" content="' . $descHtml . '">',
            str_starts_with($tag[0], '<link') => '<link rel="canonical" href="' . $canonicalHtml . '">'
                . '<meta property="og:title" content="' . $titleHtml . '"><meta property="og:description" content="' . $descHtml . '">'
                . '<meta property="og:url" content="' . $canonicalHtml . '"><meta property="og:image" content="' . $preview . '">'
                . '<script type="application/ld+json">' . $data . '</script>',
            $tag[0] === '<body>' => '<body data-route="' . escape($route) . '">',
            default => '<section id="browse-static" class="shell content-view">' . $content . '</section><main>',
        };
    }, $layout);
header('Content-Type: text/html; charset=utf-8');
echo $layout;
