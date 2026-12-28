# Pixoo Pixel

Eigene Home-Assistant-Integration für das Divoom Pixoo 64. Zeigt die Seiten aus `custom_templates/pixoo.jinja` im Wechsel, mit Animation.

## Einbauen
1. Im Marketplace (früher HACS) `https://github.com/xYzMeRLiNxYz/Pixoo-Pixel` als eigenes Repository hinzufügen, Kategorie Integration, und herunterladen.
2. Die Seiten als `/config/custom_templates/pixoo.jinja` anlegen. Sie gehören nicht zu diesem Paket, ohne sie startet die Integration nicht.
3. Home Assistant neu starten.
4. Einstellungen > Geräte & Dienste > Integration hinzufügen > „Pixoo Pixel“, IP-Adresse eingeben.

Der Schalter **Rundlauf** ist beim ersten Mal aus. So stört die neue Integration eine alte nicht.

## Umsteigen
Erst die alte Integration deaktivieren, dann den Rundlauf einschalten.

## Zurück
Rundlauf ausschalten (oder Pixoo Pixel deaktivieren) und die alte Integration wieder aktivieren.

## Aktionen
- `pixoo_pixel.seite_zeigen`: Seite einblenden (seite, dauer, vorrang)
- `pixoo_pixel.bild_zeigen`: eigenes Bild einblenden (komponenten, dauer, vorrang)
- `pixoo_pixel.summer`: piepsen
- `pixoo_pixel.naechste_seite`: weiterblättern

Höherer Vorrang gewinnt. Weniger Wichtiges wartet höchstens 2 Minuten und kommt danach.

## Animation
Das Pixoo holt sich die Animation bei Home Assistant ab, dafür muss es den Port von Home Assistant (normal 8123) erreichen. Klappt das nicht, erscheint ein Standbild und ein Hinweis im Protokoll.

Hat eine Seite Listen mit mehr als 12 Einträgen (Laufschrift), bekommt die Animation entsprechend mehr Bilder, höchstens 240.

## Nach einem Neustart des Pixoo
Helligkeit und An/Aus werden wieder so eingestellt wie vorher. Ist das Pixoo weg, wird alle 5 Sekunden nachgesehen.

## Verbindung
Verpasst das Pixoo eine einzelne Antwort, passiert nichts. Erst nach zwei verpassten Antworten hintereinander gilt es als weg.

## Update
Im Marketplace aktualisieren, Home Assistant neu starten. Einstellungen bleiben.

## Herkunft
Bitmap-Schriften und BDF-Leser stammen aus divoom_pixoo von gickowtf (MIT). Pixelify Sans und Tiny5 stehen unter der SIL Open Font License. Texte in `schrift/lizenzen`.

## Fehlersuche
Bei der Integration unter ⋮ „Diagnose herunterladen“. Drin steht für jede Seite, ob sie an ist und ob ihre Vorlage einen Fehler hat. IP-Adresse und Inhalte fehlen absichtlich.

## Lizenz
MIT, siehe `LICENSE`. Für die Schriften und den BDF-Leser gelten die Lizenzen unter „Herkunft“.
