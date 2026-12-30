"""Minimum-cost fuel purchases on a fixed route with estimated access distances."""

from bisect import bisect_left
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

RANGE_MILES = 500
MPG = 10
ZERO = Decimal(0)


class InsufficientCoverage(Exception):
    """No sequence of candidate stops satisfies the range limit."""


@dataclass(frozen=True)
class Station:
    opis_id: int
    mile: Decimal
    offset: Decimal
    price: Decimal


@dataclass(frozen=True)
class Purchase:
    station: Station
    arrival_miles: Decimal
    gallons: Decimal

    @property
    def cost(self):
        return (self.gallons * self.station.price).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )


@dataclass(frozen=True)
class Plan:
    # Compare unrounded amounts. Round individual receipts only for reporting.
    cost: Decimal = ZERO
    purchases: tuple[Purchase, ...] = ()

    @property
    def rank(self):
        return self.cost, len(self.purchases)


def _departures(station, arrivals):
    """Find the cheapest way to leave this station with any requested range.

    For arrival range r and departure target t, cost is
    prior_cost - r * price / MPG + t * price / MPG.
    The last term is common to all arrivals. Precompute the cheapest prefix
    for r < t, so every possible next stop needs only a binary search.
    """
    ranges = sorted(arrivals)
    best = []
    winner = None
    for remaining in ranges:
        plan = arrivals[remaining]
        rank = (plan.cost - remaining * station.price / MPG, len(plan.purchases))
        if winner is None or rank < winner[0]:
            winner = rank, remaining, plan
        best.append(winner)

    def buy_to(target):
        index = bisect_left(ranges, target)
        if not index:
            return None  # Skip this station instead of making a zero purchase.
        _, remaining, plan = best[index - 1]
        purchase = Purchase(station, remaining, (target - remaining) / MPG)
        return Plan(
            plan.cost + purchase.gallons * station.price,
            plan.purchases + (purchase,),
        )

    return buy_to


def optimize(distance: Decimal, stations: list[Station]) -> Plan:
    """Start full. Minimize spend, then the number of stops, in driving order.

    Between consecutive purchases we can either leave full or arrive empty.
    Otherwise fuel could be shifted to the cheaper station until one of those
    limits is reached. Skipping a station also avoids its access distance.
    """
    if distance <= RANGE_MILES:
        return Plan()
    stops = sorted(
        (s for s in stations if 0 < s.mile < distance),
        key=lambda s: (s.mile, s.offset, s.opis_id),
    )
    # Each table maps miles left in the tank to the cheapest arrival plan.
    arrivals = [{} for _ in stops]
    finish = None
    for i, station in enumerate(stops):
        first_leg = station.mile + station.offset
        if first_leg <= RANGE_MILES:
            arrivals[i][RANGE_MILES - first_leg] = Plan()
        if not arrivals[i]:
            continue

        buy_to = _departures(station, arrivals[i])
        last_leg = distance - station.mile + station.offset
        if last_leg <= RANGE_MILES:
            plan = buy_to(last_leg)
            if plan and (finish is None or plan.rank < finish.rank):
                finish = plan

        full = buy_to(Decimal(RANGE_MILES))
        for j in range(i + 1, len(stops)):
            next_stop = stops[j]
            road = next_stop.mile - station.mile
            if road > RANGE_MILES:
                break
            leg = station.offset + road + next_stop.offset
            if leg > RANGE_MILES or road == 0:
                continue
            for remaining, plan in ((RANGE_MILES - leg, full), (ZERO, buy_to(leg))):
                old = arrivals[j].get(remaining)
                if plan and (old is None or plan.rank < old.rank):
                    arrivals[j][remaining] = plan

    if finish is None:
        raise InsufficientCoverage
    return finish
