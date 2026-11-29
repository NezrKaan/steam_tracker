import pytest

from steam_tracker.steamid import (
    account_id_to_steamid64,
    is_steamid64,
    parse_target,
    to_steam2,
    to_steam3,
)

GABE = "76561197960287930"  # account id 22202


@pytest.mark.parametrize(
    "text",
    [
        GABE,
        f"https://steamcommunity.com/profiles/{GABE}",
        f"https://steamcommunity.com/profiles/{GABE}/",
        f"steamcommunity.com/profiles/{GABE}/?tab=all",
        "STEAM_0:0:11101",
        "STEAM_1:0:11101",
        "[U:1:22202]",
        "U:1:22202",
    ],
)
def test_direct_formats(text):
    assert parse_target(text).steamid == GABE


@pytest.mark.parametrize(
    ("text", "vanity"),
    [
        ("https://steamcommunity.com/id/gabelogannewell/", "gabelogannewell"),
        ("http://www.steamcommunity.com/id/gabelogannewell", "gabelogannewell"),
        ("gabelogannewell", "gabelogannewell"),
        ("some_name-123", "some_name-123"),
    ],
)
def test_vanity(text, vanity):
    ref = parse_target(text)
    assert ref.steamid is None and ref.vanity == vanity


def test_numeric_input_is_vanity_first_then_friend_code():
    ref = parse_target("22202")
    assert ref.vanity == "22202" and ref.account_id == 22202


def test_conversions():
    assert to_steam2(GABE) == "STEAM_0:0:11101"
    assert to_steam3(GABE) == "[U:1:22202]"
    assert account_id_to_steamid64(22202) == GABE
    assert is_steamid64(GABE)
    assert not is_steamid64("76561197960265728")  # account id 0
    assert not is_steamid64("12345678901234567")


@pytest.mark.parametrize("bad", ["", "   ", "a", "https://example.com/x y", "!!!"])
def test_rejects_garbage(bad):
    with pytest.raises(ValueError):
        parse_target(bad)
