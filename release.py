"""Baut die zwei Release-Dateien in dist/ und prueft sie.

  DE-Sniper.zip         komplett mit Python (fuer neue Nutzer)
  DE-Sniper-update.zip  nur die Programmdateien (laedt der eingebaute Updater)

Aufruf: python release.py            (braucht den Ordner python/ mit dem eingebetteten Python)
Danach: gh release create vX.Y.Z dist/DE-Sniper.zip dist/DE-Sniper-update.zip --notes "..."
Die Version steht in de_sniper.pyw (VERSION) und muss zum Tag passen.
"""
import os
import re
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
APP = ["de_sniper.pyw", "ui.html", "LIESMICH.txt", "Start.bat", "Verknuepfung-anlegen.bat", "de_sniper.ico"]
# Was nie in einer Release-Datei landen darf (eigene Namen/Pfade hier ergaenzen, Kleinschreibung egal)
VERBOTEN = [s.lower() for s in os.environ.get("DE_SNIPER_VERBOTEN", "").split(";") if s]
KEINE_DATEI = ("einstellungen.json", ".bak", "update-sicherung/")  # solche Dateien nie mitpacken


def main():
    version = re.search(r'^VERSION = "([^"]+)"', open(os.path.join(HERE, "de_sniper.pyw"), encoding="utf-8").read(), re.M).group(1)
    py = os.path.join(HERE, "python")
    if not os.path.isfile(os.path.join(py, "pythonw.exe")):
        sys.exit("Ordner python/ fehlt (python-3.14.x-embed-amd64 von python.org entpacken).")
    dist = os.path.join(HERE, "dist")
    os.makedirs(dist, exist_ok=True)
    full, upd = os.path.join(dist, "DE-Sniper.zip"), os.path.join(dist, "DE-Sniper-update.zip")
    with zipfile.ZipFile(full, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in APP:
            z.write(os.path.join(HERE, f), "DE-Sniper/" + f)
        for root, _, files in os.walk(py):
            for f in sorted(files):
                p = os.path.join(root, f)
                z.write(p, "DE-Sniper/" + os.path.relpath(p, HERE).replace("\\", "/"))
    with zipfile.ZipFile(upd, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in APP:
            z.write(os.path.join(HERE, f), f)
    hits = []
    for zp in (full, upd):
        with zipfile.ZipFile(zp) as z:
            assert z.testzip() is None
            for n in z.namelist():
                if any(k in n for k in KEINE_DATEI):
                    hits.append((os.path.basename(zp), n, "Datei gehoert nicht in die ZIP"))
                data = (n + "\n").encode() + z.read(n)
                for v in VERBOTEN:
                    if v.encode() in data.lower():
                        hits.append((os.path.basename(zp), n, v))
    if hits:
        for h in hits:
            print("PERSOENLICH:", *h)
        sys.exit("Nicht veroeffentlichen.")
    for zp in (full, upd):
        print("%-22s %6.1f MB" % (os.path.basename(zp), os.path.getsize(zp) / 1e6))
    print("Version %s ok. Tag: v%s" % (version, version))


if __name__ == "__main__":
    main()
