# usb_monitor

Polski monitor USB dla Windows 10/11 x64. Dane pozostają na komputerze.

## Start

Po udanej kompilacji pobierz USB_Monitor-Windows-x64 z sekcji Artifacts w zakładce Actions, rozpakuj i uruchom USB_Monitor.exe. Alternatywnie pobierz źródła, rozpakuj ZIP i uruchom START.bat. Wersja źródłowa wymaga Python 3.11+ z Tk i launcherem py. Dla RX zainstaluj wcześniej `py -3 -m pip install pyserial==3.5`. Wymagany jest Windows PowerShell z modułem PnpDevice.

## Obsługa

1. Lista pokazuje obecne interfejsy USB o identyfikatorach rozpoczynających się od USB\VID_. Jeden sprzęt może mieć kilka wierszy. Przy starcie nagłówek korzysta z ostatniej daty zgłoszonej przez Windows. Wyłącz „Śledź ostatnie”, aby zachować zaznaczenie przy podłączeniu kolejnego urządzenia.
2. „Zapisz profil” zapisuje JSON. „Backup driver” eksportuje pakiet OEM zaznaczonego interfejsu przez PnPUtil. Uruchom jako administrator w razie odmowy dostępu. Wbudowane sterowniki Windows nie podlegają temu eksportowi. Sprawdź pliki INF i pnputil.log w folderze drivers.
3. „Record” → „Tak” rozpoczyna zapis zdarzeń. Bezpiecznie wysuń pamięć masową przed odłączeniem. Poczekaj na komunikat i użyj tego samego gniazda. „Nie” zaczyna bez przepinania. Nagranie śledzi dokładny identyfikator instancji. Kliknij Stop, aby zakończyć.
4. Dla wierszy z portem COM można włączyć RX (8N1). Zamknij inne programy zajmujące port. Aplikacja otwiera go na wyłączność, co może przełączyć DTR/RTS. Odbiera dane od chwili otwarcia. Nie zapisuje transmisji innego programu ani surowych pakietów magistrali USB.
5. „Biblioteka emulacji” odtwarza oś czasu nawet po odłączeniu. Dla sesji z RX przycisk TCP uruchamia serwer na 127.0.0.1 z portem podanym w dzienniku. Pierwszy lokalny klient otrzyma strumień w tempie nagrania. Przykład klienta w Pythonie po podstawieniu portu za PORT: `import socket; s=socket.create_connection(("127.0.0.1", PORT)); print(s.makefile("rb").read())`. TCP nie zachowuje granic porcji. Brak odpowiedzi na polecenia klienta, wirtualnego USB i wirtualnego COM. Eksport BIN łączy bajty RX bez znaczników czasu.

## Dane i ograniczenia

%LOCALAPPDATA%\USB_Monitor zawiera history.jsonl, profile, drivers i sessions. Historia działa przy otwartej aplikacji. Odpytywanie następuje ok. 1,2 s po ukończeniu poprzedniego skanu. Bardzo krótkie zmiany mogą umknąć. Czasy RX dotyczą odczytów programu. Monitor nie jest analizatorem czasu rzeczywistego.

Zapisy są jawne i nie mają automatycznego limitu rozmiaru. Mogą zawierać numery seryjne i poufne dane. Nagrywaj własne urządzenia, kontroluj miejsce na dysku i usuwaj zbędne pliki po zatrzymaniu sesji. Używaj TCP tylko na zaufanym komputerze.

Testy na Windows: `py -3 -m unittest -v`. Test fizyczny wykonaj na adapterze USB-COM z nadajnikiem znanych danych. Porównaj eksport BIN z nadanym ciągiem, odłącz adapter i sprawdź odbiór tych samych bajtów w kliencie TCP.
