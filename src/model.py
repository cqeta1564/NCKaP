"""Doménový model nemocnice: lékaři, 12hodinové směny, scénář a nalezený rozpis."""

SHIFT_DAY = "DAY"
SHIFT_NIGHT = "NIGHT"
SHIFT_ANY = "ANY"
ALLOWED_SHIFT_PREFERENCES = (SHIFT_DAY, SHIFT_NIGHT, SHIFT_ANY)
WEEKDAY_NAMES = ("Pondělí", "Úterý", "Středa", "Čtvrtek", "Pátek", "Sobota", "Neděle")


class Doctor:
    """Reprezentuje lékaře včetně jeho atestací a nezávazné preference směn."""

    def __init__(self, name: str, qualifications=None, preferred_shift_type: str = SHIFT_ANY):
        """Inicializuje lékaře a zvaliduje jméno, atestace i preferenci směny."""
        self.name = name
        self.qualifications = qualifications if qualifications is not None else []
        self.preferred_shift_type = preferred_shift_type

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

    @property
    def qualifications(self) -> set:
        """Vrátí kopii množiny atestací lékaře."""
        return set(self._qualifications)

    @qualifications.setter
    def qualifications(self, values):
        """Nastaví a normalizuje atestace lékaře."""
        if type(values) not in (list, tuple, set):
            raise ValueError("Atestace musí být zadány jako seznam, n-tice nebo množina.")
        normalized = set()
        for item in values:
            if type(item) is not str or len(item.strip()) == 0:
                raise ValueError("Každá atestace musí být neprázdný řetězec.")
            normalized.add(item.strip().lower())
        self._qualifications = normalized

    @property
    def preferred_shift_type(self) -> str:
        """Vrátí preferovaný typ směny (DAY, NIGHT nebo ANY)."""
        return self._preferred_shift_type

    @preferred_shift_type.setter
    def preferred_shift_type(self, value: str):
        """Nastaví a zvaliduje preferenci typu směny."""
        if type(value) is not str or value.strip().upper() not in ALLOWED_SHIFT_PREFERENCES:
            raise ValueError(f"Nepovolená preference směny: {value}.")
        self._preferred_shift_type = value.strip().upper()

    def has_qualification(self, qualification: str) -> bool:
        """Ověří, zda lékař vlastní zadanou atestaci."""
        return type(qualification) is str and qualification.strip().lower() in self._qualifications

    def prefers_shift(self, shift_type: str) -> bool:
        """Zjistí, zda zadaný typ směny odpovídá preferenci lékaře."""
        return self._preferred_shift_type == shift_type

    @staticmethod
    def from_dictionary(data: dict):
        """Vytvoří instanci lékaře ze slovníku načteného z JSON konfigurace."""
        if type(data) is not dict or "name" not in data:
            raise ValueError("Záznam lékaře musí obsahovat klíč 'name'.")
        return Doctor(data["name"], data.get("qualifications", []), data.get("preferred_shift_type", SHIFT_ANY))

    def __str__(self) -> str:
        """Vrátí čitelný popis lékaře včetně případných atestací."""
        if len(self._qualifications) == 0:
            return self._name
        return f"{self._name} [{', '.join(sorted(list(self._qualifications)))}]"

    def __eq__(self, other) -> bool:
        """Porovná dva lékaře podle jejich jména."""
        return isinstance(other, Doctor) and self._name == other._name

    def __hash__(self) -> int:
        """Vrátí hash lékaře odvozený z jeho jména."""
        return hash(self._name)


class ShiftSlot:
    """Reprezentuje jednu denní nebo noční 12hodinovou směnu a její požadavky."""

    def __init__(self, slot_index: int, day_index: int, weekday: int, shift_type: str,
                 required_doctors_count: int, required_qualifications=None):
        """Inicializuje směnu a zvaliduje požadovaný počet lékařů i atestace."""
        if type(weekday) is not int or weekday < 0 or weekday > 6:
            raise ValueError("Den v týdnu musí být v rozsahu 0 až 6.")
        if shift_type not in (SHIFT_DAY, SHIFT_NIGHT):
            raise ValueError("Typ směny musí být DAY nebo NIGHT.")
        if type(required_doctors_count) is not int or required_doctors_count < 0:
            raise ValueError("Požadovaný počet lékařů musí být nezáporné celé číslo.")

        self.slot_index = slot_index
        self.day_index = day_index
        self.weekday = weekday
        self.shift_type = shift_type
        self.required_doctors_count = required_doctors_count
        self.required_qualifications = {}
        for qualification_name, minimum_count in (required_qualifications or {}).items():
            if type(minimum_count) is not int or minimum_count < 0 or minimum_count > required_doctors_count:
                raise ValueError("Neplatný minimální počet lékařů s atestací.")
            if minimum_count > 0:
                self.required_qualifications[qualification_name.strip().lower()] = minimum_count

    def weekday_name(self) -> str:
        """Vrátí český název dne v týdnu."""
        return WEEKDAY_NAMES[self.weekday]

    def are_qualifications_satisfied(self, assigned_doctors: list) -> bool:
        """Ověří, zda vybraná skupina lékařů splňuje všechny požadované atestace směny."""
        for qualification_name, minimum_count in self.required_qualifications.items():
            matching = sum(1 for doctor in assigned_doctors if doctor.has_qualification(qualification_name))
            if matching < minimum_count:
                return False
        return True

    def __str__(self) -> str:
        """Vrátí čitelný popis dne a typu směny."""
        label = "Denní" if self.shift_type == SHIFT_DAY else "Noční"
        return f"Den {self.day_index + 1} ({self.weekday_name()}) - {label}"


