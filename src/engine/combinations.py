"""Modul s vlastním generátorem kombinací bez opakování postaveným na klíčovém slovu yield."""


def generate_combinations(items: list, selection_count: int):
    """
    Postupně generuje všechny k-prvkové kombinace bez opakování ze zadaného seznamu.

    :param items: Vstupní seznam prvků, ze kterých vybíráme kombinace.
    :param selection_count: Počet vybíraných prvků v jedné kombinaci.
    :return: Generátor vracející n-tice vybraných prvků bez duplicitních permutací.
    """
    if type(selection_count) is not int or selection_count < 0:
        raise ValueError("Počet vybíraných prvků kombinace musí být nezáporné celé číslo.")
    total_items = len(items)
    if selection_count > total_items:
        return
    if selection_count == 0:
        yield ()
        return
    if selection_count == 1:
        for single_item in items:
            yield (single_item,)
        return

    yield from _combine_recursive(items, selection_count, 0, [])


def _combine_recursive(items: list, remaining_count: int, start_position: int, chosen: list):
    """
    Rekurzivně sestavuje kombinace se striktně rostoucími pozicemi ve vstupním seznamu.

    :param items: Vstupní seznam kandidátů.
    :param remaining_count: Kolik prvků ještě zbývá do kombinace vybrat.
    :param start_position: Nejnižší povolená pozice pro výběr dalšího prvku.
    :param chosen: Dosud vybrané prvky aktuální kombinace.
    :return: Generátor dokončených n-tic kombinací.
    """
    if remaining_count == 0:
        yield tuple(chosen)
        return

    max_start = len(items) - remaining_count
    for position in range(start_position, max_start + 1):
        chosen.append(items[position])
        yield from _combine_recursive(items, remaining_count - 1, position + 1, chosen)
        chosen.pop()
