# USB Monitor 1.2

Polski monitor USB dla Windows 10/11 x64. Dane pozostają na komputerze.

## Start

Po udanej kompilacji pobierz USB_Monitor-Windows-x64 z sekcji Artifacts w zakładce Actions, rozpakuj i uruchom USB_Monitor.exe. Alternatywnie pobierz źródła, rozpakuj ZIP i uruchom START.bat. Wersja źródłowa wymaga Python 3.11+ z Tk i launcherem py. Dla źródeł użyj Python 3.12 x64, wykonaj `py -3 -m pip install -r requirements.txt` i `build-camera.bat` (Visual Studio z C++ i Windows SDK). Wymagany jest Windows PowerShell z modułem PnpDevice.

## Kamera • Wideo

1. Zamknij aplikacje zajmujące kamerę. W Windows umożliw dostęp do kamery aplikacjom klasycznym. Wybierz zakładkę Kamera • Wideo, Odśwież kamery i sprawdź nazwę źródła. Możesz też wybrać Record na wierszu klasy Camera lub Image i przejść do tej zakładki.
2. Kliknij Nagraj obraz. Sprawdź podgląd i rosnący licznik klatek. Program zapisuje lokalnie obraz bez dźwięku (AVI MJPEG, 20 kl./s, maks. 1280×720, zachowane proporcje, domyślny tryb źródła). Nagrywanie nie obejmuje obrazu z innej aplikacji. Kontroluj ilość wolnego miejsca. Pliki nie są szyfrowane.
3. Po odłączeniu kamery lub utracie strumienia program kończy plik i domyślnie odtwarza go w pętli w oknie. Przy zawieszeniu sterownika czeka ok. 4 s od ostatniej klatki lub 15 s na pierwszą. Ręczne Stop zapisuje bez automatycznego odtwarzania. Wybierz plik z listy i Odtwórz. Ustaw pętlę przed startem odtwarzania.
4. Aby przekazać nagranie do innego programu, zatrzymaj odtwarzanie, zainstaluj OBS Studio z OBS Virtual Camera i pozostaw wyjście wolne. Kliknij Wyślij do OBS Virtual Camera i potwierdź. W odbiorniku wybierz OBS Virtual Camera. Inne aplikacje mogą wtedy otrzymać nagrany obraz. Stop kończy wysyłanie. To osobne źródło obrazu, bez kopiowania identyfikatora sprzętu.
5. Pliki znajdziesz w %LOCALAPPDATA%\USB_Monitor\video. Stare sesje JSONL nie zawierają klatek. Nagrywaj tylko obraz, który masz prawo utrwalić.

Moduł camera.cpp używa Media Foundation i przekazuje klatki RGB32 przez potok. Proces nadrzędny zamyka AVI niezależnie od sterownika. Testy używają syntetycznego źródła kończącego transmisję. Polecenie `USB_Monitor.exe --test-video` sprawdza pakiet bez kamery i zwraca kod 0 przy powodzeniu. Przy błędzie sprawdź `%LOCALAPPDATA%\USB_Monitor\video-test-error.txt`. Test nie sprawdza sterownika konkretnej kamery ani wyjścia OBS.

## Obsługa

1. Lista pokazuje obecne interfejsy USB o identyfikatorach rozpoczynających się od USB\VID_. Jeden sprzęt może mieć kilka wierszy. Przy starcie nagłówek korzysta z ostatniej daty zgłoszonej przez Windows. Wyłącz „Śledź ostatnie”, aby zachować zaznaczenie przy podłączeniu kolejnego urządzenia.
2. „Zapisz profil” zapisuje JSON. „Backup driver” eksportuje pakiet OEM zaznaczonego interfejsu przez PnPUtil. Uruchom jako administrator w razie odmowy dostępu. Wbudowane sterowniki Windows nie podlegają temu eksportowi. Sprawdź pliki INF i pnputil.log w folderze drivers.
3. „Record” → „Tak” rozpoczyna zapis zdarzeń. Bezpiecznie wysuń pamięć masową przed odłączeniem. Poczekaj na komunikat i użyj tego samego gniazda. „Nie” zaczyna bez przepinania. Nagranie śledzi dokładny identyfikator instancji. Kliknij Stop, aby zakończyć.
4. Dla wierszy z portem COM można włączyć RX (8N1). Zamknij inne programy zajmujące port. Aplikacja otwiera go na wyłączność, co może przełączyć DTR/RTS. Odbiera dane od chwili otwarcia. Nie zapisuje transmisji innego programu ani surowych pakietów magistrali USB.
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
