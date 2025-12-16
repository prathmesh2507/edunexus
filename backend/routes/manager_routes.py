from flask import Blueprint, request, jsonify, send_file
from flask_jwt_extended import get_jwt_identity, jwt_required
from extensions import mongo
from middleware.auth_middleware import role_required
from datetime import datetime
from bson import ObjectId
import random, string, io, json

manager_bp = Blueprint('manager_bp', __name__)

# ------------------------------
# Utility: Department Key Generator
# ------------------------------
def generate_department_key(name):
    prefix = ''.join([word[0].upper() for word in name.split()[:2]])
    random_digits = ''.join(random.choices(string.digits, k=6))
    return f"DEPT-{prefix}-{random_digits}"


# ------------------------------
# 1️⃣ CREATE DEPARTMENT
# ------------------------------
@manager_bp.route('/create-department', methods=['POST'])
@jwt_required()
@role_required('Manager')
def create_department():
    data = request.get_json()
    name = data.get('name')
    description = data.get('description', '')

    if not name or not isinstance(name, str):
        return jsonify({'msg': 'Department name is required and must be a string'}), 422

    existing = mongo.db.departments.find_one({'name': name})
    if existing:
        return jsonify({'msg': 'Department already exists'}), 400

    department_key = generate_department_key(name)
    department = {
        'name': name.strip(),
        'description': description.strip(),
        'department_key': department_key,
        'created_at': datetime.utcnow()
    }

    mongo.db.departments.insert_one(department)
    mongo.db.logs.insert_one({
        'action': 'Department Created',
        'name': name,
        'by': 'Manager',
        'timestamp': datetime.utcnow()
    })

    return jsonify({'status': 'ok', 'msg': 'Department created successfully', 'department_key': department_key}), 201


# ------------------------------
# 2️⃣ GET ALL DEPARTMENTS
# ------------------------------
@manager_bp.route('/departments', methods=['GET'])
@jwt_required()
@role_required('Manager')
def get_departments():
    departments = list(mongo.db.departments.find({}, {'_id': 0}))
    return jsonify({'departments': departments}), 200


# ------------------------------
# 3️⃣ ASSIGN ADMIN TO DEPARTMENT
# ------------------------------
@manager_bp.route('/assign-admin', methods=['POST'])
@jwt_required()
@role_required('Manager')
def assign_admin():
    data = request.get_json()
    admin_id = data.get('admin_id')
    department_key = data.get('department_key')

    if not admin_id or not department_key:
        return jsonify({'msg': 'admin_id and department_key are required'}), 422

    admin = mongo.db.users.find_one({'user_id': admin_id, 'role': 'Admin'})
    if not admin:
        return jsonify({'msg': 'Invalid admin_id or not an Admin'}), 404

    department = mongo.db.departments.find_one({'department_key': department_key})
    if not department:
        return jsonify({'msg': 'Invalid department_key'}), 404

    mongo.db.departments.update_one(
        {'department_key': department_key},
        {'$set': {'assigned_admin': admin_id}}
    )

    mongo.db.logs.insert_one({
        'action': 'Admin Assigned',
        'admin_id': admin_id,
        'department_key': department_key,
        'by': 'Manager',
        'timestamp': datetime.utcnow()
    })

    return jsonify({'status': 'ok', 'msg': f'Admin {admin_id} assigned to {department["name"]}'}), 200


# ------------------------------
# 4️⃣ CREATE YEAR/SEM UNDER DEPARTMENT
# ------------------------------
@manager_bp.route('/create-year-sem', methods=['POST'])
@jwt_required()
@role_required('Manager')
def create_year_sem():
    data = request.get_json()
    department_key = data.get('department_key')
    name = data.get('name')
    type_ = data.get('type', 'year')
    start_month = data.get('start_month')
    end_month = data.get('end_month')

    if not department_key or not name:
        return jsonify({'msg': 'department_key and name are required'}), 422

    department = mongo.db.departments.find_one({'department_key': department_key})
    if not department:
        return jsonify({'msg': 'Invalid department_key'}), 404

    year_sem = {
        'department_key': department_key,
        'name': name,
        'type': type_,
        'start_month': start_month,
        'end_month': end_month,
        'created_at': datetime.utcnow()
    }

    mongo.db.years_sems.insert_one(year_sem)
    mongo.db.logs.insert_one({
        'action': f'{type_.capitalize()} Created',
        'name': name,
        'department_key': department_key,
        'by': 'Manager',
        'timestamp': datetime.utcnow()
    })

    return jsonify({
        'status': 'ok',
        'msg': f'{type_.capitalize()} "{name}" created under {department["name"]}',
        'data': year_sem
    }), 201

# ------------------------------
# 5️⃣ VIEW USERS BY ROLE
# ------------------------------
@manager_bp.route('/view-users', methods=['GET'])
@jwt_required()
@role_required('Manager')
def view_users():
    role = request.args.get('role')
    if not role:
        return jsonify({'msg': 'Please provide ?role=Admin/Teacher/Student/Librarian/Manager'}), 400

    valid_roles = ['Admin', 'Teacher', 'Student', 'Librarian', 'Manager']
    if role not in valid_roles:
        return jsonify({'msg': 'Invalid role specified'}), 422

    users = list(mongo.db.users.find({'role': role}, {'_id': 0, 'password': 0}))
    return jsonify({'count': len(users), 'users': users}), 200


