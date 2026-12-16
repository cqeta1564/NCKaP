"""Modul obsahující konkrétní implementace pravidel plánování lékařských směn."""

from src.model.doctor import ALLOWED_SHIFT_PREFERENCES, SHIFT_ANY, SHIFT_DAY, SHIFT_NIGHT
from src.model.hospital_scenario import HospitalScenario
from src.model.shift_slot import ShiftSlot, WEEKDAY_NAMES
from src.rules.rule_interface import SchedulingRuleInterface

RULE_MAX_ONE_PER_DAY = "MAX_ONE_SHIFT_PER_DAY"
RULE_REST_AFTER_NIGHT = "REST_AFTER_NIGHT"
RULE_MAX_CONSECUTIVE = "MAX_CONSECUTIVE"
RULE_DOCTOR_AVAILABILITY = "DOCTOR_AVAILABILITY"
RULE_SHIFT_COUNT_LIMIT = "SHIFT_COUNT_LIMIT"
RULE_DOCTOR_PAIR = "DOCTOR_PAIR"

CONSECUTIVE_NIGHT_SHIFTS = "NIGHT_SHIFTS"
CONSECUTIVE_DAY_SHIFTS = "DAY_SHIFTS"
CONSECUTIVE_WORKING_DAYS = "WORKING_DAYS"
ALLOWED_CONSECUTIVE_MODES = (
    CONSECUTIVE_NIGHT_SHIFTS,
    CONSECUTIVE_DAY_SHIFTS,
    CONSECUTIVE_WORKING_DAYS,
)

SCOPE_TOTAL = "TOTAL"
SCOPE_PER_WEEK = "PER_WEEK"
ALLOWED_LIMIT_SCOPES = (SCOPE_TOTAL, SCOPE_PER_WEEK)

PAIR_FORBIDDEN_TOGETHER = "FORBIDDEN_TOGETHER"
PAIR_REQUIRES_PARTNER = "REQUIRES_PARTNER"
ALLOWED_PAIR_MODES = (PAIR_FORBIDDEN_TOGETHER, PAIR_REQUIRES_PARTNER)


class MaxOneShiftPerDayRule(SchedulingRuleInterface):
    """Zakazuje, aby lékař sloužil denní i noční směnu v průběhu jednoho kalendářního dne."""

    def __init__(self, doctor_name=None):
        """
        Inicializuje pravidlo maximálně jedné směny denně.

        :param doctor_name: Jméno konkrétního lékaře nebo None, pokud platí pro všechny.
        """
        if doctor_name is not None and (type(doctor_name) is not str or len(doctor_name.strip()) == 0):
            raise ValueError("Jméno lékaře v pravidle musí být neprázdný řetězec nebo None.")
        self._doctor_name = doctor_name.strip() if doctor_name is not None else None

    def is_doctor_allowed_on_slot(
        self,
        doctor_index: int,
        slot: ShiftSlot,
        scenario: HospitalScenario,
    ) -> bool:
        """
        Staticky nezakazuje žádnou jednotlivou směnu.

        :param doctor_index: Index lékaře.
        :param slot: Směna v kalendáři.
        :param scenario: Scénář nemocnice.
        :return: Vždy True.
        """
        return True

    def is_partial_valid(
        self,
        assignments: list,
        slot_index: int,
        scenario: HospitalScenario,
    ) -> bool:
        """
        Při obsazení noční směny zkontroluje, že žádný z lékařů nesloužil ranní směnu téhož dne.

        :param assignments: Dosud obsazené směny.
        :param slot_index: Index aktuálně obsazené směny.
        :param scenario: Scénář nemocnice.
        :return: True, pokud nedošlo k souběhu denní a noční směny u dotčených lékařů.
        """
        slot = scenario.get_slot(slot_index)
        if slot.shift_type != SHIFT_NIGHT:
            return True
        day_doctors = assignments[slot_index - 1]
        night_doctors = assignments[slot_index]
        target_index = (
            scenario.get_doctor_index(self._doctor_name) if self._doctor_name is not None else None
        )
        for doctor_index in night_doctors:
            if target_index is not None and doctor_index != target_index:
                continue
            if doctor_index in day_doctors:
                return False
        return True

    def is_complete_valid(self, assignments: list, scenario: HospitalScenario) -> bool:
        """
        Ověří zákaz dvou směn v jednom dni napříč všemi dny kompletního rozpisu.

        :param assignments: Kompletní přiřazení směn.
        :param scenario: Scénář nemocnice.
        :return: True, pokud je pravidlo splněno ve všech dnech.
        """
        for day_index in range(scenario.total_days):
            night_slot_index = day_index * 2 + 1
            if not self.is_partial_valid(assignments, night_slot_index, scenario):
                return False
        return True

    def to_dictionary(self) -> dict:
        """
        Vrátí slovníkovou reprezentaci pravidla.

        :return: Slovník pro JSON konfiguraci.
        """
        return {
            "type": RULE_MAX_ONE_PER_DAY,
            "doctor_name": self._doctor_name,
        }

    def describe(self) -> str:
        """
        Vrátí český popis pravidla.

        :return: Popis pravidla.
        """
        target = self._doctor_name if self._doctor_name is not None else "Každý lékař"
        return f"{target} smí pracovat maximálně na jedné směně denně."


