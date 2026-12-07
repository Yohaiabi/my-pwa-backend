"""Exercises inside a plan: add, edit, order, remove, and access control."""
import pytest


def url(plan_id, exercise_id=None):
    base = f"/api/workout_plans/{plan_id}/exercises"
    return base if exercise_id is None else f"{base}/{exercise_id}"


def add(client, headers, plan_id, name):
    return client.post(url(plan_id), json={"name": name}, headers=headers)


def listed(client, headers, plan_id):
    return client.get(url(plan_id), headers=headers).get_json()


def names(client, headers, plan_id):
    return [e["name"] for e in listed(client, headers, plan_id)]


FULL = {"sets": 4, "reps": 8, "weight": 82.5, "weight_unit": "kg",
        "video_url": "https://youtu.be/abc", "notes": "Pause on the chest."}


def test_add_exercise_starts_empty_in_kg(client, auth, plan_id):
    res = add(client, auth, plan_id, " Bench   Press ")
    assert res.status_code == 201
    body = res.get_json()
    assert body["name"] == "Bench Press"
    assert (body["sets"], body["reps"], body["weight"], body["weight_unit"]) == (0, 0, 0, "kg")


def test_newest_exercise_is_listed_first(client, auth, plan_id):
    for name in ["Bench Press", "Overhead Press", "Cable Fly"]:
        add(client, auth, plan_id, name)
    assert names(client, auth, plan_id) == ["Cable Fly", "Overhead Press", "Bench Press"]


def test_same_exercise_twice_in_a_plan(client, auth, plan_id):
    add(client, auth, plan_id, "Bench Press")
    assert add(client, auth, plan_id, "Bench Press").status_code == 409


def test_same_exercise_in_two_plans_keeps_separate_numbers(client, auth, plan_id):
    other_plan = client.post("/api/workout_plans", json={"name": "Heavy Day"}, headers=auth).get_json()["id"]
    first = add(client, auth, plan_id, "Bench Press").get_json()["id"]
    second = add(client, auth, other_plan, "Bench Press").get_json()["id"]
    assert first == second
    client.put(url(plan_id, first), json=FULL, headers=auth)
    assert listed(client, auth, other_plan)[0]["weight"] == 0


@pytest.mark.parametrize("name", [None, "", "  ", "x" * 101])
def test_add_rejects_bad_names(client, auth, plan_id, name):
    assert add(client, auth, plan_id, name).status_code == 400


def test_update_and_read_details(client, auth, plan_id):
    ex = add(client, auth, plan_id, "Bench Press").get_json()["id"]
    assert client.put(url(plan_id, ex), json=FULL, headers=auth).status_code == 200
    assert client.get(url(plan_id, ex), headers=auth).get_json() == {"name": "Bench Press", **FULL}


def test_weight_unit_is_kept_when_the_client_does_not_send_it(client, auth, plan_id):
    ex = add(client, auth, plan_id, "Dumbbell Curl").get_json()["id"]
    client.put(url(plan_id, ex), json={**FULL, "weight": 35, "weight_unit": "lb"}, headers=auth)
    without_unit = {k: v for k, v in FULL.items() if k != "weight_unit"}
    client.put(url(plan_id, ex), json=without_unit, headers=auth)
    assert listed(client, auth, plan_id)[0]["weight_unit"] == "lb"


@pytest.mark.parametrize(
    "change",
    [
        {"sets": -1},
        {"sets": 101},
        {"sets": 2.5},
        {"reps": 1001},
        {"weight": -5},
        {"weight": 1000},
        {"weight": "heavy"},
        {"weight_unit": "stone"},
        {"video_url": "javascript:alert(1)"},
        {"notes": "x" * 2001},
    ],
)
def test_update_rejects_bad_values_and_changes_nothing(client, auth, plan_id, change):
    ex = add(client, auth, plan_id, "Bench Press").get_json()["id"]
    client.put(url(plan_id, ex), json=FULL, headers=auth)
    res = client.put(url(plan_id, ex), json={**FULL, **change}, headers=auth)
    assert res.status_code == 400
    assert client.get(url(plan_id, ex), headers=auth).get_json() == {"name": "Bench Press", **FULL}


