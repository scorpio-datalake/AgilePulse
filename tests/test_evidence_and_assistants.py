import re
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app.db import ADMIN_PASSWORD, ADMIN_USERNAME
from app.main import create_app
from app.settings import Settings


def _client(path: Path) -> TestClient:
    return TestClient(create_app(Settings(database_path=path, session_secret="test-session-secret")))


def _sign_in(client: TestClient) -> None:
    response = client.post(
        "/sign-in",
        data={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD},
        follow_redirects=False,
    )
    assert response.status_code == 303


def _create(client: TestClient, path: str, data: dict) -> str:
    response = client.post(path, data=data, follow_redirects=False)
    assert response.status_code == 303, response.text
    return response.headers["location"]


def _record_id(location: str) -> str:
    return location.rstrip("/").rsplit("/", 1)[-1]


def _story(name: str, feature_id: str) -> dict:
    return {
        "name": name,
        "feature_id": feature_id,
        "kind": "feature",
        "description": f"{name}. A person can see the result.",
        "developer_notes": "",
        "test_cases": "",
        "measure_name": name,
        "threshold": "A person agrees the result matches the story.",
        "dataset_label": "One example of this story.",
        "latency_target": "Checked before the story is called done.",
    }


def test_evidence_review(tmp_path: Path):
    today = date.today()
    with _client(tmp_path / "review.sqlite") as client:
        _sign_in(client)
        portfolio_id = _record_id(_create(client, "/portfolios", {"name": "Supply chain"}))
        stream_id = _record_id(
            _create(client, "/value-streams", {"name": "Warehouse fulfillment", "portfolio_id": portfolio_id})
        )
        group_id = _record_id(
            _create(
                client,
                "/delivery-groups",
                {"name": "Optimization of the warehouse", "value_stream_id": stream_id},
            )
        )
        team_id = _record_id(
            _create(client, "/teams", {"name": "Build crew", "delivery_group_id": group_id})
        )
        facilitator_id = _record_id(
            _create(
                client,
                "/people",
                {"name": "Ada", "role": "group_facilitator", "delivery_group_id": group_id},
            )
        )
        master_id = _record_id(
            _create(client, "/people", {"name": "Sam", "role": "scrum_master", "team_id": team_id})
        )
        goal_id = _record_id(
            _create(client, "/goals", {"name": "Fewer walking miles", "value_stream_id": stream_id})
        )
        initiative_id = _record_id(
            _create(client, "/initiatives", {"name": "Slot the picks", "goal_id": goal_id})
        )
        feature_id = _record_id(
            _create(client, "/features", {"name": "Which aisle first", "initiative_id": initiative_id, "kind": "experiment"})
        )
        cycle_id = _record_id(
            _create(
                client,
                "/cycles",
                {
                    "name": "Pick weeks",
                    "delivery_group_id": group_id,
                    "starts_on": (today - timedelta(days=14)).isoformat(),
                    "ends_on": today.isoformat(),
                },
            )
        )
        iteration_id = _record_id(
            _create(
                client,
                "/iterations",
                {
                    "name": "Picker week",
                    "team_id": team_id,
                    "cycle_id": cycle_id,
                    "starts_on": (today - timedelta(days=10)).isoformat(),
                    "ends_on": (today - timedelta(days=1)).isoformat(),
                },
            )
        )
        private = client.post(
            f"/teams/{team_id}/retro-notes",
            data={
                "iteration_id": iteration_id,
                "body": "private aisle complaint",
                "person_id": master_id,
            },
            follow_redirects=True,
        )
        assert private.status_code == 200
        note_id = re.search(r"/retro-notes/(\d+)/promote", private.text).group(1)
        client.post(
            f"/teams/{team_id}/retro-notes",
            data={
                "iteration_id": iteration_id,
                "body": "second private note",
                "person_id": master_id,
            },
            follow_redirects=True,
        )
        client.post(
            f"/retro-notes/{note_id}/promote",
            data={"statement": "Share the aisle label with the group.", "person_id": master_id},
            follow_redirects=True,
        )
        opened = _create(
            client,
            f"/delivery-groups/{group_id}/reviews",
            {"kind": "boundary", "iteration_id": iteration_id},
        )
        review_id = _record_id(opened)
        page = client.get(f"/reviews/{review_id}")
        assert page.status_code == 200
        assert "Facilitator: Ada" in page.text
        assert "private aisle complaint" not in page.text
        assert "second private note" not in page.text
        assert "Share the aisle label with the group." in page.text
        learning_id = re.search(
            r'value="(\d+)">Build crew: Share the aisle label',
            page.text,
        ).group(1)
        client.post(
            f"/reviews/{review_id}/observations",
            data={"kind": "demo", "body": "The picker closed the tote on the demo aisle."},
            follow_redirects=True,
        )
        client.post(
            f"/reviews/{review_id}/observations",
            data={"kind": "customer", "body": "A picker said the closed tote was obvious."},
            follow_redirects=True,
        )
        client.post(
            f"/reviews/{review_id}/decisions",
            data={
                "choice": "drop",
                "statement": "Drop the aisle experiment",
                "target": f"feature:{feature_id}",
            },
            follow_redirects=True,
        )
        client.post(
            f"/reviews/{review_id}/learnings",
            data={"learning_id": learning_id},
            follow_redirects=True,
        )
        closed = client.post(f"/reviews/{review_id}/close", follow_redirects=True)
        assert "The picker closed the tote on the demo aisle." in closed.text
        assert "A picker said the closed tote was obvious." in closed.text
        assert "drop Drop the aisle experiment" in closed.text
        assert "Share the aisle label with the group." in closed.text
        assert "private aisle complaint" not in closed.text
        group = client.get(f"/delivery-groups/{group_id}")
        assert "drop Drop the aisle experiment" in group.text
        again = client.post(
            f"/delivery-groups/{group_id}/reviews",
            data={"kind": "boundary", "iteration_id": iteration_id},
        )
        assert again.status_code == 422
        assert "This iteration already has an evidence review." in again.text
        extra = client.post(
            f"/delivery-groups/{group_id}/reviews",
            data={"kind": "extra"},
            follow_redirects=True,
        )
        assert "No facilitator step." not in extra.text
        assert facilitator_id
        assert "Facilitator: Ada" in extra.text