class RestAfterNightShiftRule(SchedulingRuleInterface):
    """Zakazuje nástup lékaře na denní směnu bezprostředně po odsloužené noční směně."""

    def __init__(self, doctor_name=None):
        """
        Inicializuje pravidlo povinného odpočinku po noční směně.

        :param doctor_name: Jméno konkrétního lékaře nebo None pro všechny lékaře.
        """
        if doctor_name is not None and (type(doctor_name) is not str or len(doctor_name.strip()) == 0):
            raise ValueError("Jméno lékaře musí být neprázdný řetězec nebo None.")
        self._doctor_name = doctor_name.strip() if doctor_name is not None else None

    def is_doctor_allowed_on_slot(
        self,
        doctor_index: int,
        slot: ShiftSlot,
        scenario: HospitalScenario,
    ) -> bool:
        """
        Staticky nezakazuje žádnou samostatnou směnu.

        :param doctor_index: Index lékaře.
        :param slot: Směna v kalendáři.
        :param scenario: Scénář nemocnice.
        :return: Vždy True.
        """
        return True

    def is_partial_valid(
        self,
        assignments: list,
        slot_index: int,
        scenario: HospitalScenario,
    ) -> bool:
        """
        Při obsazení denní směny od 2. dne výše ověří, že lékař nesloužil předchozí noc.

        :param assignments: Dosud obsazené směny.
        :param slot_index: Index aktuálně obsazené směny.
        :param scenario: Scénář nemocnice.
        :return: True, pokud je dodržen odpočinek po noční směně.
        """
        slot = scenario.get_slot(slot_index)
        if slot.shift_type != SHIFT_DAY or slot.day_index == 0:
            return True
        previous_night_doctors = assignments[slot_index - 1]
        current_day_doctors = assignments[slot_index]
        target_index = (
            scenario.get_doctor_index(self._doctor_name) if self._doctor_name is not None else None
        )
        for doctor_index in current_day_doctors:
            if target_index is not None and doctor_index != target_index:
                continue
            if doctor_index in previous_night_doctors:
                return False
        return True

    def is_complete_valid(self, assignments: list, scenario: HospitalScenario) -> bool:
        """
        Ověří odpočinek po noční směně v celém rozpisu.

        :param assignments: Kompletní přiřazení směn.
        :param scenario: Scénář nemocnice.
        :return: True, pokud žádný dotčený lékař nejde po noční ihned na denní.
        """
        for day_index in range(1, scenario.total_days):
            day_slot_index = day_index * 2
            if not self.is_partial_valid(assignments, day_slot_index, scenario):
                return False
        return True

    def to_dictionary(self) -> dict:
        """
        Vrátí slovníkovou reprezentaci pravidla.

        :return: Slovník pro JSON konfiguraci.
        """
        return {
            "type": RULE_REST_AFTER_NIGHT,
            "doctor_name": self._doctor_name,
        }

    def describe(self) -> str:
        """
        Vrátí český popis pravidla.

        :return: Popis pravidla.
        """
        target = self._doctor_name if self._doctor_name is not None else "Žádný lékař"
        return f"{target}: po noční směně nesmí následující den nastoupit na denní směnu."


