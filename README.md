# Plánování směn v malé nemocnici (NCKaP)

Konzolová aplikace v jazyce **Python 3** pro generování a vyhledávání přípustných rozpisů 12hodinových (denních a nočních) lékařských služeb s využitím **skutečného fyzického paralelismu (`multiprocessing`)**.

Školní projekt předmětu **Programové vybavení (PV)** na **SPŠE Ječná** (autor: **Matyáš Potocký**).  
Kompletní dokumentace je v souboru [`doc/documentation.md`](doc/documentation.md).

---

## 1. Požadavky a spuštění bez IDE

- **Python 3.8+** v systémové proměnné `PATH` (využívá výhradně standardní knihovnu – **0 externích balíčků**).
- **Spuštění aplikace:** dvojklikem na `bin\run.bat` nebo příkazem:
  ```bat
  python src\main.py
  ```
  Volitelné přepínače: `--config config\vu3_qualifications.json` (načte zvolený scénář) a `--unlock` (uvolní zámek `lock.dat` po pádu OS).
- **Spuštění unit testů:**
  ```bat
  bin\run_tests.bat
  ```

---

## 2. Ovládání aplikace

Po startu aplikace **sama nespouští výpočet** – čeká na pokyn uživatele a zůstává plně interaktivní i během paralelního výpočtu:

| Volba | Funkce | Popis |
| :---: | :--- | :--- |
| `1` | **START** | Spustí fyzicky paralelní vyhledávání rozpisů na pozadí. |
| `2` | **STATUS** | Zobrazí stav výpočtu, čas, počet nalezených rozpisů, uzly a detail všech procesů (`PID`, stav, úloha, uzly, řešení). |
| `3` | **PAUSE** | Pozastaví všechny procesy přes `multiprocessing.Event` (0 % CPU). |
| `4` | **RESUME** | Obnoví pozastavený výpočet přesně z místa přerušení. |
| `5` | **RESTART** | Ukončí stávající výpočet a zahájí jej znovu od začátku. |
| `6` | **STOP** | Čistě ukončí běžící výpočet bez zavření aplikace. |
| `7` | **Výsledky a export** | Vypíše přehledný rozpis směn se souhrnem služeb lékařů a umožní export do `TXT` nebo `JSON` ve složce `output/`. |
| `8` | **Režim a procesy** | Nastavení počtu procesů a režimu (`UNLIMITED`, `LIMIT`, `TIMEOUT`) i za běhu s nabídkou restartu. |
| `9` | **JSON scénáře** | Znovunačtení aktuálního JSON souboru po úpravě na disku (i za běhu) nebo výběr jiného scénáře z `config/`. |
| `10` | **Detail a LOG** | Vypíše lékaře, aktivní pravidla scénáře a poslední záznamy z crash-safe logu (`logs/activity_*.log`). |
| `0` | **EXIT** | Bezodkladně ukončí všechny procesy, uvolní `lock.dat` a zavře aplikaci. |

---

## 3. Struktura projektu

- `/bin` – spouštěcí skripty pro Windows (`run.bat`, `run_tests.bat`)
- `/config` – nastavení `app_settings.json` a 5 vzorových scénářů (`vo1_simple.json` až `r5x_shortage.json`)
- `/doc` – projektová dokumentace ([`doc/documentation.md`](doc/documentation.md))
- `/logs` – crash-safe logy činnosti procesů a vláken (`flush()`)
- `/output` – exportované rozpisy směn (`TXT`, `JSON`)
- `/src` – 6 přehledných modulů: `model.py`, `rules.py`, `solver.py`, `parallel.py`, `storage.py`, `main.py`
- `/test` – automatizované testy (`test_core.py`, `test_parallel_and_app.py`)
