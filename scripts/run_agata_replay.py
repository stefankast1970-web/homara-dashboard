from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("HOMARA_DISABLE_ACTION_LEDGER", "1")
os.environ.setdefault("HOMARA_VOICE_DEBUG", "0")
os.environ.setdefault("HOMARA_REPLAY_MODE", "1")

import app  # noqa: E402
from agata import action_result  # noqa: E402
from agata import action_ledger  # noqa: E402
from agata import context as agata_context  # noqa: E402
from agata import intent_slots  # noqa: E402
from agata import memory_v2  # noqa: E402
from agata import perception  # noqa: E402
from agata import policy  # noqa: E402
from agata import replay_inbox  # noqa: E402
from agata import repair_loop  # noqa: E402
from agata import research  # noqa: E402
from agata import runtime  # noqa: E402
from agata import signal_interpreter  # noqa: E402
from agata import situation_engine  # noqa: E402
from agata import temporal  # noqa: E402
from agata import turn_analysis  # noqa: E402
from agata import world_state  # noqa: E402


CASES_FILE = ROOT / "tests" / "agata_replay_cases.json"


def main() -> int:
    cases = json.loads(CASES_FILE.read_text(encoding="utf-8"))
    failed = 0
    for case in cases:
        ok, details = run_case(case)
        status = "PASS" if ok else "FAIL"
        print(f"{status} {case['name']}: {details}")
        if not ok:
            failed += 1
    print(f"\n{len(cases) - failed}/{len(cases)} replay cases passed")
    return 1 if failed else 0


