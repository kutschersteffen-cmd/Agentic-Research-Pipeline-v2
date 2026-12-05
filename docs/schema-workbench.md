# Schema Workbench

Der Schema Workbench verwaltet die Felddefinitionen, die R&D Lab und Argus verwenden. Für eine ratifizierte Taxonomie erzeugt ARP die Startfelder pro Aktivität. Analysten prüfen und bearbeiten diese Felder in der Taxonomie-Bibliothek. Argus verwendet denselben Feldeditor für eigene Extraktionsschemata.

## Ein Feld definieren

| Einstellung | Zweck |
|---|---|
| Bedeutung, Datentyp und Einheit | Legen fest, welcher Wert gemeint ist und wie er dargestellt wird. |
| Extraktionsanweisung und Suchbegriffe | Beschreiben zulässige Belege sowie Formulierungen, die in Berichten auf das Feld hinweisen. |
| Dokumenttypen, Abschnitte und Fallback | Bestimmen, wo Argus zuerst sucht und ob die Suche bei fehlenden bevorzugten Quellen ausgeweitet werden darf. |
| Prüfregeln und Beleg | Werte und Zitate durchlaufen die vorhandenen Typ-, Plausibilitäts- und Quellenprüfungen. |

Ein Beispiel für **Energy Value Chain & Electrification** ist der Anteil des Konzernumsatzes aus Ladetechnik für Elektrofahrzeuge. Der Nenner ist der Konzernumsatz derselben Periode. Die bevorzugte Quelle ist der 10-K und dort die Segmentberichterstattung. „EV charging revenue“ und „charging equipment sales“ sind Suchbegriffe. Die Definition verlangt einen ausdrücklich ausgewiesenen Anteil mit Beleg. Eine Beteiligung am Geschäft und ein offengelegter Umsatzanteil sind getrennte Befunde.

## Vom Entwurf zum Lauf

1. In der Taxonomie-Bibliothek die ratifizierte Version öffnen und den **Schema Workbench** aufrufen. Das Feld auswählen, Bedeutung, Suchbegriffe und Quellen bearbeiten und als neue Revision speichern.
2. Mit **Try in Argus** einen Extraktionsentwurf mit dieser Schema-Version öffnen und an einer Firma testen. Ein Approver kann anschließend die Version freigeben. Die bereits freigegebene Revision bleibt im Theme Builder verfügbar, während die neue bearbeitet wird.
3. R&D Lab speichert die genaue Schema-ID und Version beim Start. Der Funnel nimmt die Suchbegriffe und Feldnamen aus den Feldern der jeweiligen Aktivität dieser Version. Die Taxonomie liefert die Aktivitätsdefinitionen.
4. Die gewünschten Firmen aus der Ergebnisansicht als Universum speichern und über **Argus →** weitergeben. Argus übernimmt die freigegebene Schema-Referenz des Quelllaufs. In Argus kann der Analyst die Quellen für die Firmen prüfen und den Extraktionslauf starten.
5. Argus verwendet die Feldvorgaben für die Suche in Dokumenten und Abschnitten. Der Lauf speichert den genauen Schema-Stand. Quellbelege bleiben mit ihren Dokument- und Textpositionen nachvollziehbar.

Die Modellwahl gehört zum Such- und Laufprofil. Das gemeinsame Profil verwendet Volltext und MiniLM für die erste Suche und kann BGE für die spätere Auswahl der Belegpassagen einsetzen. Felddefinitionen bleiben bei einem Wechsel der Suchkomponenten wiederverwendbar.
