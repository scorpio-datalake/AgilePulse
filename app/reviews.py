from datetime import date
from typing import Annotated

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError

from app.access import ACTION_REFUSED
from app.navigation import group_breadcrumb, shell
from app.schemas import ObservationForm, ReviewDecisionForm
from app.store import Database, get_store

ALREADY_OPEN = "This iteration already has an evidence review."
NOT_ENDED = "An evidence review at the boundary waits until the iteration has ended."
SESSION_CLOSED = "This evidence review is closed."
OBSERVATION_REFUSED = "An observation needs a metric, a customer comment, or a demo note."
DECISION_REFUSED = "A decision needs a choice, a statement, and a work item, outcome, or capacity note."
LEARNING_REFUSED = "That learning was not promoted."
TARGET_REFUSED = "That decision target is not on this delivery group."


def register_reviews(app: FastAPI, templates: Jinja2Templates, signed_in_user, sign_in, edit_blocked, hidden) -> None:
    def render(request, store, signed_in, template, breadcrumb, status_code=200, **context):
        context.update(shell(store, signed_in["organization_id"], "delivery_group", context.get("group_id"), signed_in["id"]))
        context["breadcrumb"] = breadcrumb
        return templates.TemplateResponse(request, template, context, status_code=status_code)

    def reviews_page(request, store, signed_in, group_id: int, error, status_code=200):
        group = store.get_delivery_group(signed_in["organization_id"], group_id)
        if group is None:
            raise HTTPException(status_code=404)
        blocked = hidden(store, signed_in, "group", group_id)
        if blocked is not None:
            return _refused(request, templates, store, signed_in, blocked)
        crumbs = group_breadcrumb(store, signed_in["organization_id"], group)
        crumbs[-1] = {"name": group["name"], "href": f"/delivery-groups/{group_id}"}
        crumbs.append({"name": "Evidence reviews", "href": None})
        today = date.today().isoformat()
        iterations = [
            item for item in store.list_group_iterations(group_id) if item["ends_on"] <= today
        ]
        return render(
            request,
            store,
            signed_in,
            "reviews.html",
            crumbs,
            status_code,
            group_id=group_id,
            group=group,
            sessions=store.list_evidence_sessions(group_id),
            iterations=iterations,
            error=error,
        )

    def session_page(request, store, signed_in, session_id: int, error, status_code=200):
        organization_id = signed_in["organization_id"]
        review = store.get_evidence_session(organization_id, session_id)
        if review is None:
            raise HTTPException(status_code=404)
        blocked = hidden(store, signed_in, "group", review["delivery_group_id"])
        if blocked is not None:
            return _refused(request, templates, store, signed_in, blocked)
        group = store.get_delivery_group(organization_id, review["delivery_group_id"])
        crumbs = group_breadcrumb(store, organization_id, group)
        crumbs[-1] = {"name": group["name"], "href": f"/delivery-groups/{group['id']}"}
        crumbs.append({"name": "Evidence review", "href": None})
        facilitator = None
        if review["facilitator_person_id"] is not None:
            facilitator = store.get_person(organization_id, review["facilitator_person_id"])
        targets = []
        for feature in store.features_for_stream(group["value_stream_id"]):
            targets.append({"value": f"feature:{feature['id']}", "label": f"Feature: {feature['name']}"})
        for story in store.stories_for_group(group["id"]):
            targets.append({"value": f"story:{story['id']}", "label": f"Story: {story['name']}"})
        for cycle in store.list_cycles(group["id"]):
            for outcome in store.list_cycle_outcomes(cycle["id"]):
                targets.append({"value": f"outcome:{outcome['id']}", "label": f"Outcome: {outcome['description']}"})
        return render(
            request,
            store,
            signed_in,
            "review.html",
            crumbs,
            status_code,
            group_id=group["id"],
            group=group,
            review=review,
            facilitator=facilitator,
            observations=store.list_observations(session_id),
            choices=store.list_choices(session_id),
            attached=store.list_session_learnings(session_id),
            learnings=store.list_group_promoted(group["id"]),
            targets=targets,
            error=error,
        )

    @app.get("/delivery-groups/{group_id}/reviews")
    def get_reviews(request: Request, store: Annotated[Database, Depends(get_store)], group_id: int):
        signed_in = signed_in_user(request, store)
        if signed_in is None:
            return sign_in()
        return reviews_page(request, store, signed_in, group_id, None)

    @app.post("/delivery-groups/{group_id}/reviews")
    def post_review(
        request: Request,
        store: Annotated[Database, Depends(get_store)],
        group_id: int,
        kind: Annotated[str, Form()] = "",
        iteration_id: Annotated[str, Form()] = "",
    ):
        signed_in = signed_in_user(request, store)
        if signed_in is None:
            return sign_in()
        if store.get_delivery_group(signed_in["organization_id"], group_id) is None:
            raise HTTPException(status_code=404)
        if hidden(store, signed_in, "group", group_id) is not None:
            return reviews_page(request, store, signed_in, group_id, "That record is not available.", 422)
        if edit_blocked(store, signed_in) is not None:
            return reviews_page(request, store, signed_in, group_id, ACTION_REFUSED, 422)
        today = date.today().isoformat()
        iteration = None
        if kind == "extra":
            iteration_key = None
        elif kind == "boundary":
            try:
                iteration_key = int(iteration_id)
            except ValueError:
                return reviews_page(request, store, signed_in, group_id, NOT_ENDED, 422)
            iteration = next(
                (item for item in store.list_group_iterations(group_id) if item["id"] == iteration_key),
                None,
            )
            if iteration is None or iteration["ends_on"] > today:
                return reviews_page(request, store, signed_in, group_id, NOT_ENDED, 422)
            if any(item["iteration_id"] == iteration_key for item in store.list_evidence_sessions(group_id)):
                return reviews_page(request, store, signed_in, group_id, ALREADY_OPEN, 422)
        else:
            return reviews_page(request, store, signed_in, group_id, NOT_ENDED, 422)
        facilitator = store.facilitator_person_id(signed_in["organization_id"], group_id)
        created = store.open_evidence_session(
            signed_in["organization_id"],
            group_id,
            kind,
            iteration_key,
            today,
            facilitator,
        )
        return RedirectResponse(f"/reviews/{created}", status_code=303)

    @app.get("/reviews/{session_id}")
    def get_review(request: Request, store: Annotated[Database, Depends(get_store)], session_id: int):
        signed_in = signed_in_user(request, store)
        if signed_in is None:
            return sign_in()
        return session_page(request, store, signed_in, session_id, None)

    @app.post("/reviews/{session_id}/observations")
    def post_observation(
        request: Request,
        store: Annotated[Database, Depends(get_store)],
        session_id: int,
        kind: Annotated[str, Form()] = "",
        body: Annotated[str, Form()] = "",
    ):
        signed_in, review, blocked = _open_review(request, templates, store, signed_in_user, sign_in, edit_blocked, hidden, session_id)
        if review is None:
            return blocked
        try:
            form = ObservationForm(kind=kind, body=body)
        except ValidationError:
            return session_page(request, store, signed_in, session_id, OBSERVATION_REFUSED, 422)
        store.add_observation(signed_in["organization_id"], session_id, form.kind, form.body)
        return RedirectResponse(f"/reviews/{session_id}", status_code=303)

    @app.post("/reviews/{session_id}/decisions")
    def post_decision(
        request: Request,
        store: Annotated[Database, Depends(get_store)],
        session_id: int,
        choice: Annotated[str, Form()] = "",
        statement: Annotated[str, Form()] = "",
        target: Annotated[str, Form()] = "",
    ):
        signed_in, review, blocked = _open_review(request, templates, store, signed_in_user, sign_in, edit_blocked, hidden, session_id)
        if review is None:
            return blocked
        kind, _, raw_id = target.partition(":")
        try:
            form = ReviewDecisionForm(choice=choice, statement=statement, target_kind=kind, target_id=int(raw_id))
        except (ValidationError, ValueError):
            return session_page(request, store, signed_in, session_id, DECISION_REFUSED, 422)
        group = store.get_delivery_group(signed_in["organization_id"], review["delivery_group_id"])
        if not _target_ok(store, group, form.target_kind, form.target_id):
            return session_page(request, store, signed_in, session_id, TARGET_REFUSED, 422)
        store.add_choice(
            signed_in["organization_id"],
            session_id,
            form.choice,
            form.statement,
            form.target_kind,
            form.target_id,
        )
        return RedirectResponse(f"/reviews/{session_id}", status_code=303)

    @app.post("/reviews/{session_id}/learnings")
    def post_learning(
        request: Request,
        store: Annotated[Database, Depends(get_store)],
        session_id: int,
        learning_id: Annotated[str, Form()] = "",
    ):
        signed_in, review, blocked = _open_review(request, templates, store, signed_in_user, sign_in, edit_blocked, hidden, session_id)
        if review is None:
            return blocked
        try:
            parsed = int(learning_id)
        except ValueError:
            return session_page(request, store, signed_in, session_id, LEARNING_REFUSED, 422)
        if not store.learning_in_group(review["delivery_group_id"], parsed):
            return session_page(request, store, signed_in, session_id, LEARNING_REFUSED, 422)
        store.attach_learning(signed_in["organization_id"], session_id, parsed)
        return RedirectResponse(f"/reviews/{session_id}", status_code=303)

    @app.post("/reviews/{session_id}/close")
    def post_close(request: Request, store: Annotated[Database, Depends(get_store)], session_id: int):
        signed_in, review, blocked = _open_review(request, templates, store, signed_in_user, sign_in, edit_blocked, hidden, session_id)
        if review is None:
            return blocked
        store.close_evidence_session(signed_in["organization_id"], session_id, date.today().isoformat())
        return RedirectResponse(f"/reviews/{session_id}", status_code=303)


