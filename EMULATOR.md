# USB Emulator dla Windows x64

Rozpakuj ZIP. Uruchom dist/USB_Emulator.exe. Python, OpenCV, pyvirtualcam i psutil są w EXE.
Kreator zapisuje profil w %LOCALAPPDATA%\USB_Emulator\profile.json.

1. Wybierz nagranie z %LOCALAPPDATA%\USB_Monitor\video lub sessions.
2. Ustaw tryb i nazwę procesu, np. obs64.exe. Puste pole uruchamia od razu. Dopasowanie po nazwie procesu jest wyzwalaczem. Nie sprawdza, kto otworzył sprzęt.
3. Ustaw S/N profilu. SN i PING działają w trybie testowym po starcie. Import device.json pokazuje dane źródła. Dopisek (ID) wskazuje fragment identyfikatora instancji, bez potwierdzenia numeru seryjnego.
4. Zbuduj EXE tworzy folder Player z kopią programu, profilem i nagraniem. Przenoś cały folder. Uruchom jego EXE, pozostaw okno otwarte. Po zamknięciu docelowej aplikacji program wraca do oczekiwania. Stop kończy oczekiwanie. Nagranie i logi mogą zawierać dane prywatne.
5. Kamera OBS zapętla obraz bez dźwięku. Zainstaluj OBS Studio z OBS Virtual Camera, jeśli brakuje sterownika. Przycisk Pobierz OBS uruchamia instalację przez winget po potwierdzeniu lub otwiera stronę pobierania, jeśli winget jest niedostępny. Wyłącz nadawanie z OBS. W OBS dodaj źródło Urządzenie do przechwytywania wideo i wybierz OBS Virtual Camera. Inne aplikacje też mogą odebrać obraz. S/N profilu nie zmienia danych sterownika.
6. TCP RX wysyła zapis jednemu lokalnemu klientowi na 127.0.0.1, domyślnie port 38001. TCP TX → RX oczekuje nagranych poleceń. Klient musi obsługiwać TCP. Oś czasu pokazuje zdarzenia JSONL. Sam zapis PnP nie zawiera obrazu ani protokołu USB. Po końcu sesji użyj Połącz ponownie.
7. Program nie tworzy urządzenia PnP. Dla innych klas urządzeń potrzebny jest odpowiedni interfejs wyjściowy.

Kompilacja ze źródeł na Windows z Pythonem 3.12 x64 przez build-emulator.bat.

Przed nagrywaniem w USB Monitor wybierz nazwę aplikacji w górnym pasku. Obok sesji powstanie plik .target.json. Zachowaj go przy przenoszeniu nagrania do kreatora. Po wybraniu pliku kreator odczyta nazwę aplikacji. Bez powiązania dla filmu proponuje obs64.exe. Możesz to zmienić przed budową. Wybrany proces nigdy nie jest uruchamiany przez odtwarzacz.

## Diagnostyka localhost

Przycisk **Diagnostyka localhost** otwiera osobną tabelę bez zatrzymywania odtwarzania.
Widać TCP/UDP, IPv4/IPv6, adresy, porty, stan, PID i nazwę procesu (jeśli dostępna).
Obejmuje 127.0.0.0/8, ::1 i adresy IPv4 mapowane w IPv6. Wildcard 0.0.0.0 / :: jest oznaczony osobno:
taki nasłuch może obsługiwać również ruch poza localhost. Można go ukryć.
Wyszukiwanie działa po porcie, nazwie procesu, PID i adresie. Auto co 3 s odświeża migawkę;
eksport JSON zapisuje pełną ostatnią migawkę, niezależnie od filtrów, wraz z historią i wynikiem testów (schema 2).
Brak nazwy procesu oznacza brak informacji lub dostępu, nie brak procesu.
Nie jest to nagrywanie pakietów ani odtwarzanie protokołu urządzenia; migawka nie widzi wszystkich
krótkotrwałych połączeń. Odtwarzanie własnego protokołu wymaga nagrania lub specyfikacji jego interfejsu.

