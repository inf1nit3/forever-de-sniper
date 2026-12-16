"""Forever DE-Sniper: rechnet ForeverForge-Sniper-Targets fuer Entzaubern am Arcane Salvager.

Ohne KI. Liest nur Dateien von WoW (ForeverForge-Preisbuch, TSM-Entzaubertabelle,
TSM-Buchhaltung) und schreibt die Sniper-Targets in die SavedVariables des Charakters.
Online nur fuer: Update-Pruefung bei GitHub (Releases von REPO) und Addon-Downloads auf Knopfdruck.
Schreiben nur, wenn WoW zu ist oder auf der Charakterauswahl steht - sonst ueberschreibt WoW
die Datei beim Ausloggen wieder.

Oberflaeche: ui.html, ausgeliefert von einem kleinen lokalen Server (nur 127.0.0.1) und als
App-Fenster in Edge/Chrome/Brave geoeffnet. Das Programm beendet sich, wenn das Fenster zu ist.

Start: Doppelklick auf Start.bat (oder diese Datei).
  --selbsttest   rechnet einmal und gibt das Ergebnis in der Konsole aus
  --verknuepfung legt eine Desktop-Verknuepfung mit Icon an
  --dev          Server ohne Fenster und ohne Auto-Ende (Adresse steht in der Konsole)
  --port N --neustart   intern: Neustart nach einem Update im selben Fenster
"""
import base64
import collections
import csv
import datetime as dt
import glob
import http.server
import io
import json
import math
import os
import re
import secrets
import shutil
import struct
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
import zlib

VERSION = "1.5.3"  # steht in Fehlermeldungen und unten in der Oberflaeche; Release-Tag auf GitHub: v1.5.3
REPO = "inf1nit3/forever-de-sniper"
UPDATE_ASSET = "DE-Sniper-update.zip"  # nur die Programmdateien, ohne Python
UPDATE_FILES = ("de_sniper.pyw", "ui.html", "LIESMICH.txt", "Start.bat", "Verknuepfung-anlegen.bat", "de_sniper.ico")
HERE = os.path.dirname(os.path.abspath(__file__))
CFG_FILE = os.environ.get("DE_SNIPER_CFG") or os.path.join(HERE, "einstellungen.json")  # Umgebungsvariable nur zum Testen
UI_FILE = os.path.join(HERE, "ui.html")

DEFAULT_CFG = {             # leere Felder sucht das Tool beim Start selbst (siehe autodetect)
    "wow_pfad": "",            # Ordner "_forever_" der WoW-Installation
    "account": "",             # Ordnername unter WTF\Account
    "charakter_ordner": "",    # z. B. "93\Name-Realm"
    "tsm_spieler": "",
    "tsm_realm": "",
    "ff_realm": "",            # leer = passend zur Fraktion, sonst der Realm mit den meisten Preisen
    "marge_prozent": 8,
    "mindestgewinn": 300,      # Kupfer: so viel soll jedes Item mindestens bringen (3s), gilt, wenn das mehr als der Abstand ist
    # (05.-07.12.: Laeufe mit 12s Max in Level 21-25 kauften im Schnitt 21 % unter Wert, mit 13s (= 2s) nur 15 %.
    # Die 150 Stueck wurden mit 12s trotzdem voll. 3s heisst 12s Max bei ~15s Wert.)
    "salvager": True,
    "sparziel_gold": 0,
    "startgold": None,         # Gold pro Lauf; None = noch nicht gefragt, 0 = Stueckzahlen von Hand
    "einfuehrung": None,       # None = Einrichtung/Tour beim Start zeigen, sonst Version, bei der sie fertig war
    "skip_schwache": True,     # Items, die schon zum Max-Preis Verlust machen, auf die Skip-Liste von ForeverForge
    "update_pruefen": True,    # beim Start bei GitHub nach einer neuen Version fragen
    "skip_vom_tool": [],       # die hat das Tool eingetragen (nur die nimmt es auch wieder raus)
    "skip_abgelehnt": [],      # im Spiel wieder von der Skip-Liste genommen -> nicht erneut eintragen
    "baender": [
        {"von": 16, "bis": 20, "stueck": 0, "aktiv": False},
        {"von": 21, "bis": 25, "stueck": 150, "aktiv": True},   # zusammen 223, passt in einen Salvager-Buff
        {"von": 26, "bis": 30, "stueck": 30, "aktiv": True},
        {"von": 31, "bis": 35, "stueck": 25, "aktiv": True},
        {"von": 36, "bis": 40, "stueck": 10, "aktiv": True},
        {"von": 41, "bis": 45, "stueck": 5, "aktiv": True},
        {"von": 46, "bis": 50, "stueck": 3, "aktiv": True},
        {"von": 51, "bis": 55, "stueck": 3, "aktiv": False},
    ],
}

# Entzauber-Mats: ID -> (Anzeigename, Art)
MATS = {
    10940: ("Seltsamer Staub", "staub"), 11083: ("Seelenstaub", "staub"), 11137: ("Visionenstaub", "staub"),
    11176: ("Traumstaub", "staub"), 16204: ("Illusionsstaub", "staub"),
    10938: ("Kl. Magieessenz", "essenz"), 10939: ("Gr. Magieessenz", "essenz"), 10998: ("Kl. Astralessenz", "essenz"),
    11082: ("Gr. Astralessenz", "essenz"), 11134: ("Kl. Mystikessenz", "essenz"), 11135: ("Gr. Mystikessenz", "essenz"),
    11174: ("Kl. Netheressenz", "essenz"), 11175: ("Gr. Netheressenz", "essenz"), 16202: ("Kl. Ewige Essenz", "essenz"),
    16203: ("Gr. Ewige Essenz", "essenz"),
    10978: ("Kl. Gleissender Splitter", "splitter"), 11084: ("Gr. Gleissender Splitter", "splitter"),
    11138: ("Kl. Glimmender Splitter", "splitter"), 11139: ("Gr. Glimmender Splitter", "splitter"),
    11177: ("Kl. Strahlender Splitter", "splitter"), 11178: ("Gr. Strahlender Splitter", "splitter"),
    14343: ("Kl. Leuchtender Splitter", "splitter"), 14344: ("Gr. Leuchtender Splitter", "splitter"),
    20725: ("Nexuskristall", "splitter"),
}
SHARDS = {i for i, (_, kind) in MATS.items() if kind == "splitter"}
SALVAGER_IDS = {279985, 273103}
SALVAGER_ITEM = 279985  # Arcane Salvager (das Item selbst, 273103 ist das Rezept)
ENCHANTING_SKILL = 333  # Skill-ID Verzauberkunst (sprachunabhaengig)
AH_CUT = 0.05
SALVAGER_CHANCE = 0.5
RESERVE_SALV = 10000        # vom Startgold bleibt 1g fuer Salvager (~70s) und Einstellgebuehren
RESERVE_OHNE = 3000         # ohne Salvager nur 30s fuer Einstellgebuehren
PRICE_MAX_AGE = 24 * 3600   # aeltere Scan-Preise: vor dem Schreiben nachfragen
PRICE_MAX_AGE_H = 48


# ---------------------------------------------------------------- Einstellungen

def load_cfg():
    cfg = json.loads(json.dumps(DEFAULT_CFG))
    exists = os.path.exists(CFG_FILE)
    if exists:
        with open(CFG_FILE, encoding="utf-8") as f:
            cfg.update(json.load(f))
    if autodetect(cfg) or not exists:
        save_cfg(cfg)
    return cfg


