"""Jednoduchý doménový model nemocnice: lékař, směna, scénář a rozpis."""

SHIFT_DAY = "DAY"
SHIFT_NIGHT = "NIGHT"
SHIFT_ANY = "ANY"
WEEKDAY_NAMES = ("Pondělí", "Úterý", "Středa", "Čtvrtek", "Pátek", "Sobota", "Neděle")


class Doctor:
    """Reprezentuje jednoho lékaře, jeho atestace a preferenci typu směny."""

    def __init__(self, name: str, qualifications=None, preferred_shift_type: str = SHIFT_ANY):
        """Vytvoří lékaře a zkontroluje jeho jméno, atestace a preferenci."""
        self.name = name
        self.qualifications = set()
        if qualifications is not None:
            for item in qualifications:
                cleaned = item.strip().lower()
                if len(cleaned) > 0:
                    self.qualifications.add(cleaned)
        preference = str(preferred_shift_type).strip().upper()
        if preference not in (SHIFT_DAY, SHIFT_NIGHT, SHIFT_ANY):
            raise ValueError(f"Neplatná preference směny: {preferred_shift_type}")
        self.preferred_shift_type = preference

    @property
    def name(self) -> str:
        """Vrátí jméno lékaře."""
        return self._name

    @name.setter
    def name(self, value: str):
        """Nastaví jméno lékaře po kontrole, že není prázdné."""
        if type(value) is not str or len(value.strip()) == 0:
            raise ValueError("Jméno lékaře nesmí být prázdné.")
        self._name = value.strip()

    def has_qualification(self, qualification: str) -> bool:
        """Vrátí True, pokud lékař má zadanou atestaci."""
        return qualification.strip().lower() in self.qualifications

    def prefers_shift(self, shift_type: str) -> bool:
        """Vrátí True, pokud lékař preferuje tento typ směny."""
        return self.preferred_shift_type == shift_type

    @staticmethod
    def from_dictionary(data: dict):
        """Vytvoří objekt Doctor ze slovníku načteného z JSON."""
        return Doctor(data["name"], data.get("qualifications", []), data.get("preferred_shift_type", SHIFT_ANY))

    def __str__(self) -> str:
        """Vrátí jméno lékaře (případně i seznam jeho atestací)."""
        if len(self.qualifications) == 0:
            return self._name
        return f"{self._name} [{', '.join(sorted(list(self.qualifications)))}]"

    def __eq__(self, other) -> bool:
        """Dva lékaři jsou stejní, pokud mají stejné jméno."""
        return isinstance(other, Doctor) and self._name == other._name

    def __hash__(self) -> int:
        """Hash podle jména lékaře (nutné pro množiny set)."""
        return hash(self._name)


class ShiftSlot:
    """Reprezentuje jednu 12hodinovou směnu (denní nebo noční) v kalendáři."""

    def __init__(self, slot_index: int, day_index: int, weekday: int, shift_type: str,
                 required_doctors_count: int, required_qualifications=None):
        """Vytvoří jednu směnu a uloží její požadavky na počet lékařů a atestace."""
        if weekday < 0 or weekday > 6 or shift_type not in (SHIFT_DAY, SHIFT_NIGHT) or required_doctors_count < 0:
            raise ValueError("Neplatné parametry směny.")
        self.slot_index = slot_index
        self.day_index = day_index
        self.weekday = weekday
        self.shift_type = shift_type
        self.required_doctors_count = required_doctors_count
        self.required_qualifications = {}
        if required_qualifications is not None:
            for qualification_name, minimum_count in required_qualifications.items():
                if minimum_count > 0:
                    self.required_qualifications[qualification_name.strip().lower()] = minimum_count

    def weekday_name(self) -> str:
        """Vrátí český název dne v týdnu."""
        return WEEKDAY_NAMES[self.weekday]

    def are_qualifications_satisfied(self, assigned_doctors: list) -> bool:
        """Zkontroluje, zda vybraní lékaři splňují všechny požadované atestace směny."""
        for qualification_name, minimum_count in self.required_qualifications.items():
            found_count = 0
            for doctor in assigned_doctors:
                if doctor.has_qualification(qualification_name):
                    found_count += 1
            if found_count < minimum_count:
                return False
        return True

    def __str__(self) -> str:
        """Vrátí čitelný název dne a typu směny."""
        shift_label = "Denní" if self.shift_type == SHIFT_DAY else "Noční"
        return f"Den {self.day_index + 1} ({self.weekday_name()}) - {shift_label}"


