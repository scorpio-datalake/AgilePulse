
from datetime import date

from app.access import access_scope, prune_tree
from app.measures import velocity_of
from app.store import Database


def visible_tree(store: Database, organization_id: int, user_id: int | None) -> list[dict]:
    tree = store.organization_tree(organization_id)
    if user_id is not None:
        scope = access_scope(store, user_id)
        if scope is not None:
            tree = prune_tree(tree, scope)
    return tree


def shell(
    store: Database,
    organization_id: int,
    current: str | None,
    current_id: int | None = None,
    user_id: int | None = None,
) -> dict:
    tree = visible_tree(store, organization_id, user_id)
    cycles, sprints, velocity = _sidebar_work(store, tree)
    return {
        "nav_tree": tree,
        "nav_work": _work_list(store, tree),
        "nav_cycles": cycles,
        "nav_sprints": sprints,
        "nav_velocity": velocity,
        "nav_current": current,
        "nav_current_id": current_id,
        "search_query": "",
    }


def _sidebar_work(store: Database, tree: list[dict]) -> tuple[list[dict], list[dict], int | None]:
    today = date.today().isoformat()
    cycles = []
    sprints = []
    for portfolio in tree:
        for stream in portfolio["streams"]:
            for group in stream["groups"]:
                for cycle in store.list_cycles(group["id"]):
                    cycles.append(cycle)
                for team in group["teams"]:
                    for iteration in store.list_iterations(team["id"]):
                        velocity = velocity_of(store.list_iteration_board(iteration["id"]))
                        sprints.append(
                            {
                                **iteration,
                                "past": iteration["ends_on"] < today,
                                "velocity": velocity,
                                "team_name": team["name"],
                            }
                        )
    sprints.sort(key=lambda sprint: (sprint["ends_on"], sprint["id"]), reverse=True)
    finished = [sprint for sprint in sprints if sprint["past"]][:3]
    if not finished:
        return cycles, sprints, None
    score = round(sum(sprint["velocity"] for sprint in finished) / len(finished))
    return cycles, sprints, score


def _work_list(store: Database, tree: list[dict]) -> list[dict]:
    initiatives = []
    for portfolio in tree:
        for stream in portfolio["streams"]:
            for goal in store.list_goals(stream["id"]):
                for initiative in store.list_initiatives(goal["id"]):
                    initiatives.append(
                        {**initiative, "features": store.list_features(initiative["id"])}
                    )
    return initiatives


def search_records(store: Database, organization_id: int, user_id: int | None, query: str) -> list[dict]:
    needle = query.strip().casefold()
    if not needle:
        return []
    rows = []

    def add(name: str, kind: str, href: str, parent: str, extra: str = "") -> None:
        if needle in f"{name} {extra}".casefold():
            rows.append({"name": name, "kind": kind, "href": href, "parent": parent})

    for portfolio in visible_tree(store, organization_id, user_id):
        add(portfolio["name"], "Portfolio", f"/portfolios/{portfolio['id']}", "")
        for stream in portfolio["streams"]:
            add(stream["name"], "Value stream", f"/value-streams/{stream['id']}", portfolio["name"])
            for goal in store.list_goals(stream["id"]):
                add(goal["name"], "Goal", f"/goals/{goal['id']}", stream["name"])
                for initiative in store.list_initiatives(goal["id"]):
                    add(
                        initiative["name"],
                        "Initiative",
                        f"/initiatives/{initiative['id']}",
                        goal["name"],
                    )
                    for feature in store.list_features(initiative["id"]):
                        add(
                            feature["name"],
                            "Feature",
                            f"/features/{feature['id']}",
                            initiative["name"],
                        )
                        for story in store.list_stories(feature["id"]):
                            add(
                                story["name"],
                                "Story",
                                f"/stories/{story['id']}",
                                feature["name"],
                                feature["name"],
                            )
            for group in stream["groups"]:
                add(group["name"], "Delivery group", f"/delivery-groups/{group['id']}", stream["name"])
                for cycle in store.list_cycles(group["id"]):
                    add(cycle["name"], "Planning cycle", f"/cycles/{cycle['id']}", group["name"])
                for team in group["teams"]:
                    add(team["name"], "Team", f"/teams/{team['id']}", group["name"])
                    for iteration in store.list_iterations(team["id"]):
                        add(
                            iteration["name"],
                            "Iteration",
                            f"/iterations/{iteration['id']}",
                            team["name"],
                        )
    return rows


