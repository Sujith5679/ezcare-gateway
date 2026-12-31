import asyncio

import pytest
from test_chat_gateway import forbidden, request, setup

from ezcare_gateway import ErrorCode, ProviderFailure
from ezcare_gateway.privacy import detect, mask, private_text


@pytest.mark.parametrize(("raw", "kind"), [
    ("Patient Name: Fictional Test", "PATIENT_NAME"),
    ("रोगी का नाम: काल्पनिक नाम", "PATIENT_NAME"),
    ("நோயாளி எண்: UHID-TEST-342", "PATIENT_ID"),
    ("நோயாளியின் பெயர்: சோதனை பெயர்", "PATIENT_NAME"),
    ("आधार: ２３４５ ６７８９ ０１２３", "GOVERNMENT_ID"),
    ("Reach privacy-canary [at] example [dot] test", "EMAIL_ADDRESS"),
    ("Contact number: +91 ９８７６５\u200b４３２１０", "PHONE_NUMBER"),
    ("Date of birth: 1991-01-05", "DATE_OF_BIRTH"),
    ("Precise location: 12.97161, 77.59461", "PRECISE_LOCATION"),
    ("Sample ID: SPEC-ABC-100", "REPORT_ID"),
    ("Address: 21 Fictional Lane", "ADDRESS"),
    ("Access token: fake-local-canary", "CREDENTIAL"),
    ("Policy number: TEST-APP", "INSURANCE_ID"),
])
def test_identifier_spans_are_locally_masked(raw, kind):
    assert kind in {item.kind for item in detect(raw)}
    assert f"[{kind}]" in mask(raw)


def test_mask_preserves_lab_values_but_does_not_reclassify_private_context():
    literal = "HbA1c 6.4%; Glucose 103 mg/dL; 9876543210 copies/mL; Collected: 2026-10-23"
    assert mask(literal) == literal
    assert private_text("This anonymized patient record describes a fictional reading.")
    assert private_text("Private laboratory history of [PATIENT_NAME].")
    assert not private_text("What does a reference interval mean in healthcare?")


def test_revoked_egress_does_not_retry_or_open_a_local_route_with_public_state():
    attempts = []

    async def rate_limit(*args):
        attempts.append("attempt")
        raise ProviderFailure(ErrorCode.RATE_LIMITED, transient=True)

    async def exercise():
        gateway = setup(rate_limit, forbidden, retries=2)
        with pytest.raises(ProviderFailure) as failure:
            await gateway.invoke(request(), authorize=lambda: not attempts)
        assert failure.value.code is ErrorCode.POLICY_BLOCKED
        assert attempts == ["attempt"]

    asyncio.run(exercise())
