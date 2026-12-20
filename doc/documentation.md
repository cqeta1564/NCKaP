# Projektová dokumentace: Plánování směn v malé nemocnici (NCKaP)

---

## 1. Identifikace projektu

- **Název projektu:** Plánování směn v malé nemocnici (NCKaP)
- **Autor:** Matyas Potocký
- **Kontaktní údaje:** `cqeta1564@gmail.com` (GitHub: `https://github.com/cqeta1564/NCKaP`)
- **Název školy:** Střední průmyslová škola elektrotechnická, Praha 2, Ječná 30
- **Předmět a charakter díla:** Školní projekt vypracovaný v rámci předmětu **Programové vybavení (PV)** ve 4. ročníku (školní rok 2026/2027)
- **Datum vypracování:** 15. prosince 2026
- **Verze dokumentace a aplikace:** `1.9.0`

---

## 2. Specifikace požadavků

### 2.1 Cíl a účel aplikace (Business Requirements)
Cílem aplikace je poskytnout univerzální, konfigurovatelný nástroj pro generování a vyhledávání přípustných rozpisů 12hodinových lékařských služeb (denní směna `07:00–19:00` a noční směna `19:00–07:00`) pro libovolné nemocniční oddělení. Protože počet kombinací u vícedenních rozpisů a většího počtu lékařů roste exponenciálně (až do miliard stavů), aplikace musí využívat **skutečný fyzický paralelismus** na více jádrech procesoru a zároveň zůstat po celou dobu běhu interaktivně ovladatelná.

### 2.2 Funkční požadavky (Functional Requirements)
1. **Univerzální model nemocnice:** Podpora libovolného počtu lékařů, odborných atestací (kvalifikací), nezávazných preferencí typu směny, libovolné délky plánovaného období a odlišných personálních i kvalifikačních požadavků pro všední dny a víkendy.
2. **Skládatelný systém pravidel:** Možnost libovolně kombinovat pravidla bez zásahu do zdrojového kódu:
   - maximálně jedna směna denně,
   - povinný odpočinek po noční směně (zákaz nástupu na denní směnu následující den),
   - omezení maximálního počtu po sobě jdoucích nočních směn, denních směn nebo pracovních dnů,
   - individuální dostupnost (dovolené, konference, zakázané dny v týdnu včetně výjimek, omezení na denní/noční směny ve vybraném časovém okně),
   - minimální a maximální počet směn za týden nebo za celé období,
   - vzájemné vztahy lékařů na směně (zákaz společné služby, podmíněná služba jen o víkendu, povinný dohled atestovaného školitele).
3. **Předběžná kontrola proveditelnosti a konfliktů:** Okamžité odhalení neřešitelných situací (nedostatek lékařů, chybějící atestace, spor mezi dovolenou a přikázaným minimem směn) ještě před spuštěním výpočetních procesů.
4. **Tři režimy vyhledávání:**
   - `UNLIMITED` (**BEZ OMEZENÍ**) – vyhledání a přesné spočítání všech přípustných rozpisů (64bitové počítadlo pro miliardy stavů),
   - `LIMIT` (**LIMIT N**) – vyhledání nejvýše `N` různých přípustných rozpisů a okamžité zastavení,
   - `TIMEOUT` (**TIMEOUT X**) – vyhledávání po dobu maximálně `X` aktivních sekund.
5. **Interaktivní řízení i změna konfigurace za běhu:** Po startu aplikace sama nespouští žádný výpočet. Během výpočtu umožňuje operace `START`, `STATUS` (včetně detailu každého pracovního procesu), `PAUSE` (0 % CPU), `RESUME`, `RESTART`, `STOP`, bezodkladné ukončení `EXIT` i živé znovunačtení upraveného JSON scénáře nebo změnu režimu za běhu.
6. **Prezentace a export výsledků:** Srozumitelný kalendářní výpis pro lékaře včetně souhrnné statistiky odsloužených směn a export do souboru `TXT`.
7. **Diagnostika a ochrana běhu:** Průběžné crash-safe logování činnosti všech vláken a procesů na disk s vynuceným zápisem `flush()` a binární souborový zámek `lock.dat` proti dvojímu spuštění aplikace.

