# Änderungen

## 1.16.0
- New option “Access key”: protects the direct port for the Android app. Browser and Android app ask for it once, the sidebar never needs it. Without a key everything stays as before. The integration needs version 0.2.0 / Neue Option „Zugangsschlüssel“: schützt den direkten Port für die Android-App. Browser und Android-App fragen einmal danach, die Seitenleiste nie. Ohne Schlüssel bleibt alles wie bisher. Die Integration braucht Version 0.2.0
- Android app 0.4.0: “findable” also works with an access key; please install it again from the view “Measure” / Android-App 0.4.0: „findbar“ funktioniert auch mit Zugangsschlüssel; bitte in der Ansicht „Messen“ neu herunterladen

## 1.15.0
- New view “Zigbee/Thread”: reads your Zigbee networks (Zigbee2MQTT, ZHA) and Thread networks from Home Assistant and shows on the plan who is connected to whom and how good the route is. With hints on weak devices, bottlenecks and separate Thread networks, a channel plan together with your WiFi, and a suggested place for an additional router. ZHA has not been tested on a real installation yet / Neue Ansicht „Zigbee/Thread“: liest Zigbee-Netze (Zigbee2MQTT, ZHA) und Thread-Netze aus Home Assistant und zeigt auf dem Plan, wer an wem hängt und wie gut der Weg ist. Mit Hinweisen auf schwache Geräte, Engstellen und getrennte Thread-Netze, einem Kanalplan zusammen mit dem WLAN und einem Vorschlag für einen zusätzlichen Router. ZHA ist noch an keiner echten Anlage geprüft
- The networks are only read when you press the button. For this the app asks Zigbee2MQTT for its network map; it changes no settings / Abgefragt wird nur auf Knopfdruck. Dafür bittet die App Zigbee2MQTT um die Netzkarte; Einstellungen ändert sie nicht

## 1.14.0
- The whole user interface is now available in English, and the Android app (0.3.0) follows the language of the phone / Die gesamte Oberfläche gibt es jetzt auf Englisch, und die Android-App (0.3.0) folgt der Sprache des Handys
- Rooms: narrow rooms such as a toilet, storeroom or corridor are recognised as rooms of their own / Räume: Schmale Räume wie WC, Abstellraum oder Gang werden als eigene Räume erkannt
- Fixed: after switching views quickly, the side panel could show the content of the previous view / Behoben: Nach schnellem Wechsel der Ansicht konnte links noch der Inhalt der vorigen stehen

## 1.13.0
- 6 GHz: map, coverage, simulation and recommendation for access points that transmit on 6 GHz (from the measurement run, or ticked for your own access points). Estimated from the 5 GHz model until you measure with the phone / 6 GHz: Karte, Abdeckung, Simulation und Empfehlung für Zugangspunkte mit 6 GHz (laut Messlauf oder bei eigenen Zugangspunkten angehakt). Abgeschätzt aus dem 5-GHz-Modell, bis Messpunkte vom Handy vorliegen

## 1.12.0
- More recommendations: channels that overlap (2.4 GHz outside 1, 6, 11), 40 MHz on 2.4 GHz, wired access points sharing a channel or 80 MHz block, unusually high noise. Repeaters connected by Wi-Fi must share the channel of the router and are not criticised / Mehr Empfehlungen: überlappende Kanäle (2,4 GHz außerhalb 1, 6, 11), 40 MHz auf 2,4 GHz, per LAN angebundene Zugangspunkte auf demselben Kanal oder 80-MHz-Block, ungewöhnlich hohes Rauschen. Per WLAN angebundene Repeater müssen den Kanal des Routers teilen und werden nicht bemängelt
- Roaming: from three Shellys stuck on a weaker access point, one summary with a suggestion for the roaming threshold. The app does not change anything on the devices / Roaming: Ab drei Shellys an einem schwächeren Zugangspunkt eine Zusammenfassung mit Vorschlag zur Roaming-Schwelle. Die App stellt an den Geräten nichts um
- Hint per floor when 2.4 GHz covers the floor but 5 GHz does not / Hinweis je Stockwerk, wenn 2,4 GHz reicht, 5 GHz aber nicht

