from __future__ import annotations

from services.voice_service import voice_service


def announce_example_events() -> list[bool]:
    return [
        voice_service.speak("SAP ERP antwortet nicht."),
        voice_service.speak("Major Incident Verdacht erkannt."),
        voice_service.speak("Selektron ist wieder erreichbar."),
    ]
