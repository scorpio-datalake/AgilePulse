import json
from datetime import date, datetime, timezone
from typing import Annotated

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from app.access import ACTION_REFUSED, RECORD_HIDDEN, access_scope, allows
from app.navigation import group_breadcrumb, shell
from app.store import Database, get_store

AGENT_NAME = "planning-assistant"
NEEDS_TWO_TEAMS = "A dependency draft needs two teams."
NEEDS_FEATURE = "A dependency draft needs a feature on this value stream."
NEEDS_LEARNING = "A risk draft needs a promoted learning."
INSIDE_LIMIT = "Work in progress is inside the limit."
DRAFT_SETTLED = "That draft is already settled."


def dependency_text(providing: str, asking: str, feature: str) -> str:
    return f"{providing} supplies what {asking} needs for {feature}."


def split_text(name: str) -> str:
    return f"Split {name} into a feature and a platform item."


def split_items(name: str) -> list[dict]:
    return [
        {"name": f"{name} for the picker", "kind": "feature"},
        {"name": f"{name} shared service", "kind": "platform"},
    ]


def priority_numbers(name: str) -> dict:
    size = max(len(name), 1)
    return {
        "value_sooner": size % 5 + 1,
        "urgency": 3,
        "risk": 2,
        "economic_size": 4,
    }


def priority_text(name: str, numbers: dict) -> str:
    return (
        f"Suggested priority for {name}: value {numbers['value_sooner']}, "
        f"urgency {numbers['urgency']}, risk {numbers['risk']}, size {numbers['economic_size']}."
    )


def risk_text(statement: str) -> str:
    return f"Suggested risk from a promoted learning: {statement}"


def wip_text(team: str, count: int, limit: int) -> str:
    noun = "story" if count == 1 else "stories"
    return f"{team} has {count} {noun} in Build and the limit is {limit}."


