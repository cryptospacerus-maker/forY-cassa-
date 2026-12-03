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
import { readFileSync } from "node:fs";
import { join } from "node:path";

const site = process.argv[2];
const module = readFileSync(join(site, "discovery.js")).toString("base64");
const {answerCatalogQuestion} = await import("data:text/javascript;base64," + module);
const catalog = JSON.parse(readFileSync(join(site, "catalog.json"), "utf8"));
const unexpectedModel = () => assert.fail("An explicit request does not need GigaChat");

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
assert.deepEqual(fuzzy.ids, ["dress"]);
assert.equal(fuzzy.size, "L");
assert.match(fuzzy.trace[0], /GigaChat/);
const tooExpensive = await answerCatalogQuestion(catalog, "женственный образ L до 10 000", {}, model);
assert.deepEqual(tooExpensive.ids, []);
const wrongCut = await answerCatalogQuestion(catalog, "женственный образ мини L до 40 000", {}, model);
assert.deepEqual(wrongCut.ids, []);
""")