class MaxConsecutiveRule(SchedulingRuleInterface):
    """Omezuje maximální počet po sobě jdoucích nočních směn, denních směn nebo pracovních dnů."""

    def __init__(self, max_consecutive: int, mode: str = CONSECUTIVE_WORKING_DAYS, doctor_name=None):
        """
        Inicializuje pravidlo maximální souvislé řady služeb či pracovních dnů.

        :param max_consecutive: Maximální povolený počet po sobě jdoucích výskytů (alespoň 1).
        :param mode: Režim počítání (NIGHT_SHIFTS, DAY_SHIFTS nebo WORKING_DAYS).
        :param doctor_name: Jméno konkrétního lékaře nebo None pro všechny lékaře.
        """
        if type(max_consecutive) is not int or max_consecutive < 1:
            raise ValueError("Maximální počet po sobě jdoucích služeb musí být celé číslo alespoň 1.")
        if type(mode) is not str or mode.strip().upper() not in ALLOWED_CONSECUTIVE_MODES:
            raise ValueError(f"Nepovolený režim souvislé řady: {mode}.")
        if doctor_name is not None and (type(doctor_name) is not str or len(doctor_name.strip()) == 0):
            raise ValueError("Jméno lékaře musí být neprázdný řetězec nebo None.")

        self._max_consecutive = max_consecutive
        self._mode = mode.strip().upper()
        self._doctor_name = doctor_name.strip() if doctor_name is not None else None

    def is_doctor_allowed_on_slot(
        self,
        doctor_index: int,
        slot: ShiftSlot,
        scenario: HospitalScenario,
    ) -> bool:
        """
        Staticky nezakazuje žádnou samostatnou směnu.

        :param doctor_index: Index lékaře.
        :param slot: Směna v kalendáři.
        :param scenario: Scénář nemocnice.
        :return: Vždy True.
        """
        return True

    def _worked_on_day(self, doctor_index: int, day_index: int, assignments: list, max_filled_slot: int) -> bool:
        """
        Zjistí, zda lékař v zadaný den slouží podle zvoleného režimu sledování.

        :param doctor_index: Index sledovaného lékaře.
        :param day_index: Index kontrolovaného dne.
        :param assignments: Dosud vyplněná přiřazení směn.
        :param max_filled_slot: Nejvyšší dosud obsazený index směny.
        :return: True, pokud se den započítává do souvislé řady lékaře.
        """
        day_slot = day_index * 2
        night_slot = day_slot + 1
        worked_day = day_slot <= max_filled_slot and doctor_index in assignments[day_slot]
        worked_night = night_slot <= max_filled_slot and doctor_index in assignments[night_slot]

        if self._mode == CONSECUTIVE_DAY_SHIFTS:
            return worked_day
        if self._mode == CONSECUTIVE_NIGHT_SHIFTS:
            return worked_night
        return worked_day or worked_night

    def is_partial_valid(
        self,
        assignments: list,
        slot_index: int,
        scenario: HospitalScenario,
    ) -> bool:
        """
        Spočítá délku aktuální souvislé řady směrem zpět od obsazeného dne a porovná s limitem.

        :param assignments: Dosud obsazené směny.
        :param slot_index: Index právě obsazené směny.
        :param scenario: Scénář nemocnice.
        :return: True, pokud žádný dotčený lékař nepřekročil povolenou délku řady.
        """
        slot = scenario.get_slot(slot_index)
        if self._mode == CONSECUTIVE_NIGHT_SHIFTS and slot.shift_type != SHIFT_NIGHT:
            return True
        if self._mode == CONSECUTIVE_DAY_SHIFTS and slot.shift_type != SHIFT_DAY:
            return True

        target_index = (
            scenario.get_doctor_index(self._doctor_name) if self._doctor_name is not None else None
        )
        for doctor_index in assignments[slot_index]:
            if target_index is not None and doctor_index != target_index:
                continue
            streak_length = 0
            current_day = slot.day_index
            while current_day >= 0 and self._worked_on_day(
                doctor_index, current_day, assignments, slot_index
            ):
                streak_length += 1
                if streak_length > self._max_consecutive:
                    return False
                current_day -= 1
        return True

    def is_complete_valid(self, assignments: list, scenario: HospitalScenario) -> bool:
        """
        Ověří dodržení maximální souvislé řady v celém rozpisu.

        :param assignments: Kompletní přiřazení směn.
        :param scenario: Scénář nemocnice.
        :return: True, pokud pravidlo platí v celém období.
        """
        for slot_index in range(len(assignments)):
            if not self.is_partial_valid(assignments, slot_index, scenario):
                return False
        return True

    def to_dictionary(self) -> dict:
        """
        Vrátí slovníkovou reprezentaci pravidla.

        :return: Slovník pro JSON konfiguraci.
        """
        return {
            "type": RULE_MAX_CONSECUTIVE,
            "max_consecutive": self._max_consecutive,
            "mode": self._mode,
            "doctor_name": self._doctor_name,
        }

    def describe(self) -> str:
        """
        Vrátí český popis pravidla.

        :return: Popis pravidla.
        """
        target = self._doctor_name if self._doctor_name is not None else "Každý lékař"
        mode_labels = {
            CONSECUTIVE_NIGHT_SHIFTS: "nočních směn v řadě",
            CONSECUTIVE_DAY_SHIFTS: "denních směn v řadě",
            CONSECUTIVE_WORKING_DAYS: "pracovních dnů v řadě",
        }
        return f"{target}: maximálně {self._max_consecutive} {mode_labels[self._mode]}."