def register_assistants(app: FastAPI, templates: Jinja2Templates, signed_in_user, sign_in, edit_blocked, hidden) -> None:
    def assist_page(request, store, signed_in, mode, title, subject_kind, subject_id, crumbs, error, status_code=200, **extra):
        return templates.TemplateResponse(
            request,
            "assist.html",
            {
                "mode": mode,
                "title": title,
                "subject_id": subject_id,
                "drafts": store.list_assistant_drafts(signed_in["organization_id"], subject_kind, subject_id),
                "error": error,
                "breadcrumb": crumbs,
                **extra,
                **shell(store, signed_in["organization_id"], None, user_id=signed_in["id"]),
            },
            status_code=status_code,
        )

    @app.get("/cycles/{cycle_id}/assist")
    def get_cycle_assist(request: Request, store: Annotated[Database, Depends(get_store)], cycle_id: int):
        signed_in = signed_in_user(request, store)
        if signed_in is None:
            return sign_in()
        cycle, group, blocked = _cycle(store, signed_in, hidden, cycle_id)
        if blocked is not None:
            return _refused(request, templates, store, signed_in, blocked)
        return assist_page(
            request, store, signed_in, "cycle", cycle["name"], "cycle", cycle_id,
            _crumbs(store, signed_in, group, cycle["name"]), None,
            teams=store.list_teams(group["id"]),
        )

    @app.post("/cycles/{cycle_id}/assist/dependency")
    def post_dependency(request: Request, store: Annotated[Database, Depends(get_store)], cycle_id: int):
        signed_in, cycle, group, denied = _editable_cycle(request, store, signed_in_user, sign_in, edit_blocked, hidden, templates, cycle_id)
        if denied is not None:
            return denied
        teams = store.list_teams(group["id"])
        features = store.features_for_stream(group["value_stream_id"])
        people = store.list_people(signed_in["organization_id"])
        if len(teams) < 2:
            return assist_page(request, store, signed_in, "cycle", cycle["name"], "cycle", cycle_id, _crumbs(store, signed_in, group, cycle["name"]), NEEDS_TWO_TEAMS, 422, teams=teams)
        if not features or not people:
            return assist_page(request, store, signed_in, "cycle", cycle["name"], "cycle", cycle_id, _crumbs(store, signed_in, group, cycle["name"]), NEEDS_FEATURE, 422, teams=teams)
        today = date.today().isoformat()
        body = dependency_text(teams[1]["name"], teams[0]["name"], features[0]["name"])
        payload = {
            "cycle_id": cycle_id,
            "description": body,
            "owner_person_id": people[0]["id"],
            "needed_by": today,
            "opened_on": today,
            "status": "open",
            "providing_team_id": teams[1]["id"],
            "evidence_kind": "feature",
            "evidence_id": features[0]["id"],
        }
        _keep_draft(store, signed_in, "dependency", "cycle", cycle_id, body, payload, f"/cycles/{cycle_id}/assist")
        return RedirectResponse(f"/cycles/{cycle_id}/assist", status_code=303)

    @app.post("/cycles/{cycle_id}/assist/risk")
    def post_risk(request: Request, store: Annotated[Database, Depends(get_store)], cycle_id: int):
        signed_in, cycle, group, denied = _editable_cycle(request, store, signed_in_user, sign_in, edit_blocked, hidden, templates, cycle_id)
        if denied is not None:
            return denied
        learnings = store.list_group_promoted(group["id"])
        features = store.features_for_stream(group["value_stream_id"])
        teams = store.list_teams(group["id"])
        if not learnings or not features:
            return assist_page(request, store, signed_in, "cycle", cycle["name"], "cycle", cycle_id, _crumbs(store, signed_in, group, cycle["name"]), NEEDS_LEARNING, 422, teams=teams)
        body = risk_text(learnings[0]["statement"])
        payload = {
            "cycle_id": cycle_id,
            "description": body,
            "state": "owned",
            "evidence_kind": "feature",
            "evidence_id": features[0]["id"],
        }
        _keep_draft(store, signed_in, "risk", "cycle", cycle_id, body, payload, f"/cycles/{cycle_id}/assist")
        return RedirectResponse(f"/cycles/{cycle_id}/assist", status_code=303)

    @app.post("/cycles/{cycle_id}/assist/wip")
    def post_wip(
        request: Request,
        store: Annotated[Database, Depends(get_store)],
        cycle_id: int,
        team_id: Annotated[str, Form()] = "",
    ):
        signed_in, cycle, group, denied = _editable_cycle(request, store, signed_in_user, sign_in, edit_blocked, hidden, templates, cycle_id)
        if denied is not None:
            return denied
        teams = store.list_teams(group["id"])
        try:
            parsed = int(team_id)
        except ValueError:
            parsed = 0
        team = next((item for item in teams if item["id"] == parsed), None)
        breach = None if team is None else _wip_breach(store, team)
        if breach is None:
            return assist_page(request, store, signed_in, "cycle", cycle["name"], "cycle", cycle_id, _crumbs(store, signed_in, group, cycle["name"]), INSIDE_LIMIT, 422, teams=teams)
        iteration, count, story = breach
        body = wip_text(team["name"], count, team["wip_limit"])
        payload = {
            "evidence_kind": "story",
            "evidence_id": story["id"],
            "iteration_id": iteration["id"],
        }
        _keep_draft(store, signed_in, "wip", "cycle", cycle_id, body, payload, f"/cycles/{cycle_id}/assist")
        return RedirectResponse(f"/cycles/{cycle_id}/assist", status_code=303)

    @app.get("/initiatives/{initiative_id}/assist")
    def get_initiative_assist(request: Request, store: Annotated[Database, Depends(get_store)], initiative_id: int):
        signed_in = signed_in_user(request, store)
        if signed_in is None:
            return sign_in()
        initiative, denied = _initiative(request, templates, store, signed_in, initiative_id)
        if denied is not None:
            return denied
        return assist_page(
            request, store, signed_in, "initiative", initiative["name"], "initiative", initiative_id,
            [{"name": initiative["name"], "href": f"/initiatives/{initiative_id}"}, {"name": "Planning assistant", "href": None}],
            None,
        )

    @app.post("/initiatives/{initiative_id}/assist/split")
    def post_split(request: Request, store: Annotated[Database, Depends(get_store)], initiative_id: int):
        signed_in = signed_in_user(request, store)
        if signed_in is None:
            return sign_in()
        initiative, denied = _initiative(request, templates, store, signed_in, initiative_id)
        if denied is not None:
            return denied
        if edit_blocked(store, signed_in) is not None:
            return _refused(request, templates, store, signed_in, ACTION_REFUSED)
        body = split_text(initiative["name"])
        payload = {"initiative_id": initiative_id, "items": split_items(initiative["name"])}
        _keep_draft(store, signed_in, "split", "initiative", initiative_id, body, payload, f"/initiatives/{initiative_id}/assist")
        return RedirectResponse(f"/initiatives/{initiative_id}/assist", status_code=303)

    @app.get("/features/{feature_id}/assist")
    def get_feature_assist(request: Request, store: Annotated[Database, Depends(get_store)], feature_id: int):
        signed_in = signed_in_user(request, store)
        if signed_in is None:
            return sign_in()
        feature, denied = _feature(request, templates, store, signed_in, feature_id)
        if denied is not None:
            return denied
        return assist_page(
            request, store, signed_in, "feature", feature["name"], "feature", feature_id,
            [{"name": feature["name"], "href": f"/features/{feature_id}"}, {"name": "Planning assistant", "href": None}],
            None,
        )

    @app.post("/features/{feature_id}/assist/priority")
    def post_priority(request: Request, store: Annotated[Database, Depends(get_store)], feature_id: int):
        signed_in = signed_in_user(request, store)
        if signed_in is None:
            return sign_in()
        feature, denied = _feature(request, templates, store, signed_in, feature_id)
        if denied is not None:
            return denied
        if edit_blocked(store, signed_in) is not None:
            return _refused(request, templates, store, signed_in, ACTION_REFUSED)
        numbers = priority_numbers(feature["name"])
        body = priority_text(feature["name"], numbers)
        payload = {"feature_id": feature_id, **numbers, "evidence_kind": "feature", "evidence_id": feature_id}
        _keep_draft(store, signed_in, "priority", "feature", feature_id, body, payload, f"/features/{feature_id}/assist")
        return RedirectResponse(f"/features/{feature_id}/assist", status_code=303)

    @app.post("/assistant-drafts/{draft_id}/accept")
    def post_accept(request: Request, store: Annotated[Database, Depends(get_store)], draft_id: int):
        return _settle(request, store, signed_in_user, sign_in, edit_blocked, templates, draft_id, accept=True)

    @app.post("/assistant-drafts/{draft_id}/reject")
    def post_reject(request: Request, store: Annotated[Database, Depends(get_store)], draft_id: int):
        return _settle(request, store, signed_in_user, sign_in, edit_blocked, templates, draft_id, accept=False)


