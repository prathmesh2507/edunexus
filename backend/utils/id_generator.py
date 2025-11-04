# backend/utils/id_generator.py
import random
import string

def generate_unique_id(full_name: str) -> str:
    """
    Generates a unique ID for users (students/teachers)
    Format: first 4 letters of first name (or mix of first + last) + 6 random digits
    Example: 'RIYA347289'
    """
    name_parts = full_name.strip().split()

    if len(name_parts) == 1:
        # If single word name (e.g., "Prathmesh"), take first 4 chars
        prefix = name_parts[0][:4].upper()
    else:
        first = name_parts[0]
        last = name_parts[-1]
        if len(first) >= 4:
            prefix = first[:4].upper()
        else:
            # If first name < 4, take remaining from last name
            needed = 4 - len(first)
            prefix = (first + last[:needed]).upper()

    random_digits = ''.join(random.choices(string.digits, k=6))
    return prefix + random_digits
