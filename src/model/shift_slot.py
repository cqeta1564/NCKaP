"""Modul definující třídu ShiftSlot pro jednu konkrétní 12hodinovou směnu v kalendáři."""

from src.model.doctor import SHIFT_DAY, SHIFT_NIGHT

ALLOWED_SHIFT_TYPES = (SHIFT_DAY, SHIFT_NIGHT)
WEEKDAY_NAMES = (
    "Pondělí",
    "Úterý",
    "Středa",
    "Čtvrtek",
    "Pátek",
    "Sobota",
    "Neděle",
)


class ShiftSlot:
    """Reprezentuje jednu denní nebo noční směnu konkrétního dne a její personální požadavky."""

    def __init__(
        self,
        slot_index: int,
        day_index: int,
        weekday: int,
        shift_type: str,
        required_doctors_count: int,
        required_qualifications=None,
    ):
        """
        Inicializuje směnu a zvaliduje její časové i kvalifikační požadavky.

        :param slot_index: Pořadové číslo směny v celém plánovaném období (od 0).
        :param day_index: Pořadové číslo dne v plánovaném období (od 0).
        :param weekday: Den v týdnu (0 = Pondělí až 6 = Neděle).
        :param shift_type: Typ 12hodinové směny (DAY nebo NIGHT).
        :param required_doctors_count: Přesný požadovaný počet lékařů na směně.
        :param required_qualifications: Slovník minimálních počtů lékařů podle atestace.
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
        """
        Zvaliduje a normalizuje slovník požadovaných atestací pro směnu.

        :param qualifications_map: Slovník mapující název atestace na minimální počet lékařů.
        :param required_doctors_count: Celkový počet lékařů požadovaných na směně.
        :return: Normalizovaný slovník požadovaných atestací.
        """
        if type(qualifications_map) is not dict:
            raise ValueError("Požadované atestace směny musí být zadány jako slovník.")
        validated = {}
        for qualification_name, minimum_count in qualifications_map.items():
            if type(qualification_name) is not str or len(qualification_name.strip()) == 0:
                raise ValueError("Název požadované atestace musí být neprázdný řetězec.")
            if type(minimum_count) is not int or minimum_count < 0:
                raise ValueError("Minimální počet lékařů s atestací musí být nezáporné celé číslo.")
            if minimum_count > required_doctors_count:
                raise ValueError("Počet požadovaných atestací převyšuje celkový počet lékařů na směně.")
            if minimum_count > 0:
                validated[qualification_name.strip().lower()] = minimum_count
        return validated

    @property
    def slot_index(self) -> int:
        """
        Vrátí globální pořadový index směny.

        :return: Nezáporné celé číslo.
        """
        return self._slot_index

    @property
    def day_index(self) -> int:
        """
        Vrátí pořadový index dne od začátku období.

        :return: Nezáporné celé číslo.
        """
        return self._day_index

    @property
    def weekday(self) -> int:
        """
        Vrátí číslo dne v týdnu (0 = Pondělí až 6 = Neděle).

        :return: Celé číslo 0 až 6.
        """
        return self._weekday

    @property
    def shift_type(self) -> str:
        """
        Vrátí typ směny (DAY nebo NIGHT).

        :return: Řetězec DAY nebo NIGHT.
        """
        return self._shift_type

    @property
    def required_doctors_count(self) -> int:
        """
        Vrátí přesný počet lékařů, kteří musí směnu obsadit.

        :return: Nezáporné celé číslo.
        """
        return self._required_doctors_count

    @property
    def required_qualifications(self) -> dict:
        """
        Vrátí kopii slovníku požadovaných atestací na směně.

        :return: Slovník {atestace: minimalni_pocet}.
        """
        return dict(self._required_qualifications)

    @property
    def has_qualification_requirements(self) -> bool:
        """
        Zjistí, zda směna vyžaduje alespoň jednu odbornou atestaci.

        :return: True, pokud směna vyžaduje nějakou atestaci, jinak False.
        """
        return len(self._required_qualifications) > 0

    def is_weekend(self) -> bool:
        """
        Zjistí, zda směna připadá na sobotu nebo neděli.

        :return: True o víkendu, jinak False.
        """
        return self._weekday in (5, 6)

    def week_index(self) -> int:
        """
        Vrátí index sedmidenního týdne od začátku plánovaného období (od 0).

        :return: Pořadové číslo týdne.
        """
        return self._day_index // 7

    def weekday_name(self) -> str:
        """
        Vrátí český název dne v týdnu.

        :return: Český název dne (např. Pondělí).
        """
        return WEEKDAY_NAMES[self._weekday]

    def are_qualifications_satisfied(self, assigned_doctors: list) -> bool:
        """
        Ověří, zda zadaná skupina lékařů splňuje všechny požadavky na atestace této směny.

        :param assigned_doctors: Seznam instancí třídy Doctor navržených na směnu.
        :return: True, pokud jsou splněny všechny minimální počty atestací, jinak False.
        """
        if len(self._required_qualifications) == 0:
            return True
        for qualification_name, minimum_count in self._required_qualifications.items():
            matching_count = 0
            for doctor in assigned_doctors:
                if doctor.has_qualification(qualification_name):
                    matching_count += 1
            if matching_count < minimum_count:
                return False
        return True

    def __str__(self) -> str:
        """
        Vrátí čitelný popis směny.

        :return: Textová reprezentace dne a typu směny.
        """
        shift_label = "Denní" if self._shift_type == SHIFT_DAY else "Noční"
        return f"Den {self._day_index + 1} ({self.weekday_name()}) - {shift_label}"
