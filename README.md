# USB Monitor 1.7

Polski monitor USB dla Windows 10/11 x64. Dane pozostają na komputerze.

## Start

Po udanej kompilacji pobierz USB_Monitor-Windows-x64 z sekcji Artifacts w zakładce Actions, rozpakuj i uruchom USB_Monitor.exe. Alternatywnie pobierz źródła, rozpakuj ZIP i uruchom START.bat. Wersja źródłowa wymaga Python 3.11+ z Tk i launcherem py. Dla źródeł użyj Python 3.12 x64, wykonaj `py -3 -m pip install -r requirements.txt` i `build-camera.bat` (Visual Studio z C++ i Windows SDK). Wymagany jest Windows PowerShell z modułem PnpDevice.

## USB Monitor 1.7 — diagnostyka localhost

Przycisk **Diagnostyka localhost** na górnym pasku otwiera wspólne okno
diagnostyczne (to samo co w USB Emulator). Dostępne są:
- migawki TCP/UDP dla IPv4 i IPv6, PID, nazwy procesów, filtry i historia zmian;
- test PING/PONG na własnych portach loopback, odrębnych od wykrytych usług;
- symulator własnego protokołu LAB, scenariusze, edytor oraz historia testów
  z lokalnym zapisem SQLite i eksportem JSON/CSV.

Migawki nie zawierają treści pakietów, a krótko trwające połączenia mogą
nie zostać wykryte. Wildcard (0.0.0.0 / ::) nie oznacza nasłuchu wyłącznie
na localhost. Symulator nie odwzorowuje protokołu konkretnego producenta.
Zamknięcie okna diagnostycznego kończy serwer LAB; zamknięcie monitora
zamyka również diagnostykę. Historia LAB korzysta ze wspólnej bazy
%LOCALAPPDATA%\USB_Emulator\lab-history.sqlite3.

Pasek akcji i filtry urządzeń mają nowy układ; tabela urządzeń posiada
pionowy i poziomy pasek przewijania, a dziennik zdarzeń własny przewijany panel.

## USB Monitor 1.6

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

- Sieć wymaga [Npcap](https://npcap.com/) x64. Wybierz fizyczną kartę, sprawdź GUID i kliknij „PCAP sieci”. Zapis ramek Ethernet widzianych przez host, bez trybu promiscuous. Dla Wi-Fi to ruch interfejsu po konwersji do Ethernetu. Nie jest to zapis radiowy 802.11.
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