### Historia zmian i test lokalny

Zakładka Historia zmian porównuje kolejne migawki; rejestruje pojawienie się,
zniknięcie lub zmianę stanu/metadanych gniazda. Pierwszy odczyt ustala punkt
odniesienia. Historia jest w pamięci, ma limit 1000 zmian i licznik usuniętych
najstarszych zdarzeń. Wyczyść historię nie resetuje punktu odniesienia.
Odczyty mogą pomijać krótkotrwałe gniazda, więc nie są pełnym logiem sieci.

Zakładka Test TCP / UDP wykonuje cztery niezależne testy PING/PONG (TCP/UDP × IPv4/IPv6)
na własnych portach przydzielonych przez Windows, związanych z 127.0.0.1 lub ::1.
Pokazuje PASS, BŁĄD lub NIEDOSTĘPNE oraz czas całej operacji (nie sam RTT).
Brak IPv6 może oznaczać niedostępność, a nie awarię IPv4.
Nie wysyła komend do wykrytych urządzeń i nie przejmuje istniejących portów.

### Symulator LAB (własne urządzenie testowe)

Czwarta zakładka uruchamia niezależny serwer TCP albo UDP na wybranej rodzinie
IPv4/IPv6, tylko na 127.0.0.1 albo ::1 i tymczasowym porcie przydzielonym przez
system. Port jest widoczny w GUI. Można ustawić opóźnienie odpowiedzi 0–2000 ms.
To protokół testowy, nie imitacja konkretnego sprzętu czy licencji.

Każde żądanie ma postać LAB:KOMENDA z końcowym LF; TCP obsługuje jedno żądanie
na połączenie, UDP jedno żądanie na datagram. Odpowiedzi również kończą się LF.

| Komenda | Zachowanie |
|---|---|
| PING | LAB:PONG |
| STATUS | LAB:STATUS IDLE lub ACTIVE |
| START | przejście do ACTIVE |
| NEXT | rosnący licznik w ACTIVE, błąd w IDLE |
| STOP | przejście do IDLE |
| RESET | IDLE i licznik 0 |

Scenariusz demo wysyła RESET, STATUS, NEXT (oczekiwany błąd), START,
NEXT, NEXT, STOP, STATUS. GUI pokazuje ostatnie 100 odpowiedzi, liczniki
żądań i błędów, stan, adres oraz port. Zatrzymanie lub zamknięcie okna
zamyka własny serwer. Raport JSON zawiera sekcję lab z metadanymi i
syntetycznymi odpowiedziami; nie zapisuje nieznanych treści żądań.

### Profile i scenariusze LAB

W zakładce Symulator LAB można zapisać domyślny scenariusz jako JSON,
zmienić go w edytorze tekstowym i wczytać z powrotem, gdy serwer jest zatrzymany.
Profil zawiera protokół, rodzinę IP, opóźnienie, liczbę powtórzeń (1–5)
oraz kroki z komendami LAB i oczekiwanymi odpowiedziami. Format używa schema=1.
Dozwolone są wyłącznie stałe komendy własnego protokołu LAB, maksymalnie 64
kroki, 128 operacji łącznie i 64 KiB pliku. Przykładowy minimalny profil:

```json
{
  "schema": 1,
  "name": "Test PING",
  "protocol": "TCP",
  "family": "IPv4",
  "delay_ms": 100,
  "repeats": 3,
  "steps": [{"command": "PING", "expected": "LAB:PONG"}]
}
```

Zmienione ustawienia w GUI obowiązują przy zapisie i wykonaniu. Przyciskiem
Uruchom scenariusz wykonaj wszystkie kroki na własnym działającym LAB;
zakładka Scenariusz / wyniki pokazuje oczekiwane i rzeczywiste odpowiedzi,
PASS/FAIL, powtórzenie, krok i czas operacji. Oczekiwany błąd protokołu
(np. LAB:ERROR NOT_ACTIVE) może być poprawnym wynikiem testu. Anuluj test
przerywa po bieżącej operacji, bez zamykania serwera. Błąd transportu kończy
przebieg; niezgodność odpowiedzi jest zapisywana i test kontynuuje pozostałe kroki.
Raport eksportowany z okna diagnostyki zawiera wynik ostatniego przebiegu
łącznie z definicją scenariusza.