def _open_review(request, templates, store, signed_in_user, sign_in, edit_blocked, hidden, session_id):
    signed_in = signed_in_user(request, store)
    if signed_in is None:
        return None, None, sign_in()
    review = store.get_evidence_session(signed_in["organization_id"], session_id)
    if review is None:
        raise HTTPException(status_code=404)
    if hidden(store, signed_in, "group", review["delivery_group_id"]) is not None:
        return None, None, _refused(request, templates, store, signed_in, "That record is not available.")
    if edit_blocked(store, signed_in) is not None:
        return None, None, _refused(request, templates, store, signed_in, ACTION_REFUSED)
    if review["closed_on"]:
        group = store.get_delivery_group(signed_in["organization_id"], review["delivery_group_id"])
        crumbs = group_breadcrumb(store, signed_in["organization_id"], group)
        return signed_in, None, templates.TemplateResponse(
            request,
            "review.html",
            {
                "error": SESSION_CLOSED,
                "review": review,
                "group": group,
                "group_id": group["id"],
                "facilitator": None,
                "observations": store.list_observations(session_id),
                "choices": store.list_choices(session_id),
                "attached": store.list_session_learnings(session_id),
                "learnings": [],
                "targets": [],
                "breadcrumb": crumbs,
                **shell(store, signed_in["organization_id"], "delivery_group", group["id"], signed_in["id"]),
            },
            status_code=422,
        )
    return signed_in, review, None


def _refused(request, templates, store, signed_in, message):
    if templates is None:
        from app.main import templates as templates
    return templates.TemplateResponse(
        request,
        "refused.html",
        {"message": message, **shell(store, signed_in["organization_id"], None, user_id=signed_in["id"])},
        status_code=422,
    )


def _target_ok(store, group, kind: str, target_id: int) -> bool:
    if kind == "feature":
        return any(item["id"] == target_id for item in store.features_for_stream(group["value_stream_id"]))
    if kind == "story":
        return any(item["id"] == target_id for item in store.stories_for_group(group["id"]))
    if kind == "outcome":
        return store.outcome_in_group(group["id"], target_id)
    if kind == "capacity":
        return store.capacity_in_group(group["id"], target_id)
    return False
