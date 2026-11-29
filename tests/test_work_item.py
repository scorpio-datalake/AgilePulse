from pathlib import Path

from fastapi.testclient import TestClient

from app.db import ADMIN_PASSWORD, ADMIN_USERNAME
from app.main import create_app
from app.settings import Settings


def story_payload(name: str, feature_id, kind: str = "feature") -> dict:
    return {
        "name": name,
        "feature_id": feature_id,
        "kind": kind,
        "description": f"{name}. A person can see the result.",
        "developer_notes": "",
        "test_cases": "",
        "measure_name": name,
        "threshold": "A person agrees the result matches the story.",
        "dataset_label": "One example of this story.",
        "latency_target": "Checked before the story is called done.",
    }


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


def test_work_item_page(tmp_path: Path):
    with _client(tmp_path / "work-item.sqlite") as client:
        _sign_in(client)
        portfolio_id = _record_id(_create(client, "/portfolios", {"name": "Supply chain"}))
        stream_id = _record_id(
            _create(
                client,
                "/value-streams",
                {"name": "Warehouse fulfillment", "portfolio_id": portfolio_id},
            )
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
        person_id = _record_id(
            _create(client, "/people", {"name": "po1", "role": "team_member", "team_id": team_id})
        )
        initiative_id = _record_id(
            _create(
                client,
                "/initiatives",
                {
                    "name": "Slot the picks",
                    "goal_id": _record_id(
                        _create(
                            client,
                            "/goals",
                            {"name": "Fewer walking miles", "value_stream_id": stream_id},
                        )
                    ),
                },
            )
        )
        feature_id = _record_id(
            _create(
                client,
                "/features",
                {"name": "Aisle map", "initiative_id": initiative_id, "kind": "feature"},
            )
        )
        story_id = _record_id(
            _create(
                client,
                "/stories",
                {
                    **story_payload("QA Testing for this feature.", feature_id),
                    "description": "The aisle map is readable on one screen.",
                    "measure_name": "The tote shows Closed",
                    "threshold": "Closed is on screen",
                    "dataset_label": "One completed pick",
                    "latency_target": "Before the next bin",
                },
            )
        )

        page = client.get(f"/stories/{story_id}")
        assert page.status_code == 200
        assert 'class="work-item"' in page.text
        assert "The aisle map is readable on one screen." in page.text
        assert 'class="stage">Discover' in page.text
        assert "Aisle map" in page.text
        assert ">Feature<" in page.text
        assert 'name="points"' not in page.text
        assert page.text.count("The tote shows Closed") == 1
        assert page.text.count("Closed is on screen") == 1
        assert "Save path flags" not in page.text
        assert 'class="approval-form"' in page.text
        assert "<select" not in page.text.split('class="approval-form"', 1)[1].split("</form>", 1)[0]

        estimated = client.post(
            f"/stories/{story_id}/estimate",
            data={"team_id": team_id, "label": "M", "points": ""},
            follow_redirects=True,
        )
        assert "M is 3" in estimated.text
        assert 'name="points"' not in estimated.text
        assert ">XS<" in estimated.text
        assert ">XL<" in estimated.text

        acting = client.post(
            "/acting-as",
            data={"person_id": person_id, "return_to": f"/stories/{story_id}"},
            follow_redirects=False,
        )
        assert acting.status_code == 303
        client.post(
            f"/stories/{story_id}/stage",
            data={"stage": "Define", "person_id": person_id},
            follow_redirects=True,
        )
        client.post(
            f"/stories/{story_id}/approval",
            data={"person_id": person_id},
            follow_redirects=True,
        )
        evidence = client.get(f"/stories/{story_id}/evidence")
        assert "person po1 stage" in evidence.text
        assert "person po1 approval" in evidence.text

        empty = client.post(
            f"/stories/{story_id}/updates",
            data={"body": " ", "person_id": person_id},
        )
        assert empty.status_code == 422
        assert "An update needs text." in empty.text
        assert "Asked QA to rerun the aisle" not in client.get(f"/stories/{story_id}").text

        updated = client.post(
            f"/stories/{story_id}/updates",
            data={"body": "Asked QA to rerun the aisle", "person_id": person_id},
            follow_redirects=True,
        )
        assert "Asked QA to rerun the aisle" in updated.text
        assert "po1 from Discover to Define" in updated.text
        assert updated.text.index("Asked QA to rerun the aisle") < updated.text.index(
            "po1 from Discover to Define"
        )

        cleared = client.post(
            "/acting-as",
            data={"person_id": "", "return_to": f"/stories/{story_id}"},
            follow_redirects=True,
        )
        assert cleared.status_code == 200
        refused = client.post(f"/stories/{story_id}/approval", data={"person_id": ""})
        assert refused.status_code == 422
        assert "Choose who you are acting as." in refused.text

        produced = client.post(
            f"/stories/{story_id}/details",
            data={"kind": "feature", "changes_production": "1"},
            follow_redirects=True,
        )
        assert 'name="changes_production"' in produced.text
        assert '<option value="1" selected>Yes</option>' in produced.text

        feature = client.get(f"/features/{feature_id}")
        assert "QA Testing for this feature." in feature.text
        assert "Discover" in feature.text
        assert "M" in feature.text
        assert "Assign feature" not in feature.text
        flagged = client.post(
            f"/features/{feature_id}/details",
            data={
                "kind": "feature",
                "changes_production": "1",
                "architecture_applies": "1",
                "pii_applies": "0",
            },
            follow_redirects=True,
        )
        assert 'name="architecture_applies"' in flagged.text
        assert '<option value="1" selected>Applies</option>' in flagged.text
        assert 'class="work-item"' in flagged.text