class HospitalScenario:
    """Uchovává celý popis nemocnice: lékaře, vygenerované směny a pravidla."""

    def __init__(self, hospital_name: str, total_days: int, doctors: list, start_weekday: int = 0,
                 weekday_day_doctors: int = 1, weekend_day_doctors: int = 1,
                 weekday_night_doctors: int = 1, weekend_night_doctors: int = 1,
                 day_qualifications=None, night_qualifications=None, rules=None):
        """Vytvoří scénář nemocnice a vygeneruje denní i noční směny pro každý den."""
        if len(hospital_name.strip()) == 0 or total_days < 1 or len(doctors) == 0:
            raise ValueError("Neplatný název nemocnice, počet dnů nebo seznam lékařů.")
        self.hospital_name = hospital_name.strip()
        self.total_days = total_days
        self.doctors = []
        self._doctor_index = {}
        for doctor in doctors:
            if doctor.name in self._doctor_index:
                raise ValueError(f"Duplicitní lékař: {doctor.name}")
            self._doctor_index[doctor.name] = len(self.doctors)
            self.doctors.append(doctor)

        self.rules = list(rules) if rules is not None else []
        self.shift_slots = []
        for day_index in range(total_days):
            weekday = (start_weekday + day_index) % 7
            is_weekend = weekday == 5 or weekday == 6
            day_count = weekend_day_doctors if is_weekend else weekday_day_doctors
            night_count = weekend_night_doctors if is_weekend else weekday_night_doctors
            day_slot = ShiftSlot(len(self.shift_slots), day_index, weekday, SHIFT_DAY, day_count, day_qualifications)
            self.shift_slots.append(day_slot)
            night_slot = ShiftSlot(len(self.shift_slots), day_index, weekday, SHIFT_NIGHT, night_count, night_qualifications)
            self.shift_slots.append(night_slot)

    def get_doctor_index(self, doctor_name: str) -> int:
        """Vrátí pořadové číslo lékaře podle jeho jména."""
        if doctor_name not in self._doctor_index:
            raise KeyError(f"Lékař '{doctor_name}' neexistuje.")
        return self._doctor_index[doctor_name]


class Schedule:
    """Uchovává jeden kompletní nalezený rozpis směn."""

    def __init__(self, assignments: list):
        """Seřadí indexy lékařů na každé směně, aby nezáleželo na jejich pořadí."""
        sorted_slots = []
        for slot_doctors in assignments:
            sorted_slots.append(tuple(sorted(slot_doctors)))
        self.assignments = tuple(sorted_slots)

    def __eq__(self, other) -> bool:
        """Dva rozpisy jsou stejné, pokud mají stejné obsazení všech směn."""
        return isinstance(other, Schedule) and self.assignments == other.assignments

    def __hash__(self) -> int:
        """Hash rozpisu pro kontrolu duplicit v množině."""
        return hash(self.assignments)

    def format_for_doctors(self, scenario: HospitalScenario) -> str:
        """Vytvoří přehlednou tabulku směn po dnech a souhrn služeb každého lékaře."""
        lines = [f"=== {scenario.hospital_name} ==="]
        day_counts = [0] * len(scenario.doctors)
        night_counts = [0] * len(scenario.doctors)

        for day_index in range(scenario.total_days):
            day_slot = day_index * 2
            day_names = []
            for doctor_index in self.assignments[day_slot]:
                day_names.append(str(scenario.doctors[doctor_index]))
                day_counts[doctor_index] += 1
            night_names = []
            for doctor_index in self.assignments[day_slot + 1]:
                night_names.append(str(scenario.doctors[doctor_index]))
                night_counts[doctor_index] += 1
            weekday = scenario.shift_slots[day_slot].weekday_name()
            lines.append(f"Den {day_index + 1:2d} ({weekday:7s}) | Denní: {', '.join(day_names)} | Noční: {', '.join(night_names)}")

        lines.append("--- Souhrn služeb ---")
        for index in range(len(scenario.doctors)):
            total = day_counts[index] + night_counts[index]
            lines.append(f"  {scenario.doctors[index]}: {total} (denní: {day_counts[index]}, noční: {night_counts[index]})")
        return "\n".join(lines)
