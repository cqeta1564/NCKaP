"""Modul pro bezpečné načítání a validaci vstupů od uživatele v cyklu pomocí try/except."""


class InputReader:
    """Zajišťuje opakované načítání a kontrolu datových typů i rozsahů z klávesnice."""

    def __init__(self, input_function=input, output_function=print):
        """Inicializuje čtečku vstupů s injektovanými funkcemi pro čtení a výpis."""
        self._input_function = input_function
        self._output_function = output_function

    def _read_raw_line(self, full_prompt: str) -> str:
        """Načte řádek vstupu a odstraní případný znak BOM i okolní mezery."""
        return self._input_function(full_prompt).lstrip("\ufeff").strip()

    def read_non_empty_text(self, prompt: str, default_value=None) -> str:
        """Opakovaně vyzývá uživatele, dokud nezadá neprázdný textový řetězec."""
        suffix = f" [{default_value}]: " if default_value is not None else ": "
        while True:
            raw_value = self._read_raw_line(prompt + suffix)
            if len(raw_value) == 0 and default_value is not None:
                return str(default_value).strip()
            if len(raw_value) > 0:
                return raw_value
            self._output_function("Chyba: Hodnota nesmí být prázdná.")

    def read_integer(self, prompt: str, minimum_value=None, maximum_value=None, default_value=None) -> int:
        """Opakovaně načítá celé číslo v zadaném rozsahu pomocí try/except."""
        suffix = f" [{default_value}]: " if default_value is not None else ": "
        while True:
            raw_value = self._read_raw_line(prompt + suffix)
            if len(raw_value) == 0 and default_value is not None:
                return int(default_value)
            try:
                parsed = int(raw_value)
                if minimum_value is not None and parsed < minimum_value:
                    self._output_function(f"Chyba: Zadejte číslo alespoň {minimum_value}.")
                    continue
                if maximum_value is not None and parsed > maximum_value:
                    self._output_function(f"Chyba: Zadejte číslo nejvýše {maximum_value}.")
                    continue
                return parsed
            except ValueError:
                self._output_function("Chyba: Musíte zadat platné celé číslo.")

    def read_positive_float(self, prompt: str, default_value=None) -> float:
        """Opakovaně načítá kladné desetinné číslo pomocí try/except."""
        suffix = f" [{default_value}]: " if default_value is not None else ": "
        while True:
            raw_value = self._read_raw_line(prompt + suffix).replace(",", ".")
            if len(raw_value) == 0 and default_value is not None:
                return float(default_value)
            try:
                parsed = float(raw_value)
                if parsed > 0.0:
                    return parsed
                self._output_function("Chyba: Hodnota musí být větší než 0.")
            except ValueError:
                self._output_function("Chyba: Zadejte platné kladné číslo.")

    def read_choice(self, prompt: str, allowed_options: tuple, default_value=None) -> str:
        """Opakovaně načítá textovou volbu z předem dané n-tice možností."""
        options_hint = "/".join(allowed_options)
        default_hint = f" [{default_value}]" if default_value is not None else ""
        while True:
            raw_value = self._read_raw_line(f"{prompt} ({options_hint}){default_hint}: ").upper()
            if len(raw_value) == 0 and default_value is not None:
                return str(default_value).upper()
            if raw_value in allowed_options:
                return raw_value
            self._output_function(f"Chyba: Povolené možnosti jsou: {options_hint}.")

    def read_yes_no(self, prompt: str, default_yes: bool = True) -> bool:
        """Načte logické potvrzení ano/ne od uživatele."""
        hint = "A/n" if default_yes else "a/N"
        while True:
            raw_value = self._read_raw_line(f"{prompt} ({hint}): ").lower()
            if len(raw_value) == 0:
                return default_yes
            if raw_value in ("a", "ano", "y", "yes"):
                return True
            if raw_value in ("n", "ne", "no"):
                return False
            self._output_function("Chyba: Odpovězte 'a' (ano) nebo 'n' (ne).")
