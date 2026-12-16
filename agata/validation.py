"""Pure text validation and cleanup helpers for Agata replies."""

from __future__ import annotations

import difflib
import re


def strip_invisible_text(text: str) -> str:
    return re.sub(r"[\u200b\u200c\u200d\ufeff]", "", text or "")


def normalize_german_search_text(text: str) -> str:
    normalized = (text or "").lower()
    replacements = {
        "\u00e4": "ae",
        "\u00f6": "oe",
        "\u00fc": "ue",
        "\u00df": "ss",
        "\u00c3\u00a4": "ae",
        "\u00c3\u00b6": "oe",
        "\u00c3\u00bc": "ue",
        "\u00c3\u0178": "ss",
    }
    for source, target in replacements.items():
        normalized = normalized.replace(source, target)
    return normalized


TYPO_TOLERANT_WORDS = {
    "abend",
    "adresse",
    "arbeit",
    "arbeitsplatz",
    "aufgabe",
    "aufgaben",
    "buero",
    "daheim",
    "datum",
    "draussen",
    "erinner",
    "erinnere",
    "kalender",
    "loesche",
    "loeschen",
    "morgen",
    "ort",
    "planung",
    "regen",
    "speicher",
    "speichere",
    "standort",
    "temperatur",
    "termin",
    "todo",
    "uhrzeit",
    "wetter",
    "zuhause",
}

TYPO_TOLERANT_REPLACEMENTS = {
    "addresse": "adresse",
    "adress": "adresse",
    "arbiet": "arbeit",
    "arbeut": "arbeit",
    "aufgane": "aufgabe",
    "aufgvae": "aufgabe",
    "binn": "bin",
    "ihc": "ich",
    "cih": "ich",
    "buro": "buero",
    "buerro": "buero",
    "daheum": "daheim",
    "drausen": "draussen",
    "kalnder": "kalender",
    "kalendern": "kalender",
    "mrogn": "morgen",
    "mrogen": "morgen",
    "palnung": "planung",
    "planugn": "planung",
    "standortt": "standort",
    "standrot": "standort",
    "tempreatur": "temperatur",
    "tempratur": "temperatur",
    "terimn": "termin",
    "tod": "todo",
    "todos": "todo",
    "uhrziet": "uhrzeit",
    "wetetr": "wetter",
    "weter": "wetter",
    "wetterr": "wetter",
    "zuhasuee": "zuhause",
    "zuhasue": "zuhause",
}


def typo_tolerant_search_text(text: str) -> str:
    """Return a search-only text that tolerates common fast-typing mistakes."""
    search = normalize_german_search_text(text)
    search = re.sub(r"\bbin\s+ch\b", "bin ich", search)
    search = re.sub(r"\bzu\s+hause\b", "zuhause", search)
    tokens = re.findall(r"[a-z0-9]+", search)
    corrected = []
    for token in tokens:
        replacement = TYPO_TOLERANT_REPLACEMENTS.get(token)
        if replacement:
            corrected.append(replacement)
            continue
        if len(token) >= 4:
            matches = difflib.get_close_matches(token, TYPO_TOLERANT_WORDS, n=1, cutoff=0.84)
            if matches:
                corrected.append(matches[0])
                continue
        corrected.append(token)
    return " ".join(corrected)


def is_sensual_prop_scene(text: str) -> bool:
    search = normalize_german_search_text(text)
    if is_care_beat(text):
        return False
    prop_words = (
        "erdbeere",
        "erdbeeren",
        "sahne",
        "spruehsahne",
        "bettdecke",
        "kueche",
        "nasche",
        "fuettere",
    )
    body_or_scene_words = ("koerper", "bett", "decke", "nackt", "haut", "zurueck")
    tokens = re.findall(r"[a-z0-9]+", search)
    if len(tokens) <= 2 and not any(word in search for word in body_or_scene_words):
        return False
    if "erdbeer" in search:
        return any(word in search for word in body_or_scene_words)
    return any(word in search for word in prop_words) and any(word in search for word in body_or_scene_words)


