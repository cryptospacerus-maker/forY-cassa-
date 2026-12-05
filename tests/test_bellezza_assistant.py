import shutil
import subprocess
from pathlib import Path
import unittest


SITE = Path(__file__).resolve().parents[1] / "pilot/yookassa-mcp-lab/site"


@unittest.skipUnless(shutil.which("node"), "Node.js is required for the storefront assistant")
class CatalogueAssistantTests(unittest.TestCase):
    def test_follow_up_and_product_answer_use_verified_catalogue(self):
        subprocess.run(["node", "--input-type=module", "-", str(SITE)], text=True, check=True, input=r"""
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

const site = process.argv[2];
const module = readFileSync(join(site, "discovery.js")).toString("base64");
const {answerCatalogQuestion, findProducts, resolveCatalogQuery} = await import("data:text/javascript;base64," + module);
const catalog = JSON.parse(readFileSync(join(site, "catalog.json"), "utf8"));
const categories = {};
const lines = {};
for (const [sku, product] of Object.entries(catalog)) {
  categories[product.category] = (categories[product.category] || 0) + 1;
  lines[product.line] = (lines[product.line] || 0) + 1;
  assert(product.frames.includes("model"));
  assert(product.frames.length >= 2);
  for (const frame of product.frames) assert(existsSync(join(site, "assets", `${sku}-${frame}.webp`)));
}
assert.equal(Object.keys(categories).length, 7);
assert(Object.values(categories).every(count => count >= 10));
assert(Object.values(lines).every(count => count >= 10));
const unexpectedModel = () => assert.fail("An explicit request does not need GigaChat");

const wool = await resolveCatalogQuery(catalog, "Пиджак из шерсти", {}, undefined, unexpectedModel);
assert.equal(wool.filters.material, "Шерсть");
const woolJackets = findProducts(catalog, wool.filters);
assert(woolJackets.length >= 3);
assert(woolJackets.every(([, item]) => item.category === "jackets" && /шерст/i.test(item.material)));
const withoutWool = await resolveCatalogQuery(catalog, "Жакет без шерсти", {}, undefined, unexpectedModel);
assert(findProducts(catalog, withoutWool.filters).every(([, item]) => !/шерст/i.test(item.material)));
const implicit = await resolveCatalogQuery(catalog, "Куда положить телефон и ключи, бюджет до 30 000", {}, undefined,
  async () => ({category: "bags", maximum: 99999999}));
assert(implicit.modelUsed);
assert(findProducts(catalog, implicit.filters).every(([, item]) => item.category === "bags" && item.minor <= 3000000));

const found = await answerCatalogQuestion(catalog, "чёрное платье миди L до 40 000 ₽", {}, unexpectedModel);
assert.deepEqual(found.ids, ["dress"]);
assert.equal(found.size, "L");
assert.deepEqual(found.trace.map(line => line.split(" — ")[0]), ["Игорёк", "Тёма", "Андрюха", "Ксю"]);

const followUp = await answerCatalogQuestion(catalog, "А M?", found.context, unexpectedModel);
assert.deepEqual(followUp.ids, ["dress"]);
assert.equal(followUp.size, "M");
assert.equal(followUp.context.filters.maximum, 4000000);

const details = await answerCatalogQuestion(catalog, "Из чего сделано платье Nuit?", {}, unexpectedModel);
assert.match(details.message, /Шёлковый сатин/);
assert.match(details.message, /37\s900/);

const checkout = await answerCatalogQuestion(catalog, "Как оплатить?", {}, unexpectedModel);
assert.match(checkout.message, /корзину/);
assert.deepEqual(checkout.ids, []);

const model = async () => ({category: "dresses", maximum: 9999999, size: "S", arbitrary: "value"});
const fuzzy = await answerCatalogQuestion(catalog, "женственный образ L до 40 000", {}, model);
assert.equal(fuzzy.ids[0], "dress");
assert(fuzzy.ids.every(id => catalog[id].minor <= 4000000 && catalog[id].variants.L));
assert.equal(fuzzy.size, "L");
assert.match(fuzzy.trace[0], /GigaChat/);
const tooExpensive = await answerCatalogQuestion(catalog, "женственный образ L до 10 000", {}, model);
assert.deepEqual(tooExpensive.ids, []);
const wrongCut = await answerCatalogQuestion(catalog, "женственный образ мини L до 20 000", {}, model);
assert.deepEqual(wrongCut.ids, []);
""")

    def test_coat_dialogue_respects_colour_changes_and_offers_verified_alternatives(self):
        subprocess.run(["node", "--input-type=module", "-", str(SITE)], text=True, check=True, input=r"""
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {join} from "node:path";

const site = process.argv[2];
const module = readFileSync(join(site, "discovery.js")).toString("base64");
const {answerCatalogQuestion} = await import("data:text/javascript;base64," + module);
const catalog = JSON.parse(readFileSync(join(site, "catalog.json"), "utf8"));
const noModel = async () => null;

let context = {id: "coat-belt", card: "coat-belt"};
let answer = await answerCatalogQuestion(catalog, "Нужно белого цвета, M, до 50 000 ₽", context, noModel, noModel);
assert.equal(answer.context.filters.color, "Белый");
assert.equal(answer.ids[0], "coat-wrap");
assert.match(answer.message, /другие оттенки: молочный/);
assert(answer.ids.every(id => catalog[id].category === "outerwear" && catalog[id].variants.M && catalog[id].minor <= 5000000));

context = {...answer.context, previous: "Нужно белого цвета, M, до 50 000 ₽"};
answer = await answerCatalogQuestion(catalog, "Бежевого цвета?", context, noModel, async (_query, dialogue) => {
  assert.equal(dialogue.card, "coat-belt");
  assert.equal(dialogue.previous, context.previous);
  assert.equal(dialogue.filters.color, "Белый");
  return {intent: "search", filters: {color: "Молочный", category: "dresses"}};
});
assert.deepEqual(new Set(answer.ids), new Set(["coat-camel", "coat-quilt"]));
assert.match(answer.trace[0], /GigaChat/);
assert.equal(answer.context.filters.maximum, 5000000);
assert.equal(answer.context.filters.size, "M");

answer = await answerCatalogQuestion(catalog, "А какие варианты есть?", answer.context, noModel, noModel);
assert.equal(answer.ids.length, 3);
assert.equal(new Set(answer.ids.map(id => catalog[id].color)).size, 3);
assert(answer.ids.every(id => catalog[id].category === "outerwear" && catalog[id].variants.M && catalog[id].minor <= 5000000));
assert.equal(answer.context.filters.color, undefined);

const indirect = await answerCatalogQuestion(catalog, "Хочу оттенок, который напоминает какао", {card: "coat-belt"}, noModel,
  async () => ({intent: "search", filters: {color: "Коричневый"}}));
assert.deepEqual(indirect.ids, ["coat-suede"]);
const details = await answerCatalogQuestion(catalog, "А что за ткань?", {card: "coat-belt"}, noModel,
  async () => ({intent: "details", detail: "material"}));
assert.deepEqual(details.ids, ["coat-belt"]);
assert.match(details.message, /Шерсть/);
""")

    def test_model_leads_dialogue_using_only_verified_items(self):
        subprocess.run(["node", "--input-type=module", "-", str(SITE)], text=True, check=True, input=r"""
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {join} from "node:path";

const site = process.argv[2];
const module = readFileSync(join(site, "discovery.js")).toString("base64");
const {answerCatalogQuestion} = await import("data:text/javascript;base64," + module);
const catalog = JSON.parse(readFileSync(join(site, "catalog.json"), "utf8"));
const noSearch = async () => null;
const variants = await answerCatalogQuestion(catalog, "Хочу бежевое пальто M до 50 000 ₽", {card: "coat-belt"},
  noSearch, async () => ({intent: "search"}));
assert.deepEqual(variants.context.shown, ["coat-camel", "coat-quilt"]);
const history = [{role: "user", content: "Покажи бежевые пальто"}, {role: "assistant", content: "Есть Dune и Sable."}];
const context = {...variants.context, recent: history};
const details = await answerCatalogQuestion(catalog, "Из чего сделано второе?", context, noSearch,
  async (_query, state) => {
    assert.deepEqual(state.recent, history);
    assert.deepEqual(state.shown, ["coat-camel", "coat-quilt"]);
    return {intent: "details", detail: "material", position: 2};
  }, async (_query, facts, mode) => {
    assert.equal(mode, "compose");
    assert.deepEqual(facts.products, ["coat-quilt"]);
    assert.equal(facts.outcome, "details");
    return {message: "Второй вариант — Sable. Материал по каталогу — полиамид."};
  });
assert.match(details.message, /Второй вариант/);
assert.match(details.trace.at(-1), /GigaChat/);
assert.equal(details.context.filters.maximum, 5000000);
assert.deepEqual(details.context.shown, variants.context.shown);
const compare = await answerCatalogQuestion(catalog, "Как эти два отличаются?", context, noSearch,
  async () => ({intent: "compare", position: 2, second_position: 1}));
assert.deepEqual(compare.ids, ["coat-quilt", "coat-camel"]);
const selected = await answerCatalogQuestion(catalog, "Тогда возьму первый", context, noSearch,
  async () => ({intent: "select", position: 1}));
assert.equal(selected.checkout, "coat-camel");
assert.equal(selected.size, "M");
const unavailable = await answerCatalogQuestion(catalog, "Тогда возьму третий", context, noSearch,
  async () => ({intent: "select", position: 3}));
assert.equal(unavailable.checkout, null);
assert.deepEqual(unavailable.ids, []);
const outside = await answerCatalogQuestion(catalog, "Расскажи о квантовом компьютере", context, noSearch,
  async () => ({intent: "outside"}), () => assert.fail("Out-of-scope requests never reach composition"));
assert.match(outside.message, /ассортиментом Bellezza/);
assert.deepEqual(outside.ids, []);
assert.deepEqual(outside.context, context);
const fallback = await answerCatalogQuestion(catalog, "А что за ткань у второго?", context, noSearch, noSearch);
assert.match(fallback.message, /Sable/);
assert.match(fallback.message, new RegExp(catalog["coat-quilt"].material));
const advice = await answerCatalogQuestion(catalog, "С чем носить это пальто?", context, noSearch,
  async () => ({intent: "advice", filters: {category: "bags"}}),
  async (_query, facts) => {
    assert.equal(facts.outcome, "advice");
    assert.equal(facts.card, "coat-belt");
    assert(facts.products.every(id => catalog[id].category === "bags"));
    return {message: "Попробуйте сумку простой формы, чтобы сохранить акцент на пальто."};
  });
assert.match(advice.message, /акцент на пальто/);
const service = await answerCatalogQuestion(catalog, "Расскажи о марке", context, noSearch, noSearch,
  async (_query, facts) => {
    assert.equal(facts.outcome, "service");
    return {message: "Bellezza выпускает одежду, сумки и парфюм."};
  });
assert.match(service.message, /парфюм/);
const policy = await answerCatalogQuestion(catalog, "Можно ли вернуть покупку?", context, noSearch,
  () => assert.fail("Unpublished store policy must not be inferred by GigaChat"),
  () => assert.fail("Unpublished store policy must not be generated by GigaChat"));
assert.match(policy.message, /нет опубликованных условий возврата/);
const status = await answerCatalogQuestion(catalog, "Где мой заказ?", context, noSearch,
  () => assert.fail("Private order status must not go through GigaChat"), noSearch,
  async () => "Ваш заказ в доставке.");
assert.equal(status.order, true);
assert.match(status.message, /в доставке/);
""")
