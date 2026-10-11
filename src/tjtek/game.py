"""Server-owned rules and state for one two-to-four-player Seotda table."""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from pathlib import Path
from math import ceil

CARD_DIR = Path(__file__).resolve().parents[2] / "assets" / "cards"
CARD_IDS = tuple(sorted(path.stem for path in CARD_DIR.glob("*.svg")))
ANTE = 5
STARTING_CHIPS = 100
MAX_PLAYERS = 4
PROTOCOL_VERSION = 6


def hand_rank(cards: list[str]) -> tuple[int, int, str]:
    """Return a sortable rank for combinations available in the eight-card deck."""
    a, b = cards
    months = sorted((int(a[:2]), int(b[:2])))
    if months == [1, 3] and a.endswith("gwang") and b.endswith("gwang"):
        return (4, 0, "13광땡")
    if months[0] == months[1]:
        return (3, months[0], f"{months[0]}땡")
    if months == [1, 2]:
        return (2, 2, "알리")
    if months == [1, 9]:
        return (2, 1, "갑오")
    points = sum(months) % 10
    return (1, points, f"{points}끗" if points else "망통")


@dataclass
class Player:
    name: str
    socket: object | None
    is_bot: bool = False
    chips: int = STARTING_CHIPS
    lives: int = 2
    cards: list[str] = field(default_factory=list)
    committed: int = 0
    total_in: int = 0
    folded: bool = False
    all_in: bool = False
    bet_history: list[dict[str, int | str]] = field(default_factory=list)