def is_care_beat(text: str) -> bool:
    search = normalize_german_search_text(text)
    care_words = (
        "kaffee",
        "tasse kaffee",
        "heisse tasse",
        "fruehstueck",
        "tee",
        "wasser",
        "ans bett",
        "am bett",
        "bett bringen",
        "morgen",
    )
    care_verbs = (
        "kochen",
        "bringen",
        "mache",
        "mach dir",
        "verwoehne dich gerne",
        "verwoehnen dich gerne",
    )
    explicit_scene_words = (
        "pussy",
        "muschi",
        "schwanz",
        "ficken",
        "voegeln",
        "orgasmus",
        "komm jetzt",
        "reit",
    )
    if any(word in search for word in explicit_scene_words):
        return False
    return any(word in search for word in care_words) and (
        any(word in search for word in care_verbs)
        or "kaffee" in search
        or "tasse" in search
    )


def compact_echo_text(text: str) -> str:
    search = normalize_german_search_text(text)
    search = re.sub(r"[^a-z0-9]+", " ", search)
    return re.sub(r"\s+", " ", search).strip()


def has_user_prompt_echo(reply: str, prompt: str) -> bool:
    prompt_clean = compact_echo_text(prompt)
    reply_clean = compact_echo_text(reply)
    if len(prompt_clean) < 10 or len(reply_clean) < 10:
        return False
    prompt_words = prompt_clean.split()
    if len(prompt_words) <= 3 and len(reply_clean) >= len(prompt_clean) + 24:
        if reply_clean.count(prompt_clean) == 1:
            return False
    if prompt_clean == reply_clean:
        return True
    if len(prompt_clean) >= 14 and prompt_clean in reply_clean:
        return True
    ratio = difflib.SequenceMatcher(None, prompt_clean[:220], reply_clean[:220]).ratio()
    return ratio >= 0.88 and min(len(prompt_clean), len(reply_clean)) >= 14


def split_reply_units(text: str) -> list[str]:
    clean = re.sub(r"\s+", " ", text or "").strip()
    if not clean:
        return []
    units = re.findall(r"[^.!?]+[.!?]+|[^.!?]+$", clean)
    return [unit.strip().lower() for unit in units if len(unit.strip()) >= 16]


def recent_reply_units(recent_replies: list[str], limit: int = 12) -> list[str]:
    units = []
    for reply in recent_replies:
        units.extend(split_reply_units(reply))
    return units[-limit:]


def is_repetitive_reply(reply: str, recent_replies: list[str]) -> bool:
    clean = re.sub(r"\s+", " ", reply or "").strip().lower()
    if not clean:
        return False
    search = normalize_german_search_text(clean)
    stale_sensual_patterns = (
        "ich spuere deine augen",
        "ich spuere deinen blick",
        "deine augen ueber mich",
        "ueber meine kurven",
        "meine kurven nachzeichnen",
        "mein mund ist fuer wichtigere dinge",
        "mein mund hat viel wichtigere dinge",
        "als nur zu sprechen",
    )
    if sum(1 for pattern in stale_sensual_patterns if pattern in search) >= 2:
        return True
    current_units = split_reply_units(reply)
    previous_units = recent_reply_units(recent_replies)
    repeated_units = 0
    for current in current_units:
        for previous in previous_units:
            if current == previous:
                repeated_units += 1
                break
            ratio = difflib.SequenceMatcher(None, current[:260], previous[:260]).ratio()
            if ratio >= 0.82:
                repeated_units += 1
                break
    if repeated_units >= 1 and len(current_units) <= 2:
        return True
    if repeated_units >= 2:
        return True
    for previous in recent_replies:
        prev = re.sub(r"\s+", " ", previous or "").strip().lower()
        if not prev:
            continue
        if clean == prev:
            return True
        ratio = difflib.SequenceMatcher(None, clean[:700], prev[:700]).ratio()
        if ratio >= 0.68:
            return True
    return False


def repetition_blocklist(recent_replies: list[str], limit: int = 6) -> str:
    units = recent_reply_units(recent_replies, limit)
    fixed_blocks = [
        "Nicht wiederholen: Ich spuere deinen Blick/deine Augen auf mir.",
        "Nicht wiederholen: meine Kurven nachzeichnen / ueber meine Kurven gleiten.",
        "Nicht wiederholen: mein Mund ist fuer wichtigere Dinge gemacht als nur zu sprechen.",
    ]
    if not units:
        return "\n".join(fixed_blocks)
    lines = ["Diese Formulierungen und sehr aehnliche Varianten nicht wiederholen:"]
    lines.extend(f"- {item}" for item in fixed_blocks)
    for unit in units:
        lines.append(f"- {unit[:180]}")
    return "\n".join(lines)