# ------------------------------
# 6️⃣ MANAGER DASHBOARD (STATS & GRAPH DATA)
# ------------------------------
@manager_bp.route('/dashboard', methods=['GET'])
@jwt_required()
@role_required('Manager')
def manager_dashboard():
    total_departments = mongo.db.departments.count_documents({})
    total_users = mongo.db.users.count_documents({})
    total_admins = mongo.db.users.count_documents({'role': 'Admin'})
    total_teachers = mongo.db.users.count_documents({'role': 'Teacher'})
    total_students = mongo.db.users.count_documents({'role': 'Student'})
    total_librarians = mongo.db.users.count_documents({'role': 'Librarian'})

    stats = {
        'total_departments': total_departments,
        'total_users': total_users,
        'admins': total_admins,
        'teachers': total_teachers,
        'students': total_students,
        'librarians': total_librarians,
        'active_sessions': random.randint(3, 15),  # placeholder for now
        'attendance_overview': random.randint(70, 95),  # simulated %
    }

    return jsonify({'status': 'ok', 'stats': stats}), 200


# ------------------------------
# 7️⃣ VIEW SYSTEM LOGS
# ------------------------------
@manager_bp.route('/logs', methods=['GET'])
@jwt_required()
@role_required('Manager')
def view_logs():
    logs = list(mongo.db.logs.find({}, {'_id': 0}).sort('timestamp', -1).limit(25))
    return jsonify({'logs': logs}), 200


# ------------------------------
# 8️⃣ REAL-TIME ANALYTICS
# ------------------------------
@manager_bp.route('/analytics', methods=['GET'])
@jwt_required()
@role_required('Manager')
def analytics():
    active_users = list(mongo.db.users.find({}, {'_id': 0, 'user_id': 1, 'role': 1, 'email': 1}))
    return jsonify({
        'active_count': len(active_users),
        'timestamp': datetime.utcnow(),
        'users': active_users
    }), 200


# ------------------------------
# 9️⃣ DATA BACKUP / EXPORT
# ------------------------------
@manager_bp.route('/backup', methods=['GET'])
@jwt_required()
@role_required('Manager')
def backup_data():
    collections = ['users', 'departments', 'years_sems', 'logs']
    backup = {}

    for col in collections:
        data = list(mongo.db[col].find({}, {'_id': 0}))
        backup[col] = data

    backup_json = json.dumps(backup, indent=4, default=str)
    buffer = io.BytesIO(backup_json.encode('utf-8'))
    return send_file(buffer, as_attachment=True, download_name='backup.json', mimetype='application/json')

@manager_bp.route('/profile', methods=['GET'])
@jwt_required()
@role_required('Manager')
def manager_profile():
    user_id = get_jwt_identity()
    user = mongo.db.users.find_one({"user_id": user_id}, {"_id": 0, "password": 0})
    if not user:
        return jsonify({"error": "User not found"}), 404
    return jsonify({"user": user}), 200

@manager_bp.route('/role-distribution', methods=['GET'])
@jwt_required()
@role_required('Manager')
def role_distribution():
    roles = ["Admin", "Manager", "Teacher", "Student", "Librarian"]
    result = {}

    for r in roles:
        result[r.lower()] = mongo.db.users.count_documents({"role": r})

    return jsonify({"status": "ok", "roles": result}), 200

@manager_bp.route('/student-distribution', methods=['GET'])
@jwt_required()
@role_required('Manager')
def student_distribution():
    departments = mongo.db.departments.find({}, {"_id": 0, "name": 1, "department_key": 1})
    output = {}

    for d in departments:
        count = mongo.db.users.count_documents({"role": "Student", "department_key": d["department_key"]})
        output[d["name"]] = count

    return jsonify({"status": "ok", "distribution": output}), 200


# ----------------------------------------------
#  🔥 DELETE DEPARTMENT (NEW)
# ----------------------------------------------
@manager_bp.route('/delete-department', methods=['DELETE'])
@jwt_required()
@role_required('Manager')
def delete_department():
    data = request.get_json()
    department_key = data.get('department_key')

    if not department_key:
        return jsonify({'msg': 'department_key is required'}), 422

    # Check department exists
    department = mongo.db.departments.find_one({'department_key': department_key})
    if not department:
        return jsonify({'msg': 'Department not found'}), 404

    # Delete department
    mongo.db.departments.delete_one({'department_key': department_key})

    # Also delete related years/sems
    mongo.db.years_sems.delete_many({'department_key': department_key})

    mongo.db.logs.insert_one({
        'action': 'Department Deleted',
        'department_key': department_key,
        'by': 'Manager',
        'timestamp': datetime.utcnow()
    })

    return jsonify({'status': 'ok', 'msg': 'Department deleted successfully'}), 200
