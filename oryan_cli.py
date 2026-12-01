#!/usr/bin/env python3
"""
oryan_cli.py - CLI di prova per il gateway BLE Oryan.5180 (Windows / Linux / macOS)

Installazione:   pip install bleak
Esempi:
    python oryan_cli.py selftest                 # verifica offline dell'encoder (niente BLE)
    python oryan_cli.py scan                     # cerca il gateway
    python oryan_cli.py luce on
    python oryan_cli.py luce 50                  # dimmer 0..100
    python oryan_cli.py rgb rosso
    python oryan_cli.py shell                    # sessione interattiva, connessione unica
    python oryan_cli.py --dry-run rgb blu        # stampa il frame senza trasmettere
    python oryan_cli.py --motori pergola stop    # i motori richiedono --motori
    python oryan_cli.py --motori pergola 40      # posizione a tempo (dopo 'calibra' in sessione)
    python oryan_cli.py relay                    # inoltra al gateway i frame del simulatore ESPHome

Formato del frame (ricostruito da libapp.so, funzione a 0x2ae27c):
    r1, r2 = casuali 1..254          S = r1 + r2
    L      = 5 + numero argomenti    OP = codice operazione (0x20 = comando)
    chk    = 0xF0 + L + OP + r1 + r2 + somma(argomenti)      (16 bit)
    frame  = [S+0xF0, S+L, S+OP, r1, r2, chk_lo, chk_hi, S+arg0, S+arg1, ...]  (mod 256)
Per un comando: argomenti = [canale, 0, comando].
"""
import argparse
import asyncio
import json
import random
import sys
import time
from pathlib import Path

SERVICE = "0000ffe0-0000-1000-8000-00805f9b34fb"
WRITE_UUID = "0000ffe9-0000-1000-8000-00805f9b34fb"
NOTIFY_UUID = "0000ffe4-0000-1000-8000-00805f9b34fb"
NAME_PREFIX = "Oryan"

HEADER = 0xF0
OP_COMMAND = 0x20
INIT_OPS = (0x12, 0x04, 0x62)  # le tre richieste senza argomenti che l'app invia a ogni connessione

CHANNELS = {"pergola": 0, "luce": 1, "rgb": 2}

COMMON = {"on": 0xD0, "off": 0xD1}
RGB = {
    "bianco": 0xE1, "rosso": 0xE2, "giallo": 0xE3, "ciano": 0xE4, "rosa": 0xE5,
    "verde": 0xE6, "blu": 0xE7, "arancione": 0xE8, "viola": 0xE9,
    "colori": 0xEA, "flash": 0xEB, "strobo": 0xEC, "fade": 0xED, "smooth": 0xEE,
    # alias inglesi
    "white": 0xE1, "red": 0xE2, "yellow": 0xE3, "cyan": 0xE4, "pink": 0xE5,
    "green": 0xE6, "blue": 0xE7, "orange": 0xE8, "purple": 0xE9,
}
MOTOR = {"apri": 0xD0, "su": 0xD0, "chiudi": 0xD1, "giu": 0xD1, "stop": 0xD2}


# ---------------------------------------------------------------- protocollo

def build_frame(op, args=(), r1=None, r2=None):
    r1 = random.randint(1, 254) if r1 is None else r1
    r2 = random.randint(1, 254) if r2 is None else r2
    s = r1 + r2
    length = 5 + len(args)
    chk = HEADER + length + op + r1 + r2 + sum(args)
    head = [(s + HEADER) & 0xFF, (s + length) & 0xFF, (s + op) & 0xFF,
            r1, r2, chk & 0xFF, (chk >> 8) & 0xFF]
    return bytes(head + [(s + a) & 0xFF for a in args])


def parse_frame(data):
    """Ritorna (op, args, valido). Vale sia per i frame inviati sia per le notifiche."""
    b = list(data)
    if len(b) < 7:
        return None, [], False
    s = b[3] + b[4]
    op = (b[2] - s) & 0xFF
    length = (b[1] - s) & 0xFF
    args = [(x - s) & 0xFF for x in b[7:]]
    chk = HEADER + length + op + b[3] + b[4] + sum(args)
    ok = (b[0] == (s + HEADER) & 0xFF and length == 5 + len(args)
          and b[5] == chk & 0xFF and b[6] == (chk >> 8) & 0xFF)
    return op, args, ok


def command_frame(channel, command, **kw):
    return build_frame(OP_COMMAND, [channel, 0, command], **kw)


def resolve(product, action):
    """(prodotto, azione testuale) -> (canale, codice comando)."""
    product = product.lower()
    action = action.lower()
    if product not in CHANNELS:
        raise ValueError(f"prodotto sconosciuto: {product} (luce, rgb, pergola)")
    ch = CHANNELS[product]
    if product == "pergola":
        table = MOTOR
    elif product == "rgb":
        table = {**COMMON, **RGB}
    else:
        table = dict(COMMON)
        if action.rstrip("%").isdigit():
            level = int(action.rstrip("%"))
            if not 0 <= level <= 100:
                raise ValueError("il dimmer accetta 0..100")
            return ch, level
    if action not in table:
        raise ValueError(f"azione '{action}' non valida per {product}: {', '.join(sorted(table))}")
    return ch, table[action]