### 2.3 Přehled případů užití (UML Use Case Diagram)

```mermaid
flowchart LR
    USER["Uživatel (Plánovač / Vyučující)"]
    UC1["Načíst, upravit a živě znovu načíst scénář a pravidla (JSON i za běhu)"]
    UC2["Nastavit počet procesů a režim (UNLIMITED / LIMIT / TIMEOUT)"]
    UC3["Spustit paralelní generování rozpisů (START)"]
    UC4["Zobrazit živý stav výpočtu a jednotlivých procesů (STATUS / Sledování)"]
    UC5["Pozastavit a obnovit výpočet (PAUSE / RESUME)"]
    UC6["Restartovat nebo zastavit výpočet (RESTART / STOP / EXIT)"]
    UC7["Prohlédnout rozpisy a exportovat je (TXT)"]
    UC8["Analyzovat crash-safe log procesů a vláken"]

    USER --> UC1
    USER --> UC2
    USER --> UC3
    USER --> UC4
    USER --> UC5
    USER --> UC6
    USER --> UC7
    USER --> UC8
```

---

## 3. Architektura aplikace a návrhové vzory (Strukturální UML diagramy)

Aplikace je záměrně navržena co nejjednodušeji ve **4 logických modulech** přímo ve složce `src/` podle principu jediné odpovědnosti (**SRP**):
- `src/model.py` – třída `Doctor`, rozhraní `SchedulingRuleInterface`, univerzální třída `HospitalRule` (všech 6 typů pravidel), `HospitalScenario` a funkce `load_scenario`,
- `src/solver.py` – generátor kombinací `generate_combinations` (`yield`), předběžná kontrola proveditelnosti, generátor prefixů a rekurzivní funkce `backtrack`,
- `src/engine.py` – crash-safe logování (`log_event`, `read_log_lines` s `flush()` + `Lock`), binární zámek (`acquire_file_lock`, `release_file_lock` pro `lock.dat`), pomocná funkce `drain_queue`, paralelní proces `Worker` a koordinátor `ParallelEngine`,
- `src/main.py` – validované načítání čísel `read_number`, interaktivní konzolová smyčka `run_menu` a vstupní bod `run_application`.

### 3.1 Použité návrhové vzory
1. **Polymorfní rozhraní / Strategy (`SchedulingRuleInterface` → `HospitalRule`):** Pravidla jsou oddělena za společným rozhraním (implementovaným v Pythonu přes `NotImplementedError`).
2. **Producer–Consumer se Sentinelem (`None`):** Koordinátor `ParallelEngine` naplní `multiprocessing.Queue` disjunktními prefixovými úlohami a na konec vloží ukončovací tokeny `None` (jeden pro každý proces). Výpočetní procesy `Worker` úlohy odebírají a výsledky posílají do fronty výsledků, kterou průběžně vyprazdňuje dohledové vlákno `_supervise`.
3. **Worker Pool (`ParallelEngine` + `Worker`):** Spravuje konfigurovatelnou skupinu OS procesů dědících z `multiprocessing.Process`.
4. **Dependency Injection:** Vstupní/výstupní funkce (`input_function`, `output_function`), cesta k zámku i scénář se předávají parametrem bez globálního sdíleného stavu (usnadňuje deterministické unit testování).

### 3.2 UML diagram tříd (Class Diagram)

