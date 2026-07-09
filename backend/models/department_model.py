# models/department_model.py
"""
Department Model - Helper functions for department management
"""

from typing import Dict, List, Any, Optional
import random
import string


def generate_department_code(department_name: str) -> str:
    """
    Generate unique department code from name

    Args:
        department_name: Name of the department

    Returns:
        Department code (e.g., "CSE", "ECE", "MECH")
    """
    words = department_name.upper().split()

    if len(words) == 1:
        # Single word: take first 3-4 letters
        return words[0][:4]
    elif len(words) == 2:
        # Two words: take first 2 letters of each
        return words[0][:2] + words[1][:2]
    else:
        # Multiple words: take first letter of each
        return "".join(word[0] for word in words[:4])


def validate_department_data(data: Dict[str, Any]) -> tuple[bool, Optional[str]]:
    """
    Validate department data

    Args:
        data: Dictionary containing department fields

    Returns:
        Tuple of (is_valid, error_message)
    """
    if not data.get("name"):
        return False, "Department name is required"

    name = data["name"].strip()

    if len(name) < 2:
        return False, "Department name must be at least 2 characters"

    if len(name) > 100:
        return False, "Department name must not exceed 100 characters"

    # Validate description if provided
    if data.get("description") and len(data["description"]) > 500:
        return False, "Description must not exceed 500 characters"

    return True, None


def format_department_info(department: Dict[str, Any]) -> Dict[str, Any]:
    """
    Format department information for API response

    Args:
        department: Raw department document from database

    Returns:
        Formatted department info
    """
    return {
        "department_key": department.get("department_key"),
        "name": department.get("name"),
        "description": department.get("description", ""),
        "department_code": department.get("department_code", ""),
        "assigned_admin": department.get("assigned_admin"),
        "created_at": department.get("created_at"),
        "is_active": department.get("is_active", True)
    }


def get_department_statistics(department_key: str, mongo_db) -> Dict[str, Any]:
    """
    Get comprehensive statistics for a department

    Args:
        department_key: Department identifier
        mongo_db: MongoDB database instance

    Returns:
        Department statistics
    """
    stats = {
        "department_key": department_key,
        "total_students": 0,
        "total_teachers": 0,
        "total_courses": 0,
        "total_years_sems": 0,
        "admin_assigned": False
    }

    # Count students
    stats["total_students"] = mongo_db.users.count_documents({
        "role": "Student",
        "department_key": department_key
    })

    # Count teachers
    stats["total_teachers"] = mongo_db.users.count_documents({
        "role": "Teacher",
        "department_key": department_key
    })

    # Count courses
    stats["total_courses"] = mongo_db.courses.count_documents({
        "department_key": department_key
    })

    # Count years/semesters
    stats["total_years_sems"] = mongo_db.years_sems.count_documents({
        "department_key": department_key
    })

    # Check admin assignment
    dept = mongo_db.departments.find_one({"department_key": department_key})
    if dept and dept.get("assigned_admin"):
        stats["admin_assigned"] = True
        stats["admin_id"] = dept.get("assigned_admin")

    return stats


def validate_year_sem_data(data: Dict[str, Any]) -> tuple[bool, Optional[str]]:
    """
    Validate year/semester data

    Args:
        data: Dictionary containing year/sem fields

    Returns:
        Tuple of (is_valid, error_message)
    """
    required_fields = ["department_key", "name", "type"]

    for field in required_fields:
        if field not in data or not data[field]:
            return False, f"Missing required field: {field}"

    # Validate type
    valid_types = ["year", "sem", "semester"]
    if data["type"].lower() not in valid_types:
        return False, "Type must be 'year' or 'sem'"

    # Validate name
    if len(data["name"]) < 1:
        return False, "Name is required"

    if len(data["name"]) > 50:
        return False, "Name must not exceed 50 characters"

    # Validate months if provided
    valid_months = [
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December"
    ]

    if data.get("start_month") and data["start_month"] not in valid_months:
        return False, f"Invalid start_month. Must be one of: {', '.join(valid_months)}"

    if data.get("end_month") and data["end_month"] not in valid_months:
        return False, f"Invalid end_month. Must be one of: {', '.join(valid_months)}"

    return True, None