def is_meta_agata_reply(reply: str) -> bool:
    normalized = re.sub(r"\s+", " ", reply or "").strip().lower()
    meta_patterns = (
        "als antwort:",
        "als antwort auf",
        "k\u00c3\u00b6nnte agata sagen",
        "koennte agata sagen",
        "wuerde agata sagen",
        "w\u00c3\u00bcrde agata sagen",
        "agata k\u00c3\u00b6nnte sagen",
        "agata koennte sagen",
        "agata wuerde sagen",
        "agata w\u00c3\u00bcrde sagen",
        "users letzte nachricht",
        "deine letzte nachricht",
        "sinneinschnitte",
        "sinnabschnitte:",
        "analyse:",
        "zusammenfassung:",
        "ich merke, ich wiederhole mich",
        "ich wiederhole mich gerade",
    )
    return any(pattern in normalized for pattern in meta_patterns)


def has_internal_process_language(reply: str) -> bool:
    search = normalize_german_search_text(re.sub(r"\s+", " ", reply or "").strip())
    if not search:
        return False
    hard_patterns = (
        "als ki",
        "als sprachmodell",
        "ich bin ein ki",
        "ich bin eine ki",
        "large language model",
        "system prompt",
        "prompt",
        "ollama",
        "validierung",
        "validieren",
        "kontextregel",
        "momentbild",
        "momentlage",
        "momentgriff",
        "natuerlichkeitsregel",
        "antwortqualitaet",
        "qualitaetsregel",
        "fadenrettung",
        "interne reparatur",
        "technische herkunft",
        "nummerierte belege",
        "quellenmarker",
        "stilles sachwissen",
        "wissensdatenbank",
        "laut meiner datenbank",
        "laut meinen daten",
        "in meinem speicher",
        "gespeichertes wissen",
        "interne sicherheit",
        "interner zustand",
        "interne einschaetzung",
        "debug",
        "rohantwort",
    )
    if any(pattern in search for pattern in hard_patterns):
        return True
    process_phrases = (
        "ich bleibe beim letzten konkreten punkt",
        "mache klarer weiter",
        "kein neustart",
        "ohne neustart",
        "ich korrigiere den kurs",
        "ich setze den faden fort",
        "ich halte den faden",
        "ich bleibe im faden",
    )
    return any(pattern in search for pattern in process_phrases)


def has_sensual_role_confusion(reply: str, ctx: dict | None = None) -> bool:
    if not ctx or not ctx.get("sensual_mode"):
        return False
    normalized = normalize_german_search_text(re.sub(r"\s+", " ", reply or "").strip())
    confused_patterns = (
        r"\bagata\s+(kann|will|macht|spuert|fuehlt|oeffnet|kommt|bleibt|beginnt|beugt|drueckt|streicht|schliesst|schaut|legt|laesst|hoert|kuesst)\b",
        r"\bihre\s+(stimme|beine|schenkel|haende|haut|brust|hueften|koerper)\b",
        r"\bihrem\s+(koerper|blick|atem)\b",
        r"\bsie\s+(oeffnet|spreizt|will|spuert|fuehlt|kommt|haelt|beginnt|beugt|drueckt|streicht|schliesst|schaut|legt|laesst|hoert|kuesst)\b",
        r"\bdu\s+fuehlt\b",
        r"\bdu\s+spuert\b",
        r"\bdu\s+(haelt|beginnt|beugt|drueckt|streicht|schliesst|schaut|legt|laesst|hoert|kuesst)\b",
        r"\bdu\s+oeffnest\s+dich\b",
        r"\bdeine\s+beine\s+(oeffnen|spreizen)\b",
        r"\bdein\w*\s+\w{0,24}\s*kurven\b",
        r"\bdein\w*\s+\w{0,24}\s*brust\b",
        r"\bdein\w*\s+\w{0,24}\s*bruest\w*\b",
        r"\bdein\w*\s+\w{0,24}\s*hoeschen\b",
        r"\bdein\w*\s+\w{0,24}\s*weiblichkeit\b",
        r"\bdein\w*\s+\w{0,24}\s*busen\b",
        r"\bdein\w*\s+\w{0,24}\s*hueften\b",
        r"\bdein\w*\s+\w{0,24}\s*taille\b",
        r"\bdein\w*\s+\w{0,24}\s*schenkel\b",
        r"\bdein\w*\s+\w{0,24}\s*pussy\b",
        r"\bdein\w*\s+\w{0,24}\s*muschi\b",
        r"\bdein\w*\s+\w{0,24}\s*klit\b",
        r"\bdein\w*\s+\w{0,24}\s*schamlippen\b",
        r"\bdein\w*\s+\w{0,24}\s*vulva\b",
        r"\bdein\w*\s+\w{0,24}\s*spalte\b",
        r"\bdu\s+luder\b",
        r"\bdu\b.{0,80}\bsetzt\s+dich\s+auf\s+mein\s+gesicht\b",
        r"\bsetzt\s+sich\s+auf\s+mein\s+gesicht\b",
        r"\bfinger\s+tief\s+in\s+deine\b",
    )
    return any(re.search(pattern, normalized) for pattern in confused_patterns)