## 1.11.0
- Simulation and recommendation per band: with 5 GHz selected, moving, switching off or adding access points is calculated with the 5 GHz model, and the recommendation optimises for 5 GHz. Repeaters still need a good 2.4 GHz link to the FRITZ!Box / Simulation und Empfehlung je Band: Bei gewähltem 5 GHz rechnet das Verschieben, Abschalten oder Ergänzen von Zugangspunkten mit dem 5-GHz-Modell, und die Empfehlung optimiert auf 5 GHz. Repeater brauchen weiter eine gute 2,4-GHz-Verbindung zur FRITZ!Box

## 1.10.0
- Plan labels: measured values of points and devices are placed where there is room, never on top of each other or cut off at the edge, also on the phone / Beschriftungen im Plan: Messwerte von Punkten und Geräten stehen dort, wo Platz ist, nie übereinander oder abgeschnitten am Rand, auch am Handy
- Coverage: the result comes first, with a bar for the house area by quality; house overview and devices before simulation and recommendation; number of devices with a weak signal / Auswertung: Das Ergebnis steht oben, mit Balken der Hausfläche nach Güte; Haus und Geräte vor Simulation und Empfehlung; Zahl der Geräte mit schwachem Signal
- Hints: closing a hint hides only that one; “Show hint” in the status bar brings it back / Hinweise: Wegklicken verbirgt nur diesen einen; „Hinweis zeigen“ in der Statusleiste holt ihn zurück

## 1.9.1
- Example house in English: the placed devices (TV, printer, kitchen speaker, laptop) now carry English names too / Beispielhaus auf Englisch: Auch die platzierten Geräte tragen jetzt englische Namen
- Example house: “Measure here” stays off on the phone, since the example has fixed measuring points; before, it ended in an error / Beispielhaus: „Hier messen“ bleibt am Handy aus, weil das Beispiel feste Messpunkte hat; vorher endete es mit einer Fehlermeldung
- Automatic walkthrough of the user interface with the example house in the public tests / Automatischer Rundgang durch die Oberfläche mit dem Beispielhaus in den öffentlichen Tests

## 1.9.0
- Accessibility: stronger contrast in all themes, visible keyboard focus, operation by keyboard and screen reader, ratings shown by shape and text, not by colour alone, reduced motion respected / Zugänglichkeit: stärkere Kontraste in allen Darstellungen, sichtbarer Fokus, Bedienung mit Tastatur und Bildschirmleser, Bewertungen auch über Form und Text statt nur Farbe, weniger Bewegung, wenn gewünscht
- Coverage, simulation, measuring and alignment laid out more clearly / Auswertung, Simulation, Messen und Ausrichten übersichtlicher
- Every view without data says in one sentence what to do, with a button; clearer error messages / Jede Ansicht ohne Daten sagt in einem Satz, was zu tun ist, mit Knopf; verständlichere Fehlermeldungen

## 1.8.0
- Languages: English and German. The app follows the language of your Home Assistant profile or browser, or the choice in the menu at the top right. Messages, hints and the example house are already translated; the rest of the user interface follows / Sprachen: Englisch und Deutsch. Die App folgt der Sprache des Profils in Home Assistant oder des Browsers, oder der Wahl im Menü oben rechts. Meldungen, Hinweise und das Beispielhaus sind schon übersetzt, die übrige Oberfläche folgt

## 1.7.0
- Phone and tablet: plan on top, tools below; hints and messages no longer cover the plan or buttons and close with a tap; larger touch targets; buttons for everything that needed a key or the mouse before / Handy und Tablet: Plan oben, Werkzeuge darunter; Hinweise und Meldungen verdecken nichts mehr und schließen per Tippen; größere Ziele für den Finger; Knöpfe für alles, was vorher eine Taste oder die Maus brauchte
- Start page without a project: two clear choices, upload your plan or load the example house / Startseite ohne Projekt: zwei klare Wege, eigenen Plan hochladen oder Beispielhaus laden
- Logo without German subtitle / Logo ohne deutschen Untertitel

