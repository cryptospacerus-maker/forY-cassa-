from dataclasses import replace
import unittest

from docs.hackathon.rehearsal.bellezza_b2 import (
    B2_REPLY,
    PROMPT,
    Rehearsal,
    load_variants,
    model_sku,
    replay,
)


class BellezzaB2Test(unittest.TestCase):
    def setUp(self):
        self.catalog = load_variants()
        self.rehearsal = Rehearsal(lambda: self.catalog, replay)

    def test_recorded_bad_output_waits_for_explicit_size_and_runs_four_roles(self):
        rehearsal = self.rehearsal
        self.assertIsNone(model_sku(B2_REPLY))
        self.assertEqual(rehearsal.say(PROMPT), ("clarify", "Какой размер вам нужен — M или L?"))
        self.assertIsNone(rehearsal.offer)
        self.assertEqual(rehearsal.confirm("missing")[0], "no_offer")
        self.assertEqual(rehearsal.say("Тогда M")[0], "offer")
        offer = rehearsal.offer
        self.assertEqual((offer.variant.sku, offer.variant.amount_minor, offer.variant.currency),
                         ("dress-nuit-black-m", 1000, "RUB"))
        self.assertIsNone(rehearsal.confirmed)
        self.assertEqual(rehearsal.confirm(offer.id)[0], "confirmed")
        trace = rehearsal.trace.copy()
        self.assertEqual(rehearsal.confirm(offer.id)[0], "confirmed")
        self.assertEqual(rehearsal.trace, trace)
        self.assertEqual(set(role for role, _ in trace), {"Игорёк", "Ксю", "Тёма", "Андрюха"})
        self.assertEqual(trace[-1][0], "Андрюха")

    def test_valid_model_sku_without_selected_size_does_not_skip_clarification(self):
        rehearsal = Rehearsal(
            load_variants, lambda _: '{"decision":"select","sku":"dress-nuit-black-m"}'
        )
        self.assertEqual(rehearsal.say(PROMPT)[0], "clarify")
        self.assertIsNone(rehearsal.offer)

    def test_full_request_matches_the_requested_size(self):
        self.assertEqual(
            self.rehearsal.say("Хочу платье нюд чёрного цвета, размер L.")[0], "offer"
        )
        self.assertEqual(self.rehearsal.offer.variant.sku, "dress-nuit-black-l")

    def test_inactive_size_and_unsupported_color_require_a_new_choice(self):
        self.assertEqual(self.rehearsal.say("Хочу чёрное платье Nuit, XS.")[0], "clarify")
        self.assertIsNone(self.rehearsal.offer)
        self.assertEqual(self.rehearsal.say("Хочу бордовое платье Nuit L")[0], "no_match")
        self.assertIsNone(self.rehearsal.offer)

    def test_catalogue_is_rechecked_when_customer_confirms(self):
        self.rehearsal.say(PROMPT)
        self.rehearsal.say("M")
        old = self.rehearsal.offer
        self.catalog = [replace(v, amount_minor=1100) for v in self.catalog]
        self.assertEqual(self.rehearsal.confirm(old.id)[0], "changed")
        self.assertIsNone(self.rehearsal.confirmed)
        self.assertEqual(self.rehearsal.say("M")[0], "offer")
        self.assertEqual(self.rehearsal.offer.variant.amount_minor, 1100)
        self.assertEqual(self.rehearsal.confirm(old.id)[0], "no_offer")
        self.assertEqual(self.rehearsal.confirm(self.rehearsal.offer.id)[0], "confirmed")