def save_cfg(cfg):
    with open(CFG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


def _fixed_drives():
    """Laufwerksbuchstaben der eingebauten Festplatten (keine leeren CD-/Netzlaufwerke anfassen)."""
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        mask = k32.GetLogicalDrives()
        return [chr(65 + i) for i in range(26) if mask >> i & 1 and k32.GetDriveTypeW("%s:\\" % chr(65 + i)) == 3]
    except Exception:  # noqa: BLE001
        return ["C"]


def find_wow():
    """Ordner "_forever_" suchen: erst in der CurseForge-App, dann an den üblichen Orten."""
    cands = []
    try:
        with open(CF_FILE, encoding="utf-8-sig") as f:
            data = json.load(f)
        cands += [i.get("installPath") or "" for i in data if isinstance(i, dict)] if isinstance(data, list) else []
    except (OSError, ValueError):
        pass
    for d in _fixed_drives():
        for sub in (r"Program Files (x86)\World of Warcraft", r"Program Files\World of Warcraft", r"Games\World of Warcraft",
                    r"Spiele\World of Warcraft", r"World of Warcraft", r"Battle.net\World of Warcraft"):
            cands.append(r"%s:\%s\_forever_" % (d, sub))
    for c in cands:
        c = os.path.normpath(c) if c else ""
        if c and os.path.basename(c).lower() == "_forever_" and os.path.isdir(os.path.join(c, "WTF", "Account")):
            return c
    return ""


def _ff_chars(acc_dir):
    return glob.glob(os.path.join(acc_dir, "*", "*", "SavedVariables", "ForeverForge_Auction.lua"))


def autodetect(cfg):
    """Fehlende oder kaputte Pfade selbst finden. Gültige Einstellungen bleiben, wie sie sind. True = etwas geändert."""
    changed = False
    if not os.path.isdir(os.path.join(cfg.get("wow_pfad") or "?", "WTF", "Account")):
        w = find_wow()
        if w:
            cfg["wow_pfad"], changed = w, True
    root = os.path.join(cfg.get("wow_pfad") or "?", "WTF", "Account")
    if os.path.isdir(root) and not (cfg.get("account") and os.path.isdir(os.path.join(root, cfg["account"]))):
        accs = [a for a in os.listdir(root) if _ff_chars(os.path.join(root, a))]
        if accs:
            cfg["account"] = max(accs, key=lambda a: len(_ff_chars(os.path.join(root, a))))
            cfg["charakter_ordner"], changed = "", True
    if cfg.get("account") and os.path.isdir(account_dir(cfg)) and not (
            cfg.get("charakter_ordner") and os.path.exists(paths(cfg)["ff_char"])):
        files = _ff_chars(account_dir(cfg))
        if files:  # zuletzt gespielter Charakter mit ForeverForge Auction
            newest = max(files, key=os.path.getmtime)
            folder = os.path.relpath(os.path.dirname(os.path.dirname(newest)), account_dir(cfg))
            c = next(c for c in characters(cfg) if c["ordner"] == folder)
            cfg.update(charakter_ordner=folder, tsm_spieler=c["tsm_spieler"], tsm_realm=c["tsm_realm"])
            changed = True
    return changed


def setup_problem(cfg):
    if not os.path.isdir(os.path.join(cfg.get("wow_pfad") or "?", "WTF", "Account")):
        return ("WoW: Forever nicht gefunden",
                'In einstellungen.json (im Ordner des Tools) bei "wow_pfad" den Ordner "_forever_" deiner '
                "WoW-Installation eintragen, z. B. C:\\Program Files (x86)\\World of Warcraft\\_forever_. "
                "Dann hier neu laden.")
    if not cfg.get("account") or not cfg.get("charakter_ordner"):
        return ("Noch kein Charakter mit ForeverForge Auction",
                "ForeverForge Auction installieren (Tab Addons), mit deinem Verzauberer einloggen, "
                "Auktionshaus öffnen, Scan abwarten, ausloggen. Dann hier neu laden.")
    return None


def account_dir(cfg):
    return os.path.join(cfg["wow_pfad"], "WTF", "Account", cfg["account"])


def paths(cfg):
    acc = account_dir(cfg)
    add = os.path.join(cfg["wow_pfad"], "Interface", "AddOns")
    char = cfg.get("charakter_ordner")
    return {
        "ff_account": os.path.join(acc, "SavedVariables", "ForeverForge_Auction.lua"),
        "ff_char": os.path.join(acc, char, "SavedVariables", "ForeverForge_Auction.lua") if char else "",
        "tsm_sv": os.path.join(acc, "SavedVariables", "TradeSkillMaster.lua"),
        "tsm_de": os.path.join(add, "TradeSkillMaster", "LibTSMData", "Destroy", "Disenchant.lua"),
    }


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------- Charaktere

def tsm_players(cfg):
    """TSM-Spielername -> (Fraktion, TSM-Realm), aus den Gold-Eintraegen."""
    p = paths(cfg)["tsm_sv"]
    if not os.path.exists(p):
        return {}
    out = {}
    for name, faction, realm in re.findall(r'\["s@([^"@]+?) - (\w+) - (\w+)@internalData@money"\]', read(p)):
        out[name] = (faction, realm)
    return out


def characters(cfg):
    players = tsm_players(cfg)
    out = []
    for f in sorted(glob.glob(os.path.join(account_dir(cfg), "*", "*", "SavedVariables", "ForeverForge_Auction.lua"))):
        folder = os.path.relpath(os.path.dirname(os.path.dirname(f)), account_dir(cfg))
        char = os.path.basename(folder)
        tsm_name = char.replace("-", " ", 1)
        faction, realm = players.get(tsm_name, ("", ""))
        out.append(dict(ordner=folder, name=char.split("-")[0], realm=char.split("-", 1)[-1], tsm_spieler=tsm_name,
                        tsm_realm=realm, fraktion=faction))
    return out


def faction_of(cfg):
    return tsm_players(cfg).get(cfg["tsm_spieler"], ("", ""))[0]


# ---------------------------------------------------------------- ForeverForge-Preisbuch (Base64 -> Deflate -> CBOR)

def _cbor(b, i=0):
    ib = b[i]
    mt, ai = ib >> 5, ib & 31
    i += 1
    if ai < 24:
        n = ai
    elif ai == 24:
        n = b[i]; i += 1
    elif ai == 25:
        n = struct.unpack(">H", b[i:i + 2])[0]; i += 2
    elif ai == 26:
        if mt == 7:
            return struct.unpack(">f", b[i:i + 4])[0], i + 4
        n = struct.unpack(">I", b[i:i + 4])[0]; i += 4
    elif ai == 27:
        if mt == 7:
            return struct.unpack(">d", b[i:i + 8])[0], i + 8
        n = struct.unpack(">Q", b[i:i + 8])[0]; i += 8
    else:
        n = None
    if mt == 7 and ai == 25:  # half float
        s, e, f = (n >> 15) & 1, (n >> 10) & 31, n & 1023
        v = (f / 1024) * 2 ** -14 if e == 0 else (1 + f / 1024) * 2 ** (e - 15)
        return (-v if s else v), i
    if mt == 0:
        return n, i
    if mt == 1:
        return -1 - n, i
    if mt in (2, 3):
        if n is None:
            parts = []
            while b[i] != 255:
                p, i = _cbor(b, i)
                parts.append(p)
            return "".join(parts), i + 1
        raw = b[i:i + n]
        return (raw.decode("utf-8", "replace") if mt == 3 else raw.decode("latin-1")), i + n
    if mt == 4:
        out = []
        while (n is None and b[i] != 255) or (n is not None and len(out) < n):
            v, i = _cbor(b, i)
            out.append(v)
        return out, i + (1 if n is None else 0)
    if mt == 5:
        out, k = {}, 0
        while (n is None and b[i] != 255) or (n is not None and k < n):
            key, i = _cbor(b, i)
            v, i = _cbor(b, i)
            out[key] = v
            k += 1
        return out, i + (1 if n is None else 0)
    if mt == 6:
        return _cbor(b, i)
    if mt == 7:
        return {20: False, 21: True, 22: None}.get(ai), i
    raise ValueError("CBOR-Typ %d" % mt)


def _unpack(s):
    raw = base64.b64decode(s)
    for wbits in (-15, 15, 31):
        try:
            return _cbor(zlib.decompress(raw, wbits))[0]
        except zlib.error:
            pass
    raise ValueError("Preisbuch-Stueck lässt sich nicht entpacken")


def _merge(root, path, data):
    node = root
    for p in path:
        node = node.setdefault(p, {})
    node.update(data)


_price_cache = {}


def load_prices(cfg):
    """Mat-Preise aus dem ForeverForge-Preisbuch: {itemID: (copper, zeitstempel)}, realm."""
    p = paths(cfg)["ff_account"]
    if not os.path.exists(p):
        raise RuntimeError("ForeverForge-Preisbuch fehlt. Einmal ins Spiel, Auktionator öffnen, Scan abwarten, ausloggen.")
    key = (p, os.path.getmtime(p))
    if key not in _price_cache:
        text = read(p)
        market = {}
        m = re.search(r'\["packed"\] = \{(.*?)\n\},', text, re.S)
        if m:
            mm = re.search(r'\["market"\] = "([A-Za-z0-9+/=]+)"', m.group(1))
            if mm:
                market.update(_unpack(mm.group(1)))
        m = re.search(r'\["pieces"\] = \{\s*\["market"\] = \{(.*?)\n\},', text, re.S)
        if m:
            for s in re.findall(r'"([A-Za-z0-9+/=]+)"', m.group(1)):
                piece = _unpack(s)
                _merge(market, piece.get("p") or [], piece.get("d") or {})
        if not market:
            raise RuntimeError("Im ForeverForge-Preisbuch stehen keine Preise. Auktionator öffnen, Scan abwarten, ausloggen.")
        _price_cache.clear()
        _price_cache[key] = {k: v.get("items", {}) for k, v in market.items() if isinstance(v, dict)}
    realms = _price_cache[key]
    realm = cfg.get("ff_realm")
    if not realm:
        faction = faction_of(cfg)
        pick = [k for k in realms if faction and k.endswith("-" + faction)] or list(realms)
        realm = max(pick, key=lambda k: len(realms[k]))
    items = realms.get(realm) or {}
    prices = {}
    for iid in MATS:
        e = items.get(str(iid))
        if isinstance(e, dict) and e.get("low"):
            prices[iid] = (int(e["low"]), int(e.get("t") or e.get("cheapAt") or 0))
    return prices, realm


# ---------------------------------------------------------------- Was man fuer die Mats wirklich bekommt
# Gelernt am 04.12.: Der Tiefstpreis im Scan liegt oft deutlich ueber dem, was man beim Verkauf von
# hunderten Mats bekommt (Gr. Astralessenz: Tiefstpreis 21s, verkauft im Schnitt fuer 15,8s).
# Mit dem Tiefstpreis gerechnet, waren die Max-Preise zu hoch und der Lauf brachte deutlich weniger.
# Gelernt am 05.12. (Backtest ueber alle eigenen Verkaeufe): Was die Mats eines Laufs danach bringen,
# trifft der nach Menge gewichtete Schnitt am besten, wenn neuere Verkaeufe mehr zaehlen (Halbwertszeit
# 24 h): 7,2 % Fehler statt 10,1 % beim 7-Tage-Median, der zudem zu tief lag (Gr. Astral 13,7s statt ~15,8s).

SALES_DAYS = 7          # eigene Verkaeufe der letzten 7 Tage
SALES_MIN = 5           # ab so vielen verkauften Stueck zaehlt der Schnitt
SALES_HALF_LIFE = 24    # Stunden: so schnell verliert ein Verkauf an Gewicht
NO_SALES_CUT = 0.10     # ohne eigene Verkaeufe: so viel unter dem Tiefstpreis rechnen
_sales_cache = {}


def load_sales_prices(cfg):
    """Was du zuletzt fuer jedes Mat bekommen hast: nach Menge gewichteter Schnitt deiner AH-Verkaeufe
    der letzten 7 Tage, neuere zaehlen mehr. {itemID: copper}"""
    p = paths(cfg)["tsm_sv"]
    realm = cfg.get("tsm_realm")
    if not realm or not os.path.exists(p):
        return {}
    key = (p, os.path.getmtime(p), realm, int(time.time() // 3600))
    if key not in _sales_cache:
        since = time.time() - SALES_DAYS * 86400
        now = time.time()
        sold = collections.defaultdict(lambda: [0, 0.0, 0.0])  # Stueck, Gewicht, Gewicht*Preis
        for r in csv.DictReader(io.StringIO(_tsm_string(read(p), "r@%s@internalData@csvSales" % realm))):
            try:
                iid, t, q, c = int(r["itemString"].split(":")[1]), int(r["time"]), int(r["quantity"]), int(r["price"])
            except (KeyError, ValueError, IndexError, AttributeError):
                continue
            if r.get("source") == "Auction" and t >= since and iid in MATS and q > 0 and c > 0:
                w = q * 0.5 ** (max(0, now - t) / (SALES_HALF_LIFE * 3600))
                a = sold[iid]
                a[0] += q; a[1] += w; a[2] += w * c
        _sales_cache.clear()
        _sales_cache[key] = {i: int(a[2] / a[1]) for i, a in sold.items() if a[0] >= SALES_MIN and a[1] > 0}
    return _sales_cache[key]


def calc_prices(cfg):
    """Preise, mit denen gerechnet wird: {itemID: (copper, zeitstempel, quelle, tiefstpreis)}, realm.
    quelle: "verkauft" = dein Verkaufsschnitt liegt unter dem Tiefstpreis, "tief" = Tiefstpreis ist niedriger,
    "geschaetzt" = keine eigenen Verkaeufe, Tiefstpreis minus 10 %."""
    low, realm = load_prices(cfg)
    sales = load_sales_prices(cfg)
    out = {}
    for iid, (p, t) in low.items():
        med = sales.get(iid)
        if med:
            out[iid] = (min(p, med), t, "verkauft" if med < p else "tief", p)
        else:
            out[iid] = (int(p * (1 - NO_SALES_CUT)), t, "geschaetzt", p)
    return out, realm


# ---------------------------------------------------------------- Welche Itemlevel stecken in einem Level-Band?
# Nicht jede gruene Ruestung hat Itemlevel = benoetigtes Level + 5. In Lvl 36-40 haben ~18 % ein
# niedrigeres Itemlevel und bringen beim Entzaubern nur die Haelfte (04.12.: 4x Item 8159 fuer 33s gekauft,
# wert 22s). Polestar_ItemDB (falls installiert) kennt alle Items samt Forever-Aenderungen.

_itemdb_cache = {}


def _polestar(cfg):
    """Polestar_ItemDB: ({itemID: (Itemlevel, benoetigtes Level, Qualitaet, Klasse)},
    {benoetigtes Level: [(itemID, Itemlevel) aller gruenen Ruestungen]}), beides leer ohne das Addon."""
    base = os.path.join(cfg.get("wow_pfad") or "?", "Interface", "AddOns", "Polestar_ItemDB")
    files = [os.path.join(base, f) for f in ("Items.lua", "Forever.lua") if os.path.exists(os.path.join(base, f))]
    if not files:
        return {}, {}
    key = tuple((f, os.path.getmtime(f)) for f in files)
    if key not in _itemdb_cache:
        items = {}
        for f in files:  # Forever.lua zuletzt: ueberschreibt die Era-Werte
            text = read(f)
            # Aeltere Polestar-Versionen: DB.Register(..., {        Zeilen: [25]="21 2 1 1 2 7 dmin1",
            # neuere (z. B. 0.5.0.1):     DB.RegisterChunks(..., {  Zeilen: 25<Tab>21 2 1 1 2 7 dmin1
            # Eintrag: "<inv> <ilvl> <req> <quality> <class> ..." - nur der Item-Block, nicht die Quest-Liste dahinter
            for b in re.finditer(r"DB\.Register(?:Chunks)?\(", text):
                e = text.find("\n})", b.end())
                if e < 0:
                    continue
                for m in re.finditer(r'(\d+)(?:\]="|\t)\d+ (\d+) (\d+) (\d+) (\d+) ', text[b.end():e]):
                    items[int(m.group(1))] = tuple(int(x) for x in m.groups()[1:])
        by_req = collections.defaultdict(list)
        for iid, (ilvl, req, quality, cls) in items.items():
            if quality == 2 and cls == 4:  # gruen, Ruestung
                by_req[req].append((iid, ilvl))
        _itemdb_cache.clear()
        _itemdb_cache[key] = (items, dict(by_req))
    return _itemdb_cache[key]


def band_ilvls(cfg):
    """{benoetigtes Level: [(itemID, Itemlevel) aller gruenen Ruestungen]} aus Polestar_ItemDB, {} ohne das Addon."""
    return _polestar(cfg)[1]


def item_db(cfg):
    """{itemID: (Itemlevel, benoetigtes Level, Qualitaet, Klasse)} aus Polestar_ItemDB, {} ohne das Addon."""
    return _polestar(cfg)[0]


# ---------------------------------------------------------------- Entzaubertabelle (TSM, Forever)

def load_rules(cfg):
    p = paths(cfg)["tsm_de"]
    if not os.path.exists(p):
        raise RuntimeError("TradeSkillMaster fehlt - die Entzaubertabelle kommt von dort.")
    text = read(p)
    s = text.find("DATA.Forever = {")
    if s < 0:
        raise RuntimeError("Dein TradeSkillMaster hat keine Forever-Entzaubertabelle. TSM über CurseForge aktualisieren.")
    nxt = re.search(r"\nDATA\.\w+ = \{", text[s + 10:])
    block = text[s:s + 10 + nxt.start()] if nxt else text[s:]
    rules, mat = [], None
    for line in block.splitlines():
        mm = re.match(r'\s*\["i:(\d+)"\] = \{', line)
        if mm:
            mat = int(mm.group(1))
            continue
        r = re.search(r"ITEM_CLASSES\.ARMOR, quality = 2, minItemLevel = (\d+), maxItemLevel = (\d+).*"
                      r"matRate = ([\d.]+), minAmount = (\d+), maxAmount = (\d+)", line)
        if r and mat:
            rules.append(dict(mat=mat, lo=int(r.group(1)), hi=int(r.group(2)), rate=float(r.group(3)),
                              mn=int(r.group(4)), mx=int(r.group(5))))
    if not rules:
        raise RuntimeError("Keine Forever-Entzaubertabelle in TSM gefunden.")
    return rules


def composition(rules, ilvl):
    return [r for r in rules if r["lo"] <= ilvl <= r["hi"]]


def armor_value(rules, prices, ilvl, salvager):
    """Durchschnittlicher Mat-Wert einer gruenen Ruestung nach 5 % AH-Gebuehr, in Kupfer (None = Preis fehlt)."""
    comp = composition(rules, ilvl)
    if not comp:
        return None
    total = 0.0
    for r in comp:
        if r["mat"] not in prices:
            return None
        avg = (r["mn"] + r["mx"]) / 2
        if salvager and r["mat"] not in SHARDS:
            avg += SALVAGER_CHANCE
        total += r["rate"] * avg * prices[r["mat"]][0]
    return total * (1 - AH_CUT)


def band_value(rules, prices, b, salvager, by_req, m=0.08, skip=False, mindest=0):
    """Mat-Wert eines Level-Bands: Schnitt ueber alle gruenen Ruestungen darin (wenn bekannt),
    sonst Itemlevel = benoetigtes Level + 5. Gibt (Wert, Anteil schwacher Items, IDs der schwachen) zurueck.
    Schwach = bringt weniger als der Max-Preis des Bands (zu niedriges Itemlevel, z. B. 8159 in 36-40).
    Mit skip=True kommen sie auf die Skip-Liste und zaehlen nicht in den Schnitt."""
    typical = armor_value(rules, prices, b["von"] + 5, salvager)
    its = [x for rq in range(b["von"], b["bis"] + 1) for x in by_req.get(rq, [])]
    vals = [(iid, v) for iid, v in ((iid, armor_value(rules, prices, il, salvager)) for iid, il in its)
            if v is not None]
    if not vals or len(vals) < 0.9 * len(its):
        return typical, 0, []
    keep = vals
    for _ in range(5):
        cap = cap_for(sum(v for _, v in keep) / len(keep), m, mindest)
        nk = [x for x in vals if x[1] >= cap]
        if not nk or len(nk) == len(keep):
            break
        keep = nk
    weak = sorted({iid for iid, _ in vals} - {iid for iid, _ in keep})
    used = keep if skip else vals
    return sum(v for _, v in used) / len(used), len(weak) / len(vals), weak


def max_price(ev, m):
    # Verkaeufer stellen meist runde Preise ein (11s, 10.99s, 38s). Ab 5s deshalb auf volle Silber runden,
    # aber nie mehr als den halben Abstand verschenken.
    raw = ev * (1 - m)
    if raw < 500:
        return int(raw / 10) * 10
    return min(int(raw / 100 + 0.5) * 100, int(ev * (1 - m / 2) / 10) * 10)


def cap_for(ev, m, mindest=0):
    """Max-Preis: Wert minus Sicherheitsabstand, aber so, dass jedes Item etwa `mindest` Kupfer bringt
    (auf volle Silber gerundet wie in max_price).
    Gelernt am 05.12.: Ein fester Prozentsatz passt nicht zu allen Baendern. 8 % von 14s sind nur 1,1s
    (Lvl 21-25 kaufte dann fast alles bei 12,50-13s), 15 % von 84s sind 12,6s (Lvl 41-45 kaufte dann nichts
    mehr). Ueber alle Laeufe brachte 21-25 bei ~11,5s je +2,5s, 41-45 bei 77s je +7s."""
    return max_price(ev, max(m, mindest / ev if ev else m))


def compute(cfg, rules, prices):
    m = cfg["marge_prozent"] / 100
    mindest = int(cfg.get("mindestgewinn") or 0)
    by_req = band_ilvls(cfg)
    skip = bool(cfg.get("skip_schwache")) and skip_ids(cfg) is not None
    rows = []
    for b in cfg["baender"]:
        ilvl = b["von"] + 5  # typisches Itemlevel
        ev, weak, weak_ids = band_value(rules, prices, b, cfg["salvager"], by_req, m, skip, mindest)
        mx = cap_for(ev, m, mindest) if ev else None
        mats = [dict(name=MATS.get(r["mat"], (str(r["mat"]), ""))[0], chance=round(r["rate"] * 100),
                     menge="%d-%d" % (r["mn"], r["mx"]) if r["mn"] != r["mx"] else str(r["mn"]))
                for r in composition(rules, ilvl)]
        rows.append(dict(b, wert=round(ev) if ev else None, max=mx, gewinn=round(ev - mx) if ev else None, mats=mats,
                         schwach=round(weak * 100), schwach_ids=weak_ids if b["aktiv"] else [], skip=skip))
    rows_budget = fit_budget(rows, cfg)
    for r in rows:
        r["budget"] = rows_budget
    return rows


def fit_budget(rows, cfg):
    """Stueckzahlen ans Startgold anpassen. Die eingestellten Stueckzahlen sind die Hoechstmengen (ein
    Salvager-Lauf). Reicht das Gold nicht, bekommen die Baender mit dem meisten Gewinn pro eingesetztem Gold
    zuerst ihre volle Menge, dann die naechsten; was uebrig bleibt, fuellt billigere Baender auf.
    Gelernt am 06.12.: Level 21-30 brachten echte 17-22 % aufs Gold, Level 36-50 nur 7-11 %. Frueher wurde jedes
    Band anteilig gekuerzt: mit 25g gab das 140 Items statt der 230+, die ein Salvager schafft.
    Gibt None (von Hand) oder Infos fuer die Oberflaeche zurueck."""
    for r in rows:
        r["hoechst"] = r["stueck"]
    gold = cfg.get("startgold") or 0
    if gold <= 0:
        return None
    reserve = RESERVE_SALV if cfg.get("salvager") else RESERVE_OHNE
    avail = gold * 10000 - reserve
    act = [r for r in rows if r["aktiv"] and r["max"] and r["stueck"] > 0]
    full = sum(r["max"] * r["stueck"] for r in act)
    info = dict(gold=gold, reserve=reserve, voll=full, anteil=100)
    if full <= avail:
        return info
    left = max(0, avail)
    # Gewinn pro Gold in 2-%-Stufen; bei Gleichstand das billigere Band zuerst (dort kommen die Items im Schnitt
    # weiter unter dem Max-Preis weg: 31-35 brachte echte 15 %, laut Max-Preis nur 9 %).
    for r in sorted(act, key=lambda r: (-round((r["gewinn"] or 0) / r["max"] * 50), r["max"])):
        r["stueck"] = min(r["hoechst"], left // r["max"])
        left -= r["stueck"] * r["max"]
    info["anteil"] = round(100 * sum(r["stueck"] for r in act) / max(1, sum(r["hoechst"] for r in act)))
    return info


def totals(rows):
    act = [r for r in rows if r["aktiv"] and r["max"] and r["stueck"] > 0]
    return dict(items=sum(r["stueck"] for r in act), einsatz=sum(r["max"] * r["stueck"] for r in act),
                gewinn=sum(r["gewinn"] * r["stueck"] for r in act), baender=len(act))


# ---------------------------------------------------------------- Targets lesen / schreiben

# SavedVariables sind Lua-Tabellen. Schluessel werden ueber ihre Lage im Baum gesucht, nicht per Textsuche:
# ["sniper"] steht z. B. auch in der Account-Datei, und Klammern in Strings zaehlen nicht.
_TOK = re.compile(r'"[^"\\]*(?:\\.[^"\\]*)*"|[{}]', re.S)
_ASSIGN = re.compile(r"\]\s*=\s*\{")


def _close(text, i, end=None):
    """Position der schliessenden Klammer zur oeffnenden Klammer bei i, oder None."""
    d = 0
    for m in _TOK.finditer(text, i, len(text) if end is None else end):
        t = m.group()
        if t == "{":
            d += 1
        elif t == "}":
            d -= 1
            if d == 0:
                return m.start()
    return None


def _root(text, name):
    """(Anfang, Ende) der Haupttabelle `name = {...}`, oder None."""
    m = re.search(r"^%s\s*=\s*\{" % re.escape(name), text, re.M)
    if not m:
        return None
    c = _close(text, m.end() - 1)
    return (m.end() - 1, c) if c is not None else None


def _child(text, span, key):
    """(Anfang, Ende) der Tabelle ["key"] = {...} direkt in `span` (nicht tiefer), oder None."""
    if not span:
        return None
    i, j = span
    d, want = 0, '"%s"' % key
    for m in _TOK.finditer(text, i + 1, j):
        t = m.group()
        if t == "{":
            d += 1
        elif t == "}":
            d -= 1
        elif d == 0 and t == want and text[m.start() - 1] == "[":
            a = _ASSIGN.match(text, m.end())
            if a:
                c = _close(text, a.end() - 1, j)
                return (a.end() - 1, c) if c is not None else None
    return None


def _insert(text, span, lua):
    """`lua` als ersten Eintrag in die Tabelle bei span einfuegen."""
    return text[:span[0] + 1] + "\n" + lua + "," + text[span[0] + 1:]


def _entries(inner):
    out, d, st = [], 0, 0
    for m in _TOK.finditer(inner):
        t = m.group()
        if t == "{":
            if d == 0:
                st = m.start()
            d += 1
        elif t == "}":
            d -= 1
            if d == 0:
                out.append(inner[st:m.end()])
    return out


def _is_band(e):
    return ('["catPath"] = "2"' in e and '["minLevel"]' in e and '["maxPrice"]' in e
            and '["search"]' not in e and '["underDE"]' not in e)


def _targets_span(text):
    """(Anfang, Ende) von ForeverForgeAuctionCharDB.sniper.targets, oder None (Sniper nie geoeffnet)."""
    return _child(text, _child(text, _root(text, "ForeverForgeAuctionCharDB"), "sniper"), "targets")


def _ensure_targets(text):
    """Fehlt die Target-Liste (Sniper bei diesem Charakter nie geoeffnet), wird sie angelegt -
    genau so, wie ForeverForge sie beim ersten Oeffnen selbst anlegt (sniper = { targets = {} })."""
    root = _root(text, "ForeverForgeAuctionCharDB")
    if not root:
        raise RuntimeError("Die ForeverForge-Datei dieses Charakters ist unvollständig. Einmal mit ihm einloggen, "
                           "dann zur Charakterauswahl ausloggen.")
    sn = _child(text, root, "sniper")
    if not sn:
        return _insert(text, root, '["sniper"] = {\n["targets"] = {\n},\n}')
    if not _child(text, sn, "targets"):
        return _insert(text, sn, '["targets"] = {\n}')
    return text


def current_targets(cfg):
    """Was gerade im Sniper steht: Level-Baender {"21-25": {...}} und Zahl der anderen Targets."""
    p = paths(cfg)["ff_char"]
    if not os.path.exists(p):
        return {}, 0
    text = read(p)
    span = _targets_span(text)
    if not span:
        return {}, 0
    bands, others = {}, 0
    num = lambda e, k: int(re.search(r'\["%s"\] = (\d+)' % k, e).group(1)) if re.search(r'\["%s"\] = (\d+)' % k, e) else None
    for e in _entries(text[span[0] + 1:span[1]]):
        if _is_band(e):
            bands["%s-%s" % (num(e, "minLevel"), num(e, "maxLevel"))] = dict(
                max=num(e, "maxPrice"), stueck=num(e, "maxQty"), an='["on"] = true' in e)
        else:
            others += 1
    return bands, others


def write_targets(cfg, rows):
    p = paths(cfg)["ff_char"]
    if not p or not os.path.exists(p):
        raise RuntimeError("Kein Charakter mit ForeverForge Auction gewählt. Oben rechts einen Charakter auswählen.")
    with open(p, encoding="utf-8", newline="") as f:
        text = f.read()
    nl = "\r\n" if "\r\n" in text else "\n"
    orig, text = text, _ensure_targets(text)
    span = _targets_span(text)
    if not span:
        raise RuntimeError("Die Target-Liste des Snipers ließ sich nicht finden. Nichts geschrieben.")
    i, j = span
    others = [e for e in _entries(text[i + 1:j]) if not _is_band(e)]
    bands = []
    for r in rows:
        if r["aktiv"] and r["max"] and r["stueck"] > 0:
            bands.append(("{\n[\"on\"] = true,\n[\"catPath\"] = \"2\",\n[\"qualities\"] = {\n[8] = true,\n},\n"
                          "[\"minLevel\"] = %d,\n[\"maxLevel\"] = %d,\n[\"maxPrice\"] = %d,\n[\"maxQty\"] = %d,\n"
                          "[\"spendCap\"] = %d,\n}") % (r["von"], r["bis"], r["max"], r["stueck"], r["max"] * r["stueck"]))
    if len(bands) + len(others) > 20:
        raise RuntimeError("ForeverForge erlaubt höchstens 20 Targets. Ein paar Bänder abschalten.")
    body = ",\n".join(bands + others)
    out = text[:i + 1] + ("\n" + body + ",\n" if body else "\n") + text[j:]
    if nl == "\r\n":
        out = out.replace("\r\n", "\n").replace("\n", "\r\n")
    if out.count("{") != out.count("}") or _root(out, "ForeverForgeAuctionCharDB") is None:
        raise RuntimeError("Interner Fehler: Klammern stimmen nicht. Nichts geschrieben.")
    bak = p + time.strftime(".de-tool-%Y%m%d-%H%M%S.bak")
    with open(bak, "w", encoding="utf-8", newline="") as f:
        f.write(orig)
    for old in sorted(glob.glob(p + ".de-tool-*.bak"))[:-5]:  # nur die 5 neuesten Sicherungen behalten
        os.remove(old)
    with open(p, "w", encoding="utf-8", newline="") as f:
        f.write(out)
    got, got_others = current_targets(cfg)
    want = {"%d-%d" % (r["von"], r["bis"]): dict(max=r["max"], stueck=r["stueck"], an=True)
            for r in rows if r["aktiv"] and r["max"] and r["stueck"] > 0}
    if got != want or got_others != len(others):
        shutil.copy2(bak, p)
        raise RuntimeError("Nach dem Schreiben stand etwas anderes in der Datei. Alte Datei wiederhergestellt, nichts geändert.")
    return bak, len(bands)


def _skip_block(text):
    """(Anfang, Ende) von ForeverForgeAuctionDB.sniperSkip.ids, oder None."""
    return _child(text, _child(text, _root(text, "ForeverForgeAuctionDB"), "sniperSkip"), "ids")


def _ensure_skip(text):
    """Skip-Liste anlegen, falls ForeverForge sie noch nicht hat (wie A.Skip es selbst tut)."""
    root = _root(text, "ForeverForgeAuctionDB")
    if not root:
        return text
    sk = _child(text, root, "sniperSkip")
    if not sk:
        return _insert(text, root, '["sniperSkip"] = {\n["ids"] = {\n},\n["words"] = {\n},\n}')
    if not _child(text, sk, "ids"):
        return _insert(text, sk, '["ids"] = {\n}')
    return text


_skip_cache = {}


def skip_ids(cfg):
    """Item-IDs auf der Skip-Liste des Snipers (gilt fuer den ganzen Account), None = nicht lesbar."""
    p = paths(cfg)["ff_account"] if cfg.get("account") else ""
    if not p or not os.path.exists(p):
        return None
    key = (p, os.path.getmtime(p))
    if key not in _skip_cache:
        text = read(p)
        span = _skip_block(text)
        _skip_cache.clear()
        if span:
            _skip_cache[key] = {int(x) for x in re.findall(r"\[(\d+)\] = true", text[span[0]:span[1]])}
        else:  # noch keine Skip-Liste: leer, wird beim Schreiben angelegt. Ohne Haupttabelle: nicht nutzbar.
            _skip_cache[key] = set() if _root(text, "ForeverForgeAuctionDB") else None
    return _skip_cache[key]


def write_skip(cfg, weak):
    """Schwache Items auf die Skip-Liste setzen, nicht mehr schwache (nur eigene) wieder runter.
    Was der Spieler im Spiel von der Liste genommen hat, kommt nicht wieder drauf. Gibt (neu, entfernt)."""
    p = paths(cfg)["ff_account"]
    with open(p, encoding="utf-8", newline="") as f:
        orig = f.read()
    span = _skip_block(orig)
    text = orig if span else _ensure_skip(orig)
    span = span or _skip_block(text)
    if not span:
        return 0, 0
    inner = text[span[0] + 1:span[1]]
    current = {int(x) for x in re.findall(r"\[(\d+)\] = true", inner)}
    ours = set(cfg.get("skip_vom_tool") or [])
    declined = set(cfg.get("skip_abgelehnt") or []) | {i for i in ours if i not in current}
    ours &= current
    want = (set(weak) if cfg.get("skip_schwache") else set()) - declined
    add, remove = sorted(want - current), ours - want
    cfg["skip_vom_tool"], cfg["skip_abgelehnt"] = sorted((ours | set(add)) - remove), sorted(declined)
    if not add and not remove:
        return 0, 0
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = [ln for ln in inner.replace("\r\n", "\n").split("\n") if ln.strip()]
    lines = [ln for ln in lines if not (re.match(r"\[(\d+)\] = true", ln.strip()) and
                                        int(re.match(r"\[(\d+)\]", ln.strip()).group(1)) in remove)]
    lines += ["[%d] = true," % i for i in add]
    new_inner = "\n" + "\n".join(lines) + ("\n" if lines else "")
    out = text[:span[0] + 1] + new_inner.replace("\n", nl) + text[span[1]:]
    if out.count("{") - text.count("{") != 0 or out.count("}") - text.count("}") != 0:
        raise RuntimeError("Interner Fehler bei der Skip-Liste: Klammern stimmen nicht. Nichts geändert.")
    if nl == "\r\n":
        out = out.replace("\r\n", "\n").replace("\n", "\r\n")
    bak = p + time.strftime(".de-tool-%Y%m%d-%H%M%S.bak")
    with open(bak, "w", encoding="utf-8", newline="") as f:
        f.write(orig)
    for old in sorted(glob.glob(p + ".de-tool-*.bak"))[:-3]:  # Datei ist gross: nur 3 Sicherungen
        os.remove(old)
    with open(p, "w", encoding="utf-8", newline="") as f:
        f.write(out)
    _skip_cache.clear()
    got = skip_ids(cfg)
    if got is None or not set(add) <= got or got & remove:
        shutil.copy2(bak, p)
        raise RuntimeError("Skip-Liste ließ sich nicht sauber schreiben. Alte Datei wiederhergestellt.")
    return len(add), len(remove)


def wow_running():
    # Bytes statt Text: ohne Treffer meldet tasklist auf Deutsch mit Umlaut (OEM-Codepage) - das darf nichts kaputt machen.
    try:
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Wow.exe", "/NH", "/FO", "CSV"], capture_output=True,
                           stdin=subprocess.DEVNULL, timeout=10,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return b'"wow.exe"' in (r.stdout or b"").lower()
    except Exception:  # noqa: BLE001 - im Zweifel "WoW zu"; vor dem Schreiben steht trotzdem der Hinweis im Fenster
        return False


# ---------------------------------------------------------------- Bilanz (TSM-Buchhaltung)

def _tsm_string(text, key):
    k = '["%s"] = "' % key
    i = text.find(k)
    if i < 0:
        return ""
    i += len(k)
    j = i
    while text[j] != '"' or text[j - 1] == "\\":
        j += 1
    return text[i:j].replace("\\n", "\n")


def _gold_points(text, me):
    """Goldverlauf aus TSM: [(zeit, kupfer)], sortiert. TSM rundet auf volle Gold."""
    pts = []
    m = re.search(r'\["s@%s - [^"]*@internalData@goldLog"\] = "([^"]*)"' % re.escape(me), text)
    if m:
        for line in m.group(1).split("\\n")[1:]:
            if "," in line:
                minute, copper = line.split(",")
                pts.append((int(minute) * 60, int(copper)))
    pts.sort()
    return pts


def _gold_at(pts, ts):
    g = None
    for t, c in pts:
        if t > ts:
            break
        g = c
    return g


def load_ledger(cfg, days=14):
    p = paths(cfg)["tsm_sv"]
    if not os.path.exists(p):
        return [], None
    text = read(p)
    me, realm = cfg["tsm_spieler"], cfg["tsm_realm"]
    since = time.time() - days * 86400
    day = lambda ts: dt.datetime.fromtimestamp(int(ts)).strftime("%Y-%m-%d")
    agg = collections.defaultdict(collections.Counter)
    for r in csv.DictReader(io.StringIO(_tsm_string(text, "r@%s@internalData@csvBuys" % realm))):
        if r.get("player") != me or r.get("source") != "Auction" or int(r["time"]) < since:
            continue
        iid, c = int(r["itemString"].split(":")[1]), int(r["price"]) * int(r["quantity"])
        a = agg[day(r["time"])]
        if iid in SALVAGER_IDS:
            a["salv"] += c
        elif iid not in MATS:
            a["n_buy"] += int(r["quantity"]); a["buy"] += c
    for r in csv.DictReader(io.StringIO(_tsm_string(text, "r@%s@internalData@csvSales" % realm))):
        if r.get("player") != me or r.get("source") != "Auction" or int(r["time"]) < since:
            continue
        iid, c = int(r["itemString"].split(":")[1]), int(r["price"]) * int(r["quantity"])
        a = agg[day(r["time"])]
        if iid in MATS:
            a["n_mat"] += int(r["quantity"]); a["mat"] += c
    # TSM speichert Sniper-Kaeufe teils mehrfach (04.12.: 106g "gekauft" in einer Stunde bei 60g im Beutel).
    # Der Gewinn kommt deshalb aus dem Goldstand, nicht aus "verkauft minus bezahlt".
    pts = _gold_points(text, me)
    gold_now = (pts[-1][1], pts[-1][0]) if pts else None
    mm = re.search(r'\["s@%s - [^"]*@internalData@money"\] = (\d+)' % re.escape(me), text)
    if mm:
        gold_now = (int(mm.group(1)), int(os.path.getmtime(p)))
        pts.append((gold_now[1], gold_now[0]))

    def gold_at(ts):
        g = None
        for t, c in pts:
            if t > ts:
                break
            g = c
        return g

    first = dt.datetime.fromtimestamp(since).replace(hour=0, minute=0, second=0, microsecond=0)
    today = dt.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    rows, d = [], first
    while d <= today:
        tag = d.strftime("%Y-%m-%d")
        end = gold_at((d + dt.timedelta(days=1)).timestamp() - 1)
        before = gold_at(d.timestamp() - 1)
        a = agg[tag]
        if a or d == today or (end is not None and before is not None and end != before):
            rows.append(dict(tag=tag, n_buy=a["n_buy"], buy=a["buy"] + a["salv"], n_mat=a["n_mat"], mat=a["mat"],
                             gold=end, plus=(end - before) if end is not None and before is not None else None))
        d += dt.timedelta(days=1)
    return rows, gold_now


# ---------------------------------------------------------------- Lauf-Check
# Gelernt am 05.12.: Ein Lauf brachte nur ~+3g auf 29g Einsatz. Frage: Pech beim Entzaubern oder zu teuer
# eingekauft? Die Mats lagen genau im Schnitt (32,43g bekommen, erwartet 32,46g, normal sind +-2,6g), aber
# 130 von 178 Items im Band 21-25 kosteten 12,50-13s bei ~14s Wert: Es gab kaum noch billige Angebote.
# Der Lauf-Check rechnet das fuer jeden Lauf nach, damit man es selbst sieht.

RUN_GAP = 45 * 60        # Kaeufe mit mehr Abstand gehoeren zu verschiedenen Laeufen
RUN_DAYS = 7
KNAPP = 0.10             # im Schnitt weniger als 10 % unter dem Wert gekauft: zu nah am Wert
# (Frueher: Anteil der Items ueber 90 % des Werts. Bei 15 % Sicherheitsabstand stand da immer 0 bzw. 100 %,
# weil der Max-Preis selbst schon 14 % unter dem Wert liegt. Der Schnitt sagt mehr.)
SALVAGER_KOSTEN = 7000   # ~70s pro Salvager, wenn im Lauf selbst keiner gekauft wurde
SALV_AUS = 0.25          # unter 25 % des Extra-Staubs: Salvager-Buff war wohl aus. Sonst zaehlt er als an.
# Ueber alle 3161 entzauberten Items (bis 06.12.) passte die Salvager-Rechnung auf 98 %. Ein einzelner Lauf
# schwankt aber stark: 06.12. 57 %, obwohl der Buff die ganze Zeit an war (weniger Essenzen, mehr Splitter).
# Darum nur an oder aus, und was dazwischen liegt, ist Glueck oder Pech.
ITEMS_PRO_SALVAGER = 230  # beobachtet 06.12.: 230 Items alle im 15-Minuten-Buff, und er lief noch.
# Nicht aus dem Disenchant Tracker ableiten: Der Salvager-Anteil ist eine Schaetzung aus den Mat-Mengen und
# schwankt um ~+-15 % (er sagte 87 %, obwohl alle 230 Items den Bonus hatten). Auch nicht aus ForeverForge:
# Dessen Zeitstempel sind, wann die Items aus dem Briefkasten kamen, nicht wann sie entzaubert wurden.


def de_stats(rules, prices, ilvl, salvager):
    """Was ein Item beim Entzaubern im Schnitt bringt: ({mat: stueck}, wert, varianz des werts), oder None,
    wenn ein Preis fehlt. Wert in Kupfer nach 5 % AH-Gebuehr, gleiche Rechnung wie armor_value."""
    comp = composition(rules, ilvl)
    if not comp or any(r["mat"] not in prices for r in comp):
        return None
    exp, e1, e2 = collections.Counter(), 0.0, 0.0
    for r in comp:
        amts = range(r["mn"], r["mx"] + 1)
        outs = [(a, 1 / len(amts)) for a in amts]
        if salvager and r["mat"] not in SHARDS:
            outs = [(a + b, w * (SALVAGER_CHANCE if b else 1 - SALVAGER_CHANCE)) for a, w in outs for b in (0, 1)]
        p = prices[r["mat"]][0] * (1 - AH_CUT)
        for a, w in outs:
            pw = r["rate"] * w
            exp[r["mat"]] += pw * a
            e1 += pw * a * p
            e2 += pw * (a * p) ** 2
    return exp, e1, max(0.0, e2 - e1 * e1)


def _num(block, key):
    m = re.search(r'\["%s"\] = (-?[\d.]+)' % key, block)
    return int(float(m.group(1))) if m else None


def detracker_session(cfg, tsm_text):
    """Letzte Spielsitzung laut Disenchant Tracker (Addon DETracker), oder None.
    dict(n=entzaubert, mats={itemID: stueck}, gold_start, gold_ende, t=gespeichert um).
    Der Tracker speichert pro Charakter-ID ohne Namen. Den richtigen Charakter erkennt man am Goldstand:
    Beim Ausloggen schreiben ihn TSM und der Tracker gleich."""
    p = os.path.join(account_dir(cfg), "SavedVariables", "DETracker.lua")
    mm = re.search(r'\["s@%s - [^"]*@internalData@money"\] = (\d+)' % re.escape(cfg.get("tsm_spieler") or "?"), tsm_text)
    if not mm or not os.path.exists(p):
        return None
    text = read(p)
    root = _root(text, "DE_DB")
    if not root:
        return None
    for key in re.findall(r'\["(Player-[\w-]+)"\] = \{', text[root[0]:root[1]]):
        span = _child(text, root, key)
        if not span:
            continue
        block = text[span[0]:span[1]]
        if _num(block, "sessionCurrentGold") != int(mm.group(1)):
            continue
        sm = _child(text, span, "sessionMaterials")
        mats = {int(i): int(n) for i, n in re.findall(r"\[(\d+)\] = (\d+)", text[sm[0]:sm[1]])} if sm else {}
        return dict(n=_num(block, "sessionItemsDestroyed") or 0, mats=mats, gold_start=_num(block, "sessionStartingGold"),
                    gold_ende=_num(block, "sessionCurrentGold"), t=int(os.path.getmtime(p)))
    return None


def _urteil(run, salvager):
    """Kurzes Urteil fuer die Oberflaeche: dict(stufe=good|warn|bad, titel, punkte=[saetze])."""
    n = run["n"]
    rabatt = run["rabatt"]
    knapp = n and rabatt < KNAPP
    d = run.get("det") or {}
    ok = bool(d.get("passt"))
    z = d.get("z", 0) if ok else 0
    punkte = []
    salv_weg = ok and salvager and not d.get("salvager_an", True)
    if ok:
        if salv_weg:
            punkte.append("Beim Entzaubern kam kaum Extra-Staub. War der Salvager-Buff (15 Minuten) abgelaufen "
                          "oder stand das Lagerfeuer zu weit weg? Mit Salvager wären es etwa %s mehr gewesen."
                          % _g(d["salvager_plus"]))
        elif salvager and d["salvager_anteil"] < 40:
            punkte.append("Wenig Extra-Staub und Essenzen. War der Salvager-Buff die ganze Zeit an? Wenn ja, war es Pech.")
        if z <= -1:
            punkte.append("%s beim Entzaubern: %s weniger als im Schnitt. Das gleicht sich über mehrere Läufe aus."
                          % ("Viel Pech" if z <= -2 else "Pech", _g(d["erwartet"] - d["ist"])))
        elif z >= 1:
            punkte.append("Glück beim Entzaubern: %s mehr als im Schnitt." % _g(d["ist"] - d["erwartet"]))
        else:
            punkte.append("Das Entzaubern lief normal: %s bekommen, im Schnitt wären es %s gewesen."
                          % (_g(d["ist"]), _g(d["erwartet"])))
    if knapp:
        punkte.append("Im Schnitt nur %d %% unter dem Wert gekauft. Billige Angebote waren kaum da. "
                      "Mindestgewinn oder Sicherheitsabstand größer stellen, oder seltener laufen, damit sich "
                      "billige Angebote sammeln." % round(rabatt * 100))
    elif n:
        punkte.append("Im Schnitt %d %% unter dem Wert gekauft, %s Gewinn pro Item."
                      % (round(rabatt * 100), _g((run["wert"] - run["bezahlt"]) / n)))
    if run.get("doppelt"):
        punkte.insert(0, "TSM zeigt mehr Käufe, als Gold da war (%s vorher). Entweder kam Gold per Post dazu, "
                         "oder TSM hat Käufe doppelt gespeichert. Die Zahlen dieses Laufs sind unsicher."
                      % _g(run["gold_vorher"]))
        return dict(stufe="warn", titel="Zahlen unsicher", punkte=punkte)
    if salv_weg:
        titel, stufe = "Salvager-Bonus fehlte", "bad"
    elif z <= -1:
        titel, stufe = "Pech beim Entzaubern" + (" und zu teuer eingekauft" if knapp else ""), "warn"
    elif knapp:
        titel, stufe = ("Kein Pech: zu nah am Wert eingekauft" if ok else "Zu nah am Wert eingekauft"), "warn"
    elif run["gewinn"] < 0:
        titel, stufe = "Verlust", "bad"
    else:
        titel, stufe = "Lauf in Ordnung", "good"
    if run["gewinn"] < 0 and stufe != "bad":
        stufe = "bad"
    elif stufe == "good" and n and run["gewinn"] / n < 100:
        stufe = "warn"
        punkte.append("Unter 1s Gewinn pro Item: Das lohnt die Zeit kaum.")
    return dict(stufe=stufe, titel=titel, punkte=punkte)


def _g(c):
    """Kupfer als Text, z. B. 3,02g oder 45s."""
    c = round(c)
    if abs(c) >= 10000:
        return ("%.2fg" % (c / 10000)).replace(".", ",")
    return "%ds" % round(c / 100)


_paid_cache = {}


def ff_purchases(cfg, since):
    """Kaeufe des Charakters laut ForeverForge Auction (["paid"] in der Account-Datei): [(zeit, itemID, 1, kupfer)],
    leer ohne diese Liste. Genauer als TradeSkillMaster: ein Eintrag pro Item, nichts doppelt, nichts fehlt
    (06.12.: TSM hatte einen ganzen Lauf mit 215 Items gar nicht und in zwei Laeufen 13 bzw. 23 Items doppelt).
    Zeit = als das Item aus der Post kam, also ein paar Minuten nach dem Kauf."""
    p = paths(cfg)["ff_account"] if cfg.get("account") else ""
    if not p or not os.path.exists(p):
        return []
    key = (p, os.path.getmtime(p))
    if key not in _paid_cache:
        text = read(p)
        out = []
        i = text.find('["paid"] = {')
        j = text.find('["items"] = {', i) if i >= 0 else -1
        e = _close(text, text.find("{", j)) if 0 <= j - i < 40 else None
        if e is not None:
            for m in re.finditer(r'\["Item-[^"]+"\] = \{([^{}]*)\}', text[j:e]):
                kv = dict(re.findall(r'\["(\w+)"\] = "?([^",]*)"?,', m.group(1)))
                try:
                    out.append((int(kv["t"]), int(kv["id"]), int(kv["e"]), kv.get("s", ""), kv.get("c", "")))
                except (KeyError, ValueError):
                    continue
        _paid_cache.clear()
        _paid_cache[key] = out
    me = cfg.get("tsm_spieler") or "?"
    return sorted((t, iid, 1, e) for t, iid, e, src, c in _paid_cache[key]
                  if src == "ah" and c.rsplit("-", 1)[0] == me and t >= since)


def run_check(cfg):
    """Alle Sniper-Laeufe der letzten 7 Tage, aeltester zuerst: was gekauft wurde, was es wert ist
    (zu heutigen Preisen) und fuer den letzten Lauf, was beim Entzaubern wirklich rauskam (Disenchant Tracker)."""
    p = paths(cfg)["tsm_sv"]
    if not os.path.exists(p):
        raise RuntimeError("Keine TradeSkillMaster-Daten. Einmal mit dem Verzauberer einloggen und wieder ausloggen.")
    items = item_db(cfg)
    if not items and os.path.isdir(os.path.join(cfg.get("wow_pfad") or "?", "Interface", "AddOns", "Polestar_ItemDB")):
        raise RuntimeError("Polestar (ItemDB) ist da, aber das Tool kann die Datei nicht lesen. Wahrscheinlich hat "
                           "Polestar sein Format geändert. DE-Sniper aktualisieren.")
    if not items:
        raise RuntimeError("Polestar (ItemDB) fehlt. Ohne Itemlevel kann der Lauf-Check nicht rechnen. "
                           "Im Tab Addons installieren. Im Spiel darf es ausgeschaltet sein.")
    rules = load_rules(cfg)
    prices, _ = calc_prices(cfg)
    if not prices:
        raise RuntimeError("Noch keine AH-Preise. Auktionshaus öffnen, ForeverForge-Scan abwarten, ausloggen.")
    text = read(p)
    me, since = cfg["tsm_spieler"], time.time() - RUN_DAYS * 86400
    tsm_buys = []
    for r in csv.DictReader(io.StringIO(_tsm_string(text, "r@%s@internalData@csvBuys" % cfg["tsm_realm"]))):
        try:
            iid, t, q, c = int(r["itemString"].split(":")[1]), int(r["time"]), int(r["quantity"]), int(r["price"])
        except (KeyError, ValueError, IndexError, AttributeError):
            continue
        if r.get("player") == me and r.get("source") == "Auction" and t >= since and q > 0:
            tsm_buys.append((t, iid, q, c))
    tsm_buys.sort()
    ff = ff_purchases(cfg, since)
    quelle = "ff" if ff else "tsm"
    buys = ff or tsm_buys
    sales = []
    for r in csv.DictReader(io.StringIO(_tsm_string(text, "r@%s@internalData@csvSales" % cfg["tsm_realm"]))):
        try:
            if r.get("player") == me and int(r["time"]) >= since:
                sales.append((int(r["time"]), int(r["price"]) * int(r["quantity"])))
        except (KeyError, ValueError, TypeError):
            continue
    gold = _gold_points(text, me)
    groups = []
    for b in buys:
        if not groups or b[0] - groups[-1][-1][0] > RUN_GAP:
            groups.append([])
        groups[-1].append(b)
    salv = bool(cfg.get("salvager"))
    cache, runs = {}, []
    for g in groups:
        bands, x_mit, x_ohne = {}, collections.Counter(), collections.Counter()
        n = paid = n_other = paid_other = paid_salv = q_salv = 0
        e_mit = v_mit = e_ohne = v_ohne = 0.0
        if quelle == "ff":  # Salvager stehen nicht in der ForeverForge-Liste: aus TSM, bis 1 Stunde vor der Post
            g = g + [b for b in tsm_buys if b[1] in SALVAGER_IDS and g[0][0] - 3600 <= b[0] <= g[-1][0]]
        for t, iid, q, c in g:
            if iid in SALVAGER_IDS:
                paid_salv += c * q
                q_salv += q if iid == SALVAGER_ITEM else 0
                continue
            if iid in MATS:
                continue
            info = items.get(iid)
            st = None
            if info and info[2] == 2 and info[3] == 4:  # gruene Ruestung
                if info[0] not in cache:
                    cache[info[0]] = (de_stats(rules, prices, info[0], True), de_stats(rules, prices, info[0], False))
                st = cache[info[0]]
            if not st or not st[0] or not st[1]:
                n_other += q
                paid_other += c * q
                continue
            mit, ohne = st
            e = mit[1] if salv else ohne[1]
            von = max(0, info[1] - 1) // 5 * 5 + 1
            b = bands.setdefault(von, dict(von=von, bis=von + 4, n=0, bezahlt=0, wert=0.0, preise=collections.Counter()))
            b["n"] += q
            b["bezahlt"] += c * q
            b["wert"] += e * q
            b["preise"][c] += q
            n += q
            paid += c * q
            e_mit += mit[1] * q
            v_mit += mit[2] * q
            e_ohne += ohne[1] * q
            v_ohne += ohne[2] * q
            for m_, k in mit[0].items():
                x_mit[m_] += k * q
            for m_, k in ohne[0].items():
                x_ohne[m_] += k * q
        if not n:  # nur andere Sachen gekauft (z. B. Handwerkszeug): kein Entzauber-Lauf
            continue
        wert = e_mit if salv else e_ohne
        # So viele Salvager braucht der Lauf (15 Minuten Buff je Salvager), zum Preis, der in dem Lauf bezahlt
        # wurde. Mehr gekauft = liegt auf Vorrat; nichts gekauft = einer vom Vorrat.
        einer = paid_salv // q_salv if q_salv else (paid_salv or SALVAGER_KOSTEN)
        kosten = einer * max(1, round(n / ITEMS_PRO_SALVAGER)) if salv else 0
        # TSM speichert Sniper-Kaeufe manchmal doppelt (04.12.: 139g "bezahlt" bei 62g im Beutel).
        # Mehr ausgeben, als man vorher hatte plus was waehrenddessen verkauft wurde, geht nicht.
        # (Nur bei TSM als Quelle. Die Zeiten von ForeverForge sind nach dem Kauf, da passt der Goldstand nicht.)
        g = sorted(g)
        vorher = nachher = None
        verkauft, doppelt = 0, False
        if quelle == "tsm":
            vorher, nachher = _gold_at(gold, g[0][0] - 60), _gold_at(gold, g[-1][0] + 120)
            verkauft = sum(c for t, c in sales if g[0][0] - 60 <= t <= g[-1][0] + 120)
            alles = paid + paid_other + paid_salv
            doppelt = vorher is not None and alles > vorher + verkauft + 20000 + 0.05 * alles  # TSM rundet aufs Gold
        runs.append(dict(start=g[0][0], ende=g[-1][0], n=n, bezahlt=paid, wert=round(wert), quelle=quelle,
                         gold_vorher=vorher, gold_nachher=nachher, verkauft=verkauft, doppelt=doppelt,
                         sd=round(math.sqrt(v_mit if salv else v_ohne)), rabatt=round(1 - paid / wert, 4) if wert else 0,
                         andere=n_other,
                         andere_bezahlt=paid_other, salvager_bezahlt=paid_salv, salvager_kosten=kosten,
                         gewinn=round(wert - paid - kosten), det=None,
                         baender=[dict(b, wert=round(b["wert"]), preise=b["preise"].most_common(3))
                                  for _, b in sorted(bands.items())],
                         _x=(e_mit, v_mit, x_mit, e_ohne, v_ohne, x_ohne)))
    try:
        det = detracker_session(cfg, text) if runs else None
    except Exception:  # noqa: BLE001 - ohne Tracker geht der Lauf-Check trotzdem
        det = None
    if det and runs[-1]["n"]:
        last = runs[-1]
        # Passt die Tracker-Sitzung zu diesem Lauf? Gespeichert nach dem Lauf und etwa so viel entzaubert
        # wie gekauft (ein paar Items koennen noch in der Tasche liegen).
        ok = det["n"] > 0 and det["t"] >= last["ende"] and abs(det["n"] - last["n"]) <= max(3, 0.1 * last["n"])
        info = dict(n=det["n"], gold_start=det["gold_start"], gold_ende=det["gold_ende"], passt=ok)
        if ok:
            f = det["n"] / last["n"]
            e_mit, v_mit, x_mit, e_ohne, v_ohne, x_ohne = last["_x"]
            # Hat der Salvager gewirkt? Er gibt nur Staub und Essenzen extra, und davon deutlich mehr,
            # als Glueck oder Pech ausmachen (~+33 % gegen ~+-5 % bei 200 Items).
            got = sum(k for m_, k in det["mats"].items() if m_ not in SHARDS)
            w_mit = f * sum(k for m_, k in x_mit.items() if m_ not in SHARDS)
            w_ohne = f * sum(k for m_, k in x_ohne.items() if m_ not in SHARDS)
            a = max(0.0, min(1.0, (got - w_ohne) / (w_mit - w_ohne))) if w_mit > w_ohne else 1.0
            an = a >= (SALV_AUS if salv else 1 - SALV_AUS)  # siehe SALV_AUS: nur an oder aus
            b_ = 1.0 if an else 0.0
            erw = f * (e_ohne + b_ * (e_mit - e_ohne))
            sd = math.sqrt(f * (v_ohne + b_ * (v_mit - v_ohne)))
            ist = sum(k * prices[m_][0] * (1 - AH_CUT) for m_, k in det["mats"].items() if m_ in prices)
            x = {m_: f * (x_ohne[m_] + b_ * (x_mit[m_] - x_ohne[m_])) for m_ in set(x_mit) | set(x_ohne)}
            mats = []
            for m_ in set(x) | set(det["mats"]):
                k = det["mats"].get(m_, 0)
                if k or x.get(m_, 0) >= 0.5:
                    mats.append(dict(id=m_, name=MATS.get(m_, (str(m_),))[0], bekommen=k,
                                     erwartet=round(x.get(m_, 0), 1),
                                     wert=round(k * prices[m_][0] * (1 - AH_CUT)) if m_ in prices else None))
            mats.sort(key=lambda r: -(r["wert"] or 0))
            info.update(ist=round(ist), erwartet=round(erw), sd=round(sd), z=round((ist - erw) / sd, 2) if sd else 0,
                        salvager_anteil=round(a * 100), salvager_an=an, salvager_plus=round(f * (e_mit - e_ohne)),
                        mats=mats)
            kosten = (last["salvager_kosten"] or SALVAGER_KOSTEN) if an else 0
            # Noch nicht alles entzaubert: der Rest zaehlt mit dem Schnittwert. Ein paar mehr entzaubert (Items von
            # woanders): anteilig.
            rest = last["n"] - det["n"]
            ist_lauf = ist * min(1.0, last["n"] / det["n"]) + max(0, rest) * last["wert"] / last["n"]
            info.update(rest=rest, ist_lauf=round(ist_lauf))
            last.update(salvager_kosten=kosten, gewinn=round(ist_lauf - last["bezahlt"] - kosten))
        last["det"] = info
    for r in runs:
        r.pop("_x", None)
        r["urteil"] = _urteil(r, salv)
    return runs


# ---------------------------------------------------------------- Addons (Infos aus der CurseForge-App)

ADDONS = [
    dict(slug="foreverforge-auction", name="ForeverForge Auction", ordner="ForeverForge_Auction",
         text="Auktionshaus und Sniper. Hier landen die Targets aus diesem Tool."),
    dict(slug="foreverforge", name="ForeverForge", ordner="ForeverForge",
         text="Grundpaket. ForeverForge Auction läuft nur damit."),
    dict(slug="polestar", name="Polestar (ItemDB)", ordner="Polestar_ItemDB",
         text="Kennt das echte Itemlevel jeder grünen Rüstung. Der Tab „Läufe“ braucht es. Im Spiel darf es ausgeschaltet sein, das Tool liest nur die Dateien."),
    # ersetzt: (alter Ordner, Name). Ist Disenchantry da, wandert der alte Ordner nach Interface\AddOns-Sicherung.
    # datei: Download, falls die CurseForge-App Disenchantry nicht kennt (CurseForge-Datei 10109050).
    dict(slug="disenchantry", name="Disenchantry", ordner="Disenchantry", ersetzt=("DisenchantHelper", "Disenchant Helper"),
         text="Entzaubert die Taschen per Knopf oder Taste. Schützt wertvolle Items (Blacklist, Itemlevel-Grenze). Ersetzt Disenchant Helper: Den räumt das Tool weg, sobald Disenchantry da ist.",
         datei=dict(id=10109050, name="Disenchantry-1.3.6.zip", datum="2026-12-07", groesse=114753,
                    url="https://edge.forgecdn.net/files/10109/50/Disenchantry-1.3.6.zip",
                    sha1="37c5c8a07d8b7c0779af05343ee0233cda5331bf", ordner=["Disenchantry"])),
    dict(slug="disenchant-tracker", name="Disenchant Tracker", ordner="DETracker",
         text="Zählt, was beim Entzaubern rauskommt, und rechnet den Gewinn."),
]
CF_FILE = os.path.join(os.environ.get("APPDATA", ""), "CurseForge", "agent", "GameInstances", "AddonGameInstance.json")
DOWNLOAD_HOSTS = ("https://edge.forgecdn.net/", "https://mediafilez.forgecdn.net/")
MAX_ZIP = 60 * 1024 * 1024


def _norm(p):
    return os.path.normcase(os.path.normpath(p or ""))


def curseforge_addons(cfg):
    """Die Addons der passenden WoW-Installation aus der CurseForge-App: {slug: eintrag}, Stand."""
    if not os.path.exists(CF_FILE):
        return {}, None
    with open(CF_FILE, encoding="utf-8-sig") as f:
        data = json.load(f)
    for inst in data if isinstance(data, list) else []:
        if _norm(inst.get("installPath")) == _norm(cfg.get("curseforge_wow_pfad") or cfg["wow_pfad"]):
            out = {}
            for a in inst.get("installedAddons") or []:
                slug = (a.get("webSiteURL") or "").rstrip("/").rsplit("/", 1)[-1]
                out[slug] = a
            return out, os.path.getmtime(CF_FILE)
    return {}, os.path.getmtime(CF_FILE)


def toc_version(cfg, folder):
    if not cfg.get("wow_pfad"):
        return None
    d = os.path.join(cfg["wow_pfad"], "Interface", "AddOns", folder)
    for toc in sorted(glob.glob(os.path.join(d, "*.toc"))):
        with open(toc, encoding="utf-8", errors="replace") as f:
            m = re.search(r"^## Version:\s*(.+)$", f.read(), re.M)
        if m:
            return m.group(1).strip()
    return "installiert" if os.path.isdir(d) else None


def _file_info(f):
    if not f:
        return None
    sha1 = next((h["value"] for h in f.get("hashes") or [] if h.get("type") == 1), None)
    return dict(id=f.get("id"), name=f.get("fileName"), datum=(f.get("fileDate") or "")[:10], url=f.get("downloadUrl"),
                groesse=f.get("fileLength"), sha1=sha1, ordner=[m.get("foldername") for m in f.get("modules") or []])


def addon_status(cfg):
    cf, stand = curseforge_addons(cfg)
    out = []
    for a in ADDONS:
        e = cf.get(a["slug"]) or {}
        inst, latest = _file_info(e.get("installedFile")), _file_info(e.get("latestFile")) or a.get("datei")
        version = toc_version(cfg, a["ordner"])
        if not version:
            status = "fehlt"
        elif latest and version in (latest["name"] or ""):  # Version im Dateinamen = schon die neueste
            status = "aktuell"
        elif inst and latest:
            status = "aktuell" if inst["id"] == latest["id"] else "update"
        else:
            status = "unbekannt"
        out.append(dict(a, version=version, status=status, neueste=latest, bild=e.get("thumbnailUrl"),
                        seite="https://www.curseforge.com/wow/addons/" + a["slug"]))
    return dict(addons=out, cf_gefunden=bool(cf), cf_stand=stand)


def _to_backup(interface, top, stamp):
    """Addon-Ordner nach Interface\\AddOns-Sicherung schieben. 3 Sicherungen pro Addon bleiben."""
    backup_root = os.path.join(interface, "AddOns-Sicherung")
    os.makedirs(backup_root, exist_ok=True)
    shutil.move(os.path.join(interface, "AddOns", top), os.path.join(backup_root, "%s-%s" % (top, stamp)))
    for old in sorted(glob.glob(os.path.join(backup_root, top + "-2*")))[:-3]:
        shutil.rmtree(old, ignore_errors=True)


def retire_old_addons(cfg):
    """Ersetzte Addons (Disenchant Helper -> Disenchantry) wegraeumen, sobald das neue da ist.
    Der alte Ordner wandert nach Interface\\AddOns-Sicherung. Gibt die Namen der weggeraeumten zurueck."""
    if not os.path.isdir(os.path.join(cfg.get("wow_pfad") or "?", "WTF")):
        return []
    interface, gone = os.path.join(cfg["wow_pfad"], "Interface"), []
    for a in ADDONS:
        old = a.get("ersetzt")
        if old and toc_version(cfg, a["ordner"]) and os.path.isdir(os.path.join(interface, "AddOns", old[0])):
            _to_backup(interface, old[0], time.strftime("%Y%m%d-%H%M%S"))
            gone.append(old[1])
    return gone


def install_zip(cfg, blob, folders):
    """Addon-ZIP in Interface\\AddOns entpacken. Alte Ordner wandern nach Interface\\AddOns-Sicherung."""
    import zipfile
    if not os.path.isdir(os.path.join(cfg.get("wow_pfad") or "?", "WTF")):
        raise RuntimeError("WoW: Forever nicht gefunden - wohin soll das Addon? Erst den WoW-Pfad einstellen.")
    zf = zipfile.ZipFile(io.BytesIO(blob))
    names = [n for n in zf.namelist() if n and not n.endswith("/")]
    tops = {n.replace("\\", "/").split("/", 1)[0] for n in names}
    for n in names:
        parts = n.replace("\\", "/").split("/")
        if n.startswith(("/", "\\")) or ":" in parts[0] or ".." in parts or len(parts) < 2:
            raise RuntimeError("Die ZIP-Datei sieht nicht wie ein WoW-Addon aus (%s)." % n)
    if folders and not tops <= set(folders):
        raise RuntimeError("Unerwartete Ordner in der ZIP-Datei: %s" % ", ".join(sorted(tops - set(folders))))
    interface = os.path.join(cfg["wow_pfad"], "Interface")
    addons = os.path.join(interface, "AddOns")
    os.makedirs(addons, exist_ok=True)
    temp = os.path.join(interface, "_de-sniper-neu-%d" % int(time.time() * 1000))
    os.makedirs(temp)
    try:
        zf.extractall(temp)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        for top in sorted(tops):
            dst = os.path.join(addons, top)
            if os.path.isdir(dst):
                _to_backup(interface, top, stamp)
            shutil.move(os.path.join(temp, top), dst)
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    return sorted(tops)


def install_addon(cfg, slug):
    import hashlib
    import urllib.request
    if not os.path.isdir(os.path.join(cfg.get("wow_pfad") or "?", "WTF")):
        raise RuntimeError("WoW: Forever nicht gefunden - wohin soll das Addon? Erst den WoW-Pfad einstellen.")
    st = {a["slug"]: a for a in addon_status(cfg)["addons"]}
    a = st.get(slug)
    if not a or not a["neueste"] or not a["neueste"]["url"]:
        raise RuntimeError("Keine Download-Info von der CurseForge-App. Bitte über die CurseForge-Seite installieren.")
    f = a["neueste"]
    if not f["url"].startswith(DOWNLOAD_HOSTS):
        raise RuntimeError("Unbekannte Download-Adresse: " + f["url"])
    req = urllib.request.Request(f["url"], headers={"User-Agent": "DE-Sniper/1.0"})
    with urllib.request.urlopen(req, timeout=90) as r:
        blob = r.read(MAX_ZIP + 1)
    if len(blob) > MAX_ZIP:
        raise RuntimeError("Download ist zu groß.")
    if f["sha1"] and hashlib.sha1(blob).hexdigest().lower() != f["sha1"].lower():
        raise RuntimeError("Download beschädigt (Prüfsumme passt nicht). Nichts installiert.")
    tops = install_zip(cfg, blob, f["ordner"])
    return dict(name=a["name"], datei=f["name"], ordner=tops)


# ---------------------------------------------------------------- Einrichtung (erster Start)

ADDON_CHECK = [
    dict(name="TradeSkillMaster", ordner="TradeSkillMaster", slug="tradeskill-master", pflicht=True,
         text="Liefert die Entzaubertabelle und merkt sich deine Verkäufe. Ohne TSM kann das Tool nicht rechnen."),
    dict(name="ForeverForge", ordner="ForeverForge", slug="foreverforge", pflicht=True,
         text="Grundpaket. ForeverForge Auction läuft nur damit."),
    dict(name="ForeverForge Auction", ordner="ForeverForge_Auction", slug="foreverforge-auction", pflicht=True,
         text="Scannt das Auktionshaus und hat den Sniper, in den das Tool die Targets schreibt."),
    dict(name="Polestar (ItemDB)", ordner="Polestar_ItemDB", slug="polestar", pflicht=False,
         text="Kennt das echte Itemlevel jeder grünen Rüstung. Macht die Werte genauer, findet schwache Items "
              "und wird für den Tab „Läufe“ gebraucht. Im Spiel darf es ausgeschaltet sein."),
    dict(name="Disenchantry", ordner="Disenchantry", slug="disenchantry", pflicht=False,
         text="Entzaubert die Taschen per Knopf oder Taste. Schützt wertvolle Items (Blacklist, Itemlevel-Grenze)."),
    dict(name="Disenchant Tracker", ordner="DETracker", slug="disenchant-tracker", pflicht=False,
         text="Zählt, was beim Entzaubern rauskommt. Damit zeigt der Tab „Läufe“, ob du Pech hattest."),
]


def tsm_char_info(cfg):
    """Aus TSM: (Verzauberkunst-Stufe, Arcane Salvager in Taschen/Bank/Post).
    None = TSM weiss es nicht, Stufe 0 = Verzauberkunst nicht gelernt."""
    p = paths(cfg)["tsm_sv"] if cfg.get("account") else ""
    if not p or not os.path.exists(p) or not cfg.get("tsm_spieler"):
        return None, None
    text = read(p)
    pre = r'\["s@%s - [^"@]*@internalData@' % re.escape(cfg["tsm_spieler"])
    ench = None
    m = re.search(pre + r'playerProfessions"\] = \{', text)
    if m:
        c = _close(text, m.end() - 1)
        ench = 0
        for e in _entries(text[m.end():c] if c else ""):
            if re.search(r'\["skillId"\] = %d\b' % ENCHANTING_SKILL, e):
                lv = re.search(r'\["level"\] = (\d+)', e)
                ench = int(lv.group(1)) if lv else 1
    salv = None
    for kind in ("bagQuantity", "bankQuantity", "mailQuantity"):
        m = re.search(pre + kind + r'"\] = \{', text)
        if m:
            c = _close(text, m.end() - 1) or m.end()
            salv = (salv or 0) + sum(int(n) for i, n in re.findall(r'\["i:(\d+)"\] = (\d+)', text[m.end():c])
                                     if int(i) == SALVAGER_ITEM)
    return ench, salv


def setup_checks(cfg):
    """Alles, was die Einrichtung beim ersten Start pruefen kann. Wirft nie - was fehlt, steht als False/None drin."""
    wow_ok = os.path.isdir(os.path.join(cfg.get("wow_pfad") or "?", "WTF", "Account"))
    try:
        status = {a["ordner"]: a for a in addon_status(cfg)["addons"]} if wow_ok else {}
    except Exception:  # noqa: BLE001
        status = {}
    addons = []
    for a in ADDON_CHECK:
        st = status.get(a["ordner"]) or {}
        addons.append(dict(a, da=bool(wow_ok and toc_version(cfg, a["ordner"])),
                           laden=bool(st.get("neueste") and st["neueste"].get("url") and st.get("status") == "fehlt")))
    char_file = paths(cfg)["ff_char"] if cfg.get("account") and cfg.get("charakter_ordner") else ""
    char_ok = bool(char_file and os.path.exists(char_file))
    sniper = None
    if char_ok:
        try:
            sniper = _targets_span(read(char_file)) is not None
        except Exception:  # noqa: BLE001
            sniper = None
    try:
        ench, salv = tsm_char_info(cfg)
    except Exception:  # noqa: BLE001
        ench, salv = None, None
    try:
        tsm_de = bool(load_rules(cfg))
    except Exception:  # noqa: BLE001
        tsm_de = False
    n_preise = n_eigen = stand = 0
    try:
        prices, _ = calc_prices(cfg)
        n_preise, n_eigen = len(prices), sum(1 for v in prices.values() if v[2] in ("verkauft", "tief"))
        stand = max((v[1] for v in prices.values()), default=0)
    except Exception:  # noqa: BLE001
        pass
    try:
        chars = characters(cfg) if cfg.get("account") else []
    except Exception:  # noqa: BLE001
        chars = []
    return dict(wow=wow_ok, wow_pfad=cfg.get("wow_pfad") or "", addons=addons, chars=chars,
                char=cfg.get("charakter_ordner") or "", char_ok=char_ok, sniper=sniper,
                verzauberkunst=ench, salvager=salv, salvager_an=bool(cfg.get("salvager")),
                tsm_de=tsm_de, preise=n_preise, eigene_preise=n_eigen, preise_stand=stand,
                startgold=cfg.get("startgold"), wow_laeuft=wow_running())


# ---------------------------------------------------------------- Zustand fuer die Oberflaeche

def build_state(cfg, full=True):
    st = dict(cfg=cfg, wow=wow_running(), jetzt=int(time.time()), version=VERSION)
    if setup_problem(cfg) and autodetect(cfg):  # "Neu laden" sucht nochmal, z. B. nach dem ersten Einloggen
        save_cfg(cfg)
    problem = setup_problem(cfg)
    if problem:
        st["fehler_titel"], st["fehler"] = problem
        st.update(chars=characters(cfg) if cfg.get("account") else [], im_spiel={}, andere_targets=0,
                  bilanz=[], gold_jetzt=None, laeufe=[])
        return st
    rules, prices, realm = None, {}, ""
    try:
        rules = load_rules(cfg)
        prices, realm = calc_prices(cfg)
        if not prices:
            raise RuntimeError("Im ForeverForge-Preisbuch stehen noch keine Entzauber-Mats. Mit dem Verzauberer "
                               "einloggen, Auktionshaus öffnen, ForeverForge-Scan abwarten, ausloggen.")
    except Exception as e:  # noqa: BLE001 - als Hinweis in der Oberflaeche zeigen
        st["fehler_titel"] = "Noch keine AH-Preise" if rules else "Entzaubertabelle fehlt"
        st["fehler"] = str(e)
        rules = None
    if rules:
        rows = compute(cfg, rules, prices)
        st.update(rows=rows, summe=totals(rows), realm=realm, itemdb=bool(band_ilvls(cfg)))
        st["preise"] = [dict(id=i, name=MATS[i][0], art=MATS[i][1], preis=prices[i][0], t=prices[i][1],
                             quelle=prices[i][2], tief=prices[i][3]) for i in MATS if i in prices]
        st["preise_stand"] = max((v[1] for v in prices.values()), default=0)
        st["budget"] = rows[0]["budget"] if rows else None
        st["ohne_verkaeufe"] = not any(v[2] in ("verkauft", "tief") for v in prices.values())
        sk = skip_ids(cfg)
        st["skip_liste"] = None if sk is None else len(sk)
    if full:
        st["chars"] = characters(cfg)
        try:
            bands, others = current_targets(cfg)
        except Exception:  # noqa: BLE001 - dann eben ohne Vergleich mit dem Spiel
            bands, others = {}, 0
        st.update(im_spiel=bands, andere_targets=others)
        try:
            st["bilanz"], st["gold_jetzt"] = load_ledger(cfg)
        except Exception as e:  # noqa: BLE001
            st["bilanz"], st["gold_jetzt"], st["bilanz_fehler"] = [], None, str(e)
        try:
            st["laeufe"] = run_check(cfg)
        except Exception as e:  # noqa: BLE001 - als Hinweis im Tab Laeufe zeigen
            st["laeufe"], st["laeufe_fehler"] = [], _err_text(e)
    return st


def apply_ui(cfg, data):
    """Werte aus der Oberflaeche uebernehmen (nur bekannte Felder, mit Grenzen)."""
    if "marge_prozent" in data:
        cfg["marge_prozent"] = max(1, min(60, int(data["marge_prozent"])))
    if "mindestgewinn" in data:
        cfg["mindestgewinn"] = max(0, min(5000, int(data["mindestgewinn"] or 0)))
    if "salvager" in data:
        cfg["salvager"] = bool(data["salvager"])
    if "sparziel_gold" in data:
        cfg["sparziel_gold"] = max(0, int(data["sparziel_gold"] or 0))
    if "skip_schwache" in data:
        cfg["skip_schwache"] = bool(data["skip_schwache"])
    if "startgold" in data:
        cfg["startgold"] = max(0, min(100000, int(data["startgold"] or 0)))
    if "einfuehrung" in data:
        cfg["einfuehrung"] = str(data["einfuehrung"])[:20] if data["einfuehrung"] else None
    if isinstance(data.get("baender"), list):
        for b, u in zip(cfg["baender"], data["baender"]):
            b["aktiv"] = bool(u.get("aktiv"))
            b["stueck"] = max(0, min(999, int(u.get("stueck") or 0)))


# ---------------------------------------------------------------- Updates (GitHub-Releases)

def _ver(s):
    """'v1.2.3' -> (1, 2, 3)"""
    return tuple(int(x) for x in re.findall(r"\d+", s or "")[:3])


_update_cache = {}


def check_update(force=False):
    """Neuere Version auf GitHub? dict(version, notes, url, size, digest) oder None.
    Ohne Internet oder bei Fehlern einfach None. Fragt hoechstens alle 30 Minuten."""
    now = time.time()
    if not force and now - _update_cache.get("t", 0) < 1800:
        return _update_cache.get("info")
    import urllib.request
    info = None
    try:
        req = urllib.request.Request("https://api.github.com/repos/%s/releases/latest" % REPO,
                                     headers={"User-Agent": "DE-Sniper/" + VERSION,
                                              "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=8) as r:
            rel = json.loads(r.read(2_000_000))
        tag = rel.get("tag_name") or ""
        a = next((a for a in rel.get("assets") or [] if a.get("name") == UPDATE_ASSET), None)
        if a and _ver(tag) > _ver(VERSION):
            info = dict(version=tag.lstrip("v"), notes=(rel.get("body") or "").strip()[:3000],
                        url=a.get("browser_download_url") or "", size=a.get("size") or 0, digest=a.get("digest") or "")
    except Exception:  # noqa: BLE001 - offline, GitHub-Limit, ...: dann eben kein Hinweis
        info = None
    _update_cache.update(t=now, info=info)
    return info


def install_update():
    """Neueste Version laden, pruefen und die Programmdateien ersetzen. Einstellungen und Python bleiben.
    Die alten Dateien kommen nach update-sicherung/<alte Version>. Gibt die neue Version zurueck."""
    import hashlib
    import urllib.request
    import zipfile
    info = check_update(force=True)
    if not info:
        raise RuntimeError("Kein neueres Update gefunden (oder keine Verbindung zu GitHub).")
    if not info["url"].startswith("https://github.com/%s/releases/download/" % REPO):
        raise RuntimeError("Unbekannte Download-Adresse: " + info["url"])
    req = urllib.request.Request(info["url"], headers={"User-Agent": "DE-Sniper/" + VERSION})
    with urllib.request.urlopen(req, timeout=60) as r:
        blob = r.read(5_000_001)
    if len(blob) > 5_000_000 or (info["size"] and len(blob) != info["size"]):
        raise RuntimeError("Download unvollständig. Nichts geändert.")
    if info["digest"].startswith("sha256:") and hashlib.sha256(blob).hexdigest() != info["digest"][7:].lower():
        raise RuntimeError("Download beschädigt (Prüfsumme passt nicht). Nichts geändert.")
    zf = zipfile.ZipFile(io.BytesIO(blob))
    names = [n for n in zf.namelist() if not n.endswith("/")]
    if not set(names) <= set(UPDATE_FILES) or not {"de_sniper.pyw", "ui.html"} <= set(names):
        raise RuntimeError("Das Update enthält unerwartete Dateien. Nichts geändert.")
    files = {n: zf.read(n) for n in names}
    compile(files["de_sniper.pyw"], "de_sniper.pyw", "exec")  # kaputte Datei gar nicht erst einspielen
    backup = os.path.join(HERE, "update-sicherung", VERSION)
    os.makedirs(backup, exist_ok=True)
    for n in names:
        if os.path.exists(os.path.join(HERE, n)):
            shutil.copy2(os.path.join(HERE, n), os.path.join(backup, n))
    done = []
    try:
        for n, data in files.items():
            tmp = os.path.join(HERE, n + ".neu")
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, os.path.join(HERE, n))
            done.append(n)
    except OSError as e:
        for n in done:  # halbes Update zuruecknehmen
            if os.path.exists(os.path.join(backup, n)):
                shutil.copy2(os.path.join(backup, n), os.path.join(HERE, n))
        raise RuntimeError("Update ließ sich nicht schreiben (%s). Alte Version bleibt." % e)
    return info["version"]


# ---------------------------------------------------------------- Lokaler Server

class App:
    def __init__(self, dev=False):
        self.cfg = load_cfg()
        self.token = secrets.token_urlsafe(18)
        self.last_ping = None
        self.started = time.time()
        self.dev = dev
        self.lock = threading.Lock()
        self.restart = False


def _err_text(e):
    """Meldung fuer die Oberflaeche. Unerwartete Fehler bekommen Funktion und Zeile dazu (fuer Screenshots)."""
    if isinstance(e, RuntimeError):
        return str(e)
    tb = [f for f in traceback.extract_tb(e.__traceback__) if f.filename.endswith("de_sniper.pyw")]
    where = " (%s, Zeile %d, v%s)" % (tb[-1].name, tb[-1].lineno, VERSION) if tb else ""
    return "%s: %s%s" % (type(e).__name__, e, where)


def make_handler(app):
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):  # pythonw hat keine Konsole
            pass

        def _send(self, code, body, ctype="application/json; charset=utf-8"):
            data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _host_ok(self):
            return self.headers.get("Host", "") in ("127.0.0.1:%d" % self.server.server_port,
                                                    "localhost:%d" % self.server.server_port)

        def do_GET(self):
            if not self._host_ok():
                return self._send(403, {"fehler": "host"})
            if self.path.split("?")[0] in ("/", "/index.html"):
                html = read(UI_FILE).replace("__TOKEN__", app.token)
                return self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
            self._send(404, {"fehler": "nicht gefunden"})

        def do_POST(self):
            if not self._host_ok() or self.headers.get("X-Token") != app.token:
                return self._send(403, {"fehler": "nicht erlaubt"})
            n = int(self.headers.get("Content-Length") or 0)
            try:
                data = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return self._send(400, {"fehler": "kaputte Anfrage"})
            route = self.path.split("?")[0]
            app.last_ping = time.time()
            try:
                if route == "/api/update":
                    info = check_update(force=bool(data.get("jetzt"))) if app.cfg.get("update_pruefen", True) else None
                    return self._send(200, {"version": VERSION, "neu": info})
                if route == "/api/update/install":
                    with app.lock:
                        ver = install_update()
                    app.restart = True
                    threading.Thread(target=self.server.shutdown, daemon=True).start()
                    return self._send(200, {"ok": True, "version": ver})
                with app.lock:
                    if route == "/api/ping":
                        return self._send(200, {"ok": True})
                    if route == "/api/state":
                        return self._send(200, build_state(app.cfg))
                    if route == "/api/compute":
                        apply_ui(app.cfg, data)
                        return self._send(200, build_state(app.cfg, full=False))
                    if route == "/api/char":
                        for c in characters(app.cfg):
                            if c["ordner"] == data.get("ordner"):
                                app.cfg.update(charakter_ordner=c["ordner"], tsm_spieler=c["tsm_spieler"],
                                               tsm_realm=c["tsm_realm"] or app.cfg["tsm_realm"])
                                save_cfg(app.cfg)
                        return self._send(200, build_state(app.cfg))
                    if route == "/api/einrichtung":
                        return self._send(200, setup_checks(app.cfg))
                    if route in ("/api/sparziel", "/api/startgold", "/api/einfuehrung", "/api/salvager"):
                        apply_ui(app.cfg, data)
                        save_cfg(app.cfg)
                        return self._send(200, {"ok": True})
                    if route == "/api/write":
                        apply_ui(app.cfg, data)
                        if wow_running() and not data.get("bestaetigt"):
                            return self._send(200, {"frage": "wow"})
                        rules = load_rules(app.cfg)
                        prices, _ = calc_prices(app.cfg)
                        stand = max((v[1] for v in prices.values()), default=0)
                        if time.time() - stand > PRICE_MAX_AGE and not data.get("alt_ok"):
                            return self._send(200, {"frage": "alt", "stand": stand})
                        rows = compute(app.cfg, rules, prices)
                        bak, n = write_targets(app.cfg, rows)
                        skip_neu = skip_weg = 0
                        # ohne lesbare Itemlevel ist unbekannt, was schwach ist: Liste dann nicht anfassen (nicht leeren)
                        if skip_ids(app.cfg) is not None and (band_ilvls(app.cfg) or not app.cfg.get("skip_schwache")):
                            weak = sorted({i for r in rows for i in r.get("schwach_ids") or []})
                            skip_neu, skip_weg = write_skip(app.cfg, weak)
                        save_cfg(app.cfg)
                        st = build_state(app.cfg)
                        st["geschrieben"] = dict(n=n, sicherung=os.path.basename(bak), skip_neu=skip_neu,
                                                 skip_weg=skip_weg)
                        return self._send(200, st)
                    if route == "/api/addons":  # beim Start und im Tab Addons: Ersetztes gleich wegraeumen
                        weg = retire_old_addons(app.cfg)
                        return self._send(200, dict(addon_status(app.cfg), entfernt=weg))
                    if route == "/api/addon/install":
                        res = install_addon(app.cfg, str(data.get("slug")))
                        weg = retire_old_addons(app.cfg)
                        return self._send(200, dict(addon_status(app.cfg), installiert=res, entfernt=weg))
                    if route == "/api/addon/seite":
                        slug = str(data.get("slug"))
                        if any(a["slug"] == slug for a in ADDONS + ADDON_CHECK):
                            webbrowser.open("https://www.curseforge.com/wow/addons/" + slug)
                        return self._send(200, {"ok": True})
                    if route == "/api/quit":
                        threading.Thread(target=self.server.shutdown, daemon=True).start()
                        return self._send(200, {"ok": True})
            except Exception as e:  # noqa: BLE001 - Fehler als Meldung in der Oberflaeche
                return self._send(200, {"fehler": _err_text(e)})
            self._send(404, {"fehler": "nicht gefunden"})
    return H


def find_app_browser():
    """Ein Chromium-Browser fuer ein App-Fenster ohne Adressleiste (Edge, Chrome, Brave, Vivaldi)."""
    cands = []
    try:
        import winreg
        for exe in ("msedge.exe", "chrome.exe", "brave.exe", "vivaldi.exe"):
            for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                try:
                    with winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\\" + exe) as k:
                        cands.append(winreg.QueryValue(k, None))
                except OSError:
                    pass
    except ImportError:
        pass
    pf, pf86, local = os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", ""), os.environ.get("LOCALAPPDATA", "")
    cands += [os.path.join(pf86, r"Microsoft\Edge\Application\msedge.exe"), os.path.join(pf, r"Microsoft\Edge\Application\msedge.exe"),
              os.path.join(pf, r"Google\Chrome\Application\chrome.exe"), os.path.join(local, r"Google\Chrome\Application\chrome.exe"),
              os.path.join(pf, r"BraveSoftware\Brave-Browser\Application\brave.exe")]
    for c in cands:
        if c and os.path.exists(c.strip('"')):
            return c.strip('"')
    return None


def fatal(msg):
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, msg, "Forever DE-Sniper", 0x10)
    except Exception:  # noqa: BLE001
        print(msg)


def serve(dev=False, port=0):
    app = App(dev)
    srv = None
    for _ in range(40 if port else 1):  # nach einem Update: warten, bis der alte Prozess den Port freigibt
        try:
            srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), make_handler(app))
            break
        except OSError:
            time.sleep(0.25)
    if srv is None:  # Port bleibt belegt: neuer Port, neues Fenster
        srv, port = http.server.ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app)), 0
    url = "http://127.0.0.1:%d/" % srv.server_port
    if dev:
        print("DE-Sniper laeuft:", url, flush=True)
    elif port and "--neustart" in sys.argv:
        pass  # das alte Fenster laedt sich selbst neu
    else:
        browser = find_app_browser()
        if browser:
            subprocess.Popen([browser, "--app=" + url, "--window-size=1180,940"],
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            webbrowser.open(url)

        def watchdog():  # Fenster zu -> keine Pings mehr -> Programm beenden
            while True:
                time.sleep(5)
                quiet = time.time() - (app.last_ping or app.started)
                if quiet > (90 if app.last_ping is None else 25):
                    srv.shutdown()
                    return
        threading.Thread(target=watchdog, daemon=True).start()
    srv.serve_forever()
    srv.server_close()
    if app.restart:  # Update eingespielt: neue Version auf demselben Port starten
        args = [sys.executable, os.path.abspath(__file__), "--port", str(srv.server_port), "--neustart"]
        if dev:
            args.append("--dev")
        subprocess.Popen(args, cwd=HERE, close_fds=True,
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) |
                         getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))


