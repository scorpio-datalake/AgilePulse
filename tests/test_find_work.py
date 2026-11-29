from pathlib import Path

from fastapi.testclient import TestClient

from app.db import ADMIN_PASSWORD, ADMIN_USERNAME, attach_login, connect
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


def _sidebar(text: str) -> str:
    return text.split('<nav class="sidebar"', 1)[1].split("</nav>", 1)[0]


def _results(text: str) -> str:
    if 'class="search-results' not in text:
        return ""
    return text.split('class="search-results', 1)[1].split("</ul>", 1)[0]


def test_find_work(tmp_path: Path):
    database = tmp_path / "find-work.sqlite"
    with _client(database) as client:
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
        cycle_id = _record_id(
            _create(
                client,
                "/cycles",
                {
                    "name": "Discovery of the AI models",
                    "delivery_group_id": group_id,
                    "starts_on": "2026-01-01",
                    "ends_on": "2026-03-01",
                },
            )
        )
        _create(
            client,
            "/iterations",
            {
                "name": "Sprint 1",
                "team_id": team_id,
                "cycle_id": cycle_id,
                "starts_on": "2026-01-01",
                "ends_on": "2026-01-14",
            },
        )
        goal_id = _record_id(
            _create(client, "/goals", {"name": "Fewer walking miles", "value_stream_id": stream_id})
        )
        initiative_id = _record_id(
            _create(client, "/initiatives", {"name": "Slot the picks", "goal_id": goal_id})
        )
        feature_id = _record_id(
            _create(
                client,
                "/features",
                {"name": "Aisle map", "initiative_id": initiative_id, "kind": "platform"},
            )
        )
        story_id = _record_id(
            _create(
                client,
                "/stories",
                story_payload("QA Testing for this feature.", feature_id),
            )
        )
        other_id = _record_id(_create(client, "/portfolios", {"name": "Other portfolio"}))
        other_stream = _record_id(
            _create(client, "/value-streams", {"name": "Other stream", "portfolio_id": other_id})
        )
        other_goal = _record_id(
            _create(client, "/goals", {"name": "Other goal", "value_stream_id": other_stream})
        )
        other_initiative = _record_id(
            _create(client, "/initiatives", {"name": "Other initiative", "goal_id": other_goal})
        )
        _create(
            client,
            "/features",
            {"name": "Secret map", "initiative_id": other_initiative, "kind": "feature"},
        )

        sidebar = _sidebar(client.get("/").text)
        assert "Supply chain" in sidebar
        assert "Portfolio" in sidebar
        assert "Warehouse fulfillment" in sidebar
        assert "Value stream" in sidebar
        assert "Optimization of the warehouse" in sidebar
        assert "Delivery group" in sidebar
        assert "Build crew" in sidebar
        assert "Team" in sidebar
        assert "Discovery of the AI models" in sidebar
        assert "Planning cycle" in sidebar
        assert "Sprint 1" in sidebar
        assert "Iteration" in sidebar
        assert "Slot the picks" in sidebar
        assert f'href="/features/{feature_id}"' in sidebar
        assert "Aisle map" in sidebar
        assert "Feature" in sidebar
        assert "Secret map" in sidebar

        feature = client.get(f"/features/{feature_id}").text
        assert f'href="/features/{feature_id}" aria-current="page"' in _sidebar(feature)
        story = client.get(f"/stories/{story_id}").text
        assert f'href="/features/{feature_id}" aria-current="page"' in _sidebar(story)
        team = client.get(f"/teams/{team_id}").text
        assert f'href="/teams/{team_id}" aria-current="page"' in _sidebar(team)
        assert "Portfolio" in _breadcrumb(story)
        assert "Value stream" in _breadcrumb(story)
        assert "Goal" in _breadcrumb(story)
        assert "Initiative" in _breadcrumb(story)
        assert "Feature" in _breadcrumb(story)
        assert "Story" in _breadcrumb(story)
        assert f'href="/features/{feature_id}">Aisle map</a>' in _breadcrumb(story)

        found = client.get("/search", params={"q": "aisle"})
        results = _results(found.text)
        assert "Aisle map" in results
        assert "Feature" in results
        assert "QA Testing for this feature." in results
        assert "Story" in results

        empty = client.get("/search")
        assert "Type a name." in empty.text
        assert _results(empty.text) == ""

        home = client.get("/").text
        assert "Aisle map" in home
        assert "Slot the picks" in home
        assert "Feature" in home
        assert "Supply chain" in home
        assert "Create portfolio" in home

        person_id = _record_id(
            _create(
                client,
                "/people",
                {"name": "Ada", "role": "team_member", "team_id": team_id},
            )
        )
        session = connect(database)
        try:
            attach_login(session, int(person_id), "ada", "member-pass")
        finally:
            session.close()
        client.post("/sign-out", follow_redirects=False)
        signed_in = client.post(
            "/sign-in",
            data={"username": "ada", "password": "member-pass"},
            follow_redirects=False,
        )
        assert signed_in.status_code == 303
        hidden = client.get("/search", params={"q": "secret"})
        assert "Secret map" not in hidden.text
        assert "Secret map" not in _sidebar(hidden.text)


def _breadcrumb(text: str) -> str:
    return text.split('aria-label="Breadcrumb"', 1)[1].split("</nav>", 1)[0]
