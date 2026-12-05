"""Local B2 rehearsal. Reads a test catalogue and replays model responses."""

import argparse
from collections.abc import Callable
from dataclasses import dataclass
import json
from pathlib import Path
import re
from uuid import uuid4

CATALOG = Path(__file__).with_name("bellezza.demo.json")
PRODUCT_ID = "dress-nuit"
PROMPT = "Хочу платье Nuit"
# The B2 output archived in #44. Neither the invented SKU nor the prose is trusted.
B2_REPLY = (
    '```json\n{"decision":"select","sku":"dress-nuit-black"}\n```\n\n'
    "Обратите внимание, что в наличии есть платья размера M и L. "
    "Если вам важен именно размер, уточните его."
)
ModelReply = Callable[[str], str]
SIZE_REPLY = re.compile(r"(?:тогда\s+|размер\s+)?(XS|S|M|L|XL)[.!]?", re.I)
FULL_REQUEST = re.compile(
    r"хочу платье (?:nuit|нюд) ч[её]рного цвета,? размер (XS|S|M|L|XL)[.!]?", re.I
)
SHORT_REQUEST = re.compile(r"хочу ч[её]рное платье nuit,? (XS|S|M|L|XL)[.!]?", re.I)



@dataclass(frozen=True)
class Variant:
    sku: str
    size: str
    amount_minor: int
    currency: str
    name: str = "Платье Nuit"
    color: str = "Чёрный"
    catalog_price_minor: int | None = None

    @property
    def price(self) -> str:
        rubles, kopecks = divmod(self.amount_minor, 100)
        return f"{rubles},{kopecks:02d} ₽"


@dataclass(frozen=True)
class Offer:
    id: str
    variant: Variant


@dataclass(frozen=True)
class Invoice:
    id: str
    offer: Offer
    status: str = "pending"
    url: str | None = None


def load_variants() -> list[Variant]:
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    return [
        Variant(row["sku"], row["option_value"], row["amount_minor"], row["currency"])
        for row in catalog
        if row["product_id"] == PRODUCT_ID and row["active"]
    ]


STOREFRONT_CATALOG = CATALOG.parents[3] / "pilot/yookassa-mcp-lab/site/catalog.json"


def storefront_variant(selection: str) -> Variant | None:
    product_id, separator, option = selection.partition("/")
    if not separator:
        return None
    catalog = json.loads(STOREFRONT_CATALOG.read_text(encoding="utf-8"))
    product = catalog.get(product_id)
    if not product or option not in product["variants"]:
        return None
    # The test merchant always charges the agreed test amount. Product prices
    # are used for discovery and never substituted for this amount.
    return Variant(selection, product["variants"][option], 1000, "RUB",
                   product["name"], product["color"], product["minor"])


def replay(message: str) -> str:
    if message.casefold().strip().rstrip(".") == PROMPT.casefold():
        return B2_REPLY
    match = FULL_REQUEST.fullmatch(message) or SHORT_REQUEST.fullmatch(message)
    if match and match.group(1).upper() in {"M", "L"}:
        sku = f"dress-nuit-black-{match.group(1).lower()}"
        return json.dumps({"decision": "select", "sku": sku})
    return json.dumps({"decision": "no_match", "sku": None})


def model_sku(reply: str) -> str | None:
    fence = re.fullmatch(r"```json\s*\n(.*?)\n```", reply.strip(), re.DOTALL)
    try:
        payload = json.loads(fence.group(1) if fence else reply)
    except ValueError:
        return None
    if not isinstance(payload, dict) or payload.get("decision") != "select":
        return None
    sku = payload.get("sku")
    return sku if isinstance(sku, str) else None


def analyze(message: str, reply: str) -> tuple[str | None, str | None]:
    """Igoryok returns the requested size and the model's proposed SKU."""
    match = FULL_REQUEST.fullmatch(message) or SHORT_REQUEST.fullmatch(message)
    return (match.group(1).upper() if match else None, model_sku(reply))


def select_variant(variants: list[Variant], size: str) -> Variant | None:
    """Tyoma looks up the explicitly requested size in the active catalogue."""
    return next((variant for variant in variants if variant.size == size), None)


def verify_offer(offer: Offer, variants: list[Variant]) -> bool:
    """Andryukha compares the exact confirmed offer to the current catalogue."""
    return offer.variant == select_variant(variants, offer.variant.size)


