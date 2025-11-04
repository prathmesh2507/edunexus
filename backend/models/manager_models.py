# No need to import app or db here.
# We'll use simple helper functions with mongo directly.

from extensions import mongo

# Example function-style "models" for structure

def create_department(name):
    return mongo.db.departments.insert_one({"name": name})

def get_all_departments():
    return list(mongo.db.departments.find({}, {"_id": 0}))

def create_year_sem(year, semester):
    return mongo.db.years.insert_one({"year": year, "semester": semester})

def get_all_year_sem():
    return list(mongo.db.years.find({}, {"_id": 0}))

def assign_admin_to_department(admin_id, department):
    return mongo.db.admin_assignments.insert_one({
        "admin_id": admin_id,
        "department": department
    })