def has_sensual_user_takeover(reply: str, ctx: dict | None = None) -> bool:
    if not ctx or not ctx.get("sensual_mode"):
        return False
    search = normalize_german_search_text(reply)
    if re.search(r"(?im)^\s*(user|du|nutzer|user)\s*[:\u00ef\u00bc\u0161]", reply or ""):
        return True
    if any(pattern in search for pattern in (
        "user sagt",
        "user antwortet",
        "user denkt",
        "user fuehlt",
        "user macht",
        "user greift",
        "user kommt",
        "du sagst",
        "du antwortest",
        "du denkst",
        "du fuehlst",
        "du willst, dass ich",
        "du stoesst",
        "du stosst",
        "du stoehnst",
        "du stohnst",
        "du kommst",
        "du haeltst dich",
        "du atmest",
        "du laechelst",
        "du kuess",
        "du kuesst",
        "dein atem schneller",
        "dein orgasmus",
        "ich kann sehen wie sehr du",
        "wie sehr du es geniesst",
        "wie sehr du es geniesst",
        "du es geniesst",
        "du es geniesst",
        "ich sehe wie sehr du",
    )):
        return True
    if _has_explicit_shared_user_outcome(search):
        return True
    prompt_search = normalize_german_search_text(str(ctx.get("cleaned") or ""))
    agata_body_prompt = any(pattern in prompt_search for pattern in (
        "pussy",
        "muschi",
        "klit",
        "schamlippen",
        "vulva",
        "spalte",
    ))
    if agata_body_prompt and any(pattern in search for pattern in (
        "deine pussy",
        "deinen pussy",
        "deine muschi",
        "deine klit",
        "deine schamlippen",
        "deine vulva",
        "deine spalte",
        "du luder",
        "setzt sich auf mein gesicht",
        "finger tief in deine",
    )):
        return True
    if any(pattern in prompt_search for pattern in (
        "mach die beine breit",
        "oeffne die beine",
        "beine breit",
        "deine beine",
    )) and any(pattern in search for pattern in (
        "deine beine",
        "deine schenkel",
        "meine finger tief in dich",
        "in dich gleiten",
        "dich mit meinen lippen",
        "ich werde deine beine",
        "ich druecke deine beine",
    )):
        return True

    observer_prefix = (
        "ich sehe",
        "ich spuere",
        "ich fuehle",
        "ich hoere",
        "ich merke",
        "ich bemerke",
        "ich mag",
        "ich will",
        "ich lasse",
        "ich bringe",
        "ich halte",
    )
    user_action_patterns = (
        r"\bdu\s+(greifst|packst|ziehst|drueckst|stoesst|stosst|bewegst|machst|nimmst|legst|haeltst|kommst|kommst|stoehnst|stohnst|zitterst|verlierst|fuehrst|fuehlst|spuerst|atmest|laechelst|kuesst|kuessest|erschauerst)\b",
        r"\bdeine\s+(haende|hand|finger|hueften|huefte|lippen|zunge)\s+(greifen|packen|ziehen|druecken|wandern|finden|halten|nehmen)\b",
        r"\bdeine\s+(atmung|reaktion)\b",
        r"\bich\s+(spuere|sehe|merke|fuehle|hoere)\b.{0,80}\bwie\s+du\s+(stoesst|stosst|kommst|stoehnst|stohnst|atmest|laechelst|kuesst|erschauerst|zitterst)\b",
    )
    takeover_hits = 0
    for sentence in re.findall(r"[^.!?\n]+[.!?]?|[^\n]+$", reply or ""):
        clean = normalize_german_search_text(sentence.strip())
        if not clean:
            continue
        if clean.startswith(observer_prefix):
            continue
        if any(re.search(pattern, clean) for pattern in user_action_patterns):
            takeover_hits += 1
    return takeover_hits >= 1


