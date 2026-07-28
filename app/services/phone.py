"""
Phone number normalization utilities.
Handles NANP (North American Numbering Plan) phone numbers.
"""
import re
from typing import Optional


def normalize_phone_number(phone: Optional[str]) -> Optional[str]:
    """Normalize US/Canada numbers to 11 digits, no + sign.
    "+1-334-728-0520" and "3347280520" both become "13347280520".
    Raises ValueError if it can't be made valid."""
    if not phone:
        return None

    # Remove all non-digit characters
    digits_only = re.sub(r'\D', '', phone)

    if not digits_only:
        raise ValueError("Phone number must contain at least one digit")

    # Handle NANP numbers (US, Canada, etc.)
    # NANP format: country code (1) + area code (3 digits) + number (7 digits) = 11 digits total

    # If 10 digits, assume it's missing country code (add 1 for NANP)
    if len(digits_only) == 10:
        # Check if it starts with valid area code (NANP area codes start with 2-9)
        if digits_only[0] in '23456789':
            normalized = '1' + digits_only
            print(f"[Phone Normalization] Added country code: {phone} -> {normalized}")
            return normalized
        else:
            raise ValueError(f"Invalid area code. Phone numbers must start with 2-9: {phone}")

    # If 11 digits, check if it starts with 1 (NANP country code)
    elif len(digits_only) == 11:
        if digits_only[0] == '1':
            # Check if area code (second digit) is valid (2-9)
            if digits_only[1] in '23456789':
                print(f"[Phone Normalization] Normalized: {phone} -> {digits_only}")
                return digits_only
            else:
                raise ValueError(f"Invalid area code. Phone numbers must have area code starting with 2-9: {phone}")
        else:
            raise ValueError(f"Invalid country code. For NANP numbers, country code must be 1: {phone}")

    # Invalid length
    else:
        raise ValueError(
            f"Invalid phone number length. Expected 10 or 11 digits for NANP numbers, got {len(digits_only)} digits: {phone}"
        )


def validate_phone_number(phone: Optional[str]) -> bool:
    """
    Validate if a phone number is in correct format.

    Args:
        phone: Phone number string

    Returns:
        True if valid, False otherwise
    """
    try:
        normalize_phone_number(phone)
        return True
    except (ValueError, TypeError):
        return False