```mermaid
classDiagram
    class Doctor {
        -_name: str
        +qualifications: set
        +preferred_shift_type: str
        +name: str
        +__str__() str
    }

    class SchedulingRuleInterface {
        +is_valid(assignments: list, slot_index: int, scenario) bool
    }

    class HospitalRule {
        +rule_type: str
        +data: dict
        +allows_doctor(doctor_index: int, slot_index: int, scenario) bool
        +is_valid(assignments: list, slot_index: int, scenario) bool
    }

    class HospitalScenario {
        +data: dict
        +hospital_name: str
        +total_days: int
        +total_slots: int
        +doctors: list
        +doctor_index: dict
        +rules: list
        +slot_weekday(slot_index: int) int
        +required_doctors(slot_index: int) int
        +required_qualifications(slot_index: int) dict
        +format_schedule(assignments: tuple) str
    }

    class Worker {
        -_index: int
        -_job: dict
        -_shared: dict
        +run()
    }

    class ParallelEngine {
        +status: str
        +scenario: HospitalScenario
        +schedules: list
        +message: str
        +log_path: str
        +is_active() bool
        +start(scenario, worker_count, mode, limit_count, timeout_seconds) bool
        +pause() bool
        +resume() bool
        +stop() bool
        +wait(timeout) bool
        +get_status() dict
    }

    HospitalScenario *-- Doctor
    HospitalScenario *-- HospitalRule
    SchedulingRuleInterface <|-- HospitalRule
    ParallelEngine *-- Worker
    ParallelEngine --> HospitalScenario
    Worker --> HospitalScenario
```

### 3.3 UML komponentový a deployment diagram (Deployment & Component Diagram)

```mermaid
flowchart TB
    subgraph HOST["Školní PC (Windows OS - Vícejádrový procesor, bez IDE)"]
        subgraph MAIN["Hlavní OS proces (src/main.py)"]
            UI["run_menu + read_number (Hlavní vlákno)"]
            COORD["ParallelEngine"]
            SUP["Dohledové vlákno (_supervise)"]
        end

        subgraph IPC["Meziprocesová paměť a roury OS (multiprocessing)"]
            QUEUES["tasks / results (Queue)"]
            EVENTS["run / stop (Event)"]
            SHMEM["found (64bit Value+Lock) / states (Array) / log_lock (Lock)"]
        end

        subgraph WORKERS["Fyzicky paralelní OS procesy (metoda spawn)"]
            W1["Worker-1 (Jádro CPU 1)"]
            W2["Worker-2 (Jádro CPU 2)"]
            WP["Worker-P (Jádro CPU P)"]
        end

        subgraph FS["Lokální souborový systém"]
            LOCK["lock.dat (Binární zámek 0x00 / 0xFF)"]
            CFG["config/*.json (Scénáře)"]
            LOGS["logs/activity_*.log (Crash-safe log s flush)"]
            OUT["output/rozpis.txt (Export rozpisů)"]
        end
    end

    UI --> COORD
    COORD --> SUP
    COORD --> QUEUES
    COORD --> EVENTS
    COORD --> SHMEM
    QUEUES --> W1
    QUEUES --> W2
    QUEUES --> WP
    W1 --> SHMEM
    W2 --> SHMEM
    WP --> SHMEM
    EVENTS --> W1
    EVENTS --> W2
    EVENTS --> WP
    MAIN --> LOCK
    UI --> CFG
    UI --> OUT
    MAIN --> LOGS
    WORKERS --> LOGS
```

---

## 4. Popis běhu aplikace (Behaviorální UML diagramy)

### 4.1 Stavový diagram výpočetního koordinátoru (UML State Diagram)

```mermaid
stateDiagram-v2
    [*] --> IDLE : Spuštění aplikace (čeká na pokyn)
    IDLE --> INFEASIBLE : START (konflikt pravidel nebo nedostatek personálu)
    IDLE --> RUNNING : START (vytvořeny prefixy a spuštěny procesy Worker)
    RUNNING --> PAUSED : PAUSE (run.clear -> workeři spí na wait)
    PAUSED --> RUNNING : RESUME (run.set -> workeři pokračují)
    RUNNING --> COMPLETED : Vyčerpány všechny úlohy nebo dosažen LIMIT N
    RUNNING --> TIMEOUT : Vypršel čas TIMEOUT X
    RUNNING --> STOPPED : STOP / EXIT (stop.set)
    PAUSED --> STOPPED : STOP / EXIT (stop.set + run.set)
    COMPLETED --> RUNNING : RESTART / nový START
    TIMEOUT --> RUNNING : RESTART / nový START
    STOPPED --> RUNNING : RESTART / nový START
    INFEASIBLE --> RUNNING : Úprava scénáře a nový START
    STOPPED --> [*] : EXIT (uvolnění lock.dat)
    IDLE --> [*] : EXIT (uvolnění lock.dat)
```

