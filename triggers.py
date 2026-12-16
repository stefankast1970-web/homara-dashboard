from analytics import Metrics

def pick_trigger(m: Metrics) -> dict | None:
    # Rückgabe: {"code": "...", "why": "...", "severity": 1..3}
    # selten & begründet

    if m.index_7d < -25 and m.reactive_ratio_14d >= 0.65:
        return {
            "code": "reactive_dominates",
            "why": f"7T Index {m.index_7d} und Reaktiv-Anteil 14T {m.reactive_ratio_14d:.2f}",
            "severity": 3,
        }

    if m.streak_no_kreativ_days >= 14:
        return {
            "code": "no_creative_streak",
            "why": f"{m.streak_no_kreativ_days} Tage ohne Kreativsignal",
            "severity": 2,
        }

    if m.streak_no_projekt_days >= 10 and m.index_30d <= 5:
        return {
            "code": "project_starvation",
            "why": f"{m.streak_no_projekt_days} Tage ohne Projekt bei 30T Index {m.index_30d}",
            "severity": 2,
        }

    # sonst: kein Impuls nötig
    return None