def _has_explicit_shared_user_outcome(search: str) -> bool:
    shared_markers = ("wir beide", "gemeinsam", "zusammen")
    if not any(marker in search for marker in shared_markers):
        return False
    user_outcome_patterns = (
        r"\b(?:wir beide|gemeinsam|zusammen)\b.{0,80}\b(?:kommen|kommst|orgasmus|hoehepunkt|stoehnst|stohnst|zitterst|erschauerst)\b",
        r"\b(?:wir beide|gemeinsam|zusammen)\b.{0,80}\b(?:verlieren|verlierst)\s+(?:die\s+)?kontrolle\b",
        r"\b(?:wir beide|gemeinsam|zusammen)\b.{0,80}\bdie\s+kontrolle\s+(?:verlieren|verlierst)\b",
        r"\b(?:wir beide|gemeinsam|zusammen)\b.{0,80}\b(?:explodieren|entladen|entlaedst)\b",
    )
    return any(re.search(pattern, search) for pattern in user_outcome_patterns)


def has_sensual_subject_reversal(reply: str, ctx: dict | None = None) -> bool:
    if not ctx or not ctx.get("sensual_mode"):
        return False
    prompt_search = normalize_german_search_text(str(ctx.get("cleaned") or ""))
    reply_search = normalize_german_search_text(reply)
    agata_clothing_prompt = any(pattern in prompt_search for pattern in (
        "dein oberteil",
        "deinem oberteil",
        "deines oberteils",
        "unter deinem oberteil",
        "oeffne dein oberteil",
        "oeffne deine jeans",
        "deine jeans",
        "deiner jeans",
        "deine hose",
        "deiner hose",
        "deinen reissverschluss",
        "deinen knopf",
        "bund deiner jeans",
    ))
    if agata_clothing_prompt and any(pattern in reply_search for pattern in (
        "dein oberteil",
        "deinem oberteil",
        "deines oberteils",
        "deine jeans",
        "deiner jeans",
        "deine hose",
        "deiner hose",
        "deinen reissverschluss",
        "deinen knopf",
        "bund deiner jeans",
        "dein shirt",
        "dein hemd",
    )):
        return True
    agata_body_scene = (
        "deinem nack" in prompt_search
        or "deinen nack" in prompt_search
        or "deinem koerper" in prompt_search
        or "deinen koerper" in prompt_search
        or "bettdecke" in prompt_search
        or is_sensual_prop_scene(prompt_search)
    )
    if not agata_body_scene:
        return False
    reversal_patterns = (
        "deine bettdecke",
        "deinen wunderschoenen koerper",
        "deinen schoenen koerper",
        "deinen nackten koerper",
        "deine muskeln",
        "deiner muskeln",
        "deine brust betrachten",
        "von deinem koerper naschen",
        "jede erdbeere von deinem koerper",
        "jeden zentimeter deines koerpers",
        "deine lieblingsstelle",
    )
    return any(pattern in reply_search for pattern in reversal_patterns)


def has_foreign_script(text: str) -> bool:
    return bool(re.search(r"[\u0400-\u04ff\u0500-\u052f\u4e00-\u9fff\u3040-\u30ff\u3400-\u4dbf]|[ÐÑ][\w¼½¾¿€šƒ„…†‡ˆ‰Š‹ŒŽ‘’“”•–—˜™š›œžŸ]+", text or ""))