### 4.2 Sekvenční diagram paralelního výpočtu, pauzy a ukončení (UML Sequence Diagram)

```mermaid
sequenceDiagram
    actor User as Uživatel
    participant UI as run_menu
    participant Coord as ParallelEngine
    participant Sup as _supervise
    participant W as Worker (1..P)

    User->>UI: Volba 1 (START)
    UI->>Coord: start(scenario, worker_count, mode, ...)
    Coord->>Coord: prepare_allowed() + generate_prefixes()
    Coord->>W: Naplnění fronty tasks prefixy + P tokenů None, worker.start()
    Coord->>Sup: Spuštění dohledového a sběrného vlákna
    Coord-->>UI: Návrat řízení (konzole zůstává interaktivní)

    loop Paralelní prohledávání podstromů
        W->>W: tasks.get() -> backtrack()
        W->>Coord: Atomické navýšení Value(found) + results.put()
        Sup->>Coord: Průběžné odebírání z results do schedules
    end

    User->>UI: Volba 3 (PAUSE)
    UI->>Coord: pause() -> run.clear()
    W->>W: run.wait() (0 % CPU, stav POZASTAVEN)

    User->>UI: Volba 2 (STATUS)
    UI->>Coord: get_status() (čtení ze sdílených Array a Value)
    Coord-->>User: Výpis stavu všech procesů Worker s PID

    User->>UI: Volba 4 (RESUME)
    UI->>Coord: resume() -> run.set()
    W->>W: Probuzení z wait() a pokračování v podstromu

    Sup->>W: Po vyčerpání fronty nebo LIMIT/TIMEOUT -> join() a uzavření front
```

### 4.3 Aktivitní diagram rozdělení stavového prostoru a ořezávání (UML Activity Diagram)

```mermaid
flowchart TD
    A["Zahájení výpočtu (START)"] --> B{"Předběžná kontrola proveditelnosti (prepare_allowed)"}
    B -- "Selhala (např. R5X)" --> C["Stav INFEASIBLE + výpis konfliktního dne/směny"]
    B -- "Prošla" --> D["BFS rozvětvení prvních směn na disjunktní prefixy (generate_prefixes)"]
    D --> E["Vložení prefixů + P tokenů None do fronty tasks"]
    E --> F["Každý Worker odebere unikátní prefix"]
    F --> G{"Je token None nebo nastaven stop?"}
    G -- "Ano" --> H["Stav DOKONČEN, zápis EXIT do logu a ukončení procesu"]
    G -- "Ne" --> I["DFS backtracking další neobsazené směny (backtrack)"]
    I --> J{"Splňuje kombinace atestace a is_slot_valid všech pravidel?"}
    J -- "Ne (oříznutí větve)" --> K["Okamžitý návrat zpět (pop)"]
    J -- "Ano" --> L{"Jsou obsazeny všechny směny období?"}
    L -- "Ne" --> I
    L -- "Ano" --> M["Započtení řešení (při LIMIT N kontrola zastavení)"]
    M --> K
    K --> F
```

---

## 5. Rozhraní, meziprocesová komunikace (IPC) a závislosti

### 5.1 Meziprocesová komunikace a synchronizační primitiva
Protože v CPythonu mechanismus **GIL** (Global Interpreter Lock) nedovoluje vláknům (`threading`) vykonávat Python bytecode paralelně na více jádrech, je výpočetní jádro postaveno na modulu `multiprocessing` (sdílené objekty v `self._shared`):

