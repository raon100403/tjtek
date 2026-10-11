import unittest
from unittest.mock import patch

from tjtek.game import Game, PROTOCOL_VERSION


class BettingTests(unittest.TestCase):
    def game(self, count=2):
        game = Game()
        for seat in range(count):
            game.join(str(seat), object())
        game.start()
        return game

    def test_opening_and_bet_amounts(self):
        game = self.game()
        state = game.snapshot(0)
        self.assertEqual(state["protocol_version"], PROTOCOL_VERSION)
        self.assertFalse(state["showdown"])
        self.assertTrue(state["opening_restricted"])
        self.assertEqual(state["actions"]["half"], 5)
        self.assertEqual(game.actions_for(0)["half"], 5)
        self.assertIsNone(game.actions_for(0)["call"])
        self.assertIsNone(game.actions_for(0)["quarter"])
        game.act(0, "half")
        self.assertEqual(game.snapshot(1)["players"][0]["bet_history"], [
            {"kind": "half", "amount": 5, "round_total": 5}
        ])
        self.assertEqual(game.snapshot(1)["players"][0]["cards"], [])
        self.assertEqual(game.actions_for(1)["half"], 15)
        game.act(1, "half")
        self.assertEqual(game.snapshot(0)["players"][1]["bet_history"][-1]["amount"], 15)
        self.assertEqual(game.actions_for(0)["call"], 10)
        self.assertEqual(game.actions_for(0)["ddadang"], 30)
        self.assertEqual(game.actions_for(0)["quarter"], 20)
        self.assertEqual(game.actions_for(0)["half"], 30)

    def test_all_in_side_pot(self):
        game = self.game(3)
        cards = (["01-gwang", "03-gwang"], ["09-tti", "09-tti"], ["02-tti", "06-tti"])
        for seat, (hand, paid) in enumerate(zip(cards, (15, 30, 30))):
            player = game.players[seat]
            player.cards = hand
            player.total_in = paid
            player.chips = 100 - paid
        game.pot = 75
        game._showdown([0, 1, 2])
        state = game.snapshot(0)
        self.assertTrue(state["showdown"])
        self.assertEqual(state["result_title"], "0님 승리")
        self.assertEqual(state["reveal_pot"], 75)
        self.assertEqual(state["reveal_chips"][:3], [85, 70, 70])
        self.assertEqual(state["reveal_lives"][:3], [2, 2, 2])
        self.assertEqual([game.players[seat].chips for seat in range(3)], [130, 100, 70])
        self.assertEqual([game.players[seat].lives for seat in range(3)], [2, 2, 2])

    def test_draw_has_explicit_result_title(self):
        game = self.game()
        game.players[0].cards = ["01-gwang", "02-tti"]
        game.players[1].cards = ["01-tti", "02-yeol"]
        for player in game.players[:2]:
            player.total_in = 5
        game.pot = 10

        game._showdown([0, 1])

        self.assertEqual(game.snapshot(0)["result_title"], "무승부")

    def test_losing_with_chips_does_not_cost_life(self):
        game = self.game()
        game.act(0, "fold")
        self.assertEqual(game.snapshot(0)["result_title"], "1님 승리")
        self.assertEqual([player.lives for player in game.players[:2]], [2, 2])
        self.assertTrue(game.can_continue())
        game.start(auto=True)
        game.act(1, "half")
        game.act(0, "fold")
        self.assertEqual([player.lives for player in game.players[:2]], [2, 2])
        self.assertTrue(game.can_continue())

    def test_bankruptcy_uses_life_and_refills_only_bankrupt_player(self):
        game = Game()
        for seat in range(2):
            game.join(str(seat), object())
        game.players[0].chips = 3
        hands = ["02-tti", "06-tti", "01-gwang", "03-gwang"]
        with patch("tjtek.game.secrets.SystemRandom") as random:
            random.return_value.sample.return_value = hands
            game.start()
            self.assertEqual(game.phase, "finished")
            self.assertEqual(game.players[0].lives, 1)
            self.assertEqual(game.players[0].chips, 100)
            self.assertEqual(game.players[1].lives, 2)
            self.assertEqual(game.players[1].chips, 103)
            game.players[0].chips = 3
            game.start(auto=True)
        self.assertEqual([player.lives for player in game.players[:2]], [0, 2])
        self.assertFalse(game.can_continue())
        self.assertTrue(game.snapshot(0)["players"][0]["spectating"])
        self.assertIn("최종 승리", game.message)
        with self.assertRaises(ValueError):
            game.start(auto=True)

    def test_all_in_winner_does_not_lose_life(self):
        game = Game()
        for seat in range(2):
            game.join(str(seat), object())
        game.players[0].chips = 3
        hands = ["01-gwang", "03-gwang", "02-tti", "06-tti"]
        with patch("tjtek.game.secrets.SystemRandom") as random:
            random.return_value.sample.return_value = hands
            game.start()
        self.assertEqual(game.players[0].lives, 2)
        self.assertEqual(game.players[0].chips, 6)
        self.assertEqual(game.players[1].lives, 2)

    def test_spectator_stays_in_room_without_cards_or_actions(self):
        game = self.game(4)
        game.players[0].lives = 1
        game.players[0].chips = 0
        game._finish("1님 승리", [1])
        self.assertEqual(game.players[0].lives, 0)
        self.assertTrue(game.can_continue())
        game.start(auto=True)
        state = game.snapshot(0)
        self.assertEqual(state["phase"], "playing")
        self.assertEqual(state["players"][0]["card_count"], 0)
        self.assertEqual(state["players"][0]["cards"], [])
        self.assertTrue(all(value is None for value in state["actions"].values()))
        self.assertNotEqual(game.turn, 0)
        with self.assertRaises(ValueError):
            game.act(0, "fold")
        for player in state["players"][1:]:
            if player and player["card_count"]:
                self.assertEqual(player["cards"], [])

    def test_many_betting_actions_settle_and_refill_bankrupt_players(self):
        game = self.game(4)
        for _ in range(30):
            if game.phase == "finished":
                break
            options = game.actions_for(game.turn)
            action = next(name for name in ("allin", "call", "half", "quarter", "fold") if options[name] is not None)
            game.act(game.turn, action)
        self.assertEqual(game.phase, "finished")
        self.assertEqual(game.pot, 0)
        refills = sum(player.lives == 1 for player in game.players)
        self.assertEqual(sum(player.chips for player in game.players), 400 + 100 * refills)


if __name__ == "__main__":
    unittest.main()