### Wizualny edytor scenariusza

W zatrzymanym LAB wybierz Edytuj scenariusz. Zmieniaj nazwę, liczbę
powtórzeń, komendy oraz oczekiwane odpowiedzi za pomocą pól i tabeli.
Dodawaj kroki za zaznaczonym, duplikuj, usuwaj i przestawiaj ich kolejność.
Dla NEXT można wybrać stan NOT_ACTIVE lub wpisać oczekiwaną wartość
w formacie LAB:VALUE N. Pozostałe komendy mają zamkniętą listę odpowiedzi.
Walidacja kontroluje limity i format przed zastosowaniem. Anuluj zmiany
odrzuca kopię roboczą; Zastosuj scenariusz zmienia profil w pamięci.
Zapisz JSON, aby zachować zmiany na dysku. Serwer nie uruchamia się w trakcie edycji.

### Biblioteka i historia przebiegów

Menu Biblioteka LAB oferuje cztery gotowe, deterministyczne scenariusze:
demo, kontrolę stanu i łączności, obsługę błędów i resetu, oraz licznik
i powtarzalność. Każdy zaczyna od RESET, dzięki czemu nie zależy od poprzedniego
stanu urządzenia. Wybór zachowuje ustawienia transportu, opóźnienia i powtórzeń.

Historia testów przechowuje maksymalnie 25 zakończonych przebiegów w pamięci
okna diagnostycznego (także po zatrzymaniu i ponownym uruchomieniu serwera).
Zaznacz dwa wiersze, aby porównać wyniki i średnie czasy operacji; porównanie
czasów wymaga identycznej kolejności komend, oczekiwanych odpowiedzi,
powtórzeń i pełnych przebiegów. Różnice konfiguracji są oznaczane.
Eksport JSON zapisuje wszystkie raporty; CSV zawiera każdy krok wraz z
identyfikatorem przebiegu i konfiguracją. Od tej wersji możliwy jest automatyczny zapis historii w lokalnej bazie. Nie są to pomiary samego RTT.

### Trwała historia testów

Domyślnie automatyczny zapis jest włączony tylko dla syntetycznych
przebiegów LAB. Baza SQLite znajduje się w
%LOCALAPPDATA%\USB_Emulator\lab-history.sqlite3 (katalog użytkownika,
bez dodatkowej instalacji). Po ponownym otwarciu diagnostyki wczytywane
jest maksymalnie 25 ostatnich zapisanych przebiegów. Baza nie zawiera
migawkowych danych innych procesów ani przechwyconych treści urządzeń.
W oknie Historia testów można wyłączyć autosave, skopiować ścieżkę bazy
lub wyeksportować wyniki do JSON i CSV. Wyłączenie zapisu nie usuwa
wcześniejszych danych; nowy przebieg pozostaje w pamięci i przy ponownym
włączeniu zapisu zostaje dopisany. Niezapisane przebiegi są tracone po
zamknięciu diagnostyki. Przy problemie z bazą aplikacja pokazuje błąd
i kontynuuje z historią w pamięci bez kasowania bazy.

### Porównanie A/B localhost

W USB Monitor i USB Emulator otwórz **Diagnostyka localhost → Porównanie A/B**.
1. Kliknij **A · Przed** przed podłączeniem urządzenia lub uruchomieniem programu.
2. Wykonaj obserwowaną czynność, następnie kliknij **B · Po**.
3. Porównaj nowe, znikające i zmienione wpisy TCP/UDP. Filtruj po procesie, PID, adresie, porcie, protokole i rodzaju zmiany; opcjonalnie ukryj wildcard.
4. **Eksport A/B JSON** zapisuje obie pełne migawki i wszystkie zmiany niezależnie od filtrów. Raport ogólny localhost zawiera także pole `comparison`. Nowe A kasuje poprzednie B, a kolejne B zawsze porównuje się z tym samym A.

