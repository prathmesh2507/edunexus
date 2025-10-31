# backend/utils/id_generator.py
import random
import string

def generate_unique_id(full_name: str):
    name_parts = full_name.split()
    if len(name_parts[0]) >= 4:
        base = name_parts[0][:4].upper()
    else:
        # if first name < 4 chars, combine with last name
        last_name = name_parts[-1] if len(name_parts) > 1 else ''
        base = (name_parts[0] + last_name)[:4].upper()
    random_digits = ''.join(random.choices(string.digits, k=6))
    return f"{base}{random_digits}"