| Klíč v `_shared` | Typ | Účel a synchronizační záruka |
| :--- | :--- | :--- |
| `tasks` | `multiprocessing.Queue` | Fronta disjunktních počátečních prefixů zakončená `P` sentinely `None`. Zajišťuje vyvažování zátěže a 100% absenci duplicitní práce mezi procesy. |
| `results` | `multiprocessing.Queue` | Přenos prvních `max_stored` nalezených rozpisů z procesů `Worker` do vlákna `_supervise`. Průběžné vyprazdňování (`drain_queue`) zabraňuje zaplnění OS roury a deadlocku při `join()`. |
| `run` | `multiprocessing.Event` | Řízení `PAUSE` (`clear()`) a `RESUME` (`set()`). Čekající procesy volají blokující `wait()`, takže během pauzy nespotřebovávají procesorový čas (0 % CPU). |
| `stop` | `multiprocessing.Event` | Okamžité čisté zastavení všech procesů při příkazu `STOP`, `EXIT`, dosažení `LIMIT N` nebo `TIMEOUT X`. |
| `found` | `multiprocessing.Value("q")` | 64bitové sdílené počítadlo všech nalezených řešení (zvládá miliardy rozpisů bez přetečení 32bitového `int`) chráněné zámkem `get_lock()`. |
| `states` | `multiprocessing.Array("i")` | Sdílené pole stavů jednotlivých procesů (`0=ČEKÁ`, `1=PRACUJE`, `2=POZASTAVEN`, `3=DOKONČEN`) pro okamžitou telemetrii (`STATUS`) v čase `O(1)`. |
| `log_lock` | `multiprocessing.Lock` | Chrání souběžný zápis řádků do crash-safe logovacího souboru (`log_event`) napříč procesy i vlákny. |

### 5.2 Závislosti a použité knihovny
- **Knihovny třetích stran pro běh aplikace:** **Žádné (0 externích závislostí).**
- **Standardní knihovna Pythonu 3 (testováno na Python 3.13):** `os`, `sys`, `time`, `datetime`, `json`, `shutil`, `multiprocessing`, `threading`, `queue`, `unittest`.
- **Vývojový nástroj pro měření pokrytí testů:** `coverage` (verze `7.17`, volitelný jen pro vývojáře).

---

## 6. Právní a licenční aspekty

- Projekt je originálním autorským školním dílem vytvořeným pro výukové účely na **SPŠE Ječná**.
- Zdrojový kód je poskytován pod licencí **MIT** (plné znění v kořenovém souboru [`LICENSE`](../LICENSE)).
- **Právní vyloučení odpovědnosti:** Modelová pravidla plánování lékařských směn v ukázkových konfiguracích slouží k demonstraci paralelních algoritmů; nenahrazují závazné pracovněprávní předpisy (zákoník práce) ani interní směrnice zdravotnických zařízení.

---

## 7. Konfigurace aplikace

### 7.1 Běhová konfigurace (`config/app_settings.json`)

| Klíč | Typ | Přípustné hodnoty | Význam |
| :--- | :--- | :--- | :--- |
| `worker_count` | `int` | `1 .. 64` (výchozí `4`) | Počet paralelních výpočetních procesů (`WorkerProcess`). |
| `mode` | `str` | `"UNLIMITED"`, `"LIMIT"`, `"TIMEOUT"` | Režim zastavení vyhledávání rozpisů. |
| `limit_count` | `int` | `>= 1` (výchozí `10`) | Hledaný počet přípustných rozpisů `N` v režimu `"LIMIT"`. |
| `timeout_seconds` | `float` | `> 0.0` (výchozí `15.0`) | Maximální aktivní doba výpočtu `X` v sekundách v režimu `"TIMEOUT"`. |
| `max_stored_schedules` | `int` | `>= 1` (výchozí `100`) | Maximální počet kompletních rozpisů uchovávaných v RAM pro zobrazení a export. |
| `default_scenario` | `str` | relativní cesta k `.json` | Výchozí soubor scénáře načtený po startu programu. |