def _keep_draft(store, signed_in, kind, subject_kind, subject_id, body, payload, return_path) -> None:
    store.save_assistant_draft(
        organization_id=signed_in["organization_id"],
        kind=kind,
        subject_kind=subject_kind,
        subject_id=subject_id,
        body=body,
        payload=json.dumps(payload),
        agent_name=AGENT_NAME,
        return_path=return_path,
    )


def _settle(request, store, signed_in_user, sign_in, edit_blocked, templates, draft_id: int, accept: bool):
    signed_in = signed_in_user(request, store)
    if signed_in is None:
        return sign_in()
    draft = store.get_assistant_draft(signed_in["organization_id"], draft_id)
    if draft is None:
        raise HTTPException(status_code=404)
    if edit_blocked(store, signed_in) is not None:
        return _refused(request, templates, store, signed_in, ACTION_REFUSED)
    if draft["status"] != "pending":
        return _refused(request, templates, store, signed_in, DRAFT_SETTLED)
    if not accept:
        store.delete_assistant_draft(signed_in["organization_id"], draft_id)
        return RedirectResponse(draft["return_path"], status_code=303)
    if not store.settle_assistant_draft(signed_in["organization_id"], draft_id, "accepted"):
        return _refused(request, templates, store, signed_in, DRAFT_SETTLED)
    payload = json.loads(draft["payload"])
    _apply(store, signed_in["organization_id"], draft, payload)
    return RedirectResponse(draft["return_path"], status_code=303)