# ------------------------------------------------------------------ selftest

SAMPLES = """
917 5c748cb6b655036d6c3c
948 1e364e939b18032f2eff
5520 778fa717707002888757
5573 cee6fe607ec802dfdeaf
5672 a3bbd3743f9c02b4b383
5697 aac2da3f7ba402bbba8b
4136 455d752d283e02565525
6520 e0f810b43cda02f1f0c1
13345 051d35d63f6002161547
13366 385068db6d7a02494861
13404 a8c0d877411c02b9b803
13480 e0f810e709da02f2f0c0
13523 c6def634a2d202d8d6b8
13555 bbd3ebf9d2cb03cdcbb1
13567 233b5343f0340335331a
13595 b8d0e87454b302cac899
13646 142c44f4300e032424f6
13664 d4ec048262cc02e4e4b4
13691 688098f0886103787849
rgb_on_new e7ff17f205e102f9f7c7
rgb_red_new 556d85491c6102676547
rgb_red_frida 758da50c798102878567
frida_30ott acc4dc2399a602bdbc8d
off_53 536b83f66d4d03646334
init_816 d5eaf706dfec01
init_823 23383779ba2c02
init_846 1e339068c68502
init_5447 0e23306faf2502
init_5455 122726d9491b02
init_5472 fe1370e12d6502
notify_on 526b833c26400463616127
notify_off 667f979dd9cc04777575b3
motori_stop_30ott c7dff74e8bc302d9d9ab
"""


def selftest():
    bad = 0
    for line in SAMPLES.strip().splitlines():
        name, hx = line.split()
        raw = bytes.fromhex(hx)
        op, args, ok = parse_frame(raw)
        again = build_frame(op, args, r1=raw[3], r2=raw[4])
        same = again == raw
        known_odd = name == "motori_stop_30ott"  # trascrizione incoerente col codice: vedi note
        if not (ok and same) and not known_odd:
            bad += 1
        if known_odd:
            name += "*"
        print(f"{name:18s} {hx:22s} op={op:#04x} args={[hex(a) for a in args]} "
              f"checksum={'ok' if ok else 'NO'} rigenerato={'identico' if same else again.hex()}")
    print("\n* campione gia' segnalato come anomalo (b0..b2 spostati di 2): escluso dal verdetto")
    print('TUTTO OK' if bad == 0 else f'{bad} campione/i non conformi')
    return bad


# ----------------------------------------------------------------------- BLE

# nomi delle operazioni, dall'enum del protocollo nell'app (codice -> nome)
OP_NAMES = {
    0x02: "BPSWS password-set", 0x03: "BPSWS risposta", 0x04: "BPSWL password-read", 0x05: "BPSWL risposta",
    0x10: "BRTCS orologio-set", 0x11: "BRTCS risposta", 0x12: "BRTCL orologio-read", 0x13: "BRTCL risposta",
    0x1C: "BDISIL", 0x1D: "BDISIL risposta", 0x1E: "BDISA", 0x1F: "BDISA risposta",
    0x20: "BDISE comando", 0x21: "BDISE risposta (id, message, estimatedTime)",
    0x2A: "BDIAG", 0x2B: "BDIAG risposta",
    0x60: "BHUBR revisione-hub", 0x61: "BHUBR risposta", 0x62: "BHUBA", 0x63: "BHUBA risposta",
    0x66: "BHUBM", 0x67: "BHUBM risposta", 0x6F: "BHUBE evento-hub",
    0x80: "BPOLL", 0x81: "BPOLL risposta", 0x82: "NPOLL", 0x83: "NSNIF",
}
OP_KEEPALIVE = 0x12          # lettura orologio: richiesta innocua che l'app manda a ogni connessione
VERBOSE = False


def on_notify(_, data):
    op, args, ok = parse_frame(bytes(data))
    if op == OP_KEEPALIVE + 1 and not VERBOSE:
        return                                   # risposte al keep-alive: silenziose
    name = OP_NAMES.get(op, "?") if op is not None else ""
    extra = (f"op={op:#04x} {name} args={[hex(a) for a in args]} checksum={'ok' if ok else 'NO'}"
             if op is not None else "")
    print(f"   <- notifica {bytes(data).hex()}  {extra}")


class ConnectFailed(Exception):
    pass