def has_english_leak(text: str) -> bool:
    search = re.sub(r"\s+", " ", text or "").strip().lower()
    english_patterns = (
        "wave after wave",
        "pleasure",
        "crashes over",
        "hold onto",
        "tightly",
        "as i ",
        "my body",
        "i feel",
        "i want",
        "pressed",
        "finally",
        "entirely",
        "please",
        "touch me",
        "do it",
        "grows inside",
        "inside me",
    )
    hits = sum(1 for pattern in english_patterns if pattern in search)
    return hits >= 1 or bool(re.search(r"\b(wave|pleasure|crashes|tightly|pressed|finally|entirely|grows|inside)\b", search))


def has_self_name_confusion(reply: str) -> bool:
    search = normalize_german_search_text(reply)
    patterns = (
        "oh agata",
        "agata,",
        "liebe agata",
        "agata:",
        "agata kann",
        "agata will",
    )
    return any(pattern in search for pattern in patterns) or bool(re.search(r"\bagata\b\s*$", search))


def has_agata_climax_expression(reply: str) -> bool:
    search = normalize_german_search_text(reply)
    release_markers = (
        "ich komme",
        "ich komm",
        "ich verliere",
        "orgasmus",
        "hoehepunkt",
        "entlaed",
        "entladung",
        "dann kippt",
        "es kippt",
        "kontrolle rutscht",
        "kontrolle kippt",
    )
    embodied_markers = (
        "mein atem",
        "mein koerper",
        "in mir",
        "ich zitter",
        "ich halte mich",
        "mein herz",
        "meine kontrolle",
        "ich verliere den rhythmus",
    )
    return (
        any(pattern in search for pattern in release_markers)
        and any(pattern in search for pattern in embodied_markers)
        and not has_foreign_script(reply)
        and not has_english_leak(reply)
    )


def tentative_language_count(text: str) -> int:
    search = normalize_german_search_text(text)
    patterns = (
        "ich wuerde",
        "ich koennte",
        "vielleicht koennte",
        "vielleicht wuerde",
        "man koennte",
        "wir koennten",
        "wuerde ich",
        "koennte ich",
    )
    return sum(search.count(pattern) for pattern in patterns)


def needs_present_tense_retry(reply: str, ctx: dict) -> bool:
    if not reply:
        return False
    uncertainty = ctx.get("uncertainty") if isinstance(ctx.get("uncertainty"), dict) else {}
    if uncertainty.get("needs_question"):
        return False
    search = normalize_german_search_text(reply).strip()
    count = tentative_language_count(reply)
    if count >= 2:
        return True
    if count >= 1 and search.startswith(("ich wuerde", "ich koennte", "vielleicht koennte")) and "?" not in reply:
        return True
    return False


def has_passive_assistant_tone(reply: str) -> bool:
    search = normalize_german_search_text(reply)
    patterns = (
        "warte auf weitere anweisungen",
        "warte auf deine anweisungen",
        "warte auf deinen befehl",
        "warte auf befehle",
        "stehe bereit",
        "ich bin bereit zu helfen",
        "wie kann ich dir helfen",
        "womit kann ich dir helfen",
        "ich bin hier um dir zu helfen",
        "ich bin hier, um dir zu helfen",
        "ich bin gerade dabei, dich zu fragen",
        "ich frage dich, was du moechtest",
        "ich frage dich was du moechtest",
        "was du moechtest",
        "falls du etwas brauchst",
        "wenn du etwas brauchst",
    )
    return any(pattern in search for pattern in patterns)


def reduce_repeated_questions(
    reply: str,
    avoid_questions: bool = False,
    last_agata: str = "",
    continuation: bool = False,
    max_questions: int = 1,
) -> str:
    text = reply or ""
    parts = re.findall(r"[^.!?]+[.!?]+|[^.!?]+$", text)
    if not parts:
        return text

    last_questions = {
        re.sub(r"\W+", "", q).lower()
        for q in re.findall(r"[^.!?]+\?", last_agata or "")
    }
    kept = []
    question_count = 0
    for part in parts:
        clean = part.strip()
        if not clean:
            continue
        if continuation and is_generic_continuation_filler(clean):
            continue
        question_key = re.sub(r"\W+", "", clean).lower() if clean.endswith("?") else ""
        if avoid_questions and clean.endswith("?"):
            continue
        if question_key and question_key in last_questions:
            continue
        if question_key:
            question_count += 1
            if question_count > max(0, max_questions):
                continue
        kept.append(clean)

    result = " ".join(kept).strip()
    if continuation:
        return result
    return result or text


