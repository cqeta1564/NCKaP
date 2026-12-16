"""Modul definující třídu HospitalScenario se všemi vstupními daty plánovací úlohy."""

from src.model.doctor import Doctor, SHIFT_DAY, SHIFT_NIGHT
from src.model.shift_slot import ShiftSlot


class HospitalScenario:
    """Sdružuje lékaře, vygenerované směny plánovaného období a aktivní pravidla plánování."""

    def __init__(self, hospital_name: str, total_days: int, doctors: list, start_weekday: int = 0,
                 weekday_day_doctors: int = 1, weekend_day_doctors: int = 1,
                 weekday_night_doctors: int = 1, weekend_night_doctors: int = 1,
                 day_qualifications=None, night_qualifications=None, slot_overrides=None, rules=None):
        """Vytvoří scénář nemocnice a vygeneruje denní i noční směny pro každý den období.

        :param hospital_name: Název nemocnice nebo oddělení.
        :param total_days: Počet plánovaných dnů (alespoň 1).
        :param doctors: Seznam unikátních instancí třídy Doctor.
        :param start_weekday: Počáteční den v týdnu (0 = Pondělí až 6 = Neděle).
        :param weekday_day_doctors: Počet lékařů na denní směně ve všední den.
        :param weekend_day_doctors: Počet lékařů na denní směně o víkendu.
        :param weekday_night_doctors: Počet lékařů na noční směně ve všední den.
        :param weekend_night_doctors: Počet lékařů na noční směně o víkendu.
        :param day_qualifications: Výchozí požadované atestace pro denní směny.
        :param night_qualifications: Výchozí požadované atestace pro noční směny.
        :param slot_overrides: Volitelný seznam mimořádných přepisů konkrétních směn.
        :param rules: Seznam pravidel implementujících SchedulingRuleInterface.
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
        """Ověří seznam lékařů a sestaví slovník jméno -> index pro O(1) dotazy."""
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
        """Vygeneruje chronologický seznam všech denních a nočních směn v období."""
        override_lookup = {}
        for override in self._slot_overrides:
            override_lookup[(override["day_index"], override["shift_type"].strip().upper())] = override

        slots = []
        for day_index in range(self._total_days):
            weekday = (self._start_weekday + day_index) % 7
            is_weekend = weekday in (5, 6)
            for shift_type in (SHIFT_DAY, SHIFT_NIGHT):
                if shift_type == SHIFT_DAY:
                    default_count = self._weekend_day_doctors if is_weekend else self._weekday_day_doctors
                    default_qualifications = self._day_qualifications
                else:
                    default_count = self._weekend_night_doctors if is_weekend else self._weekday_night_doctors
                    default_qualifications = self._night_qualifications
                override = override_lookup.get((day_index, shift_type))
                required_count = override.get("required_doctors_count", default_count) if override else default_count
                qualifications = (
                    override.get("required_qualifications", default_qualifications)
                    if override else default_qualifications
                )
                slots.append(ShiftSlot(len(slots), day_index, weekday, shift_type, required_count, qualifications))
        return slots

    @property
    def hospital_name(self) -> str:
        """Vrátí název nemocnice či oddělení."""
        return self._hospital_name

    @property
    def total_days(self) -> int:
        """Vrátí počet dnů plánovaného období."""
        return self._total_days

    @property
    def start_weekday(self) -> int:
        """Vrátí číslo dne v týdnu prvního dne období."""
        return self._start_weekday

    @property
    def weekday_day_doctors(self) -> int:
        """Vrátí počet lékařů na denní směně ve všední den."""
        return self._weekday_day_doctors

    @property
    def weekend_day_doctors(self) -> int:
        """Vrátí počet lékařů na denní směně o víkendu."""
        return self._weekend_day_doctors

    @property
    def weekday_night_doctors(self) -> int:
        """Vrátí počet lékařů na noční směně ve všední den."""
        return self._weekday_night_doctors

    @property
    def weekend_night_doctors(self) -> int:
        """Vrátí počet lékařů na noční směně o víkendu."""
        return self._weekend_night_doctors

    @property
    def day_qualifications(self) -> dict:
        """Vrátí kopii výchozích atestací pro denní směny."""
        return dict(self._day_qualifications)

    @property
    def night_qualifications(self) -> dict:
        """Vrátí kopii výchozích atestací pro noční směny."""
        return dict(self._night_qualifications)

    @property
    def slot_overrides(self) -> list:
        """Vrátí kopii seznamu mimořádných přepisů směn."""
        return list(self._slot_overrides)

    @property
    def doctors(self) -> list:
        """Vrátí kopii seznamu lékařů."""
        return list(self._doctors)

    @property
    def shift_slots(self) -> list:
        """Vrátí kopii seznamu všech směn období."""
        return list(self._shift_slots)

    @property
    def rules(self) -> list:
        """Vrátí kopii seznamu aktivních pravidel."""
        return list(self._rules)

    def set_rules(self, rules: list):
        """Nastaví nový seznam aktivních pravidel scénáře."""
        self._rules = list(rules)

    def get_doctor_index(self, doctor_name: str) -> int:
        """Vyhledá index lékaře podle jeho jména v čase O(1)."""
        if doctor_name not in self._doctor_index_by_name:
            raise KeyError(f"Lékař se jménem '{doctor_name}' ve scénáři neexistuje.")
        return self._doctor_index_by_name[doctor_name]

    def get_doctor(self, doctor_index: int) -> Doctor:
        """Vrátí instanci lékaře na zadaném indexu."""
        return self._doctors[doctor_index]

    def get_slot(self, slot_index: int) -> ShiftSlot:
        """Vrátí instanci směny na zadaném indexu."""
        return self._shift_slots[slot_index]