async def find_device(address, timeout):
    """Scansione fresca: ritorna (BLEDevice, rssi). Su Windows serve un oggetto appena visto,
    e un indirizzo vecchio non basta (il gateway usa un indirizzo random che puo' cambiare)."""
    from bleak import BleakScanner
    seen = {}

    def match(d, ad):
        name = d.name or ad.local_name or ""
        ok = d.address.upper() == address.upper() if address else name.startswith(NAME_PREFIX)
        if ok:
            seen["rssi"] = ad.rssi
        return ok

    what = address or f"'{NAME_PREFIX}*'"
    print(f"Ricerca di {what} ({timeout:.0f}s)...")
    dev = await BleakScanner.find_device_by_filter(match, timeout=timeout)
    if dev is None:
        raise ConnectFailed("gateway non trovato in scansione")
    rssi = seen.get("rssi")
    weak = "  (segnale debole: avvicina il PC)" if rssi is not None and rssi < -85 else ""
    print(f"Trovato {dev.name} [{dev.address}] rssi={rssi}{weak}")
    return dev


async def connect(args, on_disconnect=None):
    import bleak
    from bleak import BleakClient
    try:
        from importlib.metadata import version
        print(f"bleak {version('bleak')}, Python {sys.version.split()[0]}, {sys.platform}")
    except Exception:
        pass
    last = None
    for attempt in range(1, args.retries + 1):
        dev = await find_device(args.address, args.timeout)
        uncached = args.no_cache or attempt > 1
        print(f"Connessione (tentativo {attempt}/{args.retries}"
              f"{', cache GATT di Windows ignorata' if uncached else ''})...")
        client = BleakClient(
            dev,
            disconnected_callback=on_disconnect or (lambda _c: print("   !! il gateway ha chiuso la connessione")),
            services=[SERVICE],                      # scopre solo FFE0: piu' veloce su Windows
            timeout=args.timeout,
            winrt={"use_cached_services": not uncached},
        )
        try:
            await client.connect()
            return client
        except (asyncio.TimeoutError, TimeoutError):
            last = f"timeout dopo {args.timeout:.0f}s"
        except Exception as e:
            last = f"{type(e).__name__}: {e}"
        print(f"   fallito: {last}")
        try:
            await client.disconnect()
        except Exception:
            pass
        await asyncio.sleep(2)
    raise ConnectFailed(last)


async def send(client, frame, label, wait):
    print(f"-> {label}: {frame.hex()}")
    await client.write_gatt_char(WRITE_UUID, frame, response=True)
    await asyncio.sleep(wait)


async def send_init(client, wait):
    for op in INIT_OPS:
        await send(client, build_frame(op), f"init op {op:#04x}", wait)


def frame_for(tokens, allow_motors):
    if len(tokens) != 2:
        raise ValueError("uso: <luce|rgb|pergola> <azione>")
    product, action = tokens
    ch, cmd = resolve(product, action)
    if ch == 0 and not allow_motors:
        raise ValueError("i comandi pergola muovono i motori: usa --motori (o scrivi 'motori on' nella sessione)")
    return command_frame(ch, cmd), f"{product} {action} (canale {ch}, comando {cmd:#04x})"


HELP = """Comandi:
  luce on | luce off | luce 50          (dimmer 0..100)
  rgb on | rgb off | rgb rosso | rgb blu | rgb verde | rgb bianco ...
  rgb natale | rgb fontana | rgb tramonto | rgb festa   scene animate (es. 'rgb natale 0.8')
  rgb ciclo rosso blu bianco 2          scena personalizzata, 2s per colore
  rgb stop                              ferma la scena
  motori on | motori off                abilita/disabilita i comandi pergola
  pergola apri | pergola chiudi         corsa completa
  stop  (oppure pergola stop)           ferma subito, anche durante un movimento a tempo
  calibra                               misura i tempi di apertura e chiusura (una volta sola)
  pergola 40                            porta la pergola al 40% (a tempo, serve 'calibra')
  posizione                             mostra la posizione stimata
  pergola raw 40                        SPERIMENTALE: manda 40 come comando diretto al motore
  diagnosi                              quante volte e dopo quanto il gateway ha chiuso
  init | riconnetti | aiuto | esci"""

STATE_FILE = Path(__file__).with_name("oryan_pergola.json")
CMD_OPEN, CMD_CLOSE, CMD_STOP = 0xD0, 0xD1, 0xD2


