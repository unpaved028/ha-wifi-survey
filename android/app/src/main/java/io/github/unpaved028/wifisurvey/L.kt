package io.github.unpaved028.wifisurvey

import java.util.Locale

/** Texte der App in der Sprache des Handys: Deutsch, sonst Englisch (die Oberfläche selbst übersetzt die Web-App). */
object L {
    fun t(de: String, en: String): String = if (Locale.getDefault().language == "de") de else en
}
