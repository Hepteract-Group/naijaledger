"""Unit tests for public party role projection (#263)."""

from naijaledger.api.queries import roles_from_party_meta


def test_roles_from_party_meta_normalizes_and_dedupes() -> None:
    assert roles_from_party_meta({"roles": ["buyer", "procuringEntity", "buyer", " "]}) == [
        "buyer",
        "procuringentity",
    ]


def test_roles_from_party_meta_empty_when_missing_or_invalid() -> None:
    assert roles_from_party_meta(None) == []
    assert roles_from_party_meta({}) == []
    assert roles_from_party_meta({"roles": "buyer"}) == []
    assert roles_from_party_meta({"roles": [1, None, "supplier"]}) == ["supplier"]