def test_empty_numbers_mean_zero(client, auth, plan_id):
    ex = add(client, auth, plan_id, "Plank").get_json()["id"]
    assert client.put(url(plan_id, ex), json={"sets": "", "reps": None}, headers=auth).status_code == 200
    details = client.get(url(plan_id, ex), headers=auth).get_json()
    assert (details["sets"], details["reps"], details["weight"]) == (0, 0, 0)


def test_removed_exercise_comes_back_with_its_numbers_on_top(client, auth, plan_id):
    bench = add(client, auth, plan_id, "Bench Press").get_json()["id"]
    client.put(url(plan_id, bench), json=FULL, headers=auth)
    add(client, auth, plan_id, "Cable Fly")

    assert client.delete(url(plan_id, bench), headers=auth).status_code == 200
    assert names(client, auth, plan_id) == ["Cable Fly"]
    assert client.get(url(plan_id, bench), headers=auth).status_code == 404

    assert add(client, auth, plan_id, "Bench Press").status_code == 201
    first = listed(client, auth, plan_id)[0]
    assert (first["name"], first["sets"], first["weight"]) == ("Bench Press", 4, 82.5)


def test_reorder(client, auth, plan_id):
    ids = {n: add(client, auth, plan_id, n).get_json()["id"] for n in ["A", "B", "C"]}
    res = client.put(url(plan_id) + "/reorder", json={"exercise_ids": [ids["A"], ids["C"], ids["B"]]}, headers=auth)
    assert res.status_code == 200
    assert names(client, auth, plan_id) == ["A", "C", "B"]
    # A new exercise still lands above a manually ordered list.
    add(client, auth, plan_id, "D")
    assert names(client, auth, plan_id) == ["D", "A", "C", "B"]


@pytest.mark.parametrize("ids", [None, [], [1, 1], ["1"], [0], "1,2"])
def test_reorder_rejects_bad_lists(client, auth, plan_id, ids):
    res = client.put(url(plan_id) + "/reorder", json={"exercise_ids": ids}, headers=auth)
    assert res.status_code == 400


def test_clear_all_exercises(client, auth, plan_id):
    add(client, auth, plan_id, "A")
    add(client, auth, plan_id, "B")
    assert client.delete(url(plan_id), headers=auth).status_code == 200
    assert listed(client, auth, plan_id) == []


def test_deleting_a_plan_deletes_its_rows(client, auth, plan_id, db):
    add(client, auth, plan_id, "A")
    client.delete(f"/api/workout_plans/{plan_id}", headers=auth)
    with db.cursor() as cur:
        cur.execute("SELECT count(*) FROM workout_plan_exercises")
        assert cur.fetchone()[0] == 0


def test_another_user_cannot_read_or_change_a_plan(client, auth, other_auth, plan_id):
    ex = add(client, auth, plan_id, "Bench Press").get_json()["id"]
    client.put(url(plan_id, ex), json=FULL, headers=auth)

    assert client.get(url(plan_id), headers=other_auth).status_code == 404
    assert add(client, other_auth, plan_id, "Intruder").status_code == 404
    assert client.get(url(plan_id, ex), headers=other_auth).status_code == 404
    assert client.put(url(plan_id, ex), json={**FULL, "weight": 1}, headers=other_auth).status_code == 404
    assert client.delete(url(plan_id, ex), headers=other_auth).status_code == 404
    assert client.delete(url(plan_id), headers=other_auth).status_code == 404
    assert client.put(url(plan_id) + "/reorder", json={"exercise_ids": [ex]}, headers=other_auth).status_code == 404

    assert client.get(url(plan_id, ex), headers=auth).get_json() == {"name": "Bench Press", **FULL}


def test_exercises_need_a_token(client, plan_id):
    assert client.get(url(plan_id)).status_code == 401
