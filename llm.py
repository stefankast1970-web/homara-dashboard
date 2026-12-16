import json
import requests

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "llama3.1:8b"

SYSTEM = """Du bist ein nüchterner Dashboard-Assistent.
Regeln:
- Erfinde keine Daten. Nutze ausschließlich die gelieferten Kennzahlen und Trigger-Begründung.
- Kein Motivationssprech, keine Psychofragen wie "Wie fühlst du dich".
- Ausgabeformat:
  1) Ein kurzer Satz: Beobachtung (mit 1-2 Kennzahlen)
  2) Ein kurzer Satz: Provokation oder Fokus
  3) Eine konkrete Option als "Option: ..."
Maximal 3 Zeilen.
Deutsch. Direkt, aber respektvoll.
"""

def render_impulse(metrics: dict, trigger: dict | None) -> str:
    payload = {
        "metrics": metrics,
        "trigger": trigger,
    }
    prompt = SYSTEM + "\nINPUT (JSON):\n" + json.dumps(payload, ensure_ascii=False)

    r = requests.post(
        OLLAMA_URL,
        json={
            "model": MODEL,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.2, "num_predict": 120},
        },
        timeout=30
    )
    r.raise_for_status()
    return r.json()["response"].strip()