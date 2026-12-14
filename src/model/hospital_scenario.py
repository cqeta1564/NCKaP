"""Modul definující třídu HospitalScenario se všemi vstupními daty plánovací úlohy."""

from src.model.doctor import Doctor, SHIFT_DAY, SHIFT_NIGHT
from src.model.shift_slot import ShiftSlot


class HospitalScenario:
    """Sdružuje lékaře, vygenerované směny plánovaného období a aktivní pravidla plánování."""

    def __init__(
        self,
        hospital_name: str,
        total_days: int,
        doctors: list,
        start_weekday: int = 0,
        weekday_day_doctors: int = 1,
        weekend_day_doctors: int = 1,
        weekday_night_doctors: int = 1,
        weekend_night_doctors: int = 1,
        day_qualifications=None,
        night_qualifications=None,
        slot_overrides=None,
        rules=None,
    ):
        """
        Vytvoří kompletní scénář nemocnice a vygeneruje denní a noční směny pro každý den.

        :param hospital_name: Název nemocnice nebo oddělení.
        :param total_days: Celkový počet plánovaných dnů (alespoň 1).
        :param doctors: Seznam unikátních instancí třídy Doctor.
        :param start_weekday: Den v týdnu pro první den období (0 = Pondělí až 6 = Neděle).
        :param weekday_day_doctors: Počet lékařů na denní směně ve všední den.
        :param weekend_day_doctors: Počet lékařů na denní směně o víkendu.
        :param weekday_night_doctors: Počet lékařů na noční směně ve všední den.
        :param weekend_night_doctors: Počet lékařů na noční směně o víkendu.
        :param day_qualifications: Výchozí požadované atestace pro denní směny.
        :param night_qualifications: Výchozí požadované atestace pro noční směny.
        :param slot_overrides: Volitelný seznam výjimek pro konkrétní den a typ směny.
        :param rules: Seznam instancí pravidel implementujících SchedulingRuleInterface.
        """
        if type(hospital_name) is not str or len(hospital_name.strip()) == 0:
            raise ValueError("Název nemocnice musí být neprázdný řetězec.")
        if type(total_days) is not int or total_days < 1:
            raise ValueError("Počet plánovaných dnů musí být celé číslo alespoň 1.")
        if type(start_weekday) is not int or start_weekday < 0 or start_weekday > 6:
            raise ValueError("Počáteční den v týdnu musí být v rozsahu 0 až 6.")

        self._hospital_name = hospital_name.strip()
        self._total_days = total_days
        self._start_weekday = start_weekday
        self._weekday_day_doctors = weekday_day_doctors
        self._weekend_day_doctors = weekend_day_doctors
        self._weekday_night_doctors = weekday_night_doctors
        self._weekend_night_doctors = weekend_night_doctors
        self._day_qualifications = dict(day_qualifications) if day_qualifications is not None else {}
        self._night_qualifications = dict(night_qualifications) if night_qualifications is not None else {}
        self._slot_overrides = list(slot_overrides) if slot_overrides is not None else []

        self._doctors, self._doctor_index_by_name = self._validate_doctors(doctors)
        self._shift_slots = self._build_shift_slots()
        self._rules = list(rules) if rules is not None else []

    @staticmethod
    def _validate_doctors(doctors: list) -> tuple:
        """
        Ověří seznam lékařů a sestaví rychlou vyhledávací mapu jméno -> index.

        :param doctors: Vstupní seznam instancí Doctor.
        :return: Dvojice (seznam lékařů, slovník indexů podle jména).
        """
        if type(doctors) is not list or len(doctors) == 0:
            raise ValueError("Scénář musí obsahovat neprázdný seznam lékařů.")
        validated_doctors = []
        index_by_name = {}
        for doctor in doctors:
            if not isinstance(doctor, Doctor):
                raise ValueError("Všechny položky seznamu lékařů musí být instance třídy Doctor.")
            if doctor.name in index_by_name:
                raise ValueError(f"Duplicitní jméno lékaře ve scénáři: {doctor.name}.")
            index_by_name[doctor.name] = len(validated_doctors)
            validated_doctors.append(doctor)
        return validated_doctors, index_by_name

    def _build_shift_slots(self) -> list:
        """
        Vygeneruje chronologický seznam všech denních a nočních směn v období.

        :return: Seznam instancí třídy ShiftSlot.
        """
        override_lookup = {}
        for override in self._slot_overrides:
            key = (override["day_index"], override["shift_type"].strip().upper())
            override_lookup[key] = override

        slots = []
        for day_index in range(self._total_days):
            weekday = (self._start_weekday + day_index) % 7
            is_weekend = weekday in (5, 6)
            for shift_type in (SHIFT_DAY, SHIFT_NIGHT):
                required_count, qualifications = self._resolve_slot_requirements(
                    day_index, shift_type, is_weekend, override_lookup
                )
                slot = ShiftSlot(
                    slot_index=len(slots),
                    day_index=day_index,
                    weekday=weekday,
                    shift_type=shift_type,
                    required_doctors_count=required_count,
                    required_qualifications=qualifications,
                )
                slots.append(slot)
        return slots

    def _resolve_slot_requirements(
        self,
        day_index: int,
        shift_type: str,
        is_weekend: bool,
        override_lookup: dict,
    ) -> tuple:
        """
        Určí požadovaný počet lékařů a atestací pro konkrétní den a typ směny.

        :param day_index: Pořadové číslo dne.
        :param shift_type: Typ směny (DAY nebo NIGHT).
        :param is_weekend: Příznak, zda jde o víkendový den.
        :param override_lookup: Mapa individuálních přepisů směn.
        :return: Dvojice (required_doctors_count, required_qualifications).
        """
        if shift_type == SHIFT_DAY:
            default_count = self._weekend_day_doctors if is_weekend else self._weekday_day_doctors
            default_qualifications = self._day_qualifications
        else:
            default_count = self._weekend_night_doctors if is_weekend else self._weekday_night_doctors
            default_qualifications = self._night_qualifications

        override = override_lookup.get((day_index, shift_type))
        if override is None:
            return default_count, default_qualifications

        resolved_count = override.get("required_doctors_count", default_count)
        resolved_qualifications = override.get("required_qualifications", default_qualifications)
        return resolved_count, resolved_qualifications

    @property
    def hospital_name(self) -> str:
        """
        Vrátí název nemocnice či oddělení.

        :return: Název nemocnice.
        """
        return self._hospital_name

    @property
    def total_days(self) -> int:
        """
        Vrátí počet dnů plánovaného období.

        :return: Celkový počet dnů.
        """
        return self._total_days

    @property
    def start_weekday(self) -> int:
        """
        Vrátí číslo dne v týdnu prvního dne období.

        :return: Celé číslo 0 až 6.
        """
        return self._start_weekday

    @property
    def weekday_day_doctors(self) -> int:
        """
        Vrátí výchozí počet lékařů na denní směně ve všední den.

        :return: Počet lékařů.
        """
        return self._weekday_day_doctors

    @property
    def weekend_day_doctors(self) -> int:
        """
        Vrátí výchozí počet lékařů na denní směně o víkendu.

        :return: Počet lékařů.
        """
        return self._weekend_day_doctors

    @property
    def weekday_night_doctors(self) -> int:
        """
        Vrátí výchozí počet lékařů na noční směně ve všední den.

        :return: Počet lékařů.
        """
        return self._weekday_night_doctors

    @property
    def weekend_night_doctors(self) -> int:
        """
        Vrátí výchozí počet lékařů na noční směně o víkendu.

        :return: Počet lékařů.
        """
        return self._weekend_night_doctors

    @property
    def day_qualifications(self) -> dict:
        """
        Vrátí kopii výchozích požadovaných atestací pro denní směny.

        :return: Slovník atestací.
        """
        return dict(self._day_qualifications)

    @property
    def night_qualifications(self) -> dict:
        """
        Vrátí kopii výchozích požadovaných atestací pro noční směny.

        :return: Slovník atestací.
        """
        return dict(self._night_qualifications)

    @property
    def slot_overrides(self) -> list:
        """
        Vrátí kopii seznamu individuálních přepisů směn.

        :return: Seznam slovníků s přepisy.
        """
        return list(self._slot_overrides)

    @property
    def doctors(self) -> list:
        """
        Vrátí seznam lékařů ve scénáři.

        :return: Kopie seznamu instancí Doctor.
        """
        return list(self._doctors)

    @property
    def shift_slots(self) -> list:
        """
        Vrátí chronologický seznam všech směn období.

        :return: Kopie seznamu instancí ShiftSlot.
        """
        return list(self._shift_slots)

    @property
    def rules(self) -> list:
        """
        Vrátí seznam aktivních pravidel plánování.

        :return: Kopie seznamu pravidel.
        """
        return list(self._rules)

    def set_rules(self, rules: list):
        """
        Nastaví nový seznam aktivních pravidel scénáře.

        :param rules: Seznam instancí pravidel.
        """
        self._rules = list(rules)

    def get_doctor_index(self, doctor_name: str) -> int:
        """
        Vyhledá pořadový index lékaře podle jeho jména v konstantním čase O(1).

        :param doctor_name: Přesné jméno lékaře.
        :return: Celočíselný index lékaře v seznamu.
        """
        if doctor_name not in self._doctor_index_by_name:
            raise KeyError(f"Lékař se jménem '{doctor_name}' ve scénáři neexistuje.")
        return self._doctor_index_by_name[doctor_name]

    def get_doctor(self, doctor_index: int) -> Doctor:
        """
        Vrátí instanci lékaře na zadaném indexu.

        :param doctor_index: Pořadový index lékaře.
        :return: Instance třídy Doctor.
        """
        return self._doctors[doctor_index]

    def get_slot(self, slot_index: int) -> ShiftSlot:
        """
        Vrátí instanci směny na zadaném indexu.

        :param slot_index: Pořadový index směny.
        :return: Instance třídy ShiftSlot.
        """
        return self._shift_slots[slot_index]