### 7.2 Konfigurace scénáře nemocnice a pravidel (`config/*.json`)
- `hospital_name` (`str`) – název nemocnice či oddělení,
- `total_days` (`int >= 1`) – počet plánovaných dnů,
- `start_weekday` (`int 0..6`) – den v týdnu prvního dne (`0` = Pondělí až `6` = Neděle),
- `weekday_day_doctors`, `weekend_day_doctors`, `weekday_night_doctors`, `weekend_night_doctors` (`int >= 0`) – požadované počty lékařů na směnách,
- `day_qualifications`, `night_qualifications` (`dict`) – slovník minimálních počtů atestací na směně, např. `{"chirurgie": 1}`,
- `slot_overrides` (`list`) – volitelné přepisy kapacity nebo atestací pro konkrétní `day_index` a `shift_type`,
- `doctors` (`list`) – objekty `{"name": str, "qualifications": [str, ...], "preferred_shift_type": "DAY"|"NIGHT"|"ANY"}`,
- `rules` (`list`) – pole pravidel s klíčem `"type"` z 6 podporovaných typů (`MAX_ONE_SHIFT_PER_DAY`, `REST_AFTER_NIGHT`, `MAX_CONSECUTIVE`, `DOCTOR_AVAILABILITY`, `SHIFT_COUNT_LIMIT`, `DOCTOR_PAIR`).

---

## 8. Instalace, spuštění a návod k použití

1. Naklonujte nebo rozbalte projekt na cílové školní PC:
   ```bat
   git clone https://github.com/cqeta1564/NCKaP.git
   cd NCKaP
   ```
2. Spusťte aplikaci zcela bez IDE dvojklikem na **`bin\run.bat`** (případně příkazem `python src\main.py`).
3. **Zadání slovní úlohy a interaktivní řízení:**
   - Přes **`[9]`** načtete připravený scénář z `config/` nebo volbou **`[0]`** živě znovu načtete upravený aktivní JSON soubor i během běžícího výpočtu s nabídkou okamžitého restartu.
   - Přes **`[10]`** zobrazíte posledních 20 záznamů z crash-safe logu procesů a vláken.
   - Přes **`[8]`** nastavíte počet procesů a režim (`UNLIMITED`, `LIMIT`, `TIMEOUT`).
   - Přes **`[1] START`**, **`[2] STATUS`**, **`[3] PAUSE`**, **`[4] RESUME`**, **`[5] RESTART`**, **`[6] STOP`** a **`[0] EXIT`** plně řídíte paralelní výpočet.
   - Přes **`[7]`** zobrazíte kalendářní rozpis pro lékaře a uložíte jej do `output/rozpis.txt`.
4. Stručný přehled příkazů obsahuje kořenový soubor [`README.md`](../README.md).

---

## 9. Chybové stavy a postupy jejich řešení

| Chybový stav / situace | Způsob detekce a chování aplikace | Postup řešení pro uživatele |
| :--- | :--- | :--- |
| **Souběžné spuštění druhé instance (`lock.dat` obsahuje `0xFF`)** | `acquire_file_lock()` detekuje bajt `0xFF`, vypíše varování a ukončí duplicitní spuštění s návratovým kódem `1`. | Pracujte v již otevřené instanci. Pokud zámek zůstal po pádu OS, spusťte `bin\run.bat --unlock`. |
| **Neplatný vstup z klávesnice** | `read_number()` zachytí `ValueError` nebo číslo mimo rozsah v `try / except` smyčce a vyzve k novému zadání. | Zadejte hodnotu v požadovaném typu a rozsahu. |
| **Poškozený JSON nebo neexistující lékař v pravidle** | `load_scenario()` vyhodí popisnou výjimku, kterou `run_menu()` zachytí bez pádu aplikace a ponechá předchozí platný scénář. | Opravte syntaktickou chybu nebo jméno lékaře v JSON souboru. |
| **Protichůdná pravidla nebo nedostatek personálu** | `prepare_allowed()` odhalí neřešitelný den či chybějící atestaci před spuštěním procesů (`INFEASIBLE`). | Upravte pravidla dostupnosti nebo kapacitu směny v JSON a znovu načtěte scénář. |
| **Pád / restart OS uprostřed výpočtu** | Každý záznam v `logs/activity_*.log` je ihned zapsán na disk voláním `flush()`, takže nedojde ke ztrátě dat v RAM bufferu. | Spusťte `bin\run.bat --unlock` a pomocí volby `[10]` zobrazte poslední události všech PID před výpadkem. |

---

## 10. Ověření, testování a validace