## 1.6.0
- Find a device: the list of rooms comes first, with a bar per room; the most likely room stands out, a click on a room in the plan selects it / Gerät suchen: Die Raumliste steht oben, mit Balken je Raum; der wahrscheinlichste Raum hebt sich ab, ein Klick auf einen Raum im Plan wählt ihn
- Rooms tool: neighbouring rooms in different colours, names placed off the walls, origin of each name (own, Home Assistant, automatic), hint on how to split rooms / Werkzeug „Räume“: Nachbarräume in verschiedenen Farben, Namen nicht auf Wänden, Herkunft jedes Namens, Hinweis zum Trennen von Räumen
- Found locations: clearer hit column and room hit rate / Fundorte: verständliche Spalte „Treffer“ und Trefferquote der Räume
- New icon and logo / Neues Symbol und Logo

## 1.5.0
- New name: **WiFi Survey** (before: WLAN-Ausleuchtung). Documentation in English and German. / Neuer Name: **WiFi Survey** (vorher WLAN-Ausleuchtung), Doku auf Englisch und Deutsch
- Preparation for publishing in Home Assistant (public app repository with prebuilt images) / Vorbereitung der Veröffentlichung (öffentliches App-Repository mit vorgebauten Abbildern)

## 1.4.0
- Beispielhaus: In einem leeren Projekt lädt „Start“ ein erzeugtes Haus mit zwei Stockwerken, Router, Repeater, Messpunkten, benannten Räumen und Geräten zum Suchen. So lässt sich die App ohne eigenen Plan und ohne FRITZ!Box ausprobieren. Im Beispiel sind Messlauf und Messen aus; „Beispiel beenden“ leert das Projekt wieder

## 1.3.1
- Räume: Stehen Geräte eines Bereichs in zwei Räumen, heißt der zweite z. B. „Büro 2“

## 1.3.0
- Suchen nach Räumen: Die Suche nennt die wahrscheinlichsten Räume der Reihe nach („Wo zuerst nachsehen“) und zeichnet sie im Plan ein. In der Kreuzprobe mit einem echten Haus lag der richtige Raum mit dem Scan der App in 8 von 10 Fällen unter den ersten zwei
- Räume erkennt die App aus den Wänden (Türöffnungen bis 1,2 m gelten als zu). Namen kommen aus den Bereichen der Geräte in Home Assistant; im Editor (Werkzeug „Räume“, Taste R) lassen sie sich ändern
- „findbar“: Hat sich das Signal an der FRITZ!Box seit der Meldung des Handys deutlich geändert, gilt die Meldung als überholt; die Suche sagt das und rechnet mit dem Wert der FRITZ!Box
- Fundorte merken sich, auf welchem Platz ihr Raum in der Liste stand

## 1.2.1
- Editor: Die Werkzeug-Knöpfe passen wieder vollständig in die Seitenleiste (rechte Spalte war abgeschnitten)
- Dunkel-Modus auf iPhone und iPad (Safari): Der Plan liegt jetzt auch dort auf gedämpftem Papier statt grellweiß; Farben im Plan sind für ältere Safari-Versionen zusätzlich abgesichert

## 1.2.0
- Darstellungen: oben rechts zwischen Automatisch, Hell, Dunkel und Classic (bisheriges Aussehen) wählen. Hell und Dunkel sind an Home Assistant angelehnt; Automatisch folgt in der Seitenleiste von Home Assistant dessen Modus, sonst dem System. Im Dunkel-Modus liegt der Plan auf gedämpftem Papier
- Bedienung: Beschriftungen der Zugangspunkte überlappen nicht mehr; in der Auswertung stehen Karte und Hinweise vor Simulation und Empfehlung; kompaktere Seitenleiste im Editor mit Symbolen; Geräte-Namen im Plan ausblendbar; Griffe der Wandenden nur bei Einzelauswahl; auf dem Handy größere Knöpfe, kürzere Hinweise und der aktive Reiter bleibt sichtbar; in der 3D-Suche „Drehung zurücksetzen“
- Messen: 0 dBm aus älteren Rundgängen (Platzhalter von Android) erscheint nicht mehr als stärkster Wert eines Messpunkts

## 1.1.0
- Wanderkennung für weitere Zeichenstile: hellgrau gefüllte Wände mit dünnem Rand (Exposés) und Wände nur als Umrisslinien (CAD-Pläne); Auswahl „Wände im Plan“ im Editor, falls die Automatik danebenliegt