Migawki są pobierane na żądanie, nie z historii automatycznej. To korelacja czasowa metadanych, nie dowód, że konkretne gniazdo należy do urządzenia. Brak przechwytywania treści pakietów; połączenia krótkotrwałe i niedostępne dla systemowego odczytu mogą nie pojawić się w raporcie.

**Import i podsumowania A/B.** Przycisk **Wczytaj JSON** przyjmuje wcześniej zapisany raport A/B, raport ogólny localhost z sekcją `comparison` albo pojedynczą migawkę jako A. Wczytane dane są walidowane, a różnice i grupy przeliczane od nowa. Nie następuje odtworzenie ruchu sieciowego. Widok **Procesy** sumuje zmiany według nazwy i PID (preferuje najnowszą dostępną nazwę), a **Porty lokalne** według numeru portu, protokołu, rodziny IP i zakresu. Filtry działają we wszystkich widokach. Eksport zawiera również pełne `groups_by_process` i `groups_by_port`. Import jest ograniczony do 16 MiB i 20 000 wpisów na migawkę, a tabela wyświetla do 2000 wyników po filtrowaniu (eksport zachowuje pełne dane). PID i daty z importu nie są weryfikowane względem aktualnego systemu.

### Sesja obserwacji localhost

Zakładka **Sesja obserwacji** w obu aplikacjach korzysta z tego samego odczytu metadanych gniazd. Wybierz interwał 1, 3, 5 lub 10 s, naciśnij **Start obserwacji**, wykonaj test i naciśnij **Stop**. Oś czasu pokazuje czas od startu, liczbę gniazd, TCP/UDP, liczby zmian i błędy; wybierz odczyt, aby obejrzeć jego zmiany. Wyłącz śledzenie najnowszego, aby pozostać na wybranym odczycie. Pierwszy poprawny odczyt stanowi punkt odniesienia. Błąd nie jest pustą migawką: kolejny odczyt wskazuje lukę i porównuje się z ostatnim poprawnym. Interwał liczony jest od końca odczytu, w trakcie sesji ma pierwszeństwo przed zwykłym Auto; ręczne odświeżenia też należą do sesji. Maks. 300 odczytów (automatyczny stop), 10 000 ostatnich szczegółów zmian i 2000 szczegółów na ekranie. Liczniki całej sesji są zachowywane mimo odrzucenia najstarszych szczegółów. Eksport JSON zawiera oś czasu, zachowane szczegóły, liczniki, luki oraz powód zatrzymania; raport ogólny ma pole `observation`. Sesja jest w pamięci do wyczyszczenia lub zamknięcia okna — przed zamknięciem zapisz potrzebny raport. Nie przechwytuje zawartości pakietów ani nie przypisuje połączeń automatycznie do urządzenia.

**Znaczniki, wykres, CSV.** W trakcie sesji wybierz lub wpisz własny znacznik (maks. 120 znaków, 300 znaczników), a następnie kliknij **Dodaj znacznik**. W zakładce **Znaczniki** można przejść do ostatniego zakończonego odczytu przed notatką. Znacznik jest ręczną notatką, a nie automatycznym potwierdzeniem zdarzenia USB. Zakładka **Wykres** pokazuje liczbę obserwowanych gniazd TCP/UDP lub liczby nowych/usuniętych/zmienionych wpisów z kolejnych odczytów. Linie fioletowe to znaczniki, przerywane czerwone to błędy. Nie rysujemy linii przez błędy, a różnice po luce są dostępne w tabeli, nie na wykresie zmian. **CSV ZIP** zapisuje `timeline.csv`, `changes.csv`, `markers.csv` i `summary.json`. CSV używa UTF-8 z BOM i separatora średnika, z zabezpieczeniem tekstu przed interpretacją jako formuła arkusza. Eksport zawiera tylko zachowane szczegóły zmian; liczniki utraconych szczegółów pozostają w podsumowaniu.