class Pergola:
    """Posizionamento a tempo: la radio e' monodirezionale, quindi la posizione e' stimata
    dal tempo di marcia misurato con 'calibra'. 0% = chiusa, 100% = aperta."""

    def __init__(self, session):
        self.session = session
        try:
            self.cfg = json.loads(STATE_FILE.read_text())
        except Exception:
            self.cfg = {}
        self.pos = self.cfg.get("posizione")
        self.task = None
        self.motion = None          # (direzione +1/-1, posizione di partenza, istante di partenza)

    # ---- stato
    def save(self):
        self.cfg["posizione"] = None if self.pos is None else round(self.pos, 1)
        try:
            STATE_FILE.write_text(json.dumps(self.cfg, indent=2))
        except Exception as e:
            print(f"   (impossibile salvare {STATE_FILE.name}: {e})")

    def calibrated(self):
        return bool(self.cfg.get("t_apertura")) and bool(self.cfg.get("t_chiusura"))

    def travel(self, direction):
        return self.cfg["t_apertura"] if direction > 0 else self.cfg["t_chiusura"]

    def estimate(self):
        if self.motion is None or not self.calibrated():
            return self.pos
        d, p0, t0 = self.motion
        p = p0 + d * (time.monotonic() - t0) / self.travel(d) * 100
        return max(0.0, min(100.0, p))

    @property
    def busy(self):
        return self.task is not None and not self.task.done()

    def describe(self):
        p = self.estimate()
        txt = "sconosciuta" if p is None else f"{p:.0f}%"
        return f"posizione {'(in movimento) ' if self.busy else ''}{txt}"

    # ---- comandi radio
    async def _cmd(self, code, label):
        await self.session.send(command_frame(0, code), f"pergola {label}", wait=0)

    async def _halt_task(self):
        """Annulla il timer in corso congelando la posizione stimata (non invia nulla)."""
        if self.busy:
            self.pos = self.estimate()
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
        self.task = None
        self.motion = None

    async def stop(self):
        await self._halt_task()
        await self._cmd(CMD_STOP, "stop")
        self.save()
        print(f"   {self.describe()}")

    def _leg(self, start, target):
        """Calcola una tratta: (direzione, durata, corsa_completa)."""
        full = target in (0.0, 100.0)
        d = 1 if target > start else -1
        if full and abs(target - start) < 0.5:
            d = 1 if target == 100 else -1
        duration = abs(target - start) / 100 * self.travel(d) if self.calibrated() else 0.0
        if full:   # a fine corsa ci pensano i finecorsa: nessuno STOP, solo un margine
            duration += max(2.0, 0.1 * self.travel(d)) if self.calibrated() else 2.0
        return d, duration, full

    async def _drive(self, legs):
        """Esegue in sequenza le tratte [(partenza, arrivo)] senza bloccare il prompt."""
        for start, target in legs:
            d, duration, full = self._leg(start, target)
            await self._cmd(CMD_OPEN if d > 0 else CMD_CLOSE, "apri" if d > 0 else "chiudi")
            self.motion = (d, start, time.monotonic())
            how = "corsa completa" if full else f"{duration:.1f}s poi STOP"
            print(f"\n   {start:.0f}% -> {target:.0f}% ({how}); scrivi 'stop' per fermare")
            await asyncio.sleep(duration)
            if full:
                self.pos = float(target)
            else:
                await self._cmd(CMD_STOP, "stop (arrivo)")
                # se lo STOP e' partito in ritardo (es. riconnessione) la stima ne tiene conto
                self.pos = self.estimate()
                if abs(self.pos - target) > 2:
                    print(f"\n   STOP inviato in ritardo: la pergola e' circa al {self.pos:.0f}% "
                          f"invece che al {target:.0f}%")
            self.motion = None
            self.save()
            print(f"\n   pergola a {self.pos:.0f}%")

    async def move_to(self, target):
        target = max(0.0, min(100.0, float(target)))
        full = target in (0.0, 100.0)
        if not full and not self.calibrated():
            raise ValueError("prima esegui 'calibra' per misurare i tempi di corsa")
        await self._halt_task()
        legs = []
        start = self.pos
        if start is None:
            if full:
                start = 100.0 if target == 0 else 0.0     # ipotesi peggiore per la stima
            else:
                print("   posizione sconosciuta: prima chiudo del tutto per ripartire da 0%")
                legs.append((100.0, 0.0))
                start = 0.0
        if not full and abs(target - start) < 0.5 and not legs:
            print(f"   gia' a {target:.0f}%")
            return
        if full or abs(target - start) >= 0.5:
            legs.append((start, target))
        self.task = asyncio.create_task(self._drive(legs))

    async def calibrate(self, ask):
        await self._halt_task()
        print("Calibrazione: misuro quanto ci mette la pergola ad aprirsi e chiudersi del tutto.")
        print("In qualunque momento scrivi 'stop' per fermare il motore e annullare.")
        if (await ask("1) Porta la pergola TUTTA CHIUSA e ferma, poi premi Invio > ")).strip() == "stop":
            return await self.stop()
        await self._cmd(CMD_OPEN, "apri")
        t0 = time.monotonic()
        if (await ask("   apertura in corso: premi Invio appena il motore SI FERMA tutto aperto > ")).strip() == "stop":
            return await self.stop()
        t_open = time.monotonic() - t0
        if (await ask(f"   apertura {t_open:.1f}s. 2) Premi Invio per chiudere > ")).strip() == "stop":
            return await self.stop()
        await self._cmd(CMD_CLOSE, "chiudi")
        t0 = time.monotonic()
        if (await ask("   chiusura in corso: premi Invio appena il motore SI FERMA tutto chiuso > ")).strip() == "stop":
            return await self.stop()
        t_close = time.monotonic() - t0
        if min(t_open, t_close) < 1.0:
            print("   tempi sotto 1 secondo: probabilmente Invio premuto per errore. Ripeti 'calibra'.")
            self.pos = 0.0
            return self.save()
        self.cfg.update(t_apertura=round(t_open, 2), t_chiusura=round(t_close, 2))
        self.pos = 0.0
        self.save()
        print(f"   salvato in {STATE_FILE.name}: apertura {t_open:.1f}s, chiusura {t_close:.1f}s")
        print("   (puoi correggerli a mano nel file se vuoi affinare)")

    async def raw(self, value):
        if not 0 <= value <= 100:
            raise ValueError("valore 0..100")
        await self._halt_task()
        print("   SPERIMENTALE: comando mai visto nelle catture per la pergola. Tieni pronto 'stop'.")
        await self._cmd(value, f"raw {value}")
        self.pos = None
        self.save()