def make_shortcut():
    """Desktop-Verknüpfung "DE-Sniper" mit eigenem Icon; startet über pythonw, also ohne Konsolenfenster."""
    exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(exe):
        exe = sys.executable
    env = dict(os.environ, DS_EXE=exe, DS_SCRIPT=os.path.abspath(__file__), DS_DIR=HERE,
               DS_ICON=os.path.join(HERE, "de_sniper.ico"))
    ps = ("$d=[Environment]::GetFolderPath('Desktop'); $p=Join-Path $d 'DE-Sniper.lnk';"
          "$l=(New-Object -ComObject WScript.Shell).CreateShortcut($p);"
          "$l.TargetPath=$env:DS_EXE; $l.Arguments='\"'+$env:DS_SCRIPT+'\"'; $l.WorkingDirectory=$env:DS_DIR;"
          "if (Test-Path -LiteralPath $env:DS_ICON) { $l.IconLocation=$env:DS_ICON+',0' };"
          "$l.Description='Forever DE-Sniper'; $l.Save(); Write-Output $p")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], env=env,
                       capture_output=True, stdin=subprocess.DEVNULL, encoding="oem", errors="replace")
    if r.returncode != 0 or not r.stdout.strip():
        raise RuntimeError("Verknüpfung ging nicht: " + (r.stderr.strip() or "unbekannter Fehler"))
    return r.stdout.strip()


