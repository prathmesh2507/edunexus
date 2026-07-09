# models/marks_model.py
"""
Marks Model - Business logic and validation functions for marks/grades management
"""

from typing import Dict, List, Any, Optional


def validate_marks_data(data: Dict[str, Any]) -> tuple[bool, Optional[str]]:
    """
    Validate marks record data

    Args:
        data: Dictionary containing marks fields

    Returns:
        Tuple of (is_valid, error_message)
    """
    required_fields = ["course_id", "student_id", "assessment", "marks_obtained", "total_marks"]

    for field in required_fields:
        if field not in data:
            return False, f"Missing required field: {field}"

    # Validate marks are numeric
    try:
        marks_obtained = float(data["marks_obtained"])
        total_marks = float(data["total_marks"])
    except (ValueError, TypeError):
        return False, "Marks must be numeric values"

    # Validate marks range
    if marks_obtained < 0:
        return False, "Marks obtained cannot be negative"

    if total_marks <= 0:
        return False, "Total marks must be greater than zero"

    if marks_obtained > total_marks:
        return False, "Marks obtained cannot exceed total marks"

    # Validate assessment type
    valid_assessments = [
        "Quiz", "Assignment", "Midterm", "Final", "Project",
        "Lab", "Practical", "Viva", "Internal", "External"
    ]
    if data["assessment"] not in valid_assessments:
        return False, f"Invalid assessment type. Must be one of: {', '.join(valid_assessments)}"

    return True, None


def calculate_percentage(marks_obtained: float, total_marks: float) -> float:
    """
    Calculate percentage from marks

    Args:
        marks_obtained: Marks scored
        total_marks: Maximum marks

    Returns:
        Percentage (0-100)
    """
    if total_marks == 0:
        return 0.0
    return round((marks_obtained / total_marks) * 100, 2)


def calculate_grade(percentage: float) -> str:
    """
    Calculate letter grade from percentage

    Args:
        percentage: Score percentage

    Returns:
        Letter grade (A+, A, B+, etc.)
    """
    if percentage >= 90:
        return "A+"
    elif percentage >= 80:
        return "A"
    elif percentage >= 70:
        return "B+"
    elif percentage >= 60:
        return "B"
    elif percentage >= 50:
        return "C+"
    elif percentage >= 40:
        return "C"
    elif percentage >= 35:
        return "D"
    else:
        return "F"


def calculate_gpa(percentage: float) -> float:
    """
    Calculate GPA from percentage (4.0 scale)

    Args:
        percentage: Score percentage

    Returns:
        GPA on 4.0 scale
    """
    if percentage >= 90:
        return 4.0
    elif percentage >= 80:
        return 3.7
    elif percentage >= 70:
        return 3.3
    elif percentage >= 60:
        return 3.0
    elif percentage >= 50:
        return 2.7
    elif percentage >= 40:
        return 2.3
    elif percentage >= 35:
        return 2.0
    else:
        return 0.0