class Session:
    """Una connessione BLE tenuta aperta: keep-alive quando e' inattiva e riconnessione
    immediata in background se il gateway la chiude."""

    def __init__(self, args):
        self.args = args
        self.client = None
        self.lock = asyncio.Lock()
        self.closing = False
        self.connected_at = None
        self.last_write = None
        self.drops = []                 # secondi di durata di ogni connessione caduta
        self.reconnect_task = None
        self.keepalive_task = None

    # ---- connessione
    def _on_disconnect(self, client):
        if self.closing or client is not self.client:
            return
        now = time.monotonic()
        alive = now - (self.connected_at or now)
        idle = now - (self.last_write or now)
        self.drops.append(alive)
        print(f"\n   !! il gateway ha chiuso la connessione dopo {alive:.1f}s "
              f"(ultima scrittura {idle:.1f}s prima). Riconnessione...")
        if self.reconnect_task is None or self.reconnect_task.done():
            self.reconnect_task = asyncio.get_running_loop().create_task(self._reconnect())

    async def _reconnect(self):
        async with self.lock:
            if self.client is not None and self.client.is_connected:
                return
            try:
                await self._open_locked()
            except ConnectFailed as e:
                print(f"   riconnessione non riuscita ({e}); scrivi 'riconnetti' per riprovare")

    async def _open_locked(self):
        await self._drop_client()
        self.client = await connect(self.args, self._on_disconnect)
        self.connected_at = self.last_write = time.monotonic()
        await self.client.start_notify(NOTIFY_UUID, on_notify)
        print("Connesso.")
        if not self.args.no_init:
            await send_init(self.client, self.args.wait)
            self.last_write = time.monotonic()

    async def _drop_client(self):
        client, self.client = self.client, None
        if client is not None:
            try:
                if client.is_connected:
                    await client.stop_notify(NOTIFY_UUID)
                await client.disconnect()
            except Exception:
                pass

    async def open(self):
        self.closing = False
        async with self.lock:
            await self._open_locked()
        if self.keepalive_task is None and self.args.keepalive > 0:
            self.keepalive_task = asyncio.get_running_loop().create_task(self._keepalive())

    async def reopen(self):
        self.closing = True
        async with self.lock:
            await self._drop_client()
        await self.open()

    async def close(self):
        self.closing = True
        for t in (self.keepalive_task, self.reconnect_task):
            if t is not None and not t.done():
                t.cancel()
        self.keepalive_task = None
        async with self.lock:
            await self._drop_client()

    async def ensure(self):
        """Da chiamare con il lock preso."""
        if self.client is None or not self.client.is_connected:
            print("   connessione assente, riconnessione...")
            await self._open_locked()

    # ---- scrittura
    async def _write(self, frame, label, wait, quiet=False):
        if not quiet:
            print(f"-> {label}: {frame.hex()}")
        await self.client.write_gatt_char(WRITE_UUID, frame, response=True)
        self.last_write = time.monotonic()
        if wait:
            await asyncio.sleep(wait)

    async def send(self, frame, label, wait=None, quiet=False):
        wait = self.args.wait if wait is None else wait
        async with self.lock:
            await self.ensure()
            try:
                await self._write(frame, label, wait, quiet)
            except Exception as e:
                print(f"   scrittura fallita ({type(e).__name__}), riconnessione e nuovo tentativo...")
                await self._open_locked()
                await self._write(frame, label, wait, quiet)

    async def send_init(self):
        async with self.lock:
            await self.ensure()
            await send_init(self.client, self.args.wait)
            self.last_write = time.monotonic()

    async def _keepalive(self):
        period = self.args.keepalive
        while True:
            await asyncio.sleep(0.5)
            if self.closing or self.client is None or not self.client.is_connected:
                continue
            if time.monotonic() - (self.last_write or 0) < period:
                continue
            async with self.lock:
                if self.client is None or not self.client.is_connected:
                    continue
                try:
                    await self._write(build_frame(OP_KEEPALIVE), "keep-alive", 0, quiet=not VERBOSE)
                except Exception:
                    pass                             # ci pensa _on_disconnect