class HospitalScenario:
    """Sdružuje lékaře, vygenerované směny plánovaného období a aktivní pravidla."""

    def __init__(self, hospital_name: str, total_days: int, doctors: list, start_weekday: int = 0,
                 weekday_day_doctors: int = 1, weekend_day_doctors: int = 1,
                 weekday_night_doctors: int = 1, weekend_night_doctors: int = 1,
                 day_qualifications=None, night_qualifications=None, rules=None):
        """Vytvoří scénář nemocnice a vygeneruje chronologický seznam směn."""
        if type(hospital_name) is not str or len(hospital_name.strip()) == 0:
            raise ValueError("Název nemocnice musí být neprázdný řetězec.")
        if type(total_days) is not int or total_days < 1:
            raise ValueError("Počet dnů musí být celé číslo alespoň 1.")
        if type(doctors) is not list or len(doctors) == 0:
            raise ValueError("Scénář musí obsahovat alespoň jednoho lékaře.")

        self.hospital_name = hospital_name.strip()
        self.total_days = total_days
        self.start_weekday = start_weekday
        self.doctors = []
        self._doctor_index_by_name = {}
        for doctor in doctors:
            if not isinstance(doctor, Doctor) or doctor.name in self._doctor_index_by_name:
                raise ValueError(f"Neplatný nebo duplicitní lékař ve scénáři: {doctor}.")
            self._doctor_index_by_name[doctor.name] = len(self.doctors)
            self.doctors.append(doctor)

        self.rules = list(rules) if rules is not None else []
        self.shift_slots = []
        for day_index in range(total_days):
            weekday = (start_weekday + day_index) % 7
            is_weekend = weekday in (5, 6)
            day_count = weekend_day_doctors if is_weekend else weekday_day_doctors
            night_count = weekend_night_doctors if is_weekend else weekday_night_doctors
            self.shift_slots.append(ShiftSlot(len(self.shift_slots), day_index, weekday, SHIFT_DAY, day_count, day_qualifications))
            self.shift_slots.append(ShiftSlot(len(self.shift_slots), day_index, weekday, SHIFT_NIGHT, night_count, night_qualifications))

    def get_doctor_index(self, doctor_name: str) -> int:
        """Vyhledá index lékaře podle jeho jména v čase O(1)."""
        if doctor_name not in self._doctor_index_by_name:
            raise KeyError(f"Lékař '{doctor_name}' ve scénáři neexistuje.")
        return self._doctor_index_by_name[doctor_name]


class Schedule:
    """Neměnná reprezentace jednoho platného rozpisu lékařských směn."""

    def __init__(self, assignments: list):
        """Vytvoří kanonický neměnný rozpis ze seznamu obsazení jednotlivých směn."""
        if type(assignments) not in (list, tuple) or len(assignments) == 0:
            raise ValueError("Rozpis nesmí být prázdný.")
        self.assignments = tuple([tuple(sorted(slot_doctors)) for slot_doctors in assignments])

    def __len__(self) -> int:
        """Vrátí počet směn v rozpisu."""
        return len(self.assignments)

    def __eq__(self, other) -> bool:
        """Porovná dva rozpisy na úplnou shodu obsazení."""
        return isinstance(other, Schedule) and self.assignments == other.assignments

    def __hash__(self) -> int:
        """Vrátí hash rozpisu pro ukládání do množiny bez duplicit."""
        return hash(self.assignments)

    def format_for_doctors(self, scenario: HospitalScenario) -> str:
        """Vytvoří čitelnou tabulku směn po dnech včetně souhrnu úvazků lékařů."""
        lines = [f"=== Rozpis služeb: {scenario.hospital_name} ==="]
        day_counts = [0] * len(scenario.doctors)
        night_counts = [0] * len(scenario.doctors)
        for day_index in range(scenario.total_days):
            day_slot = day_index * 2
            weekday = scenario.shift_slots[day_slot].weekday_name()
            day_names = [str(scenario.doctors[index]) for index in self.assignments[day_slot]]
            night_names = [str(scenario.doctors[index]) for index in self.assignments[day_slot + 1]]
            for doctor_index in self.assignments[day_slot]:
                day_counts[doctor_index] += 1
            for doctor_index in self.assignments[day_slot + 1]:
                night_counts[doctor_index] += 1
            lines.append(
                f"Den {day_index + 1:2d} ({weekday:7s}) | "
                f"Denní: {', '.join(day_names) or '-'} | Noční: {', '.join(night_names) or '-'}"
            )
        lines.append("--- Souhrn služeb ---")
        for index in range(len(scenario.doctors)):
            total = day_counts[index] + night_counts[index]
            lines.append(f"  {scenario.doctors[index]}: celkem {total} (denní: {day_counts[index]}, noční: {night_counts[index]})")
        return "\n".join(lines)

    def to_dictionary(self, scenario: HospitalScenario) -> dict:
        """Převede rozpis do slovníku vhodného pro export do JSON."""
        days = []
        for day_index in range(scenario.total_days):
            day_slot = day_index * 2
            days.append({
                "day_number": day_index + 1,
                "weekday": scenario.shift_slots[day_slot].weekday_name(),
                "day_shift": [scenario.doctors[index].name for index in self.assignments[day_slot]],
                "night_shift": [scenario.doctors[index].name for index in self.assignments[day_slot + 1]],
            })
        return {"hospital_name": scenario.hospital_name, "days": days}