### 10.1 Automatizované unit a integrační testy (`unittest`) a pokrytí (`coverage`)
Sada automatizovaných testů v souboru `/test/test_all.py` (spouštěná přes `bin\run_tests.bat`) pokrývá doménový model, rozhraní `SchedulingRuleInterface`, všech 6 typů pravidel, paralelní vyřešení všech 5 vzorových scénářů `VO1`–`R5X`, synchronizaci (`UNLIMITED`, `LIMIT`, `TIMEOUT`, `PAUSE`/`RESUME`, `STOP`, `INFEASIBLE`), binární zámek `lock.dat`, crash-safe log i konzolové rozhraní s celkovým pokrytím **85 %** (`model` 98 %, `engine` 81 %, `solver` 80 %, `main` 80 %) nad **538 výkonnými příkazy** v `src/`.

### 10.2 Výsledky ověření na všech 5 referenčních scénářích

| Scénář | Nastavený režim | Výsledek aplikace | Ověření správnosti |
| :--- | :--- | :--- | :--- |
| **VO1** (2 lékaři, 2 dny) | `UNLIMITED` | Nalezeny **přesně 4** unikátní rozpisy (`< 0,01 s`) | Matematický důkaz úplnosti: $2 \times 2 = 4$ kombinace. |
| **VT2** (5 lékařů, 7 dnů, dostupnost, min/max, po noční) | `UNLIMITED` | Nalezeno **přesně 4 066 278** přípustných rozpisů (prohledáno `10 586 292` uzlů paralelně na všech jádrech CPU bez duplicit) | Každý nalezený rozpis 100% splňuje všech 7 pravidel scénáře. |
| **VU3** (8 lékařů, chirurgie, dohled, zákaz dvojice) | `LIMIT 10` | Nalezeno **10 unikátních** přípustných rozpisů (`< 0,05 s`) | Na každé směně $\ge 1$ chirurg, David vždy s Adamem/Gabrielou, Barbora nikdy s Cyrilem. |
| **O4V** (10 lékařů, 28 dnů / 4 týdny, dovolená, preference) | `LIMIT 1` | Nalezen platný čtyřtýdenní rozpis (`< 0,05 s`) | Dodržena dovolená Adama, výjimka posledního pondělí Barbory, max. 8 směn Davida i týdenní denní směny Hany. |
| **R5X** (6 lékařů, v pátek 4 chybí) | `UNLIMITED` | Stav `INFEASIBLE` (**0 rozpisů**, `< 0,001 s`) | Den 5 (Pátek) vyžaduje 4 různé lékaře, dostupní jsou pouze 2. |

---

## 11. Přehled verzí a známá omezení (Issues & Limitations)

### 11.1 Historie verzí
- `v0.1.0` – Doménový model nemocnice, lékařů, směn a rozpisů + unit testy modelu.
- `v0.2.0` – Rozhraní `SchedulingRuleInterface`, 6 skládatelných pravidel a továrna `RuleFactory`.
- `v0.3.0` – Generátor kombinací (`yield`) a sekvenční backtracking řešič s ořezáváním.
- `v0.4.0` – Fyzicky paralelní `WorkerProcess`, `ParallelCoordinator`, synchronizační primitiva a crash-safe `ActivityLogger`.
- `v0.5.0` – Binární zámek `lock.dat`, JSON konfigurace `VO1`–`R5X`, exportéry `TXT/CSV/JSON`, konzolové UI a `.bat` skripty.
- `v1.0.0` – Kompletní dokumentace, UML diagramy a měření pokrytí testy.
- `v1.1.0` – Živá změna požadavků za běhu výpočtu, detekce protichůdných/neetických pravidel, 64bitové dávkové čítače řešení a živé sledování postupu.
- `v1.2.0` – Refaktoring a zeštíhlení kódu (odstranění duplicit, živé znovunačtení JSON).
- `v1.3.0` – Zjednodušení na 6 modulů v `src/` a 2 testovací soubory v `test/`.
- `v1.4.0` – Minimalistická 6modulová podoba a sjednocené testy v `test/test_all.py`.
- `v1.5.0` – Přepis do přímočarého Pythonu bez `lambda`, comprehensions a vnořených funkcí.
- `v1.6.0` – Zmenšení na 6 modulů a 771 výkonných příkazů.
- `v1.7.0` – Zjednodušení do 4 modulů v `src/`.
- `v1.8.0` – Sloučení 6 tříd pravidel do `HospitalRule(SchedulingRuleInterface)` (696 řádků čistého kódu, 602 výkonných příkazů v `src/`).
- `v1.9.0` – Další zeštíhlení a sjednocení: nahrazení pomocných tříd `ActivityLogger` a `InstanceLock` funkcemi (`log_event`, `read_log_lines`, `acquire_file_lock`, `release_file_lock`), sjednocení sdílených IPC objektů do slovníku `_shared` a zjednodušení kontroly `SHIFT_COUNT_LIMIT` – celkem **547 řádků čistého kódu v `src/`** (692 řádků včetně PyDoc a prázdných řádků; **538 výkonných příkazů**), pokrytí **85 %**, 0 `lambda`, 0 comprehensions, 0 vnořených funkcí.

