from decimal import Decimal

from app.services.amount_check import validate_amounts


def check(case_id: str, payload: dict, **expected):
    result = validate_amounts(payload)
    for key, value in expected.items():
        actual = result[key]
        if actual != value:
            raise AssertionError(f"{case_id} {key}: expected {value!r}, got {actual!r} ({result['message']})")
    print(f"{case_id} ok {result['validationStatus']}")


def base(**amounts):
    values = {"total": "", "supply": "", "exempt": "", "vat": ""}
    states = {}
    for key, value in amounts.items():
        values[key] = "" if value is None else str(value)
        if value is not None:
            states[key] = "entered"
    return {
        "currency": "KRW",
        "tax": "mixed",
        "compositionComplete": True,
        "samePaymentScope": True,
        "values": values,
        "states": states,
    }


def main():
    check(
        "TC01",
        base(total=18000, supply=10000, exempt=7000, vat=1000),
        validationStatus="MATCHED",
        netAmount="17000",
        expenseAmount="17000",
        independentlyVerified=True,
    )
    check(
        "TC02",
        base(total=18100, supply=10000, exempt=7000, vat=1000),
        validationStatus="MISMATCH",
        difference="100",
    )
    tc03 = validate_amounts(base(total=18000, supply=10000, exempt=None, vat=1000))
    check(
        "TC03",
        base(total=18000, supply=10000, exempt=None, vat=1000),
        validationStatus="DERIVED",
        netAmount="17000",
    )
    if tc03["suggestions"][0]["field"] != "exempt" or tc03["suggestions"][0]["value"] != "7000":
        raise AssertionError(tc03["suggestions"])

    tc04 = validate_amounts(base(total=18000, supply=None, exempt=7000, vat=1000))
    if tc04["validationStatus"] != "DERIVED" or tc04["suggestions"][0]["value"] != "10000":
        raise AssertionError(tc04)

    tc05 = validate_amounts(base(total=18000, supply=10000, exempt=7000, vat=None))
    if (
        tc05["validationStatus"] != "DERIVED"
        or tc05["suggestions"][0]["value"] != "1000"
        or tc05["netAmount"] != "17000"
        or tc05["expenseStatus"] != "PROVISIONAL"
    ):
        raise AssertionError(tc05)

    tc06 = validate_amounts(base(total=None, supply=10000, exempt=7000, vat=1000))
    if tc06["validationStatus"] != "DERIVED" or tc06["suggestions"][0]["value"] != "18000":
        raise AssertionError(tc06)

    check(
        "TC07",
        base(total=18000, supply=None, exempt=None, vat=1000),
        validationStatus="INSUFFICIENT",
        netAmount="17000",
        expenseAmount="17000",
    )
    check(
        "TC08",
        {
            **base(total=4350, supply=None, exempt=None, vat=None),
            "tax": "unknown",
            "compositionComplete": False,
        },
        validationStatus="INSUFFICIENT",
        netAmount=None,
        expenseAmount=None,
    )
    check(
        "TC10",
        {**base(total=18000, supply=None, exempt=None, vat=0), "tax": "unknown"},
        validationStatus="INSUFFICIENT",
        netAmount="18000",
    )
    check(
        "TC11",
        base(total=1000, supply=900, exempt=None, vat=200),
        validationStatus="MISMATCH",
    )
    check(
        "TC12",
        base(total=1000, supply=None, exempt=None, vat=1100),
        validationStatus="INVALID",
        netAmount=None,
    )
    check(
        "TC13",
        {**base(total=18000, supply=10000, exempt=7000, vat=1000), "compositionComplete": False},
        validationStatus="INSUFFICIENT",
        independentlyVerified=False,
    )
    derived = base(total=18000, supply=10000, exempt=7000, vat=1000)
    derived["states"]["exempt"] = "calculated"
    check("TC14", derived, validationStatus="DERIVED", independentlyVerified=False)
    check(
        "TC15",
        {
            "currency": "USD",
            "tax": "mixed",
            "compositionComplete": True,
            "values": {"total": "10.99", "supply": "10.00", "exempt": "0", "vat": "0.99"},
            "states": {
                "total": "entered",
                "supply": "entered",
                "exempt": "zero",
                "vat": "entered",
            },
        },
        validationStatus="MATCHED",
        netAmount="10.00",
    )
    check(
        "TC16",
        {**base(total=18000, supply=10000, exempt=7000, vat=1000), "tax": "exempt"},
        validationStatus="MISMATCH",
    )
    empty_vs_zero = validate_amounts(base(total=18000, supply=10000, exempt="", vat=1000))
    zero = validate_amounts(base(total=18000, supply=17000, exempt=0, vat=1000))
    if empty_vs_zero["validationStatus"] != "DERIVED" or zero["validationStatus"] != "MATCHED":
        raise AssertionError((empty_vs_zero["validationStatus"], zero["validationStatus"]))
    print("empty/zero ok")
    print("all passed", Decimal("1"))


if __name__ == "__main__":
    main()
