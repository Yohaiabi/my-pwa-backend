"""Exercises inside a plan.

An exercise belongs to the user; the row in workout_plan_exercises holds the
numbers for one plan. Removing an exercise from a plan only marks that row
inactive, so adding it again brings back its sets, reps, weight and notes."""
from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from db import access_denied, get_body, get_db_connection, owns_plan
from validators import (
    REPS_MAX, SETS_MAX, WEIGHT_MAX,
    validate_id_list, validate_int, validate_name, validate_number,
    validate_text, validate_url, validate_weight_unit,
)

exercises_bp = Blueprint("exercises", __name__, url_prefix="/workout_plans/<int:plan_id>/exercises")

SUMMARY_COLUMNS = "e.id, e.name, wpe.sets, wpe.reps, wpe.weight, wpe.weight_unit"


def summary(row):
    """One exercise as the plan list shows it."""
    return {"id": row[0], "name": row[1], "sets": row[2] or 0, "reps": row[3] or 0,
            "weight": float(row[4]) if row[4] else 0, "weight_unit": row[5]}


def top_order_index(cur, plan_id):
    """Position for a newly added (or revived) exercise: above the current first one.

    The default list order is newest first; manual drag-and-drop reassigns
    order_index from 0, so a negative value here is harmless."""
    cur.execute("SELECT COALESCE(MIN(order_index), 1) - 1 FROM workout_plan_exercises WHERE plan_id = %s AND is_active = TRUE", (plan_id,))
    return cur.fetchone()[0]


@exercises_bp.route('', methods=['GET', 'POST', 'DELETE'])
@jwt_required()
def handle_plan_exercises(plan_id):
    user_id = get_jwt_identity()
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        if not owns_plan(cur, plan_id, user_id):
            return access_denied()

        if request.method == 'GET':
            cur.execute(
                f"SELECT {SUMMARY_COLUMNS} FROM exercises e "
                "JOIN workout_plan_exercises wpe ON e.id = wpe.exercise_id "
                "WHERE wpe.plan_id = %s AND wpe.is_active = TRUE "
                "ORDER BY wpe.order_index ASC, wpe.added_at DESC, wpe.id DESC",
                (plan_id,))
            return jsonify([summary(r) for r in cur.fetchall()]), 200

        if request.method == 'POST':
            name = validate_name(get_body().get('name'), "Exercise name")

            cur.execute("SELECT id FROM exercises WHERE user_id = %s AND name = %s", (user_id, name))
            ex = cur.fetchone()
            if ex:
                ex_id = ex[0]
            else:
                cur.execute("INSERT INTO exercises (user_id, name) VALUES (%s, %s) RETURNING id", (user_id, name))
                ex_id = cur.fetchone()[0]

            cur.execute("SELECT is_active FROM workout_plan_exercises WHERE plan_id = %s AND exercise_id = %s", (plan_id, ex_id))
            row = cur.fetchone()
            if row and row[0]:
                return jsonify({"error": "This exercise is already in the plan."}), 409
            if row:
                # Revive soft-deleted exercise: keeps its sets/reps/weight/notes
                # (a feature: "remembered history"), but goes to the top like a new one.
                cur.execute(
                    "UPDATE workout_plan_exercises SET is_active = TRUE, added_at = now(), order_index = %s "
                    "WHERE plan_id = %s AND exercise_id = %s",
                    (top_order_index(cur, plan_id), plan_id, ex_id))
            else:
                cur.execute(
                    "INSERT INTO workout_plan_exercises (plan_id, exercise_id, order_index) VALUES (%s, %s, %s)",
                    (plan_id, ex_id, top_order_index(cur, plan_id)))
            conn.commit()

            # Return the stored row so the client shows exactly what was saved.
            cur.execute(
                f"SELECT {SUMMARY_COLUMNS} FROM exercises e "
                "JOIN workout_plan_exercises wpe ON e.id = wpe.exercise_id "
                "WHERE wpe.plan_id = %s AND wpe.exercise_id = %s",
                (plan_id, ex_id))
            return jsonify(summary(cur.fetchone())), 201

        # DELETE: remove every exercise from the plan
        cur.execute("UPDATE workout_plan_exercises SET is_active = FALSE WHERE plan_id = %s", (plan_id,))
        conn.commit()
        return jsonify({"message": "All exercises removed from plan"}), 200
    finally:
        cur.close()
        conn.close()


@exercises_bp.route('/reorder', methods=['PUT'])
@jwt_required()
def reorder_exercises(plan_id):
    user_id = get_jwt_identity()
    exercise_ids = validate_id_list(get_body().get('exercise_ids'))
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        if not owns_plan(cur, plan_id, user_id):
            return access_denied()
        for index, ex_id in enumerate(exercise_ids):
            cur.execute(
                "UPDATE workout_plan_exercises SET order_index = %s WHERE plan_id = %s AND exercise_id = %s AND is_active = TRUE",
                (index, plan_id, ex_id))
        conn.commit()
        return jsonify({"message": "Order updated"}), 200
    finally:
        cur.close()
        conn.close()


@exercises_bp.route('/<int:exercise_id>', methods=['GET', 'PUT', 'DELETE'])
@jwt_required()
def handle_single_exercise(plan_id, exercise_id):
    user_id = get_jwt_identity()
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        if not owns_plan(cur, plan_id, user_id):
            return access_denied()

        if request.method == 'GET':
            cur.execute(
                "SELECT e.name, wpe.video_url, wpe.notes, wpe.sets, wpe.reps, wpe.weight, wpe.weight_unit "
                "FROM exercises e JOIN workout_plan_exercises wpe ON e.id = wpe.exercise_id "
                "WHERE wpe.plan_id = %s AND wpe.exercise_id = %s AND e.user_id = %s AND wpe.is_active = TRUE",
                (plan_id, exercise_id, user_id))
            r = cur.fetchone()
            if not r:
                return jsonify({"error": "Not found"}), 404
            return jsonify({"name": r[0], "video_url": r[1] or "", "notes": r[2] or "", "sets": r[3], "reps": r[4],
                            "weight": float(r[5]) if r[5] else 0, "weight_unit": r[6]}), 200

        if request.method == 'PUT':
            d = get_body()
            sets = validate_int(d.get('sets'), "Sets", 0, SETS_MAX)
            reps = validate_int(d.get('reps'), "Reps", 0, REPS_MAX)
            weight = validate_number(d.get('weight'), "Weight", 0, WEIGHT_MAX)
            video_url = validate_url(d.get('video_url'))
            notes = validate_text(d.get('notes'))
            # Unit is optional so clients that predate it keep the stored one.
            weight_unit = validate_weight_unit(d.get('weight_unit'))
            cur.execute(
                "UPDATE workout_plan_exercises SET sets=%s, reps=%s, weight=%s, weight_unit=COALESCE(%s, weight_unit), video_url=%s, notes=%s "
                "WHERE plan_id=%s AND exercise_id=%s",
                (sets, reps, weight, weight_unit, video_url, notes, plan_id, exercise_id))
            conn.commit()
            return jsonify({"message": "Updated"}), 200

        # DELETE: remove from this plan only (soft delete)
        cur.execute("UPDATE workout_plan_exercises SET is_active = FALSE WHERE plan_id = %s AND exercise_id = %s", (plan_id, exercise_id))
        conn.commit()
        return jsonify({"message": "Removed"}), 200
    finally:
        cur.close()
        conn.close()
