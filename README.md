# Ponte ESP32 per la pergola Oryan → Home Assistant

Un ESP32 vicino alla pergola si collega in Bluetooth al gateway `Oryan.5180` e, via Wi-Fi, a un broker MQTT sulla tua VPS.
Home Assistant (sempre sulla VPS) trova da solo le entità tramite MQTT discovery.
L'ESP32 si collega **in uscita**: a casa non devi aprire nessuna porta.

```
Home Assistant (VPS) ── MQTT ── Mosquitto (VPS) ◄── wss:443 ── ESP32 (casa) ── BLE ── Oryan.5180 ── radio ── pergola / luce / RGB
```

## Cosa trovi in Home Assistant

| Entità | Cosa fa |
|---|---|
| **Pergola** (copertura) | Apri, chiudi, stop e **posizione in percentuale**, stimata dai tempi di corsa |
| **Luce** | Accesa/spenta e luminosità (= percentuale del dimmer) |
| **Luce RGB** | Accesa/spenta + effetti: Natale, Fontana, Tramonto, Festa, e quelli del ricevitore (Colori, Flash, Strobo, Fade, Smooth) |
| **Colore RGB** (selezione) | I 9 colori fissi del ricevitore; sceglierne uno ferma l'effetto |
| **Collegamento al gateway** (interruttore) | Spegnilo per liberare il gateway e usare l'app o la CLI dal telefono/PC |
| Gateway connesso, Segnale gateway, Segnale Wi-Fi, Riavvia ponte | Diagnostica |

## File

| File | A cosa serve |
|---|---|
| `oryan.yaml` | Firmware dell'ESP32 (Bluetooth, Wi-Fi, MQTT) |
| `oryan-common.yaml` | Pergola, luci, scene e colori: condiviso da firmware e simulatore |
| `oryan.h` | Costruzione dei pacchetti radio (stesso formato della CLI) |
| `oryan-sim.yaml`, `oryan_sim.h`, `Dockerfile.sim`, `compose.test.yaml` | Prova sul PC senza ESP32 (sezione 0) |
| `secrets.yaml.example` | Modello per password e indirizzi |

## 0. Provarlo sul PC prima di comprare/flashare l'ESP32

In Docker il Bluetooth del PC non arriva, quindi la prova è divisa così:

```
Home Assistant di prova (Docker) ── API ESPHome ── simulatore (Docker) ── UDP ── oryan_cli.py relay (Windows) ── BLE ── gateway vero
```

Il simulatore è **lo stesso firmware** (stessi file `oryan-common.yaml` e `oryan.h`) compilato come programma Linux:
cambia solo la trasmissione, che invece del Bluetooth dell'ESP32 passa dalla CLI sul PC.
Non verifica il Bluetooth dell'ESP32 né il tratto MQTT, ma tutto il resto sì: entità, scene, dimmer e posizione della pergola.