class Game:
    def __init__(self) -> None:
        self.players: list[Player | None] = [None] * MAX_PLAYERS
        self.phase = "waiting"
        self.turn: int | None = None
        self.dealer = -1
        self.pot = 0
        self.current_bet = 0
        self.last_wager = 0
        self.opening_actions = 0
        self.round_number = 0
        self.acted: set[int] = set()
        self.test_mode = False
        self.showdown = False
        self.reveal_pot = 0
        self.reveal_chips: list[int | None] = [None] * MAX_PLAYERS
        self.reveal_lives: list[int | None] = [None] * MAX_PLAYERS
        self.result_title = ""
        self.message = "2~4명이 입장하면 시작할 수 있습니다. 로고를 누르면 혼자 연습할 수 있습니다."

    def occupied(self) -> list[int]:
        return [seat for seat, player in enumerate(self.players) if player is not None]

    def contenders(self) -> list[int]:
        return [seat for seat in self.occupied() if self.players[seat].lives > 0]

    def can_continue(self) -> bool:
        return len(self.contenders()) >= 2

    def active(self) -> list[int]:
        return [seat for seat in self.contenders() if not self.players[seat].folded]

    def join(self, name: str, socket: object, test_mode: bool = False) -> int:
        if self.phase != "waiting":
            raise ValueError("게임방이 비워지면 입장할 수 있습니다.")
        if test_mode:
            if self.occupied():
                raise ValueError("연습 모드는 빈 테이블에서 시작할 수 있습니다.")
            self.test_mode = True
            self.players[0] = Player(name=name[:16], socket=socket)
            self.message = "빈 자리의 + 버튼으로 연습 상대를 추가하세요."
            return 0
        if self.test_mode:
            raise ValueError("현재 1인 연습 중입니다. 잠시 후 다시 접속해 주세요.")
        for seat, player in enumerate(self.players):
            if player is None:
                self.players[seat] = Player(name=name[:16], socket=socket)
                self.message = f"{name[:16]}님이 입장했습니다. ({len(self.occupied())}/4)"
                return seat
        raise ValueError("네 자리가 모두 찼습니다. 잠시 후 다시 접속해 주세요.")

    def add_bot(self, seat: int, target: int) -> None:
        if not self.test_mode or seat != 0 or self.phase != "waiting":
            raise ValueError("연습 상대는 테스트 모드 로비에서만 추가할 수 있습니다.")
        if type(target) is not int or not 1 <= target < MAX_PLAYERS or self.players[target] is not None:
            raise ValueError("추가할 수 없는 자리입니다.")
        self.players[target] = Player(name=f"연습 상대 {target}", socket=None, is_bot=True)
        self.message = f"연습 상대 {target}이(가) 입장했습니다."

    def leave(self, seat: int, socket: object) -> None:
        player = self.players[seat]
        if player is None or player.socket is not socket:
            return
        if self.phase == "playing":
            for other in self.players:
                if other is not None:
                    other.chips += other.total_in
            self.pot = 0
        self.players[seat] = None
        if self.test_mode:
            for index, other in enumerate(self.players):
                if other is not None and other.is_bot:
                    self.players[index] = None
            self.test_mode = False
        self.phase = "waiting"
        self.turn = None
        self.showdown = False
        self.result_title = ""
        for other in self.players:
            if other is not None:
                other.lives = 2
                other.chips = STARTING_CHIPS
                other.cards = []
                other.committed = 0
                other.total_in = 0
                other.folded = False
                other.all_in = False
                other.bet_history.clear()
        self.message = f"{player.name}님이 퇴장했습니다. 로비에서 새 게임을 시작할 수 있습니다."

    def start(self, *, auto: bool = False) -> None:
        if self.phase != "waiting" and not (auto and self.phase == "finished"):
            raise ValueError("게임은 로비에서 시작하며 다음 판은 자동으로 진행됩니다.")
        seats = self.contenders()
        if len(seats) < 2:
            raise ValueError("목숨이 남은 플레이어가 두 명 이상이어야 시작할 수 있습니다.")
        if len(CARD_IDS) < 2 * len(seats):
            raise ValueError("참가자 수에 비해 카드가 부족합니다.")
        cards = secrets.SystemRandom().sample(CARD_IDS, 2 * len(seats))
        self.dealer = seats[(seats.index(self.dealer) + 1) % len(seats)] if self.dealer in seats else seats[0]
        self.turn = None
        self.phase = "playing"
        self.pot = 0
        self.current_bet = 0
        self.last_wager = 0
        self.opening_actions = 0
        self.round_number += 1
        self.acted.clear()
        self.showdown = False
        self.result_title = ""
        self.reveal_pot = 0
        self.reveal_chips = [None] * MAX_PLAYERS
        self.reveal_lives = [None] * MAX_PLAYERS
        for player in self.players:
            if player is not None:
                player.cards = []
                player.committed = 0
                player.total_in = 0
                player.folded = False
                player.all_in = False
                player.bet_history.clear()
        for index, seat in enumerate(seats):
            player = self.players[seat]
            player.cards = cards[index * 2:index * 2 + 2]
            ante = min(ANTE, player.chips)
            player.total_in = ante
            player.chips -= ante
            player.all_in = player.chips == 0
            self.pot += ante
        able_to_bet = [seat for seat in seats if not self.players[seat].all_in]
        if len(able_to_bet) < 2:
            self._showdown(seats)
            return
        self.turn = next(seats[(seats.index(self.dealer) + step) % len(seats)]
                         for step in range(len(seats))
                         if seats[(seats.index(self.dealer) + step) % len(seats)] in able_to_bet)
        self.message = f"{self.round_number}번째 판 · {self.players[self.turn].name}님 차례"

    def actions_for(self, seat: int) -> dict[str, int | None]:
        options: dict[str, int | None] = {name: None for name in ("fold", "ddadang", "call", "quarter", "half", "allin")}
        if self.phase != "playing" or self.turn != seat or self.players[seat].lives == 0:
            return options
        player = self.players[seat]
        owed = self.current_bet - player.committed
        options["fold"] = 0
        base = self.pot + owed
        half = owed + max(1, ceil(base / 2))
        if half <= player.chips:
            options["half"] = half
        if self.opening_actions < 2:
            if options["half"] is None and player.chips:
                options["allin"] = player.chips
            return options
        if owed:
            options["call"] = min(owed, player.chips)
            ddadang = max(owed + 1, self.last_wager * 2)
            if ddadang <= player.chips:
                options["ddadang"] = ddadang
        quarter = owed + max(1, ceil(base / 4))
        if quarter <= player.chips:
            options["quarter"] = quarter
        if player.chips:
            options["allin"] = player.chips
        return options

    def act(self, seat: int, action: str) -> None:
        if self.phase != "playing" or self.turn != seat:
            raise ValueError("지금은 내 차례가 아닙니다.")
        player = self.players[seat]
        amount = self.actions_for(seat).get(action)
        if amount is None:
            raise ValueError("지금 선택할 수 없는 베팅입니다.")
        if action == "fold":
            player.folded = True
        else:
            player.chips -= amount
            player.committed += amount
            player.total_in += amount
            self.pot += amount
            player.all_in = player.chips == 0
            if player.committed > self.current_bet:
                self.current_bet = player.committed
                self.acted.clear()
            self.last_wager = amount
        player.bet_history.append({"kind": action, "amount": amount, "round_total": player.committed})
        self.opening_actions += 1
        self.acted.add(seat)
        remaining = self.active()
        if len(remaining) == 1:
            winner = remaining[0]
            self._finish(f"{self.players[winner].name}님이 {self.pot}칩을 가져갑니다.", [winner])
        elif all(self.players[s].all_in or (s in self.acted and self.players[s].committed == self.current_bet) for s in remaining):
            self._showdown(remaining)
        else:
            order = self.contenders()
            index = order.index(seat)
            pending = [s for s in remaining if not self.players[s].all_in and (s not in self.acted or self.players[s].committed < self.current_bet)]
            self.turn = next(order[(index + step) % len(order)] for step in range(1, len(order) + 1) if order[(index + step) % len(order)] in pending)
            self.message = f"{self.players[self.turn].name}님 차례"

    def run_bot(self) -> None:
        while self.phase == "playing" and self.players[self.turn].is_bot:
            bot = self.players[self.turn]
            rank = hand_rank(bot.cards)
            options = self.actions_for(self.turn)
            if self.opening_actions < 2:
                action = "half" if options["half"] is not None else "allin"
            elif options["call"] is not None:
                action = "call" if rank[0] >= 2 or rank[1] >= 5 else "fold"
            elif rank[0] >= 3 and options["half"] is not None:
                action = "half"
            elif options["quarter"] is not None:
                action = "quarter"
            else:
                action = "allin"
            self.act(self.turn, action)

    def _showdown(self, remaining: list[int]) -> None:
        self.showdown = True
        self.reveal_pot = self.pot
        self.reveal_chips = [player.chips if player is not None else None for player in self.players]
        self.reveal_lives = [player.lives if player is not None else None for player in self.players]
        ranks = {seat: hand_rank(self.players[seat].cards) for seat in remaining}
        best = max(rank[:2] for rank in ranks.values())
        winners = [seat for seat in remaining if ranks[seat][:2] == best]
        names = ", ".join(self.players[seat].name for seat in winners)
        payouts = {seat: 0 for seat in remaining}
        levels = sorted({player.total_in for player in self.players if player is not None})
        previous = 0
        for level in levels:
            contributors = [p for p in self.players if p is not None and p.total_in >= level]
            amount = (level - previous) * len(contributors)
            eligible = [seat for seat in remaining if self.players[seat].total_in >= level]
            if eligible:
                top = max(ranks[seat][:2] for seat in eligible)
                pot_winners = [seat for seat in eligible if ranks[seat][:2] == top]
                share, extra = divmod(amount, len(pot_winners))
                for index, seat in enumerate(pot_winners):
                    payouts[seat] += share + (1 if index < extra else 0)
            previous = level
        for seat, amount in payouts.items():
            self.players[seat].chips += amount
        self.pot = 0
        self.result_title = f"{names}님 승리" if len(winners) == 1 else "무승부"
        message = f"{self.result_title} · {'판돈 정산' if len(winners) == 1 else '판돈 분배'}"
        self._end_round(message)

    def _finish(self, message: str, winners: list[int]) -> None:
        share, extra = divmod(self.pot, len(winners))
        for index, seat in enumerate(winners):
            self.players[seat].chips += share + (1 if index < extra else 0)
        self.pot = 0
        names = ", ".join(self.players[seat].name for seat in winners)
        self.result_title = f"{names}님 승리"
        self._end_round(message)

    def _end_round(self, message: str) -> None:
        bankrupt = []
        for player in self.players:
            if player is not None and player.cards and player.chips == 0:
                player.lives -= 1
                if player.lives:
                    player.chips = STARTING_CHIPS
                    bankrupt.append(f"{player.name}님 파산 · 목숨 {player.lives}/2 · {STARTING_CHIPS}칩 재지급")
                else:
                    bankrupt.append(f"{player.name}님 파산 · 관전 전환")
        self.phase = "finished"
        self.turn = None
        contenders = self.contenders()
        self.message = " · ".join([message, *bankrupt])
        if len(contenders) == 1:
            self.message += f" · {self.players[contenders[0]].name}님 최종 승리!"

    def snapshot(self, seat: int) -> dict:
        reveal = self.phase == "finished"
        players = []
        for index, player in enumerate(self.players):
            if player is None:
                players.append(None)
            else:
                visible = bool(player.cards) and self.phase in ("playing", "finished") and (index == seat or (reveal and not player.folded))
                players.append({
                    "name": player.name,
                    "chips": player.chips,
                    "lives": player.lives,
                    "spectating": player.lives == 0,
                    "cards": player.cards if visible else [],
                    "card_count": len(player.cards) if self.phase in ("playing", "finished") else 0,
                    "rank": hand_rank(player.cards)[2] if visible else None,
                    "committed": player.committed,
                    "all_in": player.all_in,
                    "folded": player.folded,
                    "is_bot": player.is_bot,
                    "bet_history": player.bet_history if self.phase in ("playing", "finished") else [],
                })
        mine = self.players[seat]
        return {
            "type": "state", "protocol_version": PROTOCOL_VERSION,
            "seat": seat, "players": players,
            "phase": self.phase, "turn": self.turn, "pot": self.pot,
            "owed": self.current_bet - mine.committed,
            "actions": self.actions_for(seat),
            "opening_restricted": self.opening_actions < 2,
            "round_number": self.round_number,
            "showdown": self.showdown,
            "result_title": self.result_title if self.phase == "finished" else None,
            "reveal_pot": self.reveal_pot if self.showdown else None,
            "reveal_chips": self.reveal_chips if self.showdown else None,
            "reveal_lives": self.reveal_lives if self.showdown else None,
            "can_continue": self.can_continue(),
            "test_mode": self.test_mode, "message": self.message,
        }