def get_department_hierarchy(department_key: str, mongo_db) -> Dict[str, Any]:
    """
    Get complete department hierarchy with years/sems and courses

    Args:
        department_key: Department identifier
        mongo_db: MongoDB database instance

    Returns:
        Department hierarchy structure
    """
    department = mongo_db.departments.find_one(
        {"department_key": department_key},
        {"_id": 0}
    )

    if not department:
        return {"error": "Department not found"}

    # Get years/semesters
    years_sems = list(mongo_db.years_sems.find(
        {"department_key": department_key},
        {"_id": 0}
    ))

    # Get courses
    courses = list(mongo_db.courses.find(
        {"department_key": department_key},
        {"_id": 0}
    ))

    # Get assigned admin info
    admin_info = None
    if department.get("assigned_admin"):
        admin = mongo_db.users.find_one(
            {"user_id": department["assigned_admin"]},
            {"_id": 0, "user_id": 1, "full_name": 1, "email": 1}
        )
        admin_info = admin

    return {
        "department": format_department_info(department),
        "admin": admin_info,
        "years_sems": years_sems,
        "courses": courses,
        "statistics": get_department_statistics(department_key, mongo_db)
    }


def check_department_deletion_safety(department_key: str, mongo_db) -> tuple[bool, Optional[str], Dict[str, int]]:
    """
    Check if it's safe to delete a department

    Args:
        department_key: Department identifier
        mongo_db: MongoDB database instance

    Returns:
        Tuple of (is_safe, warning_message, associated_counts)
    """
    counts = {
        "students": mongo_db.users.count_documents({
            "role": "Student",
            "department_key": department_key
        }),
        "teachers": mongo_db.users.count_documents({
            "role": "Teacher",
            "department_key": department_key
        }),
        "courses": mongo_db.courses.count_documents({
            "department_key": department_key
        }),
        "years_sems": mongo_db.years_sems.count_documents({
            "department_key": department_key
        })
    }

    total_associated = sum(counts.values())

    if total_associated == 0:
        return True, None, counts

    warning = f"This department has {counts['students']} students, {counts['teachers']} teachers, " \
              f"{counts['courses']} courses, and {counts['years_sems']} years/semesters associated with it."

    return False, warning, counts


def search_departments(query: str, mongo_db, limit: int = 20) -> List[Dict[str, Any]]:
    """
    Search departments by name or code

    Args:
        query: Search query string
        mongo_db: MongoDB database instance
        limit: Maximum results to return

    Returns:
        List of matching departments
    """
    regex_query = {"$regex": query, "$options": "i"}

    departments = list(mongo_db.departments.find(
        {
            "$or": [
                {"name": regex_query},
                {"department_code": regex_query},
                {"department_key": regex_query}
            ]
        },
        {"_id": 0}
    ).limit(limit))

    return [format_department_info(dept) for dept in departments]


def get_active_departments(mongo_db) -> List[Dict[str, Any]]:
    """
    Get all active departments

    Args:
        mongo_db: MongoDB database instance

    Returns:
        List of active departments
    """
    departments = list(mongo_db.departments.find(
        {"is_active": {"$ne": False}},
        {"_id": 0}
    ))

    return [format_department_info(dept) for dept in departments]


def toggle_department_status(department_key: str, is_active: bool, mongo_db) -> bool:
    """
    Activate or deactivate a department

    Args:
        department_key: Department identifier
        is_active: New active status
        mongo_db: MongoDB database instance

    Returns:
        Success status
    """
    result = mongo_db.departments.update_one(
        {"department_key": department_key},
        {"$set": {"is_active": is_active}}
    )

    return result.modified_count > 0