1. Installa [Docker Desktop](https://www.docker.com/products/docker-desktop/) e apri un terminale nella cartella del progetto.
2. Avvia simulatore e Home Assistant di prova (il primo avvio compila per qualche minuto):

   ```powershell
   docker compose -f compose.test.yaml up --build
   ```

3. Apri http://localhost:8123, crea l'utente, poi *Impostazioni → Dispositivi e servizi → Aggiungi integrazione → ESPHome*:
   host `oryan-sim`, porta `6053`.
4. Nel log del simulatore ogni comando compare come `-> canale 1 comando 0xD0 ...`; in Home Assistant c'è anche il sensore *Ultimo frame*.
5. Per muovere davvero luci e pergola, con l'app del telefono chiusa, in un altro terminale:

   ```powershell
   python oryan_cli.py relay            # luci e RGB; della pergola passa solo STOP
   python oryan_cli.py relay --motori   # anche apri/chiudi/posizione
   ```

   Se nel log del simulatore vedi `(inoltrato)` ma la CLI non riceve nulla, rilanciala con `--bind 0.0.0.0`
   (Windows chiederà di consentire Python sulla rete privata).

Al primo avvio la pergola simulata non sa dove si trova (parte da 50%): **chiudila del tutto da Home Assistant** prima di usare le percentuali.
Per cambiare i tempi di corsa, modifica `tempo_apertura`/`tempo_chiusura` in `oryan-sim.yaml` e riavvia il container.

Per spegnere tutto: `docker compose -f compose.test.yaml down` (aggiungi `-v` per cancellare anche l'Home Assistant di prova).

## 1. Hardware

- Un **ESP32 classico** (DevKit con modulo WROOM-32) va benissimo. Se usi un ESP32-S3, cambia `board:` in `esp32-s3-devkitc-1`.
  Non usare ESP8266 (niente Bluetooth) né ESP32-S2 (niente Bluetooth).
- Alimentatore USB stabile (1 A), vicino al gateway: entro qualche metro, con il Wi-Fi di casa che arriva bene.

## 2. Broker MQTT sulla VPS (Coolify)

Il modo più semplice con Coolify è far passare MQTT **dentro HTTPS (websocket)**: Coolify ottiene il certificato da solo
e l'ESP32 si collega a `wss://mqtt.tuodominio.it`.

1. Crea un record DNS `mqtt.tuodominio.it` che punta alla VPS.
2. In Coolify crea una risorsa *Docker Compose* con questo contenuto:

   ```yaml
   services:
     mosquitto:
       image: eclipse-mosquitto:2
       restart: unless-stopped
       environment:
         # Variabili "magiche" di Coolify:
         # - dominio del servizio, inoltrato alla porta 9001 del container (websocket)
         - SERVICE_URL_MOSQUITTO_9001
         # - password generate da Coolify, visibili in "Environment Variables"
         - MQTT_USER_ESP32=oryan
         - MQTT_PASS_ESP32=${SERVICE_PASSWORD_ORYAN}
         - MQTT_USER_HA=homeassistant
         - MQTT_PASS_HA=${SERVICE_PASSWORD_HOMEASSISTANT}
       volumes:
         - mosquitto-data:/mosquitto/data
         - type: bind
           source: ./mosquitto.conf
           target: /mosquitto/config/mosquitto.conf
           content: |
             listener 1883
             listener 9001
             protocol websockets
             allow_anonymous false
             password_file /mosquitto/data/passwd
             persistence true
             persistence_location /mosquitto/data/
       # Il file delle password si rigenera a ogni avvio dalle variabili qui sopra.
       # "$$" = la variabile la legge la shell del container, non Compose.
       command: >
         sh -c "rm -f /mosquitto/data/passwd &&
                mosquitto_passwd -c -b /mosquitto/data/passwd \"$$MQTT_USER_ESP32\" \"$$MQTT_PASS_ESP32\" &&
                mosquitto_passwd -b /mosquitto/data/passwd \"$$MQTT_USER_HA\" \"$$MQTT_PASS_HA\" &&
                chown mosquitto:mosquitto /mosquitto/data/passwd &&
                chmod 0700 /mosquitto/data/passwd &&
                exec mosquitto -c /mosquitto/config/mosquitto.conf"
   volumes:
     mosquitto-data:
   ```

3. In *Domains* del servizio `mosquitto` metti `https://mqtt.tuodominio.it:9001`: il `:9001` è la porta del container,
   il pubblico resta sulla 443. Se hai un dominio wildcard, Coolify ne propone già uno da `SERVICE_URL_MOSQUITTO_9001`.
   Non aggiungere `ports:`: la 1883 non va pubblicata su Internet.
4. *Deploy*. Nel log devono comparire `Opening ipv4 listen socket on port 9001` e `mosquitto version ... running`.
5. Le password sono in *Environment Variables*: `SERVICE_PASSWORD_ORYAN` va in `secrets.yaml` (`mqtt_password`),
   `SERVICE_PASSWORD_HOMEASSISTANT` serve per Home Assistant. Per cambiarle, modifica la variabile e rifai il deploy.

> Hai già un broker MQTT, oppure preferisci MQTT con TLS diretto sulla porta 8883? Nel file `oryan.yaml`
> togli `transport`, `port` e `ws_path` dal blocco `mqtt:` e lascia `tls: true`: userà la 8883.

## 3. Home Assistant

*Impostazioni → Dispositivi e servizi → Aggiungi integrazione → MQTT*:

- Broker `mqtt.tuodominio.it`, porta `443`, utente `homeassistant`.
- Nelle opzioni avanzate: trasporto **websockets**, percorso `/mqtt`, **TLS attivo** con verifica del certificato.

Se Home Assistant e Mosquitto stanno nella stessa rete Docker puoi anche collegarli direttamente sulla 1883 interna,
ma la via websocket funziona sempre e non richiede di toccare le reti di Coolify.

## 4. Configurare e caricare il firmware (dal PC Windows, la prima volta via USB)

```powershell
pip install esphome
cd oryan-esp32
copy secrets.yaml.example secrets.yaml     # e compilalo
```

In `oryan.yaml`, nelle `substitutions` in alto:

- `oryan_mac`: l'indirizzo che stampa la CLI (`Trovato Oryan.5180 [..]`). Se cambia, il ponte lo riaggancia dal nome.
- `tempo_apertura` / `tempo_chiusura`: i tempi della corsa completa. Li hai già se hai fatto `calibra` nella CLI
  (file `oryan_pergola.json`, valori `t_apertura` e `t_chiusura`). Altrimenti cronometra una corsa completa.

Collega l'ESP32 al PC via USB e:

```powershell
esphome run oryan.yaml          # compila, carica (scegli la porta COM) e mostra i log
```

Gli aggiornamenti successivi passano via Wi-Fi: stesso comando, scegliendo l'ESP32 in rete (il PC deve essere a casa).

**Importante:** il gateway accetta **una sola connessione**. Quando l'ESP32 è collegato, app e CLI non si collegano.
Per usarle, spegni prima l'interruttore *Collegamento al gateway* in Home Assistant.

## 5. Primo test

Con `esphome logs oryan.yaml` (o il log mostrato da `esphome run`) devi vedere:

```
[oryan] -> canale 1 comando 0xD0  455d752d...    ← comando partito
[oryan] <- op 0x21 checksum ok ...               ← conferma del gateway
```

Ordine consigliato: Luce on/off → luminosità → RGB colori → effetti → pergola (guardandola, con lo stop a portata).

## Cose da sapere / non ancora verificate

- **Posizione pergola**: è stimata dal tempo, come nella CLI. Se la muovi da app o telecomando, HA non lo sa:
  porta la pergola tutta aperta o tutta chiusa da HA per riallinearla. La posizione sopravvive al riavvio del ponte;
  al primissimo avvio parte da 50%, quindi la prima volta chiudila del tutto.
- **Riavvio del ponte**: all'avvio non trasmette nulla (le luci restano come sono) e assume luci spente.
  Se una luce era accesa, in HA risulta spenta: accendila e spegnila per riallineare.
- **Dimmer**: dalle catture sono confermati 25/50/75%. Gli altri livelli seguono la stessa regola ma non sono provati;
  se 100% non funziona, dimmelo.
- **Scene RGB**: girano sull'ESP32, quindi restano attive anche a PC spento. Usano un comando radio per ogni cambio di colore.
- **Mai provato su un ESP32 vero**: il firmware compila con ESPHome 2026.11 (RAM 57%, flash 74%), il codice dei
  pacchetti rigenera identici tutti i 28 frame catturati e il simulatore è stato provato comandandolo come fa
  Home Assistant (luci, dimmer, scene, colori, pergola al 50% e al 25%). Connessione BLE, keep-alive e
  riaggancio dell'indirizzo dell'ESP32 vanno confermati sul campo.
- `test/frame_test.cpp` è il test del codice dei pacchetti sul PC (`g++ -std=c++17 test/frame_test.cpp`): non serve per il firmware.
- I log del ponte mostrano anche le notifiche del gateway (`<- op ...`): se qualcosa non va, mandami quelle righe.
