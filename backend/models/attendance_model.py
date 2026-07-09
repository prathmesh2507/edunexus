# models/attendance_model.py
"""
Attendance Model - Business logic and validation functions for attendance management
"""

from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional


def validate_attendance_data(data: Dict[str, Any]) -> tuple[bool, Optional[str]]:
    """
    Validate attendance record data

    Args:
        data: Dictionary containing attendance fields

    Returns:
        Tuple of (is_valid, error_message)
    """
    required_fields = ["course_id", "student_id", "date", "period", "status"]

    for field in required_fields:
        if field not in data or not data[field]:
            return False, f"Missing required field: {field}"

    # Validate status
    valid_statuses = ["Present", "Absent", "Late", "Excused"]
    if data["status"] not in valid_statuses:
        return False, f"Invalid status. Must be one of: {', '.join(valid_statuses)}"

    # Validate period (1-8 typically)
    try:
        period = int(data["period"])
        if period < 1 or period > 10:
            return False, "Period must be between 1 and 10"
    except (ValueError, TypeError):
        return False, "Period must be a valid integer"

    # Validate date format
    try:
        datetime.strptime(data["date"], "%Y-%m-%d")
    except ValueError:
        return False, "Date must be in YYYY-MM-DD format"

    return True, None


def calculate_attendance_percentage(present_count: int, total_count: int) -> float:
    """
    Calculate attendance percentage

    Args:
        present_count: Number of present days
        total_count: Total number of days

    Returns:
        Attendance percentage (0-100)
    """
    if total_count == 0:
        return 0.0
    return round((present_count / total_count) * 100, 2)


def get_attendance_summary(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Generate attendance summary statistics

    Args:
        records: List of attendance records

    Returns:
        Dictionary with summary statistics
    """
    if not records:
        return {
            "total": 0,
            "present": 0,
            "absent": 0,
            "late": 0,
            "excused": 0,
            "percentage": 0.0
        }

    summary = {
        "total": len(records),
        "present": 0,
        "absent": 0,
        "late": 0,
        "excused": 0
    }

    for record in records:
        status = record.get("status", "").lower()
        if status == "present":
            summary["present"] += 1
        elif status == "absent":
            summary["absent"] += 1
        elif status == "late":
            summary["late"] += 1
        elif status == "excused":
            summary["excused"] += 1

    summary["percentage"] = calculate_attendance_percentage(
        summary["present"],
        summary["total"]
    )

    return summary


def is_attendance_below_threshold(percentage: float, threshold: float = 75.0) -> bool:
    """
    Check if attendance is below minimum threshold

    Args:
        percentage: Current attendance percentage
        threshold: Minimum required percentage (default 75%)

    Returns:
        True if below threshold
    """
    return percentage < threshold


def get_date_range_filter(start_date: Optional[str], end_date: Optional[str]) -> Dict[str, Any]:
    """
    Generate MongoDB date range filter

    Args:
        start_date: Start date in YYYY-MM-DD format
        end_date: End date in YYYY-MM-DD format

    Returns:
        MongoDB date filter query
    """
    date_filter = {}

    if start_date:
        try:
            datetime.strptime(start_date, "%Y-%m-%d")
            date_filter["$gte"] = start_date
        except ValueError:
            pass

    if end_date:
        try:
            datetime.strptime(end_date, "%Y-%m-%d")
            date_filter["$lte"] = end_date
        except ValueError:
            pass

    return {"date": date_filter} if date_filter else {}


def generate_attendance_report_data(student_id: str, records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Generate comprehensive attendance report data for a student

    Args:
        student_id: Student identifier
        records: List of attendance records

    Returns:
        Formatted report data
    """
    summary = get_attendance_summary(records)

    # Group by course
    course_breakdown = {}
    for record in records:
        course_id = record.get("course_id")
        if course_id not in course_breakdown:
            course_breakdown[course_id] = []
        course_breakdown[course_id].append(record)

    # Calculate per-course statistics
    course_stats = {}
    for course_id, course_records in course_breakdown.items():
        course_stats[course_id] = get_attendance_summary(course_records)

    return {
        "student_id": student_id,
        "overall_summary": summary,
        "course_wise_summary": course_stats,
        "total_courses": len(course_breakdown),
        "low_attendance_courses": [
            course_id for course_id, stats in course_stats.items()
            if is_attendance_below_threshold(stats["percentage"])
        ]
    }


def validate_bulk_attendance(records: List[Dict[str, Any]]) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Validate multiple attendance records for bulk insertion

    Args:
        records: List of attendance record dictionaries

    Returns:
        Tuple of (valid_records, invalid_records_with_errors)
    """
    valid = []
    invalid = []

    for idx, record in enumerate(records):
        is_valid, error_msg = validate_attendance_data(record)
        if is_valid:
            valid.append(record)
        else:
            invalid.append({
                "index": idx,
                "record": record,
                "error": error_msg
            })

    return valid, invalid


def get_defaulter_list(attendance_data: Dict[str, List[Dict[str, Any]]], threshold: float = 75.0) -> List[Dict[str, Any]]:
    """
    Get list of students with attendance below threshold

    Args:
        attendance_data: Dictionary mapping student_id to their attendance records
        threshold: Minimum attendance percentage required

    Returns:
        List of defaulter records with student_id and percentage
    """
    defaulters = []

    for student_id, records in attendance_data.items():
        summary = get_attendance_summary(records)
        if is_attendance_below_threshold(summary["percentage"], threshold):
            defaulters.append({
                "student_id": student_id,
                "percentage": summary["percentage"],
                "present": summary["present"],
                "total": summary["total"]
            })

    # Sort by percentage (lowest first)
    defaulters.sort(key=lambda x: x["percentage"])

    return defaulters
