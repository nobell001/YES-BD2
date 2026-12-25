"""How much gold one trade run took in and spent, for 今日报表 (Leo 2026-12-24).

Gold is the count at the shop's top right.  It is read around 买 and around
卖, never around the whole run, so the report can say what the sales brought
in, what the stock cost, and what is left of it.  Nothing between the two
moves gold: 制作料理 costs another currency (its page shows that count, not
the gold one).  A count that was not read is told as not read, never guessed.
"""

from __future__ import annotations


def one_digit_more(value: int, base: int) -> bool:
    """``value`` is ``base`` with one digit too many (a misread count)."""
    text, short = str(value), str(base)
    return len(text) == len(short) + 1 and any(
        text[:at] + text[at + 1 :] == short for at in range(len(text))
    )


class TradeGold:
    """The gold counts of one run.  Each reading stood still when taken."""

    def __init__(self) -> None:
        self.before_buy: int | None = None
        self.after_buy: int | None = None
        self.bought = False
        # Before the first sale, before every next one, after the last.
        self.sale_reads: list[int | None] = []
        self.sold = False
        self._closed = False

    # ------------------------------------------------------------- readings

    def about_to_buy(self, gold: int | None) -> None:
        # A second 买 of the run keeps the first count: what it already spent
        # is part of the day's stock.
        if self.before_buy is None and not self.bought:
            self.before_buy = gold

    def done_buying(self, gold: int | None) -> None:
        self.bought = True
        if gold is not None:
            self.after_buy = gold

    def about_to_sell(self, gold: int | None) -> None:
        self.sale_reads.append(gold)
        if gold is not None:
            # Also the count the sale before it left: when nothing more is
            # sold (the rest is kept), it is the last one.
            self._closed = True

    def sale_went_through(self) -> None:
        self.sold = True
        self._closed = False

    def done_selling(self, gold: int | None) -> None:
        self.sale_reads.append(gold)
        self._closed = gold is not None

    @property
    def needs_last_read(self) -> bool:
        return self.sold and not self._closed

    # -------------------------------------------------------------- results

    def earned(self) -> int | None:
        """What the sales brought in; None when a count was not read."""
        if not self.sold or not self._closed or not self.sale_reads:
            return None
        reads = list(self.sale_reads)
        if reads[0] is None:
            # Nothing moves gold between 买 and 卖.
            reads[0] = self.after_buy
        if reads[0] is None:
            return None
        known = [read for read in reads if read is not None]
        for low, high in zip(known, known[1:]):
            # Selling only adds: a count that fell, or grew by a whole digit
            # that is not there, was misread somewhere.
            if high < low or one_digit_more(high, low):
                return None
        gained = known[-1] - known[0]
        return gained if gained > 0 else None

    def spent(self) -> int | None:
        """What the stock cost; None when a count was not read."""
        if not self.bought or self.before_buy is None:
            return None
        after = self.after_buy
        if after is None and self.sale_reads:
            after = self.sale_reads[0]
        if after is None or one_digit_more(self.before_buy, after):
            return None
        paid = self.before_buy - after
        return paid if paid > 0 else None

    def summary(self) -> dict | None:
        """``earned`` / ``spent`` for the report: a key only for what was
        done, None in it when its gold was not read."""
        found: dict[str, int | None] = {}
        if self.sold:
            found["earned"] = self.earned()
        if self.bought:
            found["spent"] = self.spent()
        return found or None


def net(gold: dict | None) -> int | None:
    """Sales minus stock; None when one of the two was not read."""
    if not gold or None in gold.values():
        return None
    return int(gold.get("earned") or 0) - int(gold.get("spent") or 0)


def day_net(runs: list[dict | None]) -> int | None:
    """The day's 跑商 result over all its runs; None when nothing is known or
    one run's gold was not read (a part would pass for the whole)."""
    golds = [gold for gold in runs if gold]
    totals = [net(gold) for gold in golds]
    if not totals or None in totals:
        return None
    return sum(totals)