## 1.0.0
- Neue Ansicht „Start“: geführter Ablauf vom Plan bis zur Auswertung, mit dem Stand des Projekts je Schritt; der nächste offene Schritt führt direkt an die richtige Stelle. Ohne Plan öffnet die App dort

## 0.9.0
- 5 GHz mit eigenem Modell (Wände, Decken, Zugangspunkte getrennt geeicht): In der Auswertung unter „Karte“ zwischen 2,4 und 5 GHz wählen; Karte, Abdeckung und Tabelle „Haus“ folgen dem Band
- Suchen: Werte auf 5 GHz nutzen das 5-GHz-Modell; der Suchbereich mit dem Scan des Handys ist ehrlicher (Mindest-Unsicherheit 8 statt 6 dB, aus einer Kreuzprobe mit 40 Messpunkten)

## 0.8.0
- Messen ohne FRITZ!Box: In der Ansicht „Messen“ die Netze aus dem Scan des Handys eigenen Routern und Repeatern zuordnen; Messpunkte zählen dann auch für sie

## 0.7.0
- Planung ohne Messlauf: Router, Repeater, Zugangspunkte per LAN und sonstige Geräte als eigene Geräte platzieren (Werkzeug „Geräte“), umbenennen und die Art ändern. Auswertung, Simulation und Empfehlung rechnen ohne Messlauf mit Startwerten

## 0.6.0
- Auswertung: Anbindung der Repeater per WLAN aus der Mesh-Liste (Signal je Band in beide Richtungen) und die Einschätzung von FRITZ!OS zum Platz („zu nah“, „in Ordnung“, „zu weit weg“), mit Hinweisen. Erscheint nach „Neu messen“
- Simulation und Empfehlung: Die Anbindung eines verschobenen Repeaters rechnet vom gemessenen Signal aus statt nur mit dem Modell

## 0.5.0
- Hausfläche je Stockwerk im Editor (Werkzeug „Hausfläche“, Taste H): Vorschlag der Automatik übernehmen, neu zeichnen oder vom ausgerichteten Stockwerk übernehmen; Ecken ziehen, einfügen, löschen. Abdeckung und Suche rechnen mit dieser Fläche
- Karten reichen bis zu Messpunkten, Fundorten und Umriss, auch wenn dort keine Wände gezeichnet sind

## 0.4.1
- „findbar“: Der Server verwarf Scan-Ergebnisse, die älter als eine Minute waren. Im Hintergrund nutzt die App aber vorhandene Ergebnisse aus der Ruhephase; übrig blieb oft nur der verbundene Zugangspunkt. Jetzt gelten bis zu 35 Minuten
- Suchen: Ein Scan zählt erst ab zwei Zugangspunkten; die Ansicht zeigt, welche Zugangspunkte das Handy gemeldet hat

## 0.4.0
- Hintergrundmodus „findbar“ für die Android-App (Version 0.2.0): Das ruhende Handy meldet einen WLAN-Scan; die Suche rechnet dann mit allen Zugangspunkten statt mit einem
- Fundort nach einer Suche mit Scan: Der Scan zählt dort als vollständiger Messpunkt

## 0.3.1
- Messpunkte: Platzhalter-Werte aus dem Scan von Android (0 dBm) werden verworfen; sie verdrängten echte Werte und verzerrten das Modell
- Hausfläche: Fehlen Außenwände, reicht die geschätzte Fläche bis zu Messpunkten und Fundorten; um jeden Messpunkt und Fundort zählt 1 m als innen
- Suchen: Unsicherheit mindestens 8 dB (Kreuzprobe mit Fundorten und Shellys)

## 0.3.0
- Gerät im Haus suchen: Wahrscheinlichkeit über alle Stockwerke aus dem Signal an seinem Zugangspunkt, Haus in 3D; gemeldete Fundorte eichen das Modell
- Modell: Abgleich für die Sicht der FRITZ!Box und 5-GHz-Abschlag

## 0.2.0
- Erste Fassung als Home-Assistant-App: Oberfläche über Ingress in der Seitenleiste, Zugang zu Home Assistant über den Supervisor, FRITZ!Box-Zugang in der Konfiguration
- Projekt exportieren und importieren (ZIP)
- Direktzugriff für die Android-App über einen freigebbaren Port
