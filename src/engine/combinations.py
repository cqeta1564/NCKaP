"""Modul s vlastním generátorem kombinací bez opakování pomocí klíčového slova yield."""


def generate_combinations(items: list, selection_count: int):
    """Postupně generuje všechny k-prvkové kombinace bez opakování ze zadaného seznamu.

    :param items: Vstupní seznam prvků pro tvorbu kombinací.
    :param selection_count: Počet vybíraných prvků v jedné kombinaci.
    :return: Generátor n-tic vybraných prvků bez duplicitních permutací.
    """
    if type(selection_count) is not int or selection_count < 0:
        raise ValueError("Počet vybíraných prvků kombinace musí být nezáporné celé číslo.")
    if selection_count > len(items):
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
    """Rekurzivně sestavuje kombinace se striktně rostoucími indexy ve vstupním seznamu."""
    if remaining_count == 0:
        yield tuple(chosen)
        return
    for position in range(start_position, len(items) - remaining_count + 1):
        chosen.append(items[position])
        yield from _combine_recursive(items, remaining_count - 1, position + 1, chosen)
        chosen.pop()
