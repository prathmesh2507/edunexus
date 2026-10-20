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