# Scene RGB: sequenze di colori mandate a tempo dalla CLI (il ricevitore conosce solo colori fissi).
# Ogni passo = (colore, secondi). Restano attive finche' la CLI e' connessa.
SCENES = {
    "natale":  [("rosso", 1.5), ("verde", 1.5), ("rosso", 1.5), ("verde", 1.5), ("bianco", 1.0)],
    "fontana": [("blu", 1.2), ("ciano", 1.2), ("bianco", 0.8), ("ciano", 1.2), ("blu", 1.2), ("viola", 1.2)],
    "tramonto": [("arancione", 3.0), ("rosa", 3.0), ("viola", 3.0), ("rosa", 3.0)],
    "festa":   None,   # colori casuali
}
PARTY_COLORS = ["rosso", "verde", "blu", "giallo", "ciano", "rosa", "arancione", "viola", "bianco"]
MIN_STEP = 0.5     # non sommergere la radio


class Scenes:
    def __init__(self, session):
        self.session = session
        self.task = None
        self.name = None

    @property
    def busy(self):
        return self.task is not None and not self.task.done()

    async def stop(self, announce=True):
        if self.busy:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
            if announce:
                print(f"   scena '{self.name}' fermata (le luci restano sull'ultimo colore)")
        self.task = None
        self.name = None

    async def start(self, name, steps, speed=None):
        """steps: lista (colore, secondi) oppure None per colori casuali.
        speed: se indicato, sostituisce la durata di ogni passo."""
        if speed is not None and speed < MIN_STEP:
            raise ValueError(f"passo minimo {MIN_STEP}s")
        await self.stop(announce=False)
        await self.session.send(command_frame(CHANNELS["rgb"], COMMON["on"]), "rgb on", wait=0)
        self.name = name
        self.task = asyncio.create_task(self._run(steps, speed))
        what = "colori casuali" if steps is None else " -> ".join(c for c, _ in steps)
        print(f"   scena '{name}' avviata: {what}"
              f"{f' ({speed}s per colore)' if speed else ''}")
        print("   scrivi 'rgb stop' (o un altro comando rgb) per fermarla")

    async def _run(self, steps, speed):
        last = None
        while True:
            if steps is None:
                color = random.choice([c for c in PARTY_COLORS if c != last])
                pause = speed or 1.0
            else:
                for color, pause in steps:
                    await self._show(color)
                    await asyncio.sleep(speed or pause)
                continue
            last = color
            await self._show(color)
            await asyncio.sleep(pause)

    async def _show(self, color):
        await self.session.send(command_frame(CHANNELS["rgb"], RGB[color]), f"rgb {color}", wait=0,
                                quiet=not VERBOSE)


def parse_speed(token):
    try:
        return float(token.replace(",", ".").rstrip("s"))
    except ValueError:
        raise ValueError(f"'{token}' non e' una durata in secondi")


async def handle_rgb(tokens, scenes, session):
    """Ritorna True se il comando era una scena o un controllo di scena."""
    rest = tokens[1:]
    if not rest:
        return False
    cmd = rest[0]
    if cmd == "stop":
        if scenes.busy:
            await scenes.stop()
        else:
            print("   nessuna scena attiva")
        return True
    if cmd in ("scene", "scena"):
        print("   scene: " + ", ".join(SCENES) + "  |  personalizzata: rgb ciclo rosso verde blu [secondi]")
        print("   velocita': aggiungi i secondi per colore, es. 'rgb natale 0.8'")
        return True
    if cmd in SCENES:
        speed = parse_speed(rest[1]) if len(rest) > 1 else None
        await scenes.start(cmd, SCENES[cmd], speed)
        return True
    if cmd == "ciclo":
        colors = [t for t in rest[1:] if t in RGB]
        extra = [t for t in rest[1:] if t not in RGB]
        if len(colors) < 2:
            raise ValueError("uso: rgb ciclo <colore> <colore> [...] [secondi], es. rgb ciclo rosso blu 2")
        if len(extra) > 1:
            raise ValueError(f"non capisco: {' '.join(extra)}")
        speed = parse_speed(extra[0]) if extra else 1.5
        await scenes.start("ciclo", [(c, speed) for c in colors], speed)
        return True
    # qualsiasi altro comando rgb ferma la scena prima di essere eseguito
    if scenes.busy:
        await scenes.stop()
    return False


