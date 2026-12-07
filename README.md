# Forever DE-Sniper

Für **WoW: Forever**. Rechnet die Sniper-Targets von *ForeverForge Auction* für grüne Rüstung zum Entzaubern am Arcane Salvager aus und trägt sie ein. Dazu ein Lauf-Check (was hat der letzte Lauf gebracht, Pech beim Entzaubern oder zu teuer eingekauft?) und eine Bilanz aus deinem echten Goldstand (TradeSkillMaster).

## Download

**[DE-Sniper.zip (neueste Version)](https://github.com/inf1nit3/forever-de-sniper/releases/latest/download/DE-Sniper.zip)**

1. ZIP komplett entpacken, z. B. nach `Dokumente\DE-Sniper`.
2. `Verknuepfung-anlegen.bat` doppelklicken → „DE-Sniper“ liegt auf dem Desktop.
3. Im Spiel: TradeSkillMaster, ForeverForge und ForeverForge Auction. Mit dem Verzauberer das Auktionshaus öffnen, Scan abwarten, ausloggen.
4. DE-Sniper starten. Die Einrichtung prüft Schritt für Schritt, ob alles bereit ist, danach zeigt eine Tour mit Pfeilen, was wo ist.
5. „In ForeverForge schreiben“.
6. Nach dem Lauf: Tab „Läufe“ zeigt, was er gebracht hat und woran es lag.

Python ist dabei, installieren musst du nichts. Updates kommen danach über den Knopf oben rechts im Tool.
Alles Weitere: [LIESMICH.txt](LIESMICH.txt).

## Was es macht – und was nicht

- Liest nur Dateien aus dem WoW-Ordner (ForeverForge-Preisbuch, TSM-Entzaubertabelle, TSM-Buchhaltung, Polestar-Itemdaten, Disenchant Tracker).
- Schreibt nur die Level-Bänder in den ForeverForge-Sniper (und schwache Items auf dessen Skip-Liste), mit Sicherung und Kontrolle nach dem Schreiben. Nur bei ausgeloggtem Charakter.
- Steuert das Spiel nicht und kauft nichts. Gekauft wird weiter von dir im Spiel.
- Keine KI, kein Konto, keine Daten nach außen. Online nur für die Update-Prüfung (GitHub) und Addon-Downloads auf Knopfdruck.

## Wie die Max-Preise entstehen

- Mat-Preis = Schnitt deiner eigenen Verkäufe der letzten 7 Tage (neuere zählen mehr), höchstens der Tiefstpreis im AH. Ohne eigene Verkäufe: Tiefstpreis − 10 %.
- Wert pro Band = Durchschnitt aller grünen Rüstungen im Band (Entzaubertabelle von TSM, +50 % Extra-Staub/Essenz am Salvager, −5 % AH-Gebühr).
- Max-Preis = Wert − 8 % (Sicherheitsabstand), aber mindestens Wert − 3s (Mindestgewinn pro Item). Was mehr abzieht, gilt: Billige Bänder brauchen den festen Mindestgewinn, teure den Prozent-Abstand.
- Ab 5s auf volle Silber gerundet (Verkäufer stellen oft genau 11s oder 10.99s ein).
- Startgold reicht nicht für alle Bänder? Dann bekommen zuerst die Bänder ihre volle Menge, die am meisten pro Gold bringen (meist die billigen).

## Tipps aus echten Läufen

- Ein Salvager-Buff (15 Minuten) reicht für 230 Items und mehr. Ohne Buff bringt ein Item ~3s weniger, mehr als der Gewinn: zügig entzaubern, bei deutlich mehr Items einen zweiten Salvager setzen.
- Level 21–30 brachten 17–22 % aufs eingesetzte Gold, Level 36–50 nur 7–11 %.
- Mindestgewinn 3s statt 2s: Level 21–25 dann 12s statt 13s Max. Mit 12s im Schnitt 21 % unter Wert gekauft, mit 13s nur 15 %, und die 150 Stück wurden trotzdem voll.
- Nicht zu oft laufen: Billige Angebote müssen sich erst sammeln (Tab „Läufe“, „Ø unter Wert“ unter 10 % = zu oft).
- Nach dem Entzaubern `/reload` und im Tool „Neu laden“: Der Disenchant Tracker merkt sich nur die letzte Sitzung.
- Erst die Post abholen: TradeSkillMaster bucht Verkäufe erst danach.

## Release bauen (für Entwickler)

```
python release.py
gh release create vX.Y.Z dist/DE-Sniper.zip dist/DE-Sniper-update.zip --notes "..."
```

`VERSION` in `de_sniper.pyw` muss zum Tag passen. Der Ordner `python/` (python-3.14.x-embed-amd64 von python.org) ist nicht im Repo, nur in der Release-ZIP.