class Rehearsal:
    def __init__(self, catalog: Callable[[], list[Variant]], model: ModelReply):
        self.catalog = catalog
        self.model = model
        self.waiting_for_size = False
        self.offer: Offer | None = None
        self.confirmed: Offer | None = None
        self.trace: list[tuple[str, str]] = []

    def say(self, message: str) -> tuple[str, str]:
        message = message.strip()
        followup = SIZE_REPLY.fullmatch(message) if self.waiting_for_size or self.offer else None
        request = message.casefold().rstrip(".") == PROMPT.casefold()
        request = request or FULL_REQUEST.fullmatch(message) or SHORT_REQUEST.fullmatch(message)
        self.offer = self.confirmed = None
        self.waiting_for_size = False
        variants = self.catalog()
        if followup:
            size, sku = followup.group(1).upper(), None
        elif request:
            size, sku = analyze(message, self.model(message))
        else:
            self.trace.append(("Игорёк", "Запрос вне набора репетиции B2"))
            return self._respond("no_match", "Для репетиции попробуйте «Хочу платье Nuit».")
        self.trace.append(("Игорёк", f"Размер {size}" if size else "Нужен размер"))
        if size is None:
            return self._ask_size(variants, "")
        variant = select_variant(variants, size)
        if variant is None:
            return self._ask_size(variants, f"Размер {size} недоступен. ")
        if sku is not None and sku != variant.sku:
            return self._ask_size(variants, "Проверьте размер. ")
        self.trace.append(("Тёма", f"{variant.sku} · {variant.price}"))
        self.offer = Offer(uuid4().hex, variant)
        return self._respond("offer", f"Платье Nuit, чёрное, {size}. Тестовая сумма {variant.price}.")

    def prepare_product(self, selection: str) -> tuple[str, str]:
        self.offer = self.confirmed = None
        self.waiting_for_size = False
        variant = storefront_variant(selection)
        if variant is None:
            return self._respond("no_match", "Выбранный вариант недоступен. Проверьте карточку товара.")
        self.trace.append(("Игорёк", f"Выбрана позиция {variant.sku}"))
        self.trace.append(("Тёма", f"{variant.name} · {variant.size} · {variant.price}"))
        self.offer = Offer(uuid4().hex, variant)
        return self._respond("offer", (
            f"{variant.name} · {variant.color} · {variant.size}. Тестовая сумма {variant.price}."
        ))

    def confirm(self, offer_id: str) -> tuple[str, str]:
        if self.confirmed and self.confirmed.id == offer_id:
            return "confirmed", "Это предложение уже подтверждено."
        if self.offer is None or self.offer.id != offer_id:
            return self._respond("no_offer", "Сначала выберите и проверьте актуальный вариант.")
        self.trace.append(("Ксю", "Покупатель подтвердил предложение"))
        variant = self.offer.variant
        valid = (variant == storefront_variant(variant.sku)
                 if "/" in variant.sku else verify_offer(self.offer, self.catalog()))
        if not valid:
            self.offer = None
            self.waiting_for_size = True
            self.trace.append(("Андрюха", "Предложение изменилось"))
            return self._respond("changed", "Цена или наличие изменились. Выберите вариант ещё раз.")
        self.confirmed = self.offer
        self.trace.append(("Андрюха", "SKU, размер, цена и валюта совпадают"))
        return "confirmed", "Предложение подтверждено и проверено."

    def _ask_size(self, variants: list[Variant], prefix: str) -> tuple[str, str]:
        if not variants:
            return self._respond("no_match", "Платье Nuit сейчас недоступно.")
        self.waiting_for_size = True
        sizes = " или ".join(variant.size for variant in variants)
        return self._respond("clarify", f"{prefix}Какой размер вам нужен — {sizes}?")

    def _respond(self, status: str, text: str) -> tuple[str, str]:
        self.trace.append(("Ксю", text))
        return status, text


def interactive(rehearsal: Rehearsal) -> None:
    print("Введите «Хочу платье Nuit», затем «Тогда M» и «Подтвердить».")
    while True:
        try:
            message = input("Покупатель — ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if not message or message.casefold() == "выход":
            return
        start = len(rehearsal.trace)
        if message.casefold() == "подтвердить":
            _, response = rehearsal.confirm(rehearsal.offer.id if rehearsal.offer else "")
        else:
            _, response = rehearsal.say(message)
        print(response)
        for role, result in rehearsal.trace[start:]:
            print(f"  {role} — {result}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interactive", action="store_true", help="вводить реплики вручную")
    args = parser.parse_args()
    rehearsal = Rehearsal(load_variants, replay)
    print("Репетиция Bellezza B2 · сохранённый ответ модели · локальный каталог")
    if args.interactive:
        interactive(rehearsal)
        return
    for message in (PROMPT, "Тогда M"):
        print(f"Покупатель — {message}")
        print(rehearsal.say(message)[1])
    offer = rehearsal.offer
    if offer is None or rehearsal.confirm(offer.id)[0] != "confirmed":
        raise SystemExit("B2 остановлен до подтверждения.")
    print("Покупатель подтвердил предложение.")
    for role, result in rehearsal.trace:
        print(f"{role} — {result}")
    print("Результат — проверенное предложение. Счёт отсутствует.")


if __name__ == "__main__":
    main()
