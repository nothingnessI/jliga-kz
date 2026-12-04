
"""Pure generators: no DB access and no deletion of existing matches."""

from dataclasses import dataclass

MAX_FIXTURES_PER_GENERATION = 100_000


@dataclass(frozen=True)
class FixturePlan:
    round_number: int
    position: int
    home_team_id: int | None = None
    away_team_id: int | None = None
    home_source: tuple[int, int] | None = None
    away_source: tuple[int, int] | None = None
    bye_winner_id: int | None = None


@dataclass(frozen=True)
class RoundPlan:
    number: int
    name: str
    group_key: str
    fixtures: tuple[FixturePlan, ...]


def _validate_teams(team_ids: list[int]) -> None:
    if len(team_ids) < 2:
        raise ValueError("Для генерации нужно минимум две команды")
    if any(type(team_id) is not int or team_id <= 0 for team_id in team_ids):
        raise ValueError("ID команд должны быть положительными целыми числами")
    if len(team_ids) != len(set(team_ids)):
        raise ValueError("Команды в одном этапе не должны повторяться")


def generate_league_rounds(
    team_ids: list[int], circles: int = 1, group_key: str = ""
) -> list[RoundPlan]:
    """Circle method: one match per pair per circle, odd teams have a bye."""
    _validate_teams(team_ids)
    if type(circles) is not int or circles < 1:
        raise ValueError("Количество кругов должно быть положительным целым числом")
    total = len(team_ids) * (len(team_ids) - 1) // 2 * circles
    if total > MAX_FIXTURES_PER_GENERATION:
        raise ValueError("Слишком много матчей для одной операции генерации")

    rotation: list[int | None] = list(team_ids)
    if len(rotation) % 2:
        rotation.append(None)
    n = len(rotation)
    base_rounds: list[list[tuple[int, int]]] = []

    for round_index in range(n - 1):
        pairs: list[tuple[int, int]] = []
        for index in range(n // 2):
            a, b = rotation[index], rotation[n - index - 1]
            if a is None or b is None:
                continue
            if (round_index + index) % 2:
                a, b = b, a
            pairs.append((a, b))
        base_rounds.append(pairs)
        rotation = [rotation[0], rotation[-1], *rotation[1:-1]]

    result: list[RoundPlan] = []
    for circle in range(circles):
        for index, pairs in enumerate(base_rounds):
            number = circle * len(base_rounds) + index + 1
            reverse = circle % 2 == 1
            fixtures = tuple(
                FixturePlan(
                    round_number=number,
                    position=position,
                    home_team_id=away if reverse else home,
                    away_team_id=home if reverse else away,
                )
                for position, (home, away) in enumerate(pairs, start=1)
            )
            result.append(RoundPlan(number, f"Тур {number}", group_key, fixtures))
    return result


def _seed_order(bracket_size: int) -> list[int]:
    seeds = [1, 2]
    while len(seeds) < bracket_size:
        complement = len(seeds) * 2 + 1
        seeds = [item for seed in seeds for item in (seed, complement - seed)]
    return seeds


def generate_knockout_rounds(team_ids: list[int]) -> list[RoundPlan]:
    """team_ids are ordered by seed (strongest first). BYEs never create matches."""
    _validate_teams(team_ids)
    bracket_size = 1 << (len(team_ids) - 1).bit_length()
    if bracket_size - 1 > MAX_FIXTURES_PER_GENERATION:
        raise ValueError("Слишком большая сетка для одной операции генерации")

    slots = [team_ids[seed - 1] if seed <= len(team_ids) else None
             for seed in _seed_order(bracket_size)]
    result: list[RoundPlan] = []
    round_count = bracket_size.bit_length() - 1

    for number in range(1, round_count + 1):
        matches_in_round = bracket_size // (2 ** number)
        if matches_in_round == 1:
            name = "Финал"
        elif matches_in_round == 2:
            name = "Полуфинал"
        else:
            name = f"1/{matches_in_round} финала"

        fixtures: list[FixturePlan] = []
        for position in range(1, matches_in_round + 1):
            if number == 1:
                home, away = slots[2 * position - 2:2 * position]
                bye = (home or away) if (home is None) != (away is None) else None
                fixtures.append(FixturePlan(
                    number, position, home_team_id=home, away_team_id=away,
                    bye_winner_id=bye,
                ))
            else:
                fixtures.append(FixturePlan(
                    number, position,
                    home_source=(number - 1, position * 2 - 1),
                    away_source=(number - 1, position * 2),
                ))
        result.append(RoundPlan(number, name, "", tuple(fixtures)))
    return result