### 11.2 Známá omezení aplikace
1. **Exponenciální velikost stavového prostoru v režimu `UNLIMITED`:** U velkých nemocnic (např. 10 lékařů na 28 dnů) existují miliardy platných rozpisů, takže úplné prohledání celého prostoru v režimu `UNLIMITED` není v reálném čase dokončitelné – k tomu slouží režimy `LIMIT N` a `TIMEOUT X`.
2. **Omezení ukládání plných objektů v RAM (`max_stored_schedules`):** Pro ochranu paměti a IPC rour při milionech řešení ukládá aplikace do RAM prvních `max_stored_schedules` plných rozpisů, zatímco 64bitové počítadlo `found_count` přesně spočítá všechna nalezená řešení.
3. **Heuristická povaha měkkých preferencí:** Nezávazné preference řadí kandidáty při větvení (takže nalezené rozpisy přirozeně preferují přání lékařů), nehledají však globální numerické optimum přes všechny miliardy rozpisů.

---

## 12. Struktura databáze

Aplikace **nevyužívá relační ani jinou databázi** (neobsahuje tedy E-R model ani SQL skripty); veškerá konfigurace, logování a exporty jsou řešeny souborově pro bezproblémový přenos a spuštění na školním PC bez databázového serveru.

---

## 13. Síťová komunikace

Aplikace **nevyužívá síťovou komunikaci**, neotevírá žádné TCP/UDP porty a nevyžaduje připojení k internetu ani úpravu nastavení proxy serveru na školním PC. Veškerá komunikace probíhá lokálně mezi procesy téhož počítače.

---

## 14. Externí služby, hardware a software

Aplikace nevyžaduje žádný externí serverový software ani speciální hardware. Pro plné využití fyzického paralelismu postačuje běžné vícejádrové PC s operačním systémem Windows (nebo Linux/macOS) a nainstalovaným interpretem Python 3.8+.

---

## 15. Specifikace datových formátů pro import a export

- **Import scénáře (`config/*.json`, UTF-8):** Povinné položky kořenového JSON objektu jsou `hospital_name` (`str`), `total_days` (`int >= 1`) a neprázdné pole `doctors` (každý objekt má povinný klíč `name`). Nepovinné položky (`start_weekday`, kapacity směn, `day_qualifications`, `night_qualifications`, `slot_overrides`, `rules`) mají definované výchozí hodnoty a podléhají typové i doménové validaci při načtení.
- **Export rozpisů (`output/rozpis.txt`, UTF-8):** Lidsky čitelný kalendář směn po dnech včetně souhrnné statistiky odsloužených směn každého lékaře.
- **Crash-safe log (`logs/activity_*.log`, UTF-8):** Řádkový záznam `HH:MM:SS.mmm | PID=<int> | <aktér> | <událost>` zapisovaný pod zámkem `multiprocessing.Lock` s okamžitým `flush()`.

---

## 16. Forma a umístění dokumentace

Tato kompletní projektová dokumentace je v souladu s pravidly předmětu zpracována **v jednom uceleném souboru formátu Markdown** na cestě `doc/documentation.md` (s doprovodným stručným návodem ke spuštění v kořenovém `README.md`).