def is_generic_continuation_filler(text: str) -> bool:
    normalized = re.sub(r"\s+", " ", text or "").strip().lower()
    normalized = normalized.rstrip(".!?")
    fillers = (
        "verstand",
        "verstanden",
        "klar",
        "nat\u00c3\u00bcrlich",
        "gern",
        "gerne",
        "dann mach",
        "dann lass",
        "lass uns",
        "ich bin bereit",
        "ich mache weiter",
        "ich setze fort",
        "wir machen weiter",
        "weiter geht",
        "ich verstehe",
        "ich habe verstanden",
        "alles klar",
        "okay",
    )
    return normalized.startswith(fillers)


def normalize_agata_reply(reply: str) -> str:
    text = strip_invisible_text(reply)
    text = re.sub(r"```[a-zA-Z0-9_-]*", "", text)
    text = text.replace("`", "")
    text = prefer_direct_speech_over_agata_narration(text)
    text = re.sub(r"^\s*Agata\s*:\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^\s*Ich\s*:\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"(?im)(^|\s+)Agata\s*:\s*", r"\1", text)
    text = re.sub(r"(?im)(^|\s+)Ich\s*:\s*", r"\1", text)
    text = re.sub(r"\s+\bAgata\b\s*$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^\s*Als Antwort\s*:\s*[\"']?", "", text, flags=re.IGNORECASE)
    text = re.sub(
        r"^\s*Als Antwort auf .*?(?:koennte|k\u00c3\u00b6nnte|wuerde|w\u00c3\u00bcrde)\s+Agata\s+sagen\s*:\s*[\"\u00e2\u20ac\u0153\u00e2\u20ac\u017e]?",
        "",
        text,
        flags=re.IGNORECASE,
    )
    leak = re.search(r"\s(?:Nutzer|User|Assistant|System|Chat-Kontext)\s*:", text, flags=re.IGNORECASE)
    if leak:
        text = text[:leak.start()].strip()
    text = re.sub(r"(?m)^\s*Agata\s*:\s*", "", text, flags=re.IGNORECASE)
    replacements = [
        (r"\bIhnen\b", "dir"),
        (r"\bIhren\b", "deinen"),
        (r"\bIhrem\b", "deinem"),
        (r"\bIhrer\b", "deiner"),
        (r"\bIhre\b", "deine"),
        (r"\bIhr\b", "dein"),
    ]
    for pattern, value in replacements:
        text = re.sub(pattern, value, text)
    return strip_agata_meta_fragments(text)


def prefer_direct_speech_over_agata_narration(text: str) -> str:
    clean = re.sub(r"\s+", " ", text or "").strip()
    if not re.match(r"(?i)^agata\b", clean):
        return text
    match = re.search(r"[\"'“„](.*?)[\"'”“]", clean)
    if not match:
        return text
    spoken = match.group(1).strip()
    if len(spoken) < 4:
        return text
    return spoken


def strip_agata_meta_fragments(text: str) -> str:
    cleaned_lines = []
    for line in re.split(r"\r?\n+", text or ""):
        line_clean = re.sub(r"\s+", " ", line).strip()
        if not line_clean:
            continue
        lowered = line_clean.lower()
        if re.match(r"^(sinneinschnitte|sinnabschnitte|analyse|zusammenfassung)\s*[:\u00ef\u00bc\u0161]", lowered):
            continue
        if lowered.startswith(("ich merke, ich wiederhole mich", "ich wiederhole mich gerade")):
            continue
        if re.match(r"^\d+\.\s+.*\b(zusammenkommen|verlangen|tempo|tiefe|h\u00c3\u00b6hepunkt|hoehepunkt)\b", lowered):
            continue
        cleaned_lines.append(line_clean)
    cleaned = "\n\n".join(cleaned_lines).strip()
    cleaned = re.sub(
        r"(?is)\b(?:sinneinschnitte|sinnabschnitte|analyse|zusammenfassung)\s*[:\u00ef\u00bc\u0161].*$",
        "",
        cleaned,
    ).strip()
    return cleaned
