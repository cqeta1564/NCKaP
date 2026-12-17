"""Doménový model nemocnice: lékaři, směny, scénář a rozpis."""

SHIFT_DAY = "DAY"
SHIFT_NIGHT = "NIGHT"
SHIFT_ANY = "ANY"
WEEKDAY_NAMES = ("Pondělí", "Úterý", "Středa", "Čtvrtek", "Pátek", "Sobota", "Neděle")


class Doctor:
    """Reprezentuje lékaře, jeho atestace a nezávaznou preferenci směn."""

    def __init__(self, name: str, qualifications=None, preferred_shift_type: str = SHIFT_ANY):
        """Inicializuje lékaře s validací jména, atestací a preference."""
        self.name = name
        self.qualifications = set([item.strip().lower() for item in (qualifications or []) if len(item.strip()) > 0])
        normalized = str(preferred_shift_type).strip().upper()
        if normalized not in (SHIFT_DAY, SHIFT_NIGHT, SHIFT_ANY):
            raise ValueError(f"Nepovolená preference směny: {preferred_shift_type}.")
        self.preferred_shift_type = normalized

    @property
    def name(self) -> str:
        """Vrátí jméno lékaře."""
        return self._name

    @name.setter
    def name(self, value: str):
        """Nastaví a zvaliduje neprázdné jméno lékaře."""
        if type(value) is not str or len(value.strip()) == 0:
            raise ValueError("Jméno lékaře musí být neprázdný řetězec.")
        self._name = value.strip()

    def has_qualification(self, qualification: str) -> bool:
        """Ověří, zda lékař vlastní zadanou atestaci."""
        return qualification.strip().lower() in self.qualifications

    def prefers_shift(self, shift_type: str) -> bool:
        """Zjistí, zda zadaný typ směny odpovídá preferenci lékaře."""
        return self.preferred_shift_type == shift_type

    @staticmethod
    def from_dictionary(data: dict):
        """Vytvoří lékaře ze slovníku z JSON konfigurace."""
        return Doctor(data["name"], data.get("qualifications", []), data.get("preferred_shift_type", SHIFT_ANY))

    def __str__(self) -> str:
        """Vrátí čitelný popis lékaře."""
        if len(self.qualifications) == 0:
            return self._name
        return f"{self._name} [{', '.join(sorted(list(self.qualifications)))}]"

    def __eq__(self, other) -> bool:
        """Porovná dva lékaře podle jména."""
        return isinstance(other, Doctor) and self._name == other._name

    def __hash__(self) -> int:
        """Vrátí hash lékaře odvozený z jeho jména."""
        return hash(self._name)


class ShiftSlot:
    """Reprezentuje jednu 12hodinovou denní nebo noční směnu a její požadavky."""

    def __init__(self, slot_index: int, day_index: int, weekday: int, shift_type: str,
                 required_doctors_count: int, required_qualifications=None):
        """Inicializuje směnu a zvaliduje počet lékařů i atestace."""
        if weekday < 0 or weekday > 6 or shift_type not in (SHIFT_DAY, SHIFT_NIGHT) or required_doctors_count < 0:
            raise ValueError("Neplatné parametry směny.")
        self.slot_index = slot_index
        self.day_index = day_index
        self.weekday = weekday
        self.shift_type = shift_type
        self.required_doctors_count = required_doctors_count
        self.required_qualifications = {}
        for key, count in (required_qualifications or {}).items():
            if count > 0:
                self.required_qualifications[key.strip().lower()] = count

    def weekday_name(self) -> str:
        """Vrátí český název dne v týdnu."""
        return WEEKDAY_NAMES[self.weekday]

    def are_qualifications_satisfied(self, assigned_doctors: list) -> bool:
        """Ověří, zda skupina lékařů splňuje všechny požadované atestace směny."""
        for qualification_name, minimum_count in self.required_qualifications.items():
            if sum(1 for doctor in assigned_doctors if doctor.has_qualification(qualification_name)) < minimum_count:
                return False
        return True

    def __str__(self) -> str:
        """Vrátí čitelný popis dne a směny."""
        return f"Den {self.day_index + 1} ({self.weekday_name()}) - {'Denní' if self.shift_type == SHIFT_DAY else 'Noční'}"


