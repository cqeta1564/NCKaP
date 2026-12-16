"""Modul definující třídu Doctor pro reprezentaci lékaře a jeho vlastností."""

SHIFT_DAY = "DAY"
SHIFT_NIGHT = "NIGHT"
SHIFT_ANY = "ANY"
ALLOWED_SHIFT_PREFERENCES = (SHIFT_DAY, SHIFT_NIGHT, SHIFT_ANY)


class Doctor:
    """Reprezentuje jednoho lékaře v nemocnici včetně jeho atestací a preference směn."""

    def __init__(self, name: str, qualifications=None, preferred_shift_type: str = SHIFT_ANY):
        """Inicializuje lékaře s validací jména, atestací a preference směn.

        :param name: Unikátní neprázdné jméno lékaře.
        :param qualifications: Kolekce názvů atestací nebo None.
        :param preferred_shift_type: Nezávazná preference směny (DAY, NIGHT nebo ANY).
        """
        self.name = name
        self.qualifications = qualifications if qualifications is not None else set()
        self.preferred_shift_type = preferred_shift_type

    @property
    def name(self) -> str:
        """Vrátí jméno lékaře."""
        return self._name

    @name.setter
    def name(self, value: str):
        """Nastaví a zvaliduje jméno lékaře."""
        if type(value) is not str or len(value.strip()) == 0:
            raise ValueError("Jméno lékaře musí být neprázdný textový řetězec.")
        self._name = value.strip()

    @property
    def qualifications(self) -> set:
        """Vrátí kopii množiny atestací lékaře."""
        return set(self._qualifications)

    @qualifications.setter
    def qualifications(self, values):
        """Nastaví a normalizuje množinu atestací lékaře."""
        if type(values) not in (set, list, tuple):
            raise ValueError("Atestace musí být zadány jako seznam, n-tice nebo množina.")
        normalized = set()
        for item in values:
            if type(item) is not str or len(item.strip()) == 0:
                raise ValueError("Každá atestace musí být neprázdný textový řetězec.")
            normalized.add(item.strip().lower())
        self._qualifications = normalized

    @property
    def preferred_shift_type(self) -> str:
        """Vrátí nezávazně preferovaný typ směny lékaře."""
        return self._preferred_shift_type

    @preferred_shift_type.setter
    def preferred_shift_type(self, value: str):
        """Nastaví a zvaliduje preferenci typu směny."""
        if type(value) is not str or value.strip().upper() not in ALLOWED_SHIFT_PREFERENCES:
            raise ValueError(f"Nepovolená preference směny: {value}.")
        self._preferred_shift_type = value.strip().upper()

    def has_qualification(self, qualification: str) -> bool:
        """Ověří, zda má lékař zadanou atestaci."""
        return type(qualification) is str and qualification.strip().lower() in self._qualifications

    def prefers_shift(self, shift_type: str) -> bool:
        """Zjistí, zda zadaný typ směny odpovídá měkké preferenci lékaře."""
        return self._preferred_shift_type == shift_type

    def to_dictionary(self) -> dict:
        """Převede lékaře do slovníku pro JSON konfiguraci."""
        return {
            "name": self._name,
            "qualifications": sorted(list(self._qualifications)),
            "preferred_shift_type": self._preferred_shift_type,
        }

    @staticmethod
    def from_dictionary(data: dict):
        """Vytvoří instanci lékaře ze slovníku načteného z konfigurace."""
        if type(data) is not dict or "name" not in data:
            raise ValueError("Záznam lékaře musí být slovník obsahující klíč 'name'.")
        return Doctor(data["name"], data.get("qualifications", []), data.get("preferred_shift_type", SHIFT_ANY))

    def __str__(self) -> str:
        """Vrátí čitelný popis lékaře včetně případných atestací."""
        if len(self._qualifications) == 0:
            return self._name
        return f"{self._name} [{', '.join(sorted(list(self._qualifications)))}]"

    def __eq__(self, other) -> bool:
        """Porovná dva lékaře podle jejich unikátního jména."""
        return isinstance(other, Doctor) and self._name == other._name

    def __hash__(self) -> int:
        """Vrátí hash lékaře odvozený z jeho jména."""
        return hash(self._name)
