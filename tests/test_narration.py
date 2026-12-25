"""Tests for multiline narration combining and identifier preservation."""

from backend.narration_processor import (
    clean_single_line_narration,
    extract_identifiers_from_narration,
    is_noise_or_footer_line,
    sanitize_reference_string,
)


def test_multiline_narration_joins_cleanly() -> None:
    lines = [
        "UPI/PAYMENT/123456789",
        "JOHN DOE/ICICI   BANK",
        "REF NO   987654321",
    ]
    combined = clean_single_line_narration(lines)
    assert combined == "UPI/PAYMENT/123456789 JOHN DOE/ICICI BANK REF NO 987654321"

    ids = extract_identifiers_from_narration(combined)
    assert ids.get("reference_number") == "987654321"


def test_slash_wrapped_narration_preserves_upi_token() -> None:
    lines = [
        "TO TRANSFER-UPI/DR/432198765432/",
        "GROCERY MART",
    ]
    combined = clean_single_line_narration(lines)
    assert "432198765432" in combined
    assert "GROCERY MART" in combined


def test_footer_and_standalone_amount_excluded() -> None:
    lines = [
        "NEFT SALARY CREDIT",
        "500.00",
        "Page 1 of 3",
        "This is a computer generated statement",
    ]
    combined = clean_single_line_narration(lines)
    assert combined == "NEFT SALARY CREDIT"
    assert is_noise_or_footer_line("Page 2 of 5") is True


def test_reference_string_never_loses_leading_zeros() -> None:
    assert sanitize_reference_string("0000445566778899") == "0000445566778899"
    assert sanitize_reference_string("-") == ""


def test_wrapped_token_joins_and_clipped_bob_footer_filtered() -> None:
    assert (
        clean_single_line_narration(["UPI/765057159248/08:36:37/UPI/BBPSBP@ybl/Paym", "ent"])
        == "UPI/765057159248/08:36:37/UPI/BBPSBP@ybl/Payment"
    )
    assert (
        clean_single_line_narration(["UPI/545750748786/18:11:41/UPI/gpay-", "11253307051@ok"])
        == "UPI/545750748786/18:11:41/UPI/gpay-11253307051@ok"
    )
    assert (
        clean_single_line_narration(["UPI/194448156479/12:31:19/UPI/devabhai.rabari1@a", "x"])
        == "UPI/194448156479/12:31:19/UPI/devabhai.rabari1@ax"
    )

    assert (
        clean_single_line_narration(
            [
                "UPI/141482989707/08:44:50/UPI/BBPSBP@ybl/Paym",
                "ent",
                "discrepancy, we advise you to take up with your base branch or raise a",
                "hence does not require signature. Statement is generated on 18/05/2026",
                "maintained in the bank containing transactions carried out in normal",
            ]
        )
        == "UPI/141482989707/08:44:50/UPI/BBPSBP@ybl/Payment"
    )
