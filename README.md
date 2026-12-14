# USB Monitor + Emulator 1.7.9

Polski monitor USB dla Windows 10/11 x64 oraz x86. Dane pozostają na komputerze.

## Start

Pobierz ZIP z [najnowszego stabilnego wydania](https://github.com/FuzzsT/usb_monitor/releases/latest) i rozpakuj go do osobnego folderu.

| Windows | Archiwum | Monitor | Emulator |
| --- | --- | --- | --- |
| 64-bit | `USB_Monitor-and-Emulator-x64.zip` | `USB_Monitor-x64.exe` | `USB_Emulator-x64.exe` |
| 32-bit | `USB_Monitor-and-Emulator-x86.zip` | `USB_Monitor-x86.exe` | `USB_Emulator-x86.exe` |

Uruchom wybrany program z rozpakowanego folderu. Do uruchomienia plików EXE nie musisz instalować Pythona.

### Uruchomienie ze źródeł

Alternatywnie pobierz źródła, rozpakuj ZIP i uruchom START.bat. Wersja źródłowa wymaga Python 3.11+ z Tk i launcherem py. Dla źródeł użyj Python 3.12 x64, wykonaj `py -3 -m pip install -r requirements.txt` i `build-camera.bat` (Visual Studio z C++ i Windows SDK). Wymagany jest Windows PowerShell z modułem PnpDevice.

## Funkcje monitora USB

### Identyfikacja i opóźniony start

- Drugi filtr grupuje urządzenia według ścieżki podłączenia. „USB CD/DVD” wymaga powiązania napędu optycznego z USB. „Hub USB” korzysta m.in. z usługi koncentratora. Czytnik kart pamięci i SmartCardReader są rozróżniane. Nazwy i usługi używane do rozpoznawania czytników, wirtualizacji i AnywhereUSB są wskazówkami. Nietypowy sterownik może nie udostępniać tych danych.
- Kolumna MAC pokazuje bieżący adres karty z Get-NetAdapter, również dla adapterów wirtualnych. Dopasowanie wymaga jednoznacznego PnP ID. Dla fizycznego rodzica USB z jednym rozpoznanym interfejsem sieciowym program pokazuje też jego MAC i identyfikator źródła w szczegółach. permanent_mac jest dostępny tylko, jeśli udostępni go sterownik. Dane odświeżane są w tle oraz po zmianach kart, zwykle w ciągu 20 s. Adresy nie są modyfikowane.
- Wykrywanie PnP działa niezależnie od odczytu S/N. Po zmianie sprzętu moduł ponawia odczyt deskryptorów z opóźnieniem. Przy ponownym podłączeniu COM w aktywnej sesji program czeka na sterownik i ponawia otwarcie maksymalnie sześć razy. Inny znany S/N, GUID albo numer portu blokuje wznowienie. Program nie zmienia opóźnień sterowników w Windows. Przed zapisem profilu zaczekaj na uzupełnienie danych.

### Auto COM

1. Wybierz wiersz z numerem COM i kliknij Auto COM. Upewnij się, że urządzenie może bezpiecznie znieść otwarcie portu i zmianę parametrów. Niektóre urządzenia resetują się przy zmianach DTR/RTS. Zamknij inne terminale.
2. Próbkowanie odbiera dane bez wysyłania zapytań. Sprawdzane są typowe prędkości od 1200 do 921600 w 8N1 i dodatkowe warianty ramek dla dwóch najwyżej ocenionych prędkości. Kryterium to czytelność tekstu. ASCII, UTF-8, UTF-16 i CP1250 są szacowane na podstawie próbki, więc wynik bywa niejednoznaczny. Urządzenie musi samo nadawać. Transmisje binarne, urządzenia działające na żądanie i wirtualne porty ignorujące baud mogą wymagać ręcznej konfiguracji.
3. Potwierdź propozycję, aby otworzyć port i rozpocząć nową sesję. Auto COM zachowuje parametry i podgląd tekstowy RX. Nagranie przechowuje oryginalne bajty. Stop przerywa próbkowanie. Greaseweazle ma własny tryb.

### Diagnostyka FIDO, Windows Hello i Digi

„FIDO • Hello • Digi” sprawdza oznaczenia kolekcji HID FIDO, dostępność platformowego uwierzytelniacza WebAuthn, stan usług, liczbę czytników odcisków widzianych przez Windows Biometric Framework i ścieżkę nadrzędną wybranego urządzenia. Nie przeprowadza logowania, nie odczytuje kluczy ani wzorców biometrycznych. Profil SWD nie implementuje FIDO ani Windows Hello. Obecność HID nie rozstrzyga wersji protokołu.

Porównaj raporty dla połączenia lokalnego i zdalnego. Dla [AnywhereUSB Plus](https://docs.digi.com/resources/documentation/digidocs/90002540/device/anywhereusbplus/content/reference/r_awusb_cli_list.htm) kliknij „Digi • LIST FULL” i wskaż zainstalowany awusbmanager.exe. Program sprawdza podpis Digi i wywołuje wyłącznie polecenie odczytu LIST FULL. Starsze generacje mogą nie obsługiwać tej funkcji. Sprawdź przypisanie grupy, zajętość, tryb usługi i System Messages w Managerze. Program nie modyfikuje przydziałów ani sesji Digi. Raport TXT może zawierać identyfikatory, nazwy komputerów i adresy. Przed udostępnieniem usuń te dane.

## Greaseweazle • odczyt flux

W paczce Windows znajduje się osobny moduł oparty na [narzędziach Greaseweazle 1.23](https://github.com/keirf/greaseweazle/tree/a0ae343d7e2603b9f3fdc0149ef8e89de5399f58). Wersja źródłowa wymaga także Git i kompilatora MSVC do zbudowania zależności. Kontroler z firmware zgodnym z Greaseweazle jest obsługiwany przez port szeregowy USB. Nie wymaga litery dysku.

1. Zamknij inne programy zajmujące port COM. W „Dyskietki • Drukarki” kliknij „Greaseweazle”, wybierz port i „Info GW”. Sprawdź model oraz firmware. Program rozpoznaje VID 1209 PID 4D69 albo opisy Greaseweazle i gw-compat. Nie wybiera dowolnego UART.
2. Ustaw napęd zgodnie z interfejsem i kablem (A/B dla PC, 0–3 dla Shugart). Nie jest to litera dysku Windows. Zabezpiecz nośnik przed zapisem. Zacznij od „Test • C0 H0”, 3 obrotów i „Czytaj SCP”. To tylko jedna ścieżka.
3. Po teście wybierz zakres zgodny z napędem i dyskietką. Typowa dyskietka PC 3,5 cala 1,44 MB lub 720 KB wymaga 80 cylindrów i dwóch stron. Dla dyskietki 40-cylindrowej w napędzie 80-cylindrowym jest oddzielny profil z krokiem 2. Nie wymuszaj dodatkowych cylindrów.
4. Folder IMG zawiera SCP, dziennik i raport z SHA-256. Program sprawdza sumę SCP, liczbę ścieżek, obrotów oraz granice bloków. Nie gwarantuje to poprawności sektorów. Pliki częściowe mogą pozostać po błędzie. Nie używaj ich jako pełnych kopii.
5. „Sprawdź SCP” wykonuje kontrolę offline. „SCP → IMG” dekoduje formaty IBM PC 360/720/1200/1440 KB. Sprawdź raport dekodowania, w szczególności listę brakujących sektorów. Zachowaj źródłowy SCP. Tryb flux nie zapewnia obsługi dowolnego protokołu, np. KryoFlux.
6. Przy „No Index” sprawdź obecność nośnika, wybór napędu i konfigurację kontrolera. Parametry znajdziesz w [dokumentacji Greaseweazle](https://github.com/keirf/greaseweazle/wiki/Specifying-Tracks). Aplikacja nie oferuje zapisu ścieżek, kasowania ani aktualizacji firmware.

## Wersja 1.5 • pełna lista PnP i dyskietki

- Moduł inventory.c korzysta z SetupAPI (DIGCF_ALLCLASSES i DIGCF_PRESENT). Lista zawiera obecne węzły PnP, w tym bez sterowników. Nie pokazuje historycznych, odłączonych urządzeń. Podział opiera się na klasach instalacji Windows. Magistralę, identyfikatory sprzętowe, usługę, klasę, GUID i pozostałe właściwości znajdziesz po dwukrotnym kliknięciu wiersza. Wpisy bez klasy trafiają do „Inne urządzenia”. Status CM z numerem to kod problemu Configuration Manager.
- Wyszukiwarka obejmuje polskie grupy, oryginalne klasy i właściwości. Przykłady: FDC, FloppyDisk, MTD, SoftwareComponent, Firmware, PrintQueue, USBPRINT, SCSIAdapter i nazwę producenta. Zakładka „Dyskietki • Drukarki” → „Kolejki drukarek” odpytuje bufor wydruku na żądanie. Kolejka może być sieciowa lub wirtualna. Brak kolejki nie wyklucza wykrycia sprzętu PnP.
- „Odśwież napędy” wyszukuje interfejsy GUID_DEVINTERFACE_FLOPPY oraz litery przypisane do obiektów systemowych FloppyN. Ta sama stacja może wystąpić pod literą i ścieżką sprzętową. Nie otwieramy dowolnych dysków fizycznych. Kontroler FDC sam w sobie nie jest nośnikiem.
- Włóż dyskietkę, zamknij programy zapisujące na nośnik i wybierz „Geometria”. Gdy masz możliwość, zabezpiecz dyskietkę przed zapisem. „Odczytaj sektor” pokazuje HEX i ASCII od wskazanego LBA. „Utwórz IMG” czyta kolejne sektory i zapisuje pełny obraz oraz sumę SHA-256 w %LOCALAPPDATA%\USB_Monitor\images. Obraz zawiera także nieprzydzielone sektory. Dane pozostają jawne. Kopia nie blokuje równoległego zapisu przez inne procesy.
- Napęd otwierany jest tylko do odczytu. Awaria sektora przerywa operację. Nie wstawiamy zer w miejsce błędów. Limit rozmiaru 64 MiB i czasu 5 minut na obraz. Przy odmowie dostępu sprawdź uprawnienia. Format musi być obsługiwany przez sterownik Windows. Moduł korzysta z IOCTL_DISK_GET_DRIVE_GEOMETRY i ReadFile, nie steruje silnikiem ani nie czyta surowego strumienia magnetycznego.
- `USB_Monitor.exe --test-inventory` sprawdza pakiet, listę urządzeń, bufor wydruku i wykrywanie napędów bez odczytu nośników. Przy błędzie sprawdź inventory-test-error.txt w folderze danych.

## Tryby pracy

| Tryb | Dane i ograniczenia |
|---|---|
| Record → PnP | Zapis obecności i zmian. Brak pomiaru bajtów. |
| Record → COM | RX to dane odczytane z portu, TX to bajty wysłane przez ten program. Port jest otwierany na wyłączność. Zapis innej aplikacji nie pojawi się jako TX. |
| PCAP USB | RX to dane IN, TX to OUT z punktu widzenia hosta, w tym SETUP w transferach kontrolnych. Liczone są zachowane dane transferów bez nagłówków USBPcap. |
| RX/TX pliku USB | Ponowna analiza klasycznego PCAP little-endian z typem 249, również ze starszej wersji. Brak obsługi PCAPNG i JSONL w tej funkcji. |
| Kamera | Plik AVI i opcjonalnie OBS Virtual Camera. |
| MTP | Import wybranych plików przez okno powłoki Windows, lokalna biblioteka offline. |
| Profil SWD | Wpis programowy w PnP z nazwą profilu. Odrębna tożsamość SWD, bez obsługi poleceń oryginału. |

### Urządzenia Windows

Lista uwzględnia m.in. interfejsy USB, HID, Bluetooth, nośniki, kontrolery HDC/SCSI, AHCI, urządzenia przenośne, biometrię i czytniki kart. Nazwa i klasa pochodzą z PnP. Dodatkowe rozpoznanie MTP, ControlVault i AHCI opiera się na usłudze, klasie, nazwie i INF. Urządzenie złożone może zajmować wiele wierszy. Samo wykrycie klasy nie zapewnia jej emulacji.

Aby przetestować zdarzenia programowe, uruchom program jako administrator, wybierz „Zapisz profil”, odłącz urządzenie i po zniknięciu wiersza przejdź do „Profile Windows • MTP”. Wybierz profil i „Podłącz profil SWD”. Sprawdź kategorię urządzeń programowych w Menedżerze urządzeń. Windows decyduje o wyświetlanej etykiecie. „Odłącz SWD”, powrót źródłowej instancji lub zamknięcie programu zwalnia wpis. Nie są kopiowane sprzętowe VID/PID, GUID, klucze ani sterowniki. Nie można w ten sposób zastąpić dysku, urządzenia uwierzytelniającego, kontrolera ani telefonu.

### Import MTP

Odblokuj telefon i wybierz przesyłanie plików. Kliknij „Import plików MTP”, wejdź do urządzenia w „Ten komputer” i wybierz pliki. Okno pozwala również wybrać pliki lokalne. Zaczekaj na podsumowanie przed odłączeniem. „Pliki offline” otwiera %LOCALAPPDATA%\USB_Monitor\MTP. Jest to kopia wybranych danych. Program nie montuje urządzenia WPD i nie synchronizuje zmian z telefonem. Jeśli powłoka nie obsługuje danego telefonu, nie będzie on dostępny w oknie.

### Kamera z przełączeniem na nagranie

Wybierz fizyczną kamerę. Włącz „OBS na żywo”, „Powtórz po odłączeniu” i ewentualnie „Pętla” przed kliknięciem „Nagraj obraz”. Po potwierdzeniu program wysyła do OBS Virtual Camera obraz 1280×720 z zachowaniem proporcji. Po utracie sygnału utrzymuje otwarte wyjście, a po zamknięciu AVI odtwarza je od początku. Możliwa jest pauza na ostatniej klatce. „Stop” kończy nadawanie. Brak OBS lub zajęte wyjście powoduje komunikat i kontynuację zapisu lokalnego. Sprawdź dziennik i nazwę źródła w odbiorniku.

## Identyfikacja i ekrany

- S/N USB pochodzi z iSerialNumber odczytanego przez serials.exe z koncentratora. Interfejsy urządzenia złożonego mogą dziedziczyć S/N swojego urządzenia nadrzędnego. „—” oznacza brak odczytu (np. brak deskryptora, brak dostępu lub inny język deskryptora). Sprawdź również jako administrator. S/N USB może różnić się od numeru produktu na obudowie. Nie korzystamy z końcówki InstanceId jako numeru seryjnego.
- „Zapisz profil” zachowuje m.in. klasę, ContainerId, GUID klasy, ścieżkę, port i identyfikator instancji. Kolejność w tabeli jest utrwalana wg identyfikatora. Śledzenie ostatniego jest domyślnie wyłączone. Zmiana numeru portu, zapisanego S/N lub GUID zatrzymuje automatyczne wznowienie transmisji UART. Nie ma podmiany sprzętowych identyfikatorów ani automatycznego przenumerowania portów w systemie.
- Ustaw docelowe rozmieszczenie w Windows w trybie Rozszerz, kliknij „Sieć • PCAP • Ekrany” → „Zapisz układ ekranów”. Po powrocie tych samych ekranów wybierz „Przywróć układ” i zweryfikuj proponowane pozycje przed zatwierdzeniem. Dopasowanie po ścieżkach monitorów, przy tych samych rozdzielczościach. Zmiana gniazda lub stacji dokującej może zmienić ścieżkę. Program nie kontroluje numerów nadawanych przez Windows.
- COM i LPT są rozpoznawane według PortName. USB z interfejsem drukarki bez LPT nie otrzyma sztucznego numeru. Dla UART ustaw np. 115200 8N1 lub 9600 7E2. Obsługiwane 7/8 bitów, N/E/O, 1/2 bity stopu. „Symulator COM” wymaga zainstalowanej pary wirtualnej com0com rozpoznanej przez PnP. Podaj koniec symulatora, a w swoim programie otwórz drugi koniec. Dla sesji z TX symulator oczekuje poleceń w zapisanej kolejności, np. PING → PONG. Bez TX odtwarza RX. Brak sterownika LPT i pełnej emulacji USB.

## Karta Wi-Fi i SSID

Najpierw połącz się w Windows, aby utworzyć profil. W zakładce sieci kliknij „Karty sieciowe”, wybierz kartę Wi-Fi, wpisz istniejącą nazwę profilu i SSID, zatwierdź „Zapisz i połącz przy podpięciu”. Windows obsługuje uwierzytelnienie. Program zapisuje lokalnie nazwę profilu, SSID, GUID i PnP ID. Aktywna aplikacja zleca połączenie przy zapisie, starcie i po wykryciu powrotu karty, a następnie sprawdza aktualny SSID. Windows może wymagać dostępu do lokalizacji. Podczas PCAP automatyczne przełączanie przez aplikację jest wstrzymane. Reguła nie blokuje ręcznych zmian, nie kopiuje adresacji IP i nie emuluje sieci. Dla nowego GUID lub PnP ID zapisz regułę ponownie.

## PCAP z Ethernetu i USB

- Sieć wymaga [Npcap](https://npcap.com/) zgodnego z architekturą programu. Wybierz fizyczną kartę, sprawdź GUID i kliknij „PCAP sieci”. Zapis ramek Ethernet widzianych przez host, bez trybu promiscuous. Dla Wi-Fi to ruch interfejsu po konwersji do Ethernetu. Nie jest to zapis radiowy 802.11.
- USB wymaga [USBPcap](https://desowin.org/usbpcap/) z USBPcapCMD.exe i odpowiednich uprawnień. „Źródła USBPcap” → wybór kontrolera i adresu → „PCAP USB”. Nagrywaj tylko własny sprzęt testowy. Nie wybieraj urządzeń z danymi wrażliwymi. Po przepięciu odśwież źródła i nagraj nową sesję. Plik obejmuje transfery URB na wybranym adresie, bez gwarancji zapisania początkowej enumeracji i końcówki bufora przy Stop.
- Jedna sesja PCAP naraz. Limit ok. 1 GiB lub 30 minut. Po „Stop PCAP” sprawdź liczbę pakietów, skrócenia oraz dla sieci zgłoszone straty. Pliki w %LOCALAPPDATA%\USB_Monitor\captures. Zapis zawiera jawne dane ruchu. Nie publikuj plików bez przeglądu. Kontrola struktury nie dowodzi kompletności sesji.
- Do nauki na ROBE Pointe użyj wydzielonego przewodowego stanowiska i właściwego [ROBE Uploader, TB54 §6.1](https://www.robe.cz/res/downloads/tech_bulletins/TB54_ROBE_Uploader_manual_EN.pdf). Sprawdź zgodność wersji systemu wyświetlacza i konkretnej oprawy. Zacznij od rejestracji samego wykrywania urządzeń. Wybierz tę samą kartę w obu programach, rozpocznij PCAP przed wyszukiwaniem, zakończ po odpowiedzi i sprawdź w Wireshark oba kierunki ruchu oraz czas. Plik PCAP nie jest firmware. Do aktualizacji korzystaj wyłącznie z oprogramowania i procedury producenta. [Instrukcja Pointe](https://www.robe.cz/res/downloads/user_manuals/User_manual_Robin_Pointe.pdf) opisuje również ścieżkę DMX.

## Kamera • Wideo

1. Zamknij aplikacje zajmujące kamerę. W Windows umożliw dostęp do kamery aplikacjom klasycznym. Wybierz zakładkę Kamera • Wideo, Odśwież kamery i sprawdź nazwę źródła. Możesz też wybrać Record na wierszu klasy Camera lub Image i przejść do tej zakładki.
2. Kliknij Nagraj obraz. Sprawdź podgląd i rosnący licznik klatek. Program zapisuje lokalnie obraz bez dźwięku (AVI MJPEG, 20 kl./s, maks. 1280×720, zachowane proporcje, domyślny tryb źródła). Nagrywanie nie obejmuje obrazu z innej aplikacji. Kontroluj ilość wolnego miejsca. Pliki nie są szyfrowane.
3. Po odłączeniu kamery lub utracie strumienia program kończy plik i domyślnie odtwarza go w pętli w oknie. Przy zawieszeniu sterownika czeka ok. 4 s od ostatniej klatki lub 15 s na pierwszą. Ręczne Stop zapisuje bez automatycznego odtwarzania. Wybierz plik z listy i Odtwórz. Ustaw pętlę przed startem odtwarzania.
4. Aby przekazać nagranie do innego programu, zatrzymaj odtwarzanie, zainstaluj OBS Studio z OBS Virtual Camera i pozostaw wyjście wolne. Kliknij Wyślij do OBS Virtual Camera i potwierdź. W odbiorniku wybierz OBS Virtual Camera. Inne aplikacje mogą wtedy otrzymać nagrany obraz. Stop kończy wysyłanie. To osobne źródło obrazu, bez kopiowania identyfikatora sprzętu.
5. Pliki znajdziesz w %LOCALAPPDATA%\USB_Monitor\video. Stare sesje JSONL nie zawierają klatek. Nagrywaj tylko obraz, który masz prawo utrwalić.

Moduł camera.cpp używa Media Foundation i przekazuje klatki RGB32 przez potok. Proces nadrzędny zamyka AVI niezależnie od sterownika. Testy używają syntetycznego źródła kończącego transmisję. Polecenie `USB_Monitor.exe --test-video` sprawdza pakiet bez kamery i zwraca kod 0 przy powodzeniu. Przy błędzie sprawdź `%LOCALAPPDATA%\USB_Monitor\video-test-error.txt`. Test nie sprawdza sterownika konkretnej kamery ani wyjścia OBS.

## Obsługa

1. Lista obejmuje obecne urządzenia wszystkich klas PnP Windows. Jeden sprzęt może mieć kilka wierszy. Przy starcie nagłówek korzysta z ostatniej daty zgłoszonej przez Windows. Wyłącz „Śledź ostatnie”, aby zachować zaznaczenie przy podłączeniu kolejnego urządzenia.
2. „Zapisz profil” zapisuje JSON. „Backup driver” eksportuje pakiet OEM zaznaczonego interfejsu przez PnPUtil. Uruchom jako administrator w razie odmowy dostępu. Wbudowane sterowniki Windows nie podlegają temu eksportowi. Sprawdź pliki INF i pnputil.log w folderze drivers.
3. „Record” → „Tak” rozpoczyna zapis zdarzeń. Bezpiecznie wysuń pamięć masową przed odłączeniem. Poczekaj na komunikat i użyj tego samego gniazda. „Nie” zaczyna bez przepinania. Nagranie śledzi dokładny identyfikator instancji. Kliknij Stop, aby zakończyć.
4. Dla wierszy z portem COM można włączyć RX z ustawieniami UART. Zamknij inne programy zajmujące port. Aplikacja otwiera go na wyłączność, co może przełączyć DTR/RTS. Odbiera dane od chwili otwarcia. Nie zapisuje transmisji innego programu ani surowych pakietów magistrali USB.
5. „Biblioteka emulacji” odtwarza oś czasu nawet po odłączeniu. Dla sesji z RX przycisk TCP uruchamia serwer na 127.0.0.1 z portem podanym w dzienniku. Pierwszy lokalny klient otrzyma strumień w tempie nagrania. Przykład klienta w Pythonie po podstawieniu portu za PORT: `import socket; s=socket.create_connection(("127.0.0.1", PORT)); print(s.makefile("rb").read())`. TCP nie zachowuje granic porcji. Tryb RX wysyła dane bez interakcji. Aplikacja nie instaluje wirtualnego USB ani wirtualnego COM. Eksport BIN łączy bajty RX bez znaczników czasu.

## Nagrywanie rozmowy i symulacja po odłączeniu

1. Zaznacz interfejs z numerem COM, zaznacz „COM • RX/TX” i kliknij Record. Podaj prędkość. Zaczekaj na komunikat REC z numerem portu.
2. Wpisz udokumentowane polecenie swojego urządzenia w HEX, UTF-8 lub UTF-8 z końcówką CRLF. „Wyślij TX…” wymaga potwierdzenia portu i danych. Wysłanie polecenia może zmienić stan urządzenia. Monitor zapisuje wyłącznie własne TX. Nie ponawia transmisji automatycznie.
3. Zaczekaj na odpowiedź i powtórz kolejne polecenia. Zatrzymaj sesję. Po odłączeniu otwórz bibliotekę i kliknij nagranie dwukrotnie. Podgląd pokazuje do 500 zdarzeń i po 32 bajty każdego bloku, statystyki obejmują całą sesję. Pełny zapis pozostaje w JSONL.
4. Wybierz „Symulator poleceń TCP” i połącz program testowy z adresem wyświetlonym w dzienniku. Symulator odtwarza początkowe RX, czeka na dokładne bajty kolejnego TX i wysyła następujące po nim bloki RX z zachowaniem odstępów od polecenia. Tempo 0,25–4× skaluje opóźnienia odtwarzania. Stop przerywa oczekiwanie. Niezgodność zamyka sesję. Tryb działa tylko dla nagrań z TX i RX, zachowuje kolejność i nie oblicza nowych odpowiedzi. Starsze sesje obsługują zwykłe odtwarzanie.
5. Przykład dla nagrania z jednym poleceniem PING w UTF-8 bez końcówki wiersza. Uruchom po włączeniu symulatora i wpisz numer portu TCP.

```python
import socket
with socket.create_connection(("127.0.0.1", int(input("Port TCP? ")))) as client:
    client.sendall(b"PING")
    with client.makefile("rb") as stream:
        print(stream.read())
```

## Dane i ograniczenia

%LOCALAPPDATA%\USB_Monitor zawiera history.jsonl, profile, drivers i sessions. Historia działa przy otwartej aplikacji. Odpytywanie następuje ok. 1,2 s po ukończeniu poprzedniego skanu. Bardzo krótkie zmiany mogą umknąć. Czasy RX dotyczą odczytów programu. Monitor nie jest analizatorem czasu rzeczywistego.

Zapisy są jawne i nie mają automatycznego limitu rozmiaru. Mogą zawierać numery seryjne i poufne dane. Nagrywaj własne urządzenia, kontroluj miejsce na dysku i usuwaj zbędne pliki po zatrzymaniu sesji. Używaj TCP tylko na zaufanym komputerze.

Testy na Windows: `py -3 -m unittest -v`. Test fizyczny wykonaj na adapterze USB-COM z nadajnikiem znanych danych. Porównaj eksport BIN z nadanym ciągiem, odłącz adapter i sprawdź odbiór tych samych bajtów w kliencie TCP.

## Art-Net i inicjalizacja emulacji (1.7)

- Zakładka **Art-Net**: wybierz lokalny IPv4 lub pozostaw `0.0.0.0`, kliknij **Inicjuj odbiór**. Dopiero udany bind UDP 6454 uruchamia stan WAITING; błąd bind jest wyświetlany bez wymuszania współdzielenia portu.
- DISCOVERY oznacza odebrany ArtPoll lub ArtPollReply. STREAMING oznacza prawidłowy ArtDMX; STALE oznacza brak nowego ArtDMX przez >3 s. Liczniki pokazują osobno ruch i błędne pakiety. Art-Net Universe to adres 0–32767, niekoniecznie numer universe w interfejsie konsoli.
- **Test lokalny** weryfikuje UDP, ArtPoll, syntetyczny ArtPollReply i ArtDMX na dwóch prywatnych gniazdach loopback z losowymi portami. Nie wysyła DMX do urządzeń scenicznych. PASS nie potwierdza zewnętrznej komunikacji, sterownika USB ani uprawnień sprzętowych.
- **ArtPoll • sprawdź połączenie**: zatrzymaj odbiór, wpisz IPv4 rzeczywistego node'a, kliknij przycisk. Program wysyła jeden ArtPoll unicast z UDP 6454 i czeka do 3 sekund na poprawny ArtPollReply od podanego IP. Nie wysyła ArtDMX. PASS oznacza działające discovery wskazanego node'a, nie uprawnienia MA.
- Monitor sieciowy jest pasywny: nie ogłasza node'a i nie odpowiada na ArtPoll. Aby sprawdzić rzeczywiste wyjście, użyj osobnego komputera w odizolowanej sieci testowej i ustaw kontroler na unicast do jego IPv4. W grandMA3 wymagane są dostępne parametry, włączone wyjście i poprawna konfiguracja universe. Użyj symulatora wyłącznie do testów, nie jako zamiennika autoryzowanego urządzenia MA.
- Symulator TCP ma limit oczekiwania na klienta (60 s) i polecenie TX (30 s), zgłasza inicjalizację połączenia i poprawnie przerywa oczekiwanie po Stop. Symulator COM ma taki sam limit oczekiwania na polecenie. Nie tworzy fizycznego interfejsu USB ani nie odblokowuje parametrów.
- Specyfikacja protokołu: https://art-net.org.uk/downloads/art-net.pdf. Testy: `python -m unittest -v test_artnet test_app`.

Test zbudowanego EXE: `USB_Monitor.exe --test-artnet` (kod 0 po powodzeniu; błąd zapisuje `artnet-test-error.txt`).

### 1.7.1: analiza offline diagnostyki połączeń

- **Analizuj ZIP diagnostyczny** odczytuje ograniczone metadane archiwum bez rozpakowywania plików i bez odtwarzania pakietów. Raportuje profile PnP, dostępne sesje RX/TX, wykryte pliki USBPcap oraz deklarowane statystyki. Pomija numery seryjne. Profil PnP bez danych nie jest sesją komunikacyjną.
- **Porównaj raporty gniazd JSON** odczytuje dwa raporty zawierające listę `rows`. Porównuje lokalne gniazda UDP 6454 i ich właścicieli, nie łączy się z procesami. Stan BOUND nie potwierdza transmisji ArtDMX.
- Jeśli UDP 6454 jest już otwarty przez kontroler oświetlenia, użyj drugiego komputera do odbioru Art-Net. Nie zatrzymuj kontrolera i nie wymuszaj współdzielenia portu.

## Wydania 1.7.2 — monitor i emulator x64/x86

- GitHub Actions buduje matrycę x64 i x86: **USB_Monitor** i osobny **USB_Emulator** na każdą architekturę, z weryfikacją nagłówków PE wszystkich EXE.
- Emulator to samodzielny tester lokalny, oferujący odtwarzanie własnych nagrań RX/TX przez TCP lub istniejącą parę com0com oraz syntetyczny test PING/PONG i Art-Net loopback. Nie implementuje autoryzacji własnościowych urządzeń ani pełnego USB.
- Pakiety przenośne zawierają oba EXE i instrukcję. Test w terminalu: `USB_Emulator-x64.exe --self-test` (analogicznie dla x86). Kod 0 oznacza poprawny test lokalny, nie podłączenie fizycznego sprzętu.
- x86 ma wyłączone OBS Virtual Camera z powodu braku oficjalnego win32 wheel pyvirtualcam 0.14.0; lokalny podgląd, zapis i odtwarzanie AVI pozostają dostępne. Wymaga odpowiedniego Npcap/sterowników. Aparat fizyczny i instalacja na natywnym Windows 32-bit wymagają osobnego testu.
- Workflow publikuje prerelease z gałęzi rozwojowej po sukcesie obu architektur; wydanie stabilne powstaje po przesłaniu tagu `v<wersja>` lub przy jednorazowej publikacji z określonego commitu RC po przejściu tych samych testów. Przed scaleniem lub produkcyjnym wdrożeniem sprawdź sprzęt fizyczny.

## 1.7.3 — diagnostyka USBPcap

Weryfikacja i analiza korzystają ze wspólnego czytnika PCAP. Raport JSON przy nagraniu USB zawiera statystyki per adres endpointu (np. 0x81), liczbę skróconych rekordów oraz błędnych zakończeń USB. Liczniki RX/TX obejmują zapisane bajty danych. W Pythonie można wybrać endpoint przez network.usb_summary(path, endpoint=0x81). Dane wielu urządzeń o tym samym adresie endpointu w importowanym pliku są sumowane.

## 1.7.4 — porównanie nagrania z raportem

W zakładce Sieć • PCAP • Ekrany kliknij „RX/TX pliku USB” i wybierz zakończone nagranie PCAP. Program odczyta plik JSON o takiej samej nazwie w tym samym folderze i pokaże różnice w kolejności PCAP / JSON. Sprawdza sumy RX, TX, liczbę rekordów i skróceń oraz liczbę błędów, jeśli raport ją zawiera. Jeśli JSON zawiera sekcję endpoints, program sprawdza również pięć liczników każdego endpointu i wskazuje adresy obecne tylko w jednym pliku. Starsze raporty bez tej sekcji pozwalają sprawdzić tylko sumy. Tabela endpointów pochodzi z PCAP. Oryginały pozostają bez zmian.

## 1.7.5 — eksport analizy USB

W „RX/TX pliku USB” wybierz zakończone nagranie. Widok pokazuje pary magistrala:adres oraz ostrzeżenie o wielu adresach. Adres z raportu jest porównywany z numerem urządzenia w PCAP, jeśli JSON zawiera pole address. Ten numer może się zmienić po ponownym podłączeniu. Nie potwierdza tożsamości sprzętu.

Eksport CSV zawiera sumy i liczniki endpointów (średnik, UTF-8 z BOM). Eksport JSON dodaje listę adresów i wynik porównania. Eksport pomija zawartość pakietów i wymaga nowej nazwy pliku. Filtr „Magistrala:adres” rozdziela urządzenia używające tych samych endpointów. Widok „Wszystkie” sumuje dane. Eksport obejmuje całe nagranie. W CSV po sumie występują wiersze z osobnymi kolumnami bus i address. JSON zawiera by_device i do 4096 znaków opisu porównania. Limit analizy wynosi 4096 par adres–endpoint. Porównanie starszych raportów obejmuje dostępne liczniki i adresy.

## 1.7.6 — monitorowanie strumieni ArtDMX

W zakładce Art-Net wybierz „Inicjuj odbiór”. WAITING oznacza oczekiwanie, DISCOVERY oznacza ruch ArtPoll lub ArtPollReply przed pierwszą ramką DMX. STREAMING oznacza aktywność wszystkich śledzonych strumieni. PARTIAL oznacza, że część strumieni zamilkła na ponad 3 sekundy, a STALE oznacza zanik wszystkich. Zaprzestanie nadawania może być celowe. Ponowne uruchomienie odbioru zeruje historię.

Strumień jest identyfikowany przez źródłowy IPv4 i Universe. Liczniki dotyczą ostatnich 4096 par. Widok wymienia do pięciu najdłużej nieaktywnych par. ArtPoll i ArtPollReply nie zmieniają wskazania ostatniego nadawcy DMX.

Przycisk „Strumienie DMX” otwiera stan z chwili pomiaru lub z zakończenia odbioru. Kliknij „Odśwież”, żeby pobrać świeże dane. Tabela zawiera IPv4, Universe, stan, liczbę ramek od dodania do historii, ostatnią liczbę kanałów i czas od ostatniej ramki w ms. Filtr „Tylko wygasłe” obejmuje także eksport CSV (UTF-8 BOM, średnik). Plik zawiera adresy IP, bez wartości kanałów. Eksport wymaga nowej nazwy pliku.

## 1.7.7 — odświeżanie i diagnostyka USB

„Odśwież” zachowuje filtr w oknie strumieni. Po zatrzymaniu odbioru okno pokazuje ostatni pomiar. Eksport CSV zapisuje widok z chwili kliknięcia. Raport JSON USB zawiera w failed_completions do 256 pierwszych nieudanych zakończeń wraz z numerem rekordu (od 1), magistralą i adresem, endpointem i kodem USBD. Licznik errors obejmuje wszystkie takie zdarzenia, w tym anulowania.

## 1.7.8 — czas zdarzeń USB

Tabela błędów i anulowań pokazuje numer rekordu, czas w sekundach od pierwszego rekordu PCAP, adres, endpoint i kod USBD. Filtr urządzenia działa na pierwszych 256 zdarzeniach z całego nagrania. Liczniki uwzględniają wszystkie zdarzenia. W JSON czas to `elapsed_us` w mikrosekundach.

Najdłuższa przerwa w oknie dotyczy całego nagrania, również po zmianie filtra urządzenia. `longest_gap` podaje numery sąsiednich rekordów i dodatni odstęp w mikrosekundach (`gap_us`) lub ma wartość null przy braku dodatnich odstępów. Przy równych odstępach wybierany jest pierwszy. `timestamp_regressions` zlicza cofnięcia czasu. Przerwa w zapisie sama w sobie nie potwierdza odłączenia urządzenia. CSV zawiera podsumowanie.

## 1.7.9 — porównanie zdarzeń PCAP i JSON

Umieść raport JSON obok pliku PCAP pod tą samą nazwą bazową. Analiza porównuje dostępne liczniki, adresy i opcjonalne dane czasu. Dla pierwszych 256 błędów i anulowań sprawdza kolejno numer rekordu, urządzenie, endpoint, status USBD i czas od początku zapisu. Sprawdza też najdłuższą przerwę i liczbę cofnięć czasu. Różnice pokazuje w kolejności PCAP / JSON, a czasy podaje w mikrosekundach. Numer zdarzenia oznacza pozycję na liście błędów od 1.

Starsze raporty bez listy zdarzeń lub czasów nadal działają. Komunikat zgodności określa zakres porównania. Zgodność metadanych nie potwierdza identyczności zawartości pakietów.