async def handle(tokens, args, session, pergola, ask):
    """Esegue un comando gia' diviso in parole. Ritorna False per uscire."""
    if not tokens:
        return True
    head = tokens[0]
    scenes = session.scenes
    if head == "rgb" and await handle_rgb(tokens, scenes, session):
        return True
    if head in ("esci", "exit", "quit", "q"):
        if pergola.busy:
            print("   attendo la fine del movimento (scrivi 'stop' prima di uscire per fermarlo)...")
            await pergola.task
        return False
    if head in ("aiuto", "help", "?"):
        print(HELP)
    elif tokens == ["motori", "on"] or tokens == ["motori", "off"]:
        args.motori = tokens[1] == "on"
        print(f"   comandi pergola {'ABILITATI' if args.motori else 'disabilitati'}")
    elif head == "init":
        await session.send_init()
    elif head == "riconnetti":
        await session.reopen()
    elif head == "diagnosi":
        d = session.drops
        if d:
            print(f"   connessioni cadute: {len(d)}; durate: {', '.join(f'{x:.1f}s' for x in d)}")
        else:
            print("   nessuna connessione caduta finora")
        print(f"   keep-alive ogni {args.keepalive}s (0 = spento), init {'spento' if args.no_init else 'attivo'}")
    elif head == "posizione" or tokens == ["pergola", "posizione"]:
        p = pergola
        extra = (f" | corsa: apertura {p.cfg['t_apertura']}s, chiusura {p.cfg['t_chiusura']}s"
                 if p.calibrated() else " | non calibrata")
        print(f"   {p.describe()}{extra}")
    elif head in ("stop", "calibra") or head == "pergola":
        stopping = tokens[-1] == "stop"
        if not args.motori and not stopping:      # fermare e' sempre permesso
            raise ValueError("i comandi pergola muovono i motori: usa --motori (o scrivi 'motori on')")
        rest = tokens[1:] if head == "pergola" else tokens
        if not rest:
            raise ValueError("uso: pergola apri|chiudi|stop|<0..100>|raw <0..100>")
        cmd = rest[0]
        if cmd == "stop":
            await pergola.stop()
        elif cmd == "calibra":
            await pergola.calibrate(ask)
        elif cmd in ("apri", "su"):
            await pergola.move_to(100)
        elif cmd in ("chiudi", "giu"):
            await pergola.move_to(0)
        elif cmd == "raw" and len(rest) == 2 and rest[1].isdigit():
            await pergola.raw(int(rest[1]))
        elif cmd.rstrip("%").isdigit() and len(rest) == 1:
            await pergola.move_to(int(cmd.rstrip("%")))
        else:
            raise ValueError("uso: pergola apri|chiudi|stop|<0..100>|raw <0..100>")
    else:
        frame, label = frame_for(tokens, args.motori)
        await session.send(frame, label)
    return True


async def run_ble(args):
    loop = asyncio.get_running_loop()

    async def ask(prompt):
        return await loop.run_in_executor(None, input, prompt)

    session = Session(args)
    await session.open()
    pergola = Pergola(session)
    session.scenes = Scenes(session)
    clean_exit = False
    try:
        if args.product != "shell":
            await handle([args.product] + args.action, args, session, pergola, ask)
            if pergola.busy:
                await pergola.task
            if session.scenes.busy:
                print("   scena in corso: Ctrl+C per fermarla e uscire")
                await session.scenes.task
            clean_exit = True
            return
        print(HELP)
        if pergola.calibrated():
            print(f"Pergola: {pergola.describe()} (ultima nota: se nel frattempo hai usato app o "
                  f"telecomando, fai prima 'pergola chiudi')")
        while True:
            try:
                line = (await ask("oryan> ")).strip().lower()
            except EOFError:
                line = "esci"
            try:
                if not await handle(line.split(), args, session, pergola, ask):
                    clean_exit = True
                    break
            except ValueError as e:
                print(f"   {e}")
            except ConnectFailed as e:
                print(f"   riconnessione non riuscita ({e}); scrivi 'riconnetti' per riprovare")
    finally:
        await session.scenes.stop(announce=False)
        if pergola.busy and not clean_exit:
            print("   uscita durante un movimento: invio STOP")
            try:
                await pergola.stop()
            except Exception:
                pass
        await session.close()
        print("Disconnesso.")


async def run_relay(args):
    """Riceve via UDP i frame del simulatore ESPHome e li scrive sul gateway vero."""
    names = {v: k for k, v in CHANNELS.items()}
    session = Session(args)
    await session.open()
    loop = asyncio.get_running_loop()
    queue = asyncio.Queue()

    class Receiver(asyncio.DatagramProtocol):
        def datagram_received(self, data, addr):
            queue.put_nowait((bytes(data), addr))

    transport, _ = await loop.create_datagram_endpoint(Receiver, local_addr=(args.bind, args.porta))
    print(f"Relay in ascolto su {args.bind}:{args.porta} (UDP). Ctrl+C per uscire.")
    if not args.motori:
        print("Comandi pergola bloccati tranne STOP: rilancia con --motori per inoltrarli.")
    try:
        while True:
            data, addr = await queue.get()
            op, a, ok = parse_frame(data)
            if not ok or op != OP_COMMAND or len(a) != 3 or a[0] not in names:
                print(f"   scartato da {addr[0]}: {data.hex()} (non e' un comando valido)")
                continue
            ch, _, cmd = a
            if ch == 0 and cmd != CMD_STOP and not args.motori:
                print(f"   bloccato pergola {cmd:#04x} da {addr[0]} (serve --motori)")
                continue
            await session.send(data, f"relay {names[ch]} {cmd:#04x} da {addr[0]}", wait=0)
    finally:
        transport.close()
        await session.close()
        print("Disconnesso.")