class DoctorAvailabilityRule(SchedulingRuleInterface):
    """Definuje individuální dostupnost lékaře (dovolená, zakázané dny v týdnu, výjimky, typ směny)."""

    def __init__(
        self,
        doctor_name: str,
        forbidden_days=None,
        forbidden_weekdays=None,
        exception_days=None,
        allowed_shift_type: str = SHIFT_ANY,
        from_day: int = 0,
        to_day=None,
    ):
        """
        Inicializuje pravidlo dostupnosti konkrétního lékaře v zadaném časovém úseku.

        :param doctor_name: Jméno dotčeného lékaře.
        :param forbidden_days: Kolekce indexů konkrétních zakázaných dnů (od 0).
        :param forbidden_weekdays: Kolekce zakázaných dnů v týdnu (0 = Pondělí až 6 = Neděle).
        :param exception_days: Kolekce indexů dnů vyjmutých ze zákazu forbidden_weekdays.
        :param allowed_shift_type: Povolený typ směny v daném období (DAY, NIGHT nebo ANY).
        :param from_day: Počáteční index dne platnosti pravidla (včetně).
        :param to_day: Koncový index dne platnosti pravidla (včetně) nebo None do konce období.
        """
        if type(doctor_name) is not str or len(doctor_name.strip()) == 0:
            raise ValueError("Pravidlo dostupnosti vyžaduje neprázdné jméno lékaře.")
        if type(allowed_shift_type) is not str or allowed_shift_type.strip().upper() not in ALLOWED_SHIFT_PREFERENCES:
            raise ValueError(f"Nepovolený typ směny v dostupnosti: {allowed_shift_type}.")
        if type(from_day) is not int or from_day < 0:
            raise ValueError("Počáteční den platnosti musí být nezáporné celé číslo.")
        if to_day is not None and (type(to_day) is not int or to_day < from_day):
            raise ValueError("Koncový den platnosti musí být celé číslo větší nebo rovné from_day.")

        self._doctor_name = doctor_name.strip()
        self._forbidden_days = self._validate_int_set(forbidden_days, 0, None, "forbidden_days")
        self._forbidden_weekdays = self._validate_int_set(forbidden_weekdays, 0, 6, "forbidden_weekdays")
        self._exception_days = self._validate_int_set(exception_days, 0, None, "exception_days")
        self._allowed_shift_type = allowed_shift_type.strip().upper()
        self._from_day = from_day
        self._to_day = to_day

    @staticmethod
    def _validate_int_set(values, minimum_value: int, maximum_value, field_name: str) -> set:
        """
        Zvaliduje kolekci celočíselných indexů dnů a převede ji na množinu pro O(1) dotazy.

        :param values: Vstupní kolekce čísel nebo None.
        :param minimum_value: Minimální povolená hodnota.
        :param maximum_value: Maximální povolená hodnota nebo None.
        :param field_name: Název pole pro chybové hlášení.
        :return: Množina zvalidovaných celých čísel.
        """
        if values is None:
            return set()
        if type(values) not in (list, tuple, set):
            raise ValueError(f"Pole {field_name} musí být seznam, n-tice nebo množina.")
        result = set()
        for number in values:
            if type(number) is not int or number < minimum_value:
                raise ValueError(f"Neplatná hodnota v poli {field_name}: {number}.")
            if maximum_value is not None and number > maximum_value:
                raise ValueError(f"Hodnota mimo rozsah v poli {field_name}: {number}.")
            result.add(number)
        return result

    def is_doctor_allowed_on_slot(
        self,
        doctor_index: int,
        slot: ShiftSlot,
        scenario: HospitalScenario,
    ) -> bool:
        """
        Ověří, zda daný lékař smí nastoupit na zadanou směnu podle své dostupnosti.

        :param doctor_index: Index testovaného lékaře.
        :param slot: Cílová směna.
        :param scenario: Scénář nemocnice.
        :return: True, pokud lékař na směně pracovat smí, jinak False.
        """
        target_index = scenario.get_doctor_index(self._doctor_name)
        if doctor_index != target_index:
            return True
        if slot.day_index < self._from_day:
            return True
        if self._to_day is not None and slot.day_index > self._to_day:
            return True
        if slot.day_index in self._forbidden_days:
            return False
        if slot.weekday in self._forbidden_weekdays and slot.day_index not in self._exception_days:
            return False
        if self._allowed_shift_type != SHIFT_ANY and slot.shift_type != self._allowed_shift_type:
            return False
        return True

    def is_partial_valid(
        self,
        assignments: list,
        slot_index: int,
        scenario: HospitalScenario,
    ) -> bool:
        """
        Ověří, že na aktuálně obsazené směně není lékař v rozporu se svou dostupností.

        :param assignments: Dosud obsazené směny.
        :param slot_index: Index právě obsazené směny.
        :param scenario: Scénář nemocnice.
        :return: True, pokud jsou všichni lékaři na směně dostupní.
        """
        slot = scenario.get_slot(slot_index)
        for doctor_index in assignments[slot_index]:
            if not self.is_doctor_allowed_on_slot(doctor_index, slot, scenario):
                return False
        return True

    def is_complete_valid(self, assignments: list, scenario: HospitalScenario) -> bool:
        """
        Ověří dostupnost lékaře na všech směnách kompletního rozpisu.

        :param assignments: Kompletní přiřazení směn.
        :param scenario: Scénář nemocnice.
        :return: True, pokud nebyla porušena dostupnost na žádné směně.
        """
        for slot_index in range(len(assignments)):
            if not self.is_partial_valid(assignments, slot_index, scenario):
                return False
        return True

    def to_dictionary(self) -> dict:
        """
        Vrátí slovníkovou reprezentaci pravidla dostupnosti.

        :return: Slovník pro JSON konfiguraci.
        """
        return {
            "type": RULE_DOCTOR_AVAILABILITY,
            "doctor_name": self._doctor_name,
            "forbidden_days": sorted(list(self._forbidden_days)),
            "forbidden_weekdays": sorted(list(self._forbidden_weekdays)),
            "exception_days": sorted(list(self._exception_days)),
            "allowed_shift_type": self._allowed_shift_type,
            "from_day": self._from_day,
            "to_day": self._to_day,
        }

    def describe(self) -> str:
        """
        Vrátí čitelný český popis omezení dostupnosti lékaře.

        :return: Popis pravidla.
        """
        parts = [f"Dostupnost ({self._doctor_name})"]
        if len(self._forbidden_days) > 0:
            human_days = [str(day + 1) for day in sorted(list(self._forbidden_days))]
            parts.append("volno dny: " + ", ".join(human_days))
        if len(self._forbidden_weekdays) > 0:
            day_names = [WEEKDAY_NAMES[day] for day in sorted(list(self._forbidden_weekdays))]
            parts.append("nepracuje: " + ", ".join(day_names))
        if len(self._exception_days) > 0:
            exceptions = [str(day + 1) for day in sorted(list(self._exception_days))]
            parts.append("výjimka dny: " + ", ".join(exceptions))
        if self._allowed_shift_type != SHIFT_ANY:
            parts.append(f"pouze směny: {self._allowed_shift_type}")
        if self._from_day > 0 or self._to_day is not None:
            end_label = str(self._to_day + 1) if self._to_day is not None else "konec"
            parts.append(f"platnost dny {self._from_day + 1}..{end_label}")
        return " | ".join(parts)