def run_case(case: dict) -> tuple[bool, str]:
    kind = case.get("kind")
    expect = case.get("expect") or {}
    if kind == "turn_analysis":
        result = turn_analysis.analyze(case.get("prompt") or "", has_pending_action=bool(case.get("has_pending_action")))
        checks = [
            result.get("primary_intent") == expect.get("primary_intent"),
            result.get("direct_reply_allowed") == expect.get("direct_reply_allowed"),
        ]
        if expect.get("side_effects_contains"):
            checks.append(expect["side_effects_contains"] in (result.get("side_effects") or []))
        return all(checks), compact(result)

    if kind == "temporal":
        result = temporal.analyze(
            case.get("prompt") or "",
            history=case.get("history") or [],
            now=parse_case_now(case),
        )
        checks = []
        if "primary" in expect:
            checks.append(result.get("primary") == expect.get("primary"))
        if "current" in expect:
            checks.append(bool(result.get("current")) == bool(expect.get("current")))
        if "daypart" in expect:
            checks.append(result.get("daypart") == expect.get("daypart"))
        if "clock" in expect:
            checks.append(result.get("clock") == expect.get("clock"))
        for item in expect.get("markers_contains") or []:
            checks.append(str(item) in (result.get("markers") or []))
        return all(checks), json.dumps(result, ensure_ascii=False, sort_keys=True)

    if kind == "voice_state":
        client = app.app.test_client()
        query = {}
        if case.get("prompt"):
            query["prompt"] = case.get("prompt")
        response = client.get("/api/voice/state", query_string=query)
        data = response.get_json() or {}
        overview = data.get("overview") if isinstance(data.get("overview"), dict) else {}
        runtime_data = data.get("runtime") if isinstance(data.get("runtime"), dict) else {}
        runtime_temporal = runtime_data.get("temporal") if isinstance(runtime_data.get("temporal"), dict) else {}
        checks = [response.status_code == 200]
        if "overview_time_not" in expect:
            checks.append(str(overview.get("time") or "") != str(expect.get("overview_time_not")))
        if "runtime_temporal_clock" in expect:
            checks.append(bool(runtime_temporal.get("clock")) == bool(expect.get("runtime_temporal_clock")))
        return all(checks), json.dumps({
            "overview_time": overview.get("time"),
            "runtime_temporal": runtime_temporal,
        }, ensure_ascii=False, sort_keys=True)

    if kind == "policy":
        turn = turn_analysis.analyze(case.get("prompt") or "", has_pending_action=bool(case.get("has_pending_action")))
        slot_frame = intent_slots.analyze(case.get("prompt") or "", turn, has_pending_action=bool(case.get("has_pending_action")))
        perceived = perception.analyze(case.get("prompt") or "", turn=turn, intent_frame=slot_frame)
        pending = {"type": "dummy"} if case.get("has_pending_action") else None
        research_candidate = {"query": "dummy"} if case.get("research_candidate") else None
        decision = policy.decide(
            perception=perceived,
            pending_action=pending,
            research_candidate=research_candidate,
            direct_candidate=bool(case.get("direct_candidate")),
        )
        checks = [
            turn.get("primary_intent") == expect.get("primary_intent"),
            decision.get("action") == expect.get("policy_action"),
        ]
        if "tool_domain" in expect:
            checks.append(decision.get("tool_domain") == expect.get("tool_domain"))
        if "requires_confirmation" in expect:
            checks.append(decision.get("requires_confirmation") == expect.get("requires_confirmation"))
        if "route_to_tool" in expect:
            checks.append(policy.should_route_to_tool(decision) == expect.get("route_to_tool"))
        return all(checks), f"turn={compact(turn)} policy={compact_policy(decision)}"

    if kind == "world_state_update":
        prompt = case.get("prompt") or ""
        base_state = app.default_agata_session_state()
        case_state = case.get("state") if isinstance(case.get("state"), dict) else {}
        if isinstance(case_state.get("active_world"), dict):
            base_state["active_world"].update(case_state["active_world"])
        if isinstance(case_state.get("scene"), dict):
            base_state["scene"].update(case_state["scene"])
        for key in ("current_topic", "current_goal", "current_problem", "next_step"):
            if key in case_state:
                base_state[key] = case_state[key]
        place = case.get("place") if isinstance(case.get("place"), dict) else {}
        pending = case.get("pending_action") if isinstance(case.get("pending_action"), dict) else None
        last_result = case.get("last_action_result") if isinstance(case.get("last_action_result"), dict) else None
        turn = turn_analysis.analyze(prompt, has_pending_action=bool(pending))
        slot_frame = intent_slots.analyze(prompt, turn, has_pending_action=bool(pending))
        perceived = perception.analyze(prompt, turn=turn, place=place, intent_frame=slot_frame)
        world = world_state.build(
            perception=perceived,
            session_state=base_state,
            place=place,
            pending_action=pending,
            last_action_result=last_result,
            working_memory=case.get("working_memory") if isinstance(case.get("working_memory"), dict) else {},
        )
        decision = policy.decide(perception=perceived, world=world, pending_action=pending)
        updated = world_state.update_active(
            base_state,
            world,
            perception=perceived,
            policy=decision,
            last_action_result=last_result,
            now="2026-07-07T12:00:00",
        )
        active = updated.get("active_world") if isinstance(updated.get("active_world"), dict) else {}
        checks = []
        for key, value in (expect.get("active") or {}).items():
            checks.append(active.get(key) == value)
        for key, value in (expect.get("contains") or {}).items():
            checks.append(str(value) in str(active.get(key) or ""))
        for key, value in (expect.get("not_contains") or {}).items():
            checks.append(str(value) not in str(active.get(key) or ""))
        return all(checks), json.dumps(active, ensure_ascii=False, sort_keys=True)

    if kind == "session_preview":
        prompt = case.get("prompt") or ""
        base_state = app.default_agata_session_state()
        case_state = case.get("state") if isinstance(case.get("state"), dict) else {}
        for key, value in case_state.items():
            if isinstance(value, dict) and isinstance(base_state.get(key), dict):
                base_state[key].update(value)
            else:
                base_state[key] = value
        preview = app.preview_agata_session_state_for_prompt(base_state, prompt, case.get("history") or [])
        scene = preview.get("scene") if isinstance(preview.get("scene"), dict) else {}
        release = scene.get("release") if isinstance(scene.get("release"), dict) else {}
        checks = []
        for key, value in (expect.get("scene") or {}).items():
            checks.append(scene.get(key) == value)
        for key, value in (expect.get("scene_contains") or {}).items():
            checks.append(str(value) in str(scene.get(key) or ""))
        for key, value in (expect.get("scene_not_contains") or {}).items():
            checks.append(str(value) not in str(scene.get(key) or ""))
        for key, value in (expect.get("release") or {}).items():
            checks.append(release.get(key) == value)
        if "afterglow_max" in expect:
            checks.append(float(scene.get("afterglow") or 0.0) <= float(expect.get("afterglow_max")))
        if "arousal_min" in expect:
            checks.append(float(scene.get("arousal") or 0.0) >= float(expect.get("arousal_min")))
        return all(checks), json.dumps({"scene": scene, "release": release}, ensure_ascii=False, sort_keys=True)

    if kind == "intent_slots":
        turn = turn_analysis.analyze(case.get("prompt") or "", has_pending_action=bool(case.get("has_pending_action")))
        frame = intent_slots.analyze(case.get("prompt") or "", turn, has_pending_action=bool(case.get("has_pending_action")))
        checks = [
            frame.get("intent") == expect.get("intent"),
            frame.get("route") == expect.get("route"),
        ]
        if "risk" in expect:
            checks.append(frame.get("risk") == expect.get("risk"))
        if "missing_contains" in expect:
            checks.append(expect.get("missing_contains") in (frame.get("missing") or []))
        if "missing_not_contains" in expect:
            checks.append(expect.get("missing_not_contains") not in (frame.get("missing") or []))
        for key, value in (expect.get("slots") or {}).items():
            checks.append((frame.get("slots") or {}).get(key) == value)
        return all(checks), json.dumps(frame, ensure_ascii=False, sort_keys=True)

    if kind == "context_modules":
        modules = agata_context.update_modules(
            case.get("previous") if isinstance(case.get("previous"), dict) else {},
            case.get("prompt") or "",
            normal_mode=bool(case.get("normal_mode")),
            burden_context=bool(case.get("burden_context")),
            care_context=bool(case.get("care_context")),
            sensual_signal=bool(case.get("sensual_signal")),
            scene_blocked=bool(case.get("scene_blocked")),
        )
        checks = []
        for section, expected_values in (expect.get("sections") or {}).items():
            actual = modules.get(section) if isinstance(modules.get(section), dict) else {}
            for key, value in (expected_values or {}).items():
                checks.append(actual.get(key) == value)
        for section, expected_values in (expect.get("section_contains") or {}).items():
            actual = modules.get(section) if isinstance(modules.get(section), dict) else {}
            for key, value in (expected_values or {}).items():
                checks.append(str(value) in str(actual.get(key) or ""))
        return all(checks), json.dumps(modules, ensure_ascii=False, sort_keys=True)

    if kind == "action_detection":
        action = app.detect_voice_action(case.get("prompt") or "", [])
        action_type = action.get("type") if isinstance(action, dict) else None
        if "action_type_in" in expect:
            expected_types = set(expect.get("action_type_in") or [])
            return action_type in expected_types, f"action_type={action_type}"
        return action_type == expect.get("action_type"), f"action_type={action_type}"

    if kind == "source_output":
        wants_sources = research.wants_source_output(case.get("prompt") or "")
        query = research.extract_query(case.get("prompt") or "")
        checks = [
            wants_sources == expect.get("wants_sources"),
        ]
        if "query" in expect:
            checks.append(query == expect.get("query"))
        return all(checks), f"wants_sources={wants_sources}; query={query}"

    if kind == "summary_sanitizer":
        clean = app.clean_research_summary_for_chat(case.get("summary") or "")
        forbidden = expect.get("not_contains") or []
        checks = [item not in clean for item in forbidden]
        return all(checks), f"summary={clean[:180]}"

    if kind == "fallback_summary":
        summary = research.fallback_summary(case.get("report") or {}, include_source_details=bool(case.get("include_sources")))
        checks = []
        for item in expect.get("contains") or []:
            checks.append(item in summary)
        for item in expect.get("not_contains") or []:
            checks.append(item not in summary)
        return all(checks), f"summary={summary[:180]}"

    if kind == "background_research_candidate":
        candidate = app.background_research_candidate(case.get("prompt") or "")
        checks = [bool(candidate) == bool(expect.get("has_candidate"))]
        if "query" in expect:
            checks.append(bool(candidate) and candidate.get("query") == expect.get("query"))
        return all(checks), json.dumps(candidate, ensure_ascii=False, sort_keys=True)

    if kind == "research_job_reply":
        reply = app.format_research_job_reply(case.get("job") or {}, include_sources=bool(case.get("include_sources")))
        checks = []
        for item in expect.get("contains") or []:
            checks.append(item in reply)
        for item in expect.get("not_contains") or []:
            checks.append(item not in reply)
        return all(checks), f"reply={reply[:180]}"

    if kind == "action_result":
        result = action_result.for_detected_action(case.get("action") or {}, description=case.get("description") or "")
        checks = [
            result.get("status") == expect.get("status"),
            result.get("domain") == expect.get("domain"),
            result.get("action") == expect.get("action"),
            result.get("requires_confirmation") == expect.get("requires_confirmation"),
        ]
        return all(checks), json.dumps(result, ensure_ascii=False, sort_keys=True)

    if kind == "action_ledger":
        result = case.get("result") if isinstance(case.get("result"), dict) else {}
        entry = action_ledger.build_entry(
            result,
            prompt=case.get("prompt") or "",
            source=case.get("source") or "replay",
            now="2026-07-07T12:00:00",
        )
        formatted = action_ledger.format_for_prompt([entry])
        checks = []
        if "truth" in expect:
            checks.append(entry.get("truth") == expect.get("truth"))
        if "is_applied" in expect:
            checks.append(action_ledger.is_applied(entry) == expect.get("is_applied"))
        for item in expect.get("format_contains") or []:
            checks.append(item in formatted)
        for item in expect.get("format_not_contains") or []:
            checks.append(item not in formatted)
        return all(checks), json.dumps({"entry": entry, "formatted": formatted}, ensure_ascii=False, sort_keys=True)

    if kind == "memory_v2":
        decision = memory_v2.evaluate(case.get("prompt") or "", case.get("reply") or "", case.get("state"))
        candidates = decision.get("candidates") if isinstance(decision.get("candidates"), list) else []
        checks = [
            decision.get("decision") == expect.get("decision"),
        ]
        if "count" in expect:
            checks.append(len(candidates) == expect.get("count"))
        if "category" in expect:
            checks.append(any(item.get("category") == expect.get("category") for item in candidates))
        if "scope" in expect:
            checks.append(any(item.get("scope") == expect.get("scope") for item in candidates))
        if "value_contains" in expect:
            checks.append(any(str(expect.get("value_contains")) in str(item.get("value") or "") for item in candidates))
        if "key_contains" in expect:
            checks.append(any(str(expect.get("key_contains")) in str(item.get("key") or "") for item in candidates))
        return all(checks), json.dumps(decision, ensure_ascii=False, sort_keys=True)

    if kind == "signal_interpreter":
        signal = signal_interpreter.analyze(
            case.get("prompt") or "",
            history=case.get("history") or [],
            memory_map=case.get("memory_map") if isinstance(case.get("memory_map"), dict) else {},
            situation=case.get("situation") if isinstance(case.get("situation"), dict) else {},
        )
        checks = []
        expect_kinds = expect.get("kinds_contains") or []
        for item in expect_kinds:
            checks.append(item in (signal.get("kinds") or []))
        if "primary" in expect:
            checks.append(signal.get("primary") == expect.get("primary"))
        if "initiative_level" in expect:
            checks.append((signal.get("initiative") or {}).get("level") == expect.get("initiative_level"))
        if "boundary_active" in expect:
            checks.append(bool((signal.get("boundary") or {}).get("active")) == bool(expect.get("boundary_active")))
        if "tempo" in expect:
            checks.append(signal.get("tempo") == expect.get("tempo"))
        for item in expect.get("summary_contains") or []:
            checks.append(str(item) in str(signal.get("summary") or ""))
        return all(checks), json.dumps(signal, ensure_ascii=False, sort_keys=True)

    if kind == "voice_action_result":
        result = app.handle_voice_action_prompt_result(case.get("prompt") or "", [])
        result = result or {}
        checks = [
            result.get("status") == expect.get("status"),
            result.get("domain") == expect.get("domain"),
            result.get("action") == expect.get("action"),
        ]
        for item in expect.get("message_contains") or []:
            checks.append(item in str(result.get("message") or ""))
        payload = result.get("payload") if isinstance(result.get("payload"), dict) else {}
        tool_action = payload.get("tool_action") if isinstance(payload.get("tool_action"), dict) else {}
        if "payload_tool_intent" in expect:
            checks.append(tool_action.get("intent") == expect.get("payload_tool_intent"))
        if "payload_tool_missing_contains" in expect:
            checks.append(expect.get("payload_tool_missing_contains") in (tool_action.get("missing") or []))
        return all(checks), json.dumps(result, ensure_ascii=False, sort_keys=True)

    if kind == "clarification_flow":
        app.pop_pending_voice_action()
        app.pop_pending_voice_clarification()
        first = app.handle_voice_action_prompt_result(case.get("first_prompt") or "", [])
        pending_after_first = bool(app.peek_pending_voice_clarification())
        second = app.handle_voice_action_prompt_result(case.get("answer") or "", [])
        pending_after_second = bool(app.peek_pending_voice_clarification())
        result = second or {}
        payload = result.get("payload") if isinstance(result.get("payload"), dict) else {}
        tool_action = payload.get("tool_action") if isinstance(payload.get("tool_action"), dict) else {}
        checks = [
            bool(first) == bool(expect.get("first_has_result", True)),
            pending_after_first == expect.get("pending_after_first", True),
            result.get("domain") == expect.get("second_domain"),
        ]
        if "second_status_in" in expect:
            checks.append(result.get("status") in set(expect.get("second_status_in") or []))
        if "second_action_in" in expect:
            checks.append(result.get("action") in set(expect.get("second_action_in") or []))
        if "payload_tool_intent" in expect:
            checks.append(tool_action.get("intent") == expect.get("payload_tool_intent"))
        if "payload_tool_missing_not_contains" in expect:
            checks.append(expect.get("payload_tool_missing_not_contains") not in (tool_action.get("missing") or []))
        for key, value in (expect.get("payload_tool_slots") or {}).items():
            checks.append((tool_action.get("slots") or {}).get(key) == value)
        if "pending_after_second" in expect:
            checks.append(pending_after_second == expect.get("pending_after_second"))
        app.pop_pending_voice_action()
        app.pop_pending_voice_clarification()
        return all(checks), json.dumps({
            "first": first,
            "pending_after_first": pending_after_first,
            "second": second,
            "pending_after_second": pending_after_second,
        }, ensure_ascii=False, sort_keys=True)

    if kind == "direct_reply":
        if case.get("clear_pending"):
            app.pop_pending_voice_action()
            app.pop_pending_voice_clarification()
        reply = app.resolve_direct_voice_chat_reply(case.get("prompt") or "", case.get("history") or [], app.default_agata_mood())
        has_reply = bool(reply and reply.get("reply"))
        checks = [has_reply == expect.get("has_direct_reply")]
        text = str((reply or {}).get("reply") or "")
        for item in expect.get("reply_contains") or []:
            checks.append(str(item) in text)
        for item in expect.get("reply_not_contains") or []:
            checks.append(str(item) not in text)
        if case.get("clear_pending"):
            app.pop_pending_voice_action()
            app.pop_pending_voice_clarification()
        return all(checks), f"has_direct_reply={has_reply}; reply={text[:220]}"

    if kind == "normalize_reply":
        text = app.agata_validation.normalize_agata_reply(case.get("reply") or "")
        checks = []
        for item in expect.get("contains") or []:
            checks.append(str(item) in text)
        for item in expect.get("not_contains") or []:
            checks.append(str(item) not in text)
        if "role_confusion" in expect:
            checks.append(
                app.agata_validation.has_sensual_role_confusion(
                    text,
                    {"sensual_mode": True, "cleaned": case.get("prompt") or ""},
                )
                == expect.get("role_confusion")
            )
        return all(checks), f"normalized={text[:220]}"

    if kind == "place_learning":
        spec = app.user_place_learning_spec(case.get("prompt") or "", history=case.get("history") or [])
        checks = [bool(spec) == bool(expect.get("has_spec"))]
        if "kind" in expect:
            checks.append(bool(spec) and spec.get("kind") == expect.get("kind"))
        if "name_contains" in expect:
            checks.append(bool(spec) and str(expect.get("name_contains")) in str(spec.get("name") or ""))
        return all(checks), json.dumps(spec, ensure_ascii=False, sort_keys=True)

    if kind == "scene_question":
        status = app.is_agata_scene_status_question(case.get("prompt") or "")
        fact = app.is_agata_scene_fact_question(case.get("prompt") or "")
        checks = [
            status == bool(expect.get("status_question")),
            fact == bool(expect.get("fact_question")),
        ]
        return all(checks), json.dumps({"status_question": status, "fact_question": fact}, ensure_ascii=False, sort_keys=True)

    if kind == "sensual_signal":
        prompt = case.get("prompt") or ""
        checks = []
        if "renewed_initiative" in expect:
            checks.append(app.is_sensual_renewed_initiative(prompt) == expect.get("renewed_initiative"))
        if "initiative" in expect:
            checks.append(app.is_sensual_initiative_request(prompt) == expect.get("initiative"))
        if "intensity" in expect:
            checks.append(app.is_sensual_intensity_request(prompt) == expect.get("intensity"))
        if "action_followup" in expect:
            checks.append(app.is_sensual_action_followup(prompt) == expect.get("action_followup"))
        if "nonrelease_touch" in expect:
            checks.append(app.is_nonrelease_intimate_touch(prompt) == expect.get("nonrelease_touch"))
        if "desire_guess" in expect:
            checks.append(app.is_user_desire_guess_question(prompt) == expect.get("desire_guess"))
        if "passive_loop" in expect:
            checks.append(app.has_sensual_passive_pacing_loop(case.get("reply") or "") == expect.get("passive_loop"))
        return all(checks), json.dumps({
            "renewed_initiative": app.is_sensual_renewed_initiative(prompt),
            "initiative": app.is_sensual_initiative_request(prompt),
            "intensity": app.is_sensual_intensity_request(prompt),
            "action_followup": app.is_sensual_action_followup(prompt),
            "nonrelease_touch": app.is_nonrelease_intimate_touch(prompt),
            "desire_guess": app.is_user_desire_guess_question(prompt),
            "passive_loop": app.has_sensual_passive_pacing_loop(case.get("reply") or ""),
        }, ensure_ascii=False, sort_keys=True)

    if kind == "pre_ui_validation":
        ctx = dict(case.get("ctx") or {})
        before = case.get("reply") or ""
        after = app.pre_ui_validate_voice_reply(before, ctx, [])
        changed = after != before
        checks = []
        if "changed" in expect:
            checks.append(changed == expect.get("changed"))
        for item in expect.get("after_contains") or []:
            checks.append(str(item) in after)
        for item in expect.get("after_not_contains") or []:
            checks.append(str(item) not in after)
        return all(checks), f"changed={changed}; after={after[:160]}"

    if kind == "finalize_reply":
        ctx = dict(case.get("ctx") or {})
        ctx.setdefault("max_chars", 1000)
        before = case.get("reply") or ""
        after = app.finalize_ollama_voice_reply(before, ctx, case.get("history") or [])
        changed = after != before
        checks = []
        if "changed" in expect:
            checks.append(changed == expect.get("changed"))
        for item in expect.get("contains") or []:
            checks.append(str(item) in after)
        for item in expect.get("not_contains") or []:
            checks.append(str(item) not in after)
        return all(checks), f"changed={changed}; after={after[:220]}"

    if kind == "repair_loop":
        ctx = dict(case.get("ctx") or {})
        critique = app.agata_critic.evaluate(case.get("reply") or "", ctx=ctx, plan=ctx.get("response_plan"))
        decision = repair_loop.decide(
            status=case.get("status") or "approved",
            reason=case.get("reason") or "",
            critique=critique,
            ctx=ctx,
        )
        checks = [
            decision.get("ok") == expect.get("ok"),
            decision.get("needs_repair") == expect.get("needs_repair"),
        ]
        if "fallback_kind" in expect:
            checks.append(decision.get("fallback_kind") == expect.get("fallback_kind"))
        for item in expect.get("issues_contains") or []:
            checks.append(item in (decision.get("issues") or []))
        return all(checks), json.dumps(decision, ensure_ascii=False, sort_keys=True)

    if kind == "situation_engine":
        base_state = app.default_agata_session_state()
        case_state = case.get("state") if isinstance(case.get("state"), dict) else {}
        if isinstance(case_state.get("scene"), dict):
            base_state["scene"].update(case_state["scene"])
        if isinstance(case_state.get("active_world"), dict):
            base_state["active_world"].update(case_state["active_world"])
        result = situation_engine.evaluate(
            prompt=case.get("prompt") or "",
            history=case.get("history") or [],
            session_state=base_state,
            memory_map=case.get("memory_map") if isinstance(case.get("memory_map"), dict) else {},
            current_place=case.get("place") if isinstance(case.get("place"), dict) else {},
            temporal=temporal.analyze(case.get("prompt") or "", history=case.get("history") or [], now=parse_case_now(case)),
            now=parse_case_now(case),
        )
        checks = []
        if "rhythm_phase" in expect:
            checks.append((result.get("rhythm") or {}).get("phase") == expect.get("rhythm_phase"))
        if "temporal_primary" in expect:
            checks.append((result.get("temporal") or {}).get("primary") == expect.get("temporal_primary"))
        if "temporal_current" in expect:
            checks.append(bool((result.get("temporal") or {}).get("current")) == bool(expect.get("temporal_current")))
        if "energy_label" in expect:
            checks.append((result.get("energy") or {}).get("label") == expect.get("energy_label"))
        if "life_routine_contains" in expect:
            checks.append(str(expect.get("life_routine_contains")) in str((result.get("life") or {}).get("routine") or ""))
        if "life_loop_contains" in expect:
            checks.append(str(expect.get("life_loop_contains")) in str((result.get("life") or {}).get("open_loop") or ""))
        for item in expect.get("summary_contains") or []:
            checks.append(str(item) in str(result.get("summary") or ""))
        confidence = result.get("confidence_state") if isinstance(result.get("confidence_state"), dict) else {}
        for item in expect.get("confirmed_contains") or []:
            checks.append(any(str(item) in str(entry.get("value") or "") for entry in confidence.get("confirmed") or []))
        for item in expect.get("stale_contains") or []:
            checks.append(any(str(item) in str(entry.get("value") or "") or str(item) in str(entry.get("reason") or "") for entry in confidence.get("stale") or []))
        return all(checks), json.dumps(result, ensure_ascii=False, sort_keys=True)

    if kind == "runtime_turn":
        turn = runtime.build_turn(
            prompt=case.get("prompt") or "",
            history=case.get("history") or [],
            session_state=case.get("state") if isinstance(case.get("state"), dict) else app.default_agata_session_state(),
            current_place=case.get("place") if isinstance(case.get("place"), dict) else {},
            pending_action=case.get("pending_action") if isinstance(case.get("pending_action"), dict) else None,
            last_action_result=case.get("last_action_result") if isinstance(case.get("last_action_result"), dict) else None,
            direct_candidate=bool(case.get("direct_candidate")),
            now=parse_case_now(case),
        )
        checks = []
        if "policy_action" in expect:
            checks.append((turn.get("policy_decision") or {}).get("action") == expect.get("policy_action"))
        if "has_situation" in expect:
            checks.append(bool(turn.get("situation")) == bool(expect.get("has_situation")))
        if "signal_primary" in expect:
            checks.append((turn.get("signal") or {}).get("primary") == expect.get("signal_primary"))
        if "signal_initiative_level" in expect:
            checks.append(((turn.get("signal") or {}).get("initiative") or {}).get("level") == expect.get("signal_initiative_level"))
        if "temporal_primary" in expect:
            checks.append((turn.get("temporal") or {}).get("primary") == expect.get("temporal_primary"))
        if "temporal_current" in expect:
            checks.append(bool((turn.get("temporal") or {}).get("current")) == bool(expect.get("temporal_current")))
        if "rhythm_phase" in expect:
            checks.append(((turn.get("situation") or {}).get("rhythm") or {}).get("phase") == expect.get("rhythm_phase"))
        if "confidence_bucket" in expect:
            confidence = turn.get("confidence_state") if isinstance(turn.get("confidence_state"), dict) else {}
            checks.append(bool(confidence.get(expect.get("confidence_bucket"))))
        if "session_scene_active" in expect:
            scene = (turn.get("session_state") or {}).get("scene") if isinstance(turn.get("session_state"), dict) else {}
            checks.append(bool((scene or {}).get("active")) == bool(expect.get("session_scene_active")))
        if "session_active_mode" in expect:
            active = (turn.get("session_state") or {}).get("active_world") if isinstance(turn.get("session_state"), dict) else {}
            checks.append(str((active or {}).get("mode") or "") == str(expect.get("session_active_mode") or ""))
        for item in expect.get("situation_contains") or []:
            checks.append(str(item) in json.dumps(turn.get("situation") or {}, ensure_ascii=False))
        for item in expect.get("response_forbidden_contains") or []:
            checks.append(str(item) in (turn.get("response_plan") or {}).get("forbidden_content", []))
        for item in expect.get("response_allowed_contains") or []:
            checks.append(str(item) in (turn.get("response_plan") or {}).get("allowed_content", []))
        for item in expect.get("response_next_action_contains") or []:
            checks.append(str(item) in str((turn.get("response_plan") or {}).get("next_action") or ""))
        for item in expect.get("task_last_action_contains") or []:
            task = (turn.get("situation") or {}).get("task") if isinstance((turn.get("situation") or {}).get("task"), dict) else {}
            checks.append(str(item) in str(task.get("last_action_result") or ""))
        return all(checks), json.dumps({
            "policy": turn.get("policy_decision"),
            "situation": turn.get("situation"),
            "response_plan": turn.get("response_plan"),
        }, ensure_ascii=False, sort_keys=True)

    if kind == "planning_overview":
        plan = app.build_planning_overview()
        slots = plan.get("time_slots") if isinstance(plan.get("time_slots"), dict) else {}
        checks = []
        if "has_time_slots" in expect:
            checks.append(bool(slots) == bool(expect.get("has_time_slots")))
        for key in expect.get("time_slots_keys") or []:
            checks.append(key in slots)
        if "next_action_has_slot_hint_key" in expect:
            next_action = plan.get("next_action") if isinstance(plan.get("next_action"), dict) else {}
            checks.append(("slot_hint" in next_action) == bool(expect.get("next_action_has_slot_hint_key")))
        if "free_by_day_min_count" in expect:
            checks.append(len(slots.get("free_by_day") or []) >= int(expect.get("free_by_day_min_count") or 0))
        return all(checks), json.dumps({
            "next_action": plan.get("next_action"),
            "time_slots": {
                "horizon_days": slots.get("horizon_days"),
                "free_days": len(slots.get("free_by_day") or []),
                "suggestions": len(slots.get("suggestions") or []),
                "unscheduled": len(slots.get("unscheduled_tasks") or []),
            },
        }, ensure_ascii=False, sort_keys=True)

    if kind == "replay_inbox":
        analysis = replay_inbox.analyze_last_turn(
            case.get("history") or [],
            last_action_result=case.get("last_action_result") if isinstance(case.get("last_action_result"), dict) else None,
        )
        checks = []
        if "failure_type" in expect:
            checks.append(analysis.get("failure_type") == expect.get("failure_type"))
        if "status" in expect:
            checks.append(analysis.get("status") == expect.get("status"))
        if "candidate_kind" in expect:
            checks.append((analysis.get("candidate") or {}).get("kind") == expect.get("candidate_kind"))
        if "replay_candidate" in expect:
            checks.append(bool(analysis.get("replay_candidate")) == bool(expect.get("replay_candidate")))
        return all(checks), json.dumps(analysis, ensure_ascii=False, sort_keys=True)

    if kind == "replay_case_from_inbox_item":
        generated = app.replay_case_from_inbox_item(case.get("item") if isinstance(case.get("item"), dict) else {})
        checks = []
        if "case_kind" in expect:
            checks.append(generated.get("kind") == expect.get("case_kind"))
        if "name_contains" in expect:
            checks.append(str(expect.get("name_contains")) in str(generated.get("name") or ""))
        if "history_count" in expect:
            checks.append(len(generated.get("history") or []) == expect.get("history_count"))
        return all(checks), json.dumps(generated, ensure_ascii=False, sort_keys=True)

    return False, f"unknown kind {kind!r}"


def compact(value: dict) -> str:
    keys = ("primary_intent", "secondary_intents", "scene_mode", "direct_reply_allowed", "side_effects")
    return json.dumps({key: value.get(key) for key in keys}, ensure_ascii=False, sort_keys=True)


def compact_policy(value: dict) -> str:
    keys = ("action", "tool_domain", "requires_confirmation", "confidence")
    return json.dumps({key: value.get(key) for key in keys}, ensure_ascii=False, sort_keys=True)


def parse_case_now(case: dict) -> datetime | None:
    raw = str(case.get("now") or "").strip()
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        return None


if __name__ == "__main__":
    raise SystemExit(main())