async def run_scan(timeout):
    from bleak import BleakScanner
    print(f"Scansione {timeout:.0f}s...")
    found = await BleakScanner.discover(timeout=timeout, return_adv=True)
    for dev, adv in found.values():
        name = dev.name or adv.local_name or ""
        mark = "  <== gateway" if name.startswith(NAME_PREFIX) else ""
        print(f"{dev.address}  rssi={adv.rssi:4d}  {name}{mark}")


def main():
    p = argparse.ArgumentParser(description="CLI di prova per il gateway Oryan.5180")
    p.add_argument("--address", help="indirizzo BLE del gateway (altrimenti cerca per nome)")
    p.add_argument("--timeout", type=float, default=20.0, help="secondi per scansione e connessione")
    p.add_argument("--retries", type=int, default=3, help="tentativi di connessione")
    p.add_argument("--no-cache", action="store_true", help="ignora la cache GATT di Windows dal primo tentativo")
    p.add_argument("--wait", type=float, default=1.0, help="secondi di attesa dopo ogni scrittura")
    p.add_argument("--no-init", action="store_true", help="non inviare le 3 richieste iniziali")
    p.add_argument("--keepalive", type=float, default=4.0,
                   help="secondi di inattivita' prima di una lettura orologio di mantenimento (0 = spento)")
    p.add_argument("--verbose", action="store_true", help="mostra keep-alive e relative risposte")
    p.add_argument("--dry-run", action="store_true", help="stampa il frame senza usare il Bluetooth")
    p.add_argument("--motori", action="store_true", help="abilita i comandi pergola (motori)")
    p.add_argument("--porta", type=int, default=7777, help="relay: porta UDP")
    p.add_argument("--bind", default="127.0.0.1",
                   help="relay: indirizzo di ascolto (0.0.0.0 se il simulatore non arriva su 127.0.0.1)")
    p.add_argument("product", nargs="?", default="shell",
                   help="vuoto o shell = sessione interattiva | luce | rgb | pergola | relay | scan | selftest")
    p.add_argument("action", nargs="*", help="on, off, 0..100, rosso, verde, blu, apri, chiudi, stop, raw 40...")
    args = p.parse_args()
    global VERBOSE
    VERBOSE = args.verbose

    if args.product == "selftest":
        sys.exit(1 if selftest() else 0)
    if args.product == "relay":
        try:
            asyncio.run(run_relay(args))
        except KeyboardInterrupt:
            print("Interrotto.")
        except ConnectFailed as e:
            print(f"Connessione non riuscita ({e}).")
            sys.exit(2)
        return
    if args.product == "scan":
        asyncio.run(run_scan(args.timeout))
        return
    if (args.product in ("pergola", "calibra") and not args.motori and not args.dry_run
            and args.action != ["stop"]):
        p.error("i comandi pergola muovono i motori: rilancia con --motori")
    is_scene = (args.product == "rgb" and args.action
                and args.action[0] in (*SCENES, "ciclo", "stop", "scene", "scena"))
    if is_scene and args.dry_run:
        p.error("--dry-run non vale per le scene")
    if args.product not in ("shell", "pergola", "stop", "calibra", "posizione") and not is_scene:
        if not args.action:
            p.error("manca l'azione")
        try:
            frame, label = frame_for([args.product] + args.action, args.motori)
        except ValueError as e:
            p.error(str(e))
        if args.dry_run:
            print(f"{label}: {frame.hex()}")
            return
    elif args.dry_run:
        p.error("--dry-run vale solo per luce e rgb")
    try:
        asyncio.run(run_ble(args))
    except ConnectFailed as e:
        print(f"""
Connessione non riuscita ({e}). Controlla, in quest'ordine:
  1. Il telefono non deve essere connesso al gateway: chiudi l'app Oryan (forza arresto)
     oppure spegni il Bluetooth del telefono. Il gateway accetta una sola connessione.
  2. Windows > Impostazioni > Bluetooth e dispositivi: se 'Oryan' compare tra i dispositivi,
     rimuovilo. Non va associato: bleak si connette senza pairing.
  3. Spegni e riaccendi il Bluetooth del PC, poi riprova.
  4. Avvicina il PC al gateway (rssi migliore di -85).
  5. Riprova con: python oryan_cli.py --no-cache --timeout 40 luce on
""")
        sys.exit(2)
    except KeyboardInterrupt:
        print("Interrotto.")


if __name__ == "__main__":
    main()
