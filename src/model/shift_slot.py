"""Modul definující třídu ShiftSlot pro jednu 12hodinovou směnu v kalendáři."""

from src.model.doctor import SHIFT_DAY, SHIFT_NIGHT

ALLOWED_SHIFT_TYPES = (SHIFT_DAY, SHIFT_NIGHT)
WEEKDAY_NAMES = ("Pondělí", "Úterý", "Středa", "Čtvrtek", "Pátek", "Sobota", "Neděle")


class ShiftSlot:
    """Reprezentuje jednu denní nebo noční směnu konkrétního dne a její personální požadavky."""

    def __init__(self, slot_index: int, day_index: int, weekday: int, shift_type: str,
                 required_doctors_count: int, required_qualifications=None):
        """Inicializuje směnu a zvaliduje její časové i kvalifikační požadavky.

        :param slot_index: Pořadové číslo směny v celém období (od 0).
        :param day_index: Pořadové číslo dne v období (od 0).
        :param weekday: Den v týdnu (0 = Pondělí až 6 = Neděle).
        :param shift_type: Typ 12hodinové směny (DAY nebo NIGHT).
        :param required_doctors_count: Přesný požadovaný počet lékařů na směně.
        :param required_qualifications: Slovník minimálních počtů atestací na směně.
        """
        if type(slot_index) is not int or slot_index < 0:
            raise ValueError("Index směny musí být nezáporné celé číslo.")
        if type(day_index) is not int or day_index < 0:
            raise ValueError("Index dne musí být nezáporné celé číslo.")
        if type(weekday) is not int or weekday < 0 or weekday > 6:
            raise ValueError("Den v týdnu musí být celé číslo v rozsahu 0 až 6.")
        if type(shift_type) is not str or shift_type.strip().upper() not in ALLOWED_SHIFT_TYPES:
            raise ValueError("Typ směny musí být DAY nebo NIGHT.")
        if type(required_doctors_count) is not int or required_doctors_count < 0:
            raise ValueError("Požadovaný počet lékařů musí být nezáporné celé číslo.")

        self._slot_index = slot_index
        self._day_index = day_index
        self._weekday = weekday
        self._shift_type = shift_type.strip().upper()
        self._required_doctors_count = required_doctors_count
        self._required_qualifications = self._validate_qualifications(
            required_qualifications if required_qualifications is not None else {},
            required_doctors_count,
        )

    @staticmethod
    def _validate_qualifications(qualifications_map: dict, required_doctors_count: int) -> dict:
        """Zvaliduje a normalizuje slovník požadovaných atestací směny."""
        if type(qualifications_map) is not dict:
            raise ValueError("Požadované atestace směny musí být zadány jako slovník.")
        validated = {}
        for qualification_name, minimum_count in qualifications_map.items():
            if type(qualification_name) is not str or len(qualification_name.strip()) == 0:
                raise ValueError("Název požadované atestace musí být neprázdný řetězec.")
            if type(minimum_count) is not int or minimum_count < 0 or minimum_count > required_doctors_count:
                raise ValueError("Neplatný minimální počet lékařů s atestací na směně.")
            if minimum_count > 0:
                validated[qualification_name.strip().lower()] = minimum_count
        return validated

    @property
    def slot_index(self) -> int:
        """Vrátí globální pořadový index směny."""
        return self._slot_index

    @property
    def day_index(self) -> int:
        """Vrátí pořadový index dne od začátku období."""
        return self._day_index

    @property
    def weekday(self) -> int:
        """Vrátí číslo dne v týdnu (0 až 6)."""
        return self._weekday

    @property
    def shift_type(self) -> str:
        """Vrátí typ směny (DAY nebo NIGHT)."""
        return self._shift_type

    @property
    def required_doctors_count(self) -> int:
        """Vrátí přesný požadovaný počet lékařů na směně."""
        return self._required_doctors_count

    @property
    def required_qualifications(self) -> dict:
        """Vrátí kopii slovníku požadovaných atestací."""
        return dict(self._required_qualifications)

    @property
    def has_qualification_requirements(self) -> bool:
        """Zjistí, zda směna vyžaduje alespoň jednu atestaci."""
        return len(self._required_qualifications) > 0

    def is_weekend(self) -> bool:
        """Zjistí, zda směna připadá na víkend."""
        return self._weekday in (5, 6)

    def week_index(self) -> int:
        """Vrátí index sedmidenního týdne od začátku období."""
        return self._day_index // 7

    def weekday_name(self) -> str:
        """Vrátí český název dne v týdnu."""
        return WEEKDAY_NAMES[self._weekday]

    def are_qualifications_satisfied(self, assigned_doctors: list) -> bool:
        """Ověří, zda skupina lékařů splňuje všechny požadované atestace směny.

        :param assigned_doctors: Seznam instancí Doctor navržených na směnu.
        :return: True, pokud jsou splněny všechny minimální počty atestací.
        """
        for qualification_name, minimum_count in self._required_qualifications.items():
            matching_count = sum(1 for doctor in assigned_doctors if doctor.has_qualification(qualification_name))
            if matching_count < minimum_count:
                return False
        return True

    def __str__(self) -> str:
        """Vrátí čitelný popis dne a typu směny."""
        shift_label = "Denní" if self._shift_type == SHIFT_DAY else "Noční"
        return f"Den {self._day_index + 1} ({self.weekday_name()}) - {shift_label}"