def test_planning_assistants(tmp_path: Path):
    today = date.today()
    with _client(tmp_path / "assist.sqlite") as client:
        _sign_in(client)
        portfolio_id = _record_id(_create(client, "/portfolios", {"name": "Supply chain"}))
        stream_id = _record_id(
            _create(client, "/value-streams", {"name": "Warehouse fulfillment", "portfolio_id": portfolio_id})
        )
        group_id = _record_id(
            _create(
                client,
                "/delivery-groups",
                {"name": "Optimization of the warehouse", "value_stream_id": stream_id},
            )
        )
        build_id = _record_id(
            _create(client, "/teams", {"name": "Build crew", "delivery_group_id": group_id})
        )
        model_id = _record_id(
            _create(client, "/teams", {"name": "Model crew", "delivery_group_id": group_id})
        )
        owner_id = _record_id(
            _create(client, "/people", {"name": "Pat", "role": "product_owner", "team_id": build_id})
        )
        dev_id = _record_id(
            _create(client, "/people", {"name": "Dev", "role": "team_member", "team_id": build_id})
        )
        master_id = _record_id(
            _create(client, "/people", {"name": "Sam", "role": "scrum_master", "team_id": build_id})
        )
        goal_id = _record_id(
            _create(client, "/goals", {"name": "Fewer walking miles", "value_stream_id": stream_id})
        )
        initiative_id = _record_id(
            _create(client, "/initiatives", {"name": "Slot the picks", "goal_id": goal_id})
        )
        feature_id = _record_id(
            _create(client, "/features", {"name": "Pick path", "initiative_id": initiative_id, "kind": "feature"})
        )
        cycle_id = _record_id(
            _create(
                client,
                "/cycles",
                {
                    "name": "Pick weeks",
                    "delivery_group_id": group_id,
                    "starts_on": (today - timedelta(days=14)).isoformat(),
                    "ends_on": today.isoformat(),
                },
            )
        )
        iteration_id = _record_id(
            _create(
                client,
                "/iterations",
                {
                    "name": "Picker week",
                    "team_id": build_id,
                    "cycle_id": cycle_id,
                    "starts_on": (today - timedelta(days=10)).isoformat(),
                    "ends_on": today.isoformat(),
                },
            )
        )
        note = client.post(
            f"/teams/{build_id}/retro-notes",
            data={"iteration_id": iteration_id, "body": "private aisle complaint", "person_id": master_id},
            follow_redirects=True,
        )
        note_id = re.search(r"/retro-notes/(\d+)/promote", note.text).group(1)
        client.post(
            f"/retro-notes/{note_id}/promote",
            data={"statement": "Share the aisle label with the group.", "person_id": master_id},
            follow_redirects=True,
        )
        rejected = _create(client, f"/cycles/{cycle_id}/assist/dependency", {})
        assert "Model crew supplies what Build crew needs for Pick path." in client.get(rejected).text
        draft_id = re.search(r"/assistant-drafts/(\d+)/accept", client.get(rejected).text).group(1)
        client.post(f"/assistant-drafts/{draft_id}/reject", follow_redirects=True)
        cycle = client.get(f"/cycles/{cycle_id}")
        assert "Model crew supplies what Build crew needs for Pick path." not in cycle.text
        assist = client.get(f"/cycles/{cycle_id}/assist")
        assert "Model crew supplies what Build crew needs for Pick path." not in assist.text

        accepted = _create(client, f"/features/{feature_id}/assist/priority", {})
        priority = client.get(accepted)
        assert "planning-assistant" in priority.text
        assert "Suggested priority for Pick path:" in priority.text
        kept = re.search(r"/assistant-drafts/(\d+)/accept", priority.text).group(1)
        client.post(f"/assistant-drafts/{kept}/accept", follow_redirects=True)
        evidence = client.get(f"/features/{feature_id}/evidence")
        assert "planning-assistant" in evidence.text
        assert "accepted a planning draft" in evidence.text
        assert "Suggested priority for Pick path:" in evidence.text
        assert "Model crew supplies what Build crew needs for Pick path." not in evidence.text
        kept_dependency = _create(client, f"/cycles/{cycle_id}/assist/dependency", {})
        dependency_id = re.search(r"/assistant-drafts/(\d+)/accept", client.get(kept_dependency).text).group(1)
        client.post(f"/assistant-drafts/{dependency_id}/accept", follow_redirects=True)
        assert "Model crew supplies what Build crew needs for Pick path." in client.get(f"/cycles/{cycle_id}").text

        risk = client.post(f"/cycles/{cycle_id}/assist/risk", follow_redirects=True)
        assert "Suggested risk from a promoted learning: Share the aisle label with the group." in risk.text
        assert "private aisle complaint" not in risk.text
        risk_id = re.search(r"/assistant-drafts/(\d+)/accept", risk.text).group(1)
        client.post(f"/assistant-drafts/{risk_id}/accept", follow_redirects=True)
        assert "Suggested risk from a promoted learning: Share the aisle label with the group." in client.get(f"/cycles/{cycle_id}").text

        split = client.post(f"/initiatives/{initiative_id}/assist/split", follow_redirects=True)
        assert "Split Slot the picks into a feature and a platform item." in split.text
        split_id = re.search(r"/assistant-drafts/(\d+)/accept", split.text).group(1)
        client.post(f"/assistant-drafts/{split_id}/accept", follow_redirects=True)
        initiative = client.get(f"/initiatives/{initiative_id}")
        assert "Slot the picks for the picker" in initiative.text
        assert "Slot the picks shared service" in initiative.text

        story_id = _record_id(_create(client, "/stories", _story("Show the next bin", feature_id)))
        client.post(
            f"/stories/{story_id}/estimate",
            data={"team_id": build_id, "label": "M", "points": ""},
            follow_redirects=True,
        )
        client.post(
            f"/iterations/{iteration_id}/stories",
            data={"story_id": story_id, "person_id": owner_id},
            follow_redirects=True,
        )
        client.post(f"/stories/{story_id}/stage", data={"stage": "Define", "person_id": dev_id}, follow_redirects=True)
        client.post(f"/stories/{story_id}/approval", data={"person_id": dev_id}, follow_redirects=True)
        client.post(f"/stories/{story_id}/stage", data={"stage": "Build", "person_id": dev_id}, follow_redirects=True)
        client.post(f"/teams/{build_id}/wip", data={"limit": "1"}, follow_redirects=True)
        warning = client.post(
            f"/cycles/{cycle_id}/assist/wip",
            data={"team_id": build_id},
            follow_redirects=True,
        )
        assert "Build crew has 1 story in Build and the limit is 1." in warning.text
        warning_id = re.search(r"/assistant-drafts/(\d+)/accept", warning.text).group(1)
        client.post(f"/assistant-drafts/{warning_id}/accept", follow_redirects=True)
        story_evidence = client.get(f"/stories/{story_id}/evidence")
        assert "planning-assistant" in story_evidence.text
        assert model_id