class ShiftCountLimitRule(SchedulingRuleInterface):
    """Omezuje minimální a maximální počet odsloužených směn za týden nebo za celé období."""

    def __init__(
        self,
        doctor_name=None,
        scope: str = SCOPE_TOTAL,
        shift_type: str = SHIFT_ANY,
        min_shifts: int = 0,
        max_shifts=None,
    ):
        """
        Inicializuje limit počtu směn s podporou včasného ořezávání větví.

        :param doctor_name: Jméno konkrétního lékaře nebo None pro každého lékaře.
        :param scope: Časový rozsah limitu (TOTAL nebo PER_WEEK).
        :param shift_type: Typ počítaných směn (ANY, DAY nebo NIGHT).
        :param min_shifts: Minimální požadovaný počet směn v rozsahu.
        :param max_shifts: Maximální povolený počet směn v rozsahu nebo None.
        """
        if doctor_name is not None and (type(doctor_name) is not str or len(doctor_name.strip()) == 0):
            raise ValueError("Jméno lékaře musí být neprázdný řetězec nebo None.")
        if type(scope) is not str or scope.strip().upper() not in ALLOWED_LIMIT_SCOPES:
            raise ValueError(f"Nepovolený rozsah limitu směn: {scope}.")
        if type(shift_type) is not str or shift_type.strip().upper() not in ALLOWED_SHIFT_PREFERENCES:
            raise ValueError(f"Nepovolený typ směny v limitu: {shift_type}.")
        if type(min_shifts) is not int or min_shifts < 0:
            raise ValueError("Minimální počet směn musí být nezáporné celé číslo.")
        if max_shifts is not None and (type(max_shifts) is not int or max_shifts < min_shifts):
            raise ValueError("Maximální počet směn musí být celé číslo větší nebo rovné min_shifts.")

        self._doctor_name = doctor_name.strip() if doctor_name is not None else None
        self._scope = scope.strip().upper()
        self._shift_type = shift_type.strip().upper()
        self._min_shifts = min_shifts
        self._max_shifts = max_shifts

    def is_doctor_allowed_on_slot(
        self,
        doctor_index: int,
        slot: ShiftSlot,
        scenario: HospitalScenario,
    ) -> bool:
        """
        Staticky nezakazuje konkrétní směnu bez znalosti historie rozpisu.

        :param doctor_index: Index lékaře.
        :param slot: Směna v kalendáři.
        :param scenario: Scénář nemocnice.
        :return: Vždy True.
        """
        return True

    def _slot_matches_type(self, slot: ShiftSlot) -> bool:
        """
        Zjistí, zda se daná směna započítává do sledovaného typu směn.

        :param slot: Testovaná směna.
        :return: True, pokud typ směny odpovídá filtru pravidla.
        """
        return self._shift_type == SHIFT_ANY or slot.shift_type == self._shift_type

    def _window_slot_bounds(self, day_index: int, scenario: HospitalScenario) -> tuple:
        """
        Vrátí počáteční a koncový index směny pro aktuálně kontrolované okno (týden nebo celé období).

        :param day_index: Index aktuálního dne.
        :param scenario: Scénář nemocnice.
        :return: Dvojice (start_slot_index, end_slot_index).
        """
        if self._scope == SCOPE_TOTAL:
            return 0, scenario.total_days * 2 - 1
        week_start_day = (day_index // 7) * 7
        week_end_day = min(week_start_day + 6, scenario.total_days - 1)
        return week_start_day * 2, week_end_day * 2 + 1

    def is_partial_valid(
        self,
        assignments: list,
        slot_index: int,
        scenario: HospitalScenario,
    ) -> bool:
        """
        Ověří, že žádný sledovaný lékař nepřekročil maximum ani neztratil šanci splnit minimum.

        :param assignments: Dosud obsazené směny.
        :param slot_index: Index právě obsazené směny.
        :param scenario: Scénář nemocnice.
        :return: True, pokud jsou limity dosud splněny i dosažitelné.
        """
        current_slot = scenario.get_slot(slot_index)
        window_start, window_end = self._window_slot_bounds(current_slot.day_index, scenario)

        if self._doctor_name is not None:
            target_index = scenario.get_doctor_index(self._doctor_name)
            if self._min_shifts == 0 and target_index not in assignments[slot_index]:
                return True
            checked_doctors = [target_index]
        else:
            checked_doctors = list(range(len(scenario.doctors)))

        remaining_matching_slots = 0
        if self._min_shifts > 0:
            for future_slot_index in range(slot_index + 1, window_end + 1):
                future_slot = scenario.get_slot(future_slot_index)
                if future_slot.required_doctors_count > 0 and self._slot_matches_type(future_slot):
                    remaining_matching_slots += 1

        for doctor_index in checked_doctors:
            assigned_count = 0
            for past_slot_index in range(window_start, slot_index + 1):
                past_slot = scenario.get_slot(past_slot_index)
                if self._slot_matches_type(past_slot) and doctor_index in assignments[past_slot_index]:
                    assigned_count += 1

            if self._max_shifts is not None and assigned_count > self._max_shifts:
                return False
            if assigned_count + remaining_matching_slots < self._min_shifts:
                return False
        return True

    def is_complete_valid(self, assignments: list, scenario: HospitalScenario) -> bool:
        """
        Ověří splnění minimálního i maximálního počtu směn v celém dokončeném rozpisu.

        :param assignments: Kompletní přiřazení směn.
        :param scenario: Scénář nemocnice.
        :return: True, pokud jsou všechny týdenní nebo celkové limity dodrženy.
        """
        if self._scope == SCOPE_TOTAL:
            return self.is_partial_valid(assignments, len(assignments) - 1, scenario)

        day_cursor = 0
        while day_cursor < scenario.total_days:
            week_end_day = min(day_cursor + 6, scenario.total_days - 1)
            end_slot_index = week_end_day * 2 + 1
            if not self.is_partial_valid(assignments, end_slot_index, scenario):
                return False
            day_cursor += 7
        return True

    def to_dictionary(self) -> dict:
        """
        Vrátí slovníkovou reprezentaci limitu počtu směn.

        :return: Slovník pro JSON konfiguraci.
        """
        return {
            "type": RULE_SHIFT_COUNT_LIMIT,
            "doctor_name": self._doctor_name,
            "scope": self._scope,
            "shift_type": self._shift_type,
            "min_shifts": self._min_shifts,
            "max_shifts": self._max_shifts,
        }

    def describe(self) -> str:
        """
        Vrátí čitelný český popis limitu směn.

        :return: Popis pravidla.
        """
        target = self._doctor_name if self._doctor_name is not None else "Každý lékař"
        scope_label = "za celé období" if self._scope == SCOPE_TOTAL else "každý týden"
        max_label = str(self._max_shifts) if self._max_shifts is not None else "neomezeno"
        return (
            f"Limit směn ({target}, typ {self._shift_type}, {scope_label}): "
            f"min {self._min_shifts}, max {max_label}."
        )


class DoctorPairRule(SchedulingRuleInterface):
    """Vyjadřuje vzájemnou vazbu lékařů na jedné směně (zákaz společné služby nebo nutný dohled)."""

    def __init__(
        self,
        mode: str,
        primary_doctor: str,
        related_doctors: list,
        active_weekdays=None,
    ):
        """
        Inicializuje párové pravidlo mezi primárním lékařem a skupinou souvisejících lékařů.

        :param mode: Typ vztahu (FORBIDDEN_TOGETHER nebo REQUIRES_PARTNER).
        :param primary_doctor: Jméno hlavního posuzovaného lékaře.
        :param related_doctors: Seznam jmen zakázaných kolegů nebo povolených školitelů.
        :param active_weekdays: Kolekce dnů v týdnu (0..6), kdy pravidlo platí, nebo None pro všechny dny.
        """
        if type(mode) is not str or mode.strip().upper() not in ALLOWED_PAIR_MODES:
            raise ValueError(f"Nepovolený režim párového pravidla: {mode}.")
        if type(primary_doctor) is not str or len(primary_doctor.strip()) == 0:
            raise ValueError("Jméno primárního lékaře musí být neprázdný řetězec.")
        if type(related_doctors) not in (list, tuple, set) or len(related_doctors) == 0:
            raise ValueError("Seznam souvisejících lékařů nesmí být prázdný.")

        cleaned_related = []
        for name in related_doctors:
            if type(name) is not str or len(name.strip()) == 0:
                raise ValueError("Každé jméno souvisejícího lékaře musí být neprázdný řetězec.")
            if name.strip() == primary_doctor.strip():
                raise ValueError("Lékař nemůže mít párové pravidlo sám se sebou.")
            cleaned_related.append(name.strip())

        if active_weekdays is None:
            weekdays_set = set(range(7))
        else:
            weekdays_set = set()
            for day_number in active_weekdays:
                if type(day_number) is not int or day_number < 0 or day_number > 6:
                    raise ValueError(f"Neplatný den v týdnu v párovém pravidle: {day_number}.")
                weekdays_set.add(day_number)

        self._mode = mode.strip().upper()
        self._primary_doctor = primary_doctor.strip()
        self._related_doctors = cleaned_related
        self._active_weekdays = weekdays_set

    def is_doctor_allowed_on_slot(
        self,
        doctor_index: int,
        slot: ShiftSlot,
        scenario: HospitalScenario,
    ) -> bool:
        """
        Ověří, zda je směna dostatečně velká v případě povinného dohledu druhého lékaře.

        :param doctor_index: Index testovaného lékaře.
        :param slot: Cílová směna.
        :param scenario: Scénář nemocnice.
        :return: False, pokud lékař vyžaduje partnera na směně pro 1 osobu, jinak True.
        """
        if self._mode != PAIR_REQUIRES_PARTNER or slot.weekday not in self._active_weekdays:
            return True
        primary_index = scenario.get_doctor_index(self._primary_doctor)
        if doctor_index == primary_index and slot.required_doctors_count < 2:
            return False
        return True

    def is_partial_valid(
        self,
        assignments: list,
        slot_index: int,
        scenario: HospitalScenario,
    ) -> bool:
        """
        Zkontroluje přítomnost či nepřítomnost souvisejících lékařů na právě obsazené směně.

        :param assignments: Dosud obsazené směny.
        :param slot_index: Index právě obsazené směny.
        :param scenario: Scénář nemocnice.
        :return: True, pokud obsazení směny splňuje párovou podmínku.
        """
        slot = scenario.get_slot(slot_index)
        if slot.weekday not in self._active_weekdays:
            return True

        assigned_doctors = assignments[slot_index]
        primary_index = scenario.get_doctor_index(self._primary_doctor)
        if primary_index not in assigned_doctors:
            return True

        related_indices = [scenario.get_doctor_index(name) for name in self._related_doctors]
        if self._mode == PAIR_FORBIDDEN_TOGETHER:
            for partner_index in related_indices:
                if partner_index in assigned_doctors:
                    return False
            return True

        for partner_index in related_indices:
            if partner_index in assigned_doctors:
                return True
        return False

    def is_complete_valid(self, assignments: list, scenario: HospitalScenario) -> bool:
        """
        Ověří platnost párového pravidla na všech směnách rozpisu.

        :param assignments: Kompletní přiřazení směn.
        :param scenario: Scénář nemocnice.
        :return: True, pokud pravidlo platí na všech směnách.
        """
        for slot_index in range(len(assignments)):
            if not self.is_partial_valid(assignments, slot_index, scenario):
                return False
        return True

    def to_dictionary(self) -> dict:
        """
        Vrátí slovníkovou reprezentaci párového pravidla.

        :return: Slovník pro JSON konfiguraci.
        """
        return {
            "type": RULE_DOCTOR_PAIR,
            "mode": self._mode,
            "primary_doctor": self._primary_doctor,
            "related_doctors": list(self._related_doctors),
            "active_weekdays": sorted(list(self._active_weekdays)),
        }

    def describe(self) -> str:
        """
        Vrátí český popis vztahu mezi lékaři.

        :return: Popis pravidla.
        """
        partners = ", ".join(self._related_doctors)
        if self._mode == PAIR_FORBIDDEN_TOGETHER:
            relation = f"nesmí sloužit společně s: {partners}"
        else:
            relation = f"smí sloužit pouze společně s jedním z: {partners}"

        if len(self._active_weekdays) == 7:
            return f"{self._primary_doctor} {relation}."
        days_text = ", ".join([WEEKDAY_NAMES[day] for day in sorted(list(self._active_weekdays))])
        return f"{self._primary_doctor} {relation} (platí pro: {days_text})."
