"""Workout plans of the signed-in user."""
import psycopg2
from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from db import get_body, get_db_connection
from validators import validate_name

plans_bp = Blueprint("plans", __name__)


@plans_bp.route('/workout_plans', methods=['GET', 'POST', 'DELETE'])
@jwt_required()
def handle_workout_plans():
    user_id = get_jwt_identity()
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        if request.method == 'POST':
            plan_name = validate_name(get_body().get('name'), "Plan name")
            try:
                cur.execute("INSERT INTO workout_plans (user_id, name) VALUES (%s, %s) RETURNING id", (user_id, plan_name))
            except psycopg2.IntegrityError:
                conn.rollback()
                return jsonify({"error": "You already have a plan with this name."}), 409
            new_id = cur.fetchone()[0]
            conn.commit()
            return jsonify({"id": new_id, "name": plan_name}), 201

        if request.method == 'GET':
            cur.execute("SELECT id, name FROM workout_plans WHERE user_id = %s ORDER BY created_at", (user_id,))
            return jsonify([{"id": r[0], "name": r[1]} for r in cur.fetchall()]), 200

        # DELETE: all of the caller's plans
        cur.execute("DELETE FROM workout_plans WHERE user_id = %s", (user_id,))
        conn.commit()
        return jsonify({"message": "All plans deleted successfully"}), 200
    finally:
        cur.close()
        conn.close()


@plans_bp.route('/workout_plans/<int:plan_id>', methods=['GET', 'DELETE'])
@jwt_required()
def single_workout_plan(plan_id):
    user_id = get_jwt_identity()
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        if request.method == 'GET':
            cur.execute("SELECT id, name FROM workout_plans WHERE id = %s AND user_id = %s", (plan_id, user_id))
            plan = cur.fetchone()
            if not plan:
                return jsonify({"error": "Not found"}), 404
            return jsonify({"id": plan[0], "name": plan[1]}), 200

        cur.execute("DELETE FROM workout_plans WHERE id = %s AND user_id = %s", (plan_id, user_id))
        conn.commit()
        return jsonify({"message": "Plan deleted"}), 200
    finally:
        cur.close()
        conn.close()