def _apply(store, organization_id: int, draft: dict, payload: dict) -> None:
    if draft["kind"] == "dependency":
        store.add_dependency(
            organization_id,
            payload["cycle_id"],
            description=payload["description"],
            owner_person_id=payload["owner_person_id"],
            needed_by=payload["needed_by"],
            opened_on=payload["opened_on"],
            status=payload["status"],
            providing_team_id=payload["providing_team_id"],
        )
        _evidence(store, organization_id, payload, draft["body"])
    elif draft["kind"] == "risk":
        store.add_risk(organization_id, payload["cycle_id"], payload["description"], payload["state"])
        _evidence(store, organization_id, payload, draft["body"])
    elif draft["kind"] == "priority":
        store.set_feature_priority(
            organization_id,
            payload["feature_id"],
            payload["value_sooner"],
            payload["urgency"],
            payload["risk"],
            payload["economic_size"],
        )
        _evidence(store, organization_id, payload, draft["body"])
    elif draft["kind"] == "wip":
        _evidence(store, organization_id, payload, draft["body"])
    elif draft["kind"] == "split":
        for item in payload["items"]:
            created = store.create_feature(organization_id, payload["initiative_id"], item["name"], item["kind"])
            if created is not None:
                _evidence(
                    store,
                    organization_id,
                    {"evidence_kind": "feature", "evidence_id": created},
                    draft["body"],
                )


def _evidence(store, organization_id: int, payload: dict, body: str) -> None:
    store.add_evidence(
        organization_id,
        payload["evidence_kind"],
        payload["evidence_id"],
        "accepted a planning draft",
        "agent",
        AGENT_NAME,
        datetime.now(timezone.utc).isoformat(),
        "",
        body,
    )


def _wip_breach(store, team: dict):
    for iteration in store.list_iterations(team["id"]):
        count = store.build_count(iteration["id"])
        if count >= team["wip_limit"]:
            story = next(
                (item for item in store.list_iteration_board(iteration["id"]) if item["stage"] == "Build"),
                None,
            )
            if story is not None:
                return iteration, count, story
    return None


def _crumbs(store, signed_in, group, cycle_name):
    crumbs = group_breadcrumb(store, signed_in["organization_id"], group)
    crumbs[-1] = {"name": group["name"], "href": f"/delivery-groups/{group['id']}"}
    crumbs.append({"name": cycle_name, "href": None})
    crumbs.append({"name": "Planning assistant", "href": None})
    return crumbs


def _cycle(store, signed_in, hidden, cycle_id: int):
    cycle = store.get_cycle(signed_in["organization_id"], cycle_id)
    if cycle is None:
        raise HTTPException(status_code=404)
    blocked = hidden(store, signed_in, "group", cycle["delivery_group_id"])
    group = store.get_delivery_group(signed_in["organization_id"], cycle["delivery_group_id"])
    return cycle, group, blocked


def _editable_cycle(request, store, signed_in_user, sign_in, edit_blocked, hidden, templates, cycle_id):
    signed_in = signed_in_user(request, store)
    if signed_in is None:
        return None, None, None, sign_in()
    cycle, group, blocked = _cycle(store, signed_in, hidden, cycle_id)
    if blocked is not None:
        return signed_in, cycle, group, _refused(request, templates, store, signed_in, blocked)
    if edit_blocked(store, signed_in) is not None:
        return signed_in, cycle, group, _refused(request, templates, store, signed_in, ACTION_REFUSED)
    return signed_in, cycle, group, None


def _initiative(request, templates, store, signed_in, initiative_id: int):
    initiative = store.get_initiative(signed_in["organization_id"], initiative_id)
    if initiative is None:
        raise HTTPException(status_code=404)
    goal = store.get_goal(signed_in["organization_id"], initiative["goal_id"])
    if goal is None or not allows(access_scope(store, signed_in["id"]), "stream", goal["value_stream_id"]):
        return None, _refused(request, templates, store, signed_in, RECORD_HIDDEN)
    return initiative, None


def _feature(request, templates, store, signed_in, feature_id: int):
    feature = store.get_feature(signed_in["organization_id"], feature_id)
    if feature is None:
        raise HTTPException(status_code=404)
    initiative, denied = _initiative(request, templates, store, signed_in, feature["initiative_id"])
    if denied is not None or initiative is None:
        return None, denied
    return feature, None


def _refused(request, templates, store, signed_in, message):
    return templates.TemplateResponse(
        request,
        "refused.html",
        {"message": message, **shell(store, signed_in["organization_id"], None, user_id=signed_in["id"])},
        status_code=422,
    )