class HospitalScenario:
    """Sdružuje lékaře, vygenerované směny období a aktivní pravidla."""

    def __init__(self, hospital_name: str, total_days: int, doctors: list, start_weekday: int = 0,
                 weekday_day_doctors: int = 1, weekend_day_doctors: int = 1,
                 weekday_night_doctors: int = 1, weekend_night_doctors: int = 1,
                 day_qualifications=None, night_qualifications=None, rules=None):
        """Vytvoří scénář nemocnice a vygeneruje denní i noční směny."""
        if len(hospital_name.strip()) == 0 or total_days < 1 or len(doctors) == 0:
            raise ValueError("Neplatný název nemocnice, délka období nebo seznam lékařů.")
        self.hospital_name = hospital_name.strip()
        self.total_days = total_days
        self.doctors = []
        self._doctor_index = {}
        for doctor in doctors:
            if doctor.name in self._doctor_index:
                raise ValueError(f"Duplicitní lékař: {doctor.name}.")
            self._doctor_index[doctor.name] = len(self.doctors)
            self.doctors.append(doctor)

        self.rules = list(rules) if rules is not None else []
        self.shift_slots = []
        for day_index in range(total_days):
            weekday = (start_weekday + day_index) % 7
            day_count = weekend_day_doctors if weekday in (5, 6) else weekday_day_doctors
            night_count = weekend_night_doctors if weekday in (5, 6) else weekday_night_doctors
            self.shift_slots.append(ShiftSlot(len(self.shift_slots), day_index, weekday, SHIFT_DAY, day_count, day_qualifications))
            self.shift_slots.append(ShiftSlot(len(self.shift_slots), day_index, weekday, SHIFT_NIGHT, night_count, night_qualifications))

    def get_doctor_index(self, doctor_name: str) -> int:
        """Vyhledá index lékaře podle jména v čase O(1)."""
        if doctor_name not in self._doctor_index:
            raise KeyError(f"Lékař '{doctor_name}' neexistuje.")
        return self._doctor_index[doctor_name]


class Schedule:
    """Neměnná reprezentace jednoho platného rozpisu směn."""

    def __init__(self, assignments: list):
        """Uloží rozpis v kanonickém tvaru bez ohledu na pořadí lékařů na jedné směně."""
        self.assignments = tuple([tuple(sorted(slot_doctors)) for slot_doctors in assignments])

    def __eq__(self, other) -> bool:
        """Porovná dva rozpisy na úplnou shodu."""
        return isinstance(other, Schedule) and self.assignments == other.assignments

    def __hash__(self) -> int:
        """Vrátí hash rozpisu pro kontrolu unikátnosti v množině."""
        return hash(self.assignments)

    def format_for_doctors(self, scenario: HospitalScenario) -> str:
        """Vytvoří čitelnou tabulku směn po dnech a souhrn služeb každého lékaře."""
        lines = [f"=== {scenario.hospital_name} ==="]
        day_counts = [0] * len(scenario.doctors)
        night_counts = [0] * len(scenario.doctors)
        for day_index in range(scenario.total_days):
            day_slot = day_index * 2
            day_names = [str(scenario.doctors[index]) for index in self.assignments[day_slot]]
            night_names = [str(scenario.doctors[index]) for index in self.assignments[day_slot + 1]]
            for doctor_index in self.assignments[day_slot]:
                day_counts[doctor_index] += 1
            for doctor_index in self.assignments[day_slot + 1]:
                night_counts[doctor_index] += 1
            weekday = scenario.shift_slots[day_slot].weekday_name()
            lines.append(f"Den {day_index + 1:2d} ({weekday:7s}) | Denní: {', '.join(day_names)} | Noční: {', '.join(night_names)}")
        lines.append("--- Souhrn služeb ---")
        for index in range(len(scenario.doctors)):
            total = day_counts[index] + night_counts[index]
            lines.append(f"  {scenario.doctors[index]}: {total} (denní: {day_counts[index]}, noční: {night_counts[index]})")
        return "\n".join(lines)
