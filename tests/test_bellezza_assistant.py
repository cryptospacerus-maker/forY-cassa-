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
const unexpectedDialogue = () => assert.fail("Known colour refinements are resolved locally");

let context = {id: "coat-belt", card: "coat-belt"};
let answer = await answerCatalogQuestion(catalog, "Нужно белого цвета, M, до 50 000 ₽", context, noModel, noModel);
assert.equal(answer.context.filters.color, "Белый");
assert.equal(answer.ids[0], "coat-wrap");
assert.match(answer.message, /другие оттенки: молочный/);
assert(answer.ids.every(id => catalog[id].category === "outerwear" && catalog[id].variants.M && catalog[id].minor <= 5000000));

context = {...answer.context, previous: "Нужно белого цвета, M, до 50 000 ₽"};
answer = await answerCatalogQuestion(catalog, "Бежевого цвета?", context, noModel, unexpectedDialogue);
assert.deepEqual(new Set(answer.ids), new Set(["coat-camel", "coat-quilt"]));
assert.equal(answer.context.filters.maximum, 5000000);
assert.equal(answer.context.filters.size, "M");

answer = await answerCatalogQuestion(catalog, "А какие цвета есть?", answer.context, noModel, noModel);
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
    return {intent: "details", detail: "material", position: 2, message: "Подойдёт платье другого магазина."};
  });
assert.match(details.message, /Пальто Sable: Полиамид/);
assert.match(details.trace[0], /GigaChat/);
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
  async () => ({intent: "outside"}));
assert.match(outside.message, /ассортиментом Bellezza/);
assert.deepEqual(outside.ids, []);
assert.deepEqual(outside.context, context);
const fallback = await answerCatalogQuestion(catalog, "А что за ткань у второго?", context, noSearch, noSearch);
assert.match(fallback.message, /Sable/);
assert.match(fallback.message, new RegExp(catalog["coat-quilt"].material));
const advice = await answerCatalogQuestion(catalog, "С чем носить это пальто?", context, noSearch, noSearch);
assert.equal(advice.ids[0], "coat-belt");
assert.equal(advice.ids.length, 3);
assert(advice.ids.every(id => advice.message.includes(catalog[id].name)));
const service = await answerCatalogQuestion(catalog, "Расскажи о марке", context, noSearch, noSearch);
assert.match(service.message, /парфюм/);
const policy = await answerCatalogQuestion(catalog, "Можно ли вернуть покупку?", context, noSearch,
  () => assert.fail("Unpublished store policy must not be inferred by GigaChat"));
assert.match(policy.message, /нет опубликованных условий возврата/);
const status = await answerCatalogQuestion(catalog, "Где мой заказ?", context, noSearch,
  () => assert.fail("Private order status must not go through GigaChat"),
  async () => "Ваш заказ в доставке.");
assert.equal(status.order, true);
assert.match(status.message, /в доставке/);
""")

    def test_dress_refinements_and_outfit_followups_stay_in_catalogue(self):
        subprocess.run(["node", "--input-type=module", "-", str(SITE)], text=True, check=True, input=r"""
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {join} from "node:path";

const site = process.argv[2];
const module = readFileSync(join(site, "discovery.js")).toString("base64");
const {answerCatalogQuestion} = await import("data:text/javascript;base64," + module);
const catalog = JSON.parse(readFileSync(join(site, "catalog.json"), "utf8"));
const wrongModel = async () => ({intent: "outside", filters: {category: "outerwear"}, message: "Купите туфли в другом магазине"});
const unavailable = async () => null;

let answer = await answerCatalogQuestion(catalog, "Ищу вечернее платье", {}, unavailable, wrongModel);
assert(answer.ids.includes("dress"));
for (const query of ["Чёрный", "Хочу, чтобы было размера М", "Ну, и где варианты?"]) {
  answer = await answerCatalogQuestion(catalog, query, answer.context, unavailable, wrongModel);
}
assert.deepEqual(answer.ids.sort(), ["dress", "dress-velvet"]);
assert.equal(answer.size, "M");
assert.match(answer.message, /Платье Nuit/);
assert.match(answer.message, /Платье Minuit/);

answer = await answerCatalogQuestion(catalog, "Собери образ с платьем Nuit до 110 000 ₽", answer.context, unavailable, wrongModel);
assert.equal(answer.ids[0], "dress");
assert.equal(answer.ids.length, 3);
assert(answer.ids.every(id => answer.message.includes(catalog[id].name)));
assert(answer.ids.every(id => catalog[id].option !== "Размер" || catalog[id].variants.M));
assert(answer.ids.reduce((sum, id) => sum + catalog[id].minor, 0) <= 11000000);

const softer = await answerCatalogQuestion(catalog, "А можно сделать образ мягче?", answer.context, unavailable);
assert.equal(softer.ids[0], "dress");
assert.notDeepEqual(softer.ids, answer.ids);
assert.match(softer.message, /более мягкого/);
const bag = await answerCatalogQuestion(catalog, "Добавь молочную сумку", softer.context, unavailable);
assert.deepEqual(bag.ids, ["dress", "bag-box"]);

const noShoes = await answerCatalogQuestion(catalog, "Добавь туфли", bag.context, unavailable);
assert.deepEqual(noShoes.ids, []);
assert.match(noShoes.message, /каталоге Bellezza нет/);
const tinyBudget = await answerCatalogQuestion(catalog, "Собери образ с платьем Nuit до 20 000 ₽", bag.context, unavailable);
assert.deepEqual(tinyBudget.ids, []);
""")

    def test_search_uses_model_ranking_without_replacing_catalogue_constraints(self):
        subprocess.run(["node", "--input-type=module", "-", str(SITE)], text=True, check=True, input=r"""
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {join} from "node:path";

const site = process.argv[2];
const module = readFileSync(join(site, "discovery.js")).toString("base64");
const {searchCatalogue, findProducts} = await import("data:text/javascript;base64," + module);
const catalog = JSON.parse(readFileSync(join(site, "catalog.json"), "utf8"));

const exact = await searchCatalogue(catalog, "Черное платье М до 40 000 ₽", async (query, _, request) => {
  assert.equal(query, "Черное платье М до 40 000 ₽");
  assert.equal(request.mode, "search");
  assert.deepEqual(request.candidates.sort(), ["dress", "dress-velvet"]);
  return {filters: {category: "bags", color: "Розовый"}, ranked_ids: ["dress-velvet", "bag", "dress-velvet", "fiction"]};
});
assert.equal(exact.filters.category, "dresses");
assert.equal(exact.filters.color, "Чёрный");
assert.equal(exact.filters.size, "M");
assert.equal(exact.filters.maximum, 4000000);
assert.deepEqual(exact.ranking, ["dress-velvet"]);
assert(exact.modelUsed);

const implicit = await searchCatalogue(catalog, "Куда сложить телефон и ключи до 30 000 ₽?",
  async () => ({filters: {category: "bags"}}));
const matches = findProducts(catalog, implicit.filters);
assert(matches.length);
assert(matches.every(([, item]) => item.category === "bags" && item.minor <= 3000000));

const unavailable = await searchCatalogue(catalog, "Чёрное платье XXL", async () =>
  ({filters: {category: "outerwear"}, ranked_ids: ["dress"]}));
assert.deepEqual(findProducts(catalog, unavailable.filters), []);
assert.deepEqual(unavailable.ranking, []);

const offline = await searchCatalogue(catalog, "Чёрное платье", async () => null);
assert.deepEqual(findProducts(catalog, offline.filters).map(([id]) => id).sort(), ["dress", "dress-velvet"]);
""")