def selftest():
    cfg = load_cfg()
    st = build_state(cfg)
    if st.get("fehler"):
        print("FEHLER:", st.get("fehler_titel", ""), "-", st["fehler"])
        print("Einstellungen:", {k: cfg[k] for k in ("wow_pfad", "account", "charakter_ordner", "tsm_spieler", "tsm_realm")})
        return
    print("Realm:", st["realm"], "| Mat-Preise:", len(st["preise"]), "| Charaktere:", [c["ordner"] for c in st["chars"]])
    for r in st["rows"]:
        print(f"{r['von']}-{r['bis']}: Wert {r['wert']}, Max {r['max']}, Gewinn {r['gewinn']}, {r['stueck']} Stk, "
              f"{'an' if r['aktiv'] else 'aus'}")
    print("Summe:", st["summe"], "| im Spiel:", st["im_spiel"], "| andere Targets:", st["andere_targets"])
    print("Bilanz-Tage:", len(st["bilanz"]), "| Gold jetzt:", st["gold_jetzt"])


if __name__ == "__main__":
    if "--selbsttest" in sys.argv:
        selftest()
    elif "--verknuepfung" in sys.argv:
        try:
            print("Verknüpfung angelegt:", make_shortcut())
        except Exception as e:  # noqa: BLE001
            print(e)
            sys.exit(1)
    else:
        try:
            port = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 0
            serve(dev="--dev" in sys.argv, port=port)
        except Exception as e:  # noqa: BLE001
            fatal("DE-Sniper konnte nicht starten:\n\n%s" % e)