def portfolio_breadcrumb(portfolio: dict) -> list[dict]:
    return [_current(portfolio["name"], "Portfolio")]


def stream_breadcrumb(
    store: Database, organization_id: int, stream: dict
) -> list[dict]:
    portfolio = store.get_portfolio(organization_id, stream["portfolio_id"])
    return [
        _link(portfolio, f"/portfolios/{portfolio['id']}", "Portfolio"),
        _current(stream["name"], "Value stream"),
    ]


def group_breadcrumb(
    store: Database, organization_id: int, group: dict
) -> list[dict]:
    stream = store.get_value_stream(organization_id, group["value_stream_id"])
    portfolio = store.get_portfolio(organization_id, stream["portfolio_id"])
    return [
        _link(portfolio, f"/portfolios/{portfolio['id']}", "Portfolio"),
        _link(stream, f"/value-streams/{stream['id']}", "Value stream"),
        _current(group["name"], "Delivery group"),
    ]


def team_breadcrumb(
    store: Database, organization_id: int, team: dict
) -> list[dict]:
    group = store.get_delivery_group(organization_id, team["delivery_group_id"])
    stream = store.get_value_stream(organization_id, group["value_stream_id"])
    portfolio = store.get_portfolio(organization_id, stream["portfolio_id"])
    return [
        _link(portfolio, f"/portfolios/{portfolio['id']}", "Portfolio"),
        _link(stream, f"/value-streams/{stream['id']}", "Value stream"),
        _link(group, f"/delivery-groups/{group['id']}", "Delivery group"),
        _current(team["name"], "Team"),
    ]


def _link(record: dict, href: str, kind: str) -> dict:
    return {"name": record["name"], "href": href, "kind": kind}


def _current(name: str, kind: str) -> dict:
    return {"name": name, "href": None, "kind": kind}


def goal_breadcrumb(store: Database, organization_id: int, goal: dict) -> list[dict]:
    stream = store.get_value_stream(organization_id, goal["value_stream_id"])
    return stream_breadcrumb(store, organization_id, stream)[:-1] + [
        _link(stream, f"/value-streams/{stream['id']}", "Value stream"),
        _current(goal["name"], "Goal"),
    ]


def initiative_breadcrumb(
    store: Database, organization_id: int, initiative: dict
) -> list[dict]:
    goal = store.get_goal(organization_id, initiative["goal_id"])
    return goal_breadcrumb(store, organization_id, goal)[:-1] + [
        _link(goal, f"/goals/{goal['id']}", "Goal"),
        _current(initiative["name"], "Initiative"),
    ]


def feature_breadcrumb(
    store: Database, organization_id: int, feature: dict
) -> list[dict]:
    initiative = store.get_initiative(organization_id, feature["initiative_id"])
    return initiative_breadcrumb(store, organization_id, initiative)[:-1] + [
        _link(initiative, f"/initiatives/{initiative['id']}", "Initiative"),
        _current(feature["name"], "Feature"),
    ]


def story_breadcrumb(store: Database, organization_id: int, story: dict) -> list[dict]:
    feature = store.get_feature(organization_id, story["feature_id"])
    return feature_breadcrumb(store, organization_id, feature)[:-1] + [
        _link(feature, f"/features/{feature['id']}", "Feature"),
        _current(story["name"], "Story"),
    ]