def get_marks_summary(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Generate marks summary statistics

    Args:
        records: List of marks records

    Returns:
        Dictionary with summary statistics
    """
    if not records:
        return {
            "total_assessments": 0,
            "average_percentage": 0.0,
            "average_grade": "N/A",
            "average_gpa": 0.0,
            "highest_percentage": 0.0,
            "lowest_percentage": 0.0
        }

    percentages = [r.get("percentage", 0) for r in records]

    avg_percentage = round(sum(percentages) / len(percentages), 2)

    return {
        "total_assessments": len(records),
        "average_percentage": avg_percentage,
        "average_grade": calculate_grade(avg_percentage),
        "average_gpa": calculate_gpa(avg_percentage),
        "highest_percentage": round(max(percentages), 2),
        "lowest_percentage": round(min(percentages), 2)
    }


def calculate_weighted_average(records: List[Dict[str, Any]], weights: Dict[str, float]) -> float:
    """
    Calculate weighted average based on assessment types

    Args:
        records: List of marks records
        weights: Dictionary mapping assessment type to weight (e.g., {"Quiz": 0.2, "Final": 0.4})

    Returns:
        Weighted average percentage
    """
    if not records or not weights:
        return 0.0

    weighted_sum = 0.0
    total_weight = 0.0

    for record in records:
        assessment = record.get("assessment")
        percentage = record.get("percentage", 0)
        weight = weights.get(assessment, 0)

        weighted_sum += percentage * weight
        total_weight += weight

    if total_weight == 0:
        return 0.0

    return round(weighted_sum / total_weight, 2)


def get_student_performance_analysis(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Analyze student performance across assessments

    Args:
        records: List of marks records for a student

    Returns:
        Comprehensive performance analysis
    """
    if not records:
        return {
            "status": "no_data",
            "message": "No assessment records found"
        }

    summary = get_marks_summary(records)

    # Group by assessment type
    assessment_breakdown = {}
    for record in records:
        assessment = record.get("assessment")
        if assessment not in assessment_breakdown:
            assessment_breakdown[assessment] = []
        assessment_breakdown[assessment].append(record)

    # Calculate per-assessment statistics
    assessment_stats = {}
    for assessment, ass_records in assessment_breakdown.items():
        assessment_stats[assessment] = get_marks_summary(ass_records)

    # Performance trend (if dates available)
    sorted_records = sorted(
        [r for r in records if r.get("date")],
        key=lambda x: x.get("date", "")
    )

    trend = "stable"
    if len(sorted_records) >= 3:
        first_half = sorted_records[:len(sorted_records)//2]
        second_half = sorted_records[len(sorted_records)//2:]

        first_avg = sum(r.get("percentage", 0) for r in first_half) / len(first_half)
        second_avg = sum(r.get("percentage", 0) for r in second_half) / len(second_half)

        if second_avg > first_avg + 5:
            trend = "improving"
        elif second_avg < first_avg - 5:
            trend = "declining"

    return {
        "overall_summary": summary,
        "assessment_wise_breakdown": assessment_stats,
        "performance_trend": trend,
        "strong_areas": [
            assessment for assessment, stats in assessment_stats.items()
            if stats["average_percentage"] >= 70
        ],
        "weak_areas": [
            assessment for assessment, stats in assessment_stats.items()
            if stats["average_percentage"] < 50
        ]
    }


def validate_bulk_marks(records: List[Dict[str, Any]]) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Validate multiple marks records for bulk insertion

    Args:
        records: List of marks record dictionaries

    Returns:
        Tuple of (valid_records, invalid_records_with_errors)
    """
    valid = []
    invalid = []

    for idx, record in enumerate(records):
        is_valid, error_msg = validate_marks_data(record)
        if is_valid:
            # Calculate and add percentage
            record["percentage"] = calculate_percentage(
                float(record["marks_obtained"]),
                float(record["total_marks"])
            )
            record["grade"] = calculate_grade(record["percentage"])
            valid.append(record)
        else:
            invalid.append({
                "index": idx,
                "record": record,
                "error": error_msg
            })

    return valid, invalid


def get_failing_students(marks_data: Dict[str, List[Dict[str, Any]]], passing_percentage: float = 40.0) -> List[Dict[str, Any]]:
    """
    Get list of students failing in any assessment

    Args:
        marks_data: Dictionary mapping student_id to their marks records
        passing_percentage: Minimum passing percentage

    Returns:
        List of failing student records
    """
    failing = []

    for student_id, records in marks_data.items():
        failed_assessments = [
            r for r in records
            if r.get("percentage", 0) < passing_percentage
        ]

        if failed_assessments:
            failing.append({
                "student_id": student_id,
                "failed_assessments": len(failed_assessments),
                "details": [
                    {
                        "assessment": r.get("assessment"),
                        "percentage": r.get("percentage"),
                        "course_id": r.get("course_id")
                    }
                    for r in failed_assessments
                ]
            })

    return failing


def calculate_cgpa(semester_gpas: List[float]) -> float:
    """
    Calculate Cumulative GPA from semester GPAs

    Args:
        semester_gpas: List of semester GPA values

    Returns:
        Cumulative GPA
    """
    if not semester_gpas:
        return 0.0

    return round(sum(semester_gpas) / len(semester_gpas), 2)


def get_class_statistics(all_records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Calculate class-wide statistics for an assessment

    Args:
        all_records: All marks records for the class

    Returns:
        Class statistics
    """
    if not all_records:
        return {
            "total_students": 0,
            "average": 0.0,
            "median": 0.0,
            "highest": 0.0,
            "lowest": 0.0,
            "pass_rate": 0.0
        }

    percentages = sorted([r.get("percentage", 0) for r in all_records])
    n = len(percentages)

    # Calculate median
    if n % 2 == 0:
        median = (percentages[n//2 - 1] + percentages[n//2]) / 2
    else:
        median = percentages[n//2]

    # Calculate pass rate
    passed = len([p for p in percentages if p >= 40])
    pass_rate = (passed / n) * 100 if n > 0 else 0

    return {
        "total_students": n,
        "average": round(sum(percentages) / n, 2),
        "median": round(median, 2),
        "highest": round(max(percentages), 2),
        "lowest": round(min(percentages), 2),
        "pass_rate": round(pass_rate, 2)
    }
