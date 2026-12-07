"""Workout plans: create, list, delete, and isolation between users."""
import pytest


def create(client, headers, name):
    return client.post("/api/workout_plans", json={"name": name}, headers=headers)


def names(client, headers):
    return [p["name"] for p in client.get("/api/workout_plans", headers=headers).get_json()]


def test_new_user_has_no_plans(client, auth):
    assert client.get("/api/workout_plans", headers=auth).get_json() == []


def test_create_and_list_in_creation_order(client, auth):
    res = create(client, auth, "  Push   Day ")
    assert res.status_code == 201
    assert res.get_json()["name"] == "Push Day"
    create(client, auth, "Legs")
    assert names(client, auth) == ["Push Day", "Legs"]


def test_get_single_plan(client, auth, plan_id):
    res = client.get(f"/api/workout_plans/{plan_id}", headers=auth)
    assert res.get_json() == {"id": plan_id, "name": "Push Day"}


def test_duplicate_name_is_a_conflict(client, auth, plan_id):
    assert create(client, auth, "Push Day").status_code == 409
    assert names(client, auth) == ["Push Day"]


def test_two_users_may_use_the_same_name(client, auth, other_auth, plan_id):
    assert create(client, other_auth, "Push Day").status_code == 201


@pytest.mark.parametrize("name", [None, "", "   ", 12, "x" * 101])
def test_create_rejects_bad_names(client, auth, name):
    assert create(client, auth, name).status_code == 400


def test_hebrew_name_round_trips(client, auth):
    create(client, auth, "יום רגליים")
    assert names(client, auth) == ["יום רגליים"]


def test_delete_one_plan(client, auth, plan_id):
    create(client, auth, "Legs")
    assert client.delete(f"/api/workout_plans/{plan_id}", headers=auth).status_code == 200
    assert names(client, auth) == ["Legs"]


def test_delete_all_plans_only_touches_the_caller(client, auth, other_auth, plan_id):
    create(client, other_auth, "Pull Day")
    assert client.delete("/api/workout_plans", headers=auth).status_code == 200
    assert names(client, auth) == []
    assert names(client, other_auth) == ["Pull Day"]


def test_plans_are_private(client, auth, other_auth, plan_id):
    assert names(client, other_auth) == []
    assert client.get(f"/api/workout_plans/{plan_id}", headers=other_auth).status_code == 404
    client.delete(f"/api/workout_plans/{plan_id}", headers=other_auth)
    assert names(client, auth) == ["Push Day"]
