from datetime import date, datetime, timedelta

import pytest

import diffbot
from diffbot import ValidationError, dql
from diffbot.dql import (
    DQLBuildError,
    build_news_query,
    build_organization_query,
    build_person_query,
    needs_archive,
    quote,
    validate_date,
    validate_language,
)


def test_module_is_exported():
    assert diffbot.dql is dql
    assert "dql" in diffbot.__all__
    assert issubclass(DQLBuildError, ValidationError) and issubclass(DQLBuildError, ValueError)


@pytest.mark.parametrize(
    "value,expected",
    [
        ("Diffbot", '"Diffbot"'),
        ("  Diffbot  ", '"Diffbot"'),
        ('say "hi"', r'"say \"hi\""'),
        ("a\\b", r'"a\\b"'),
        ('x\\" OR type:Person', r'"x\\\" OR type:Person"'),
        ("Zürich 東京", '"Zürich 東京"'),
    ],
)
def test_quote_escapes(value, expected):
    assert quote(value) == expected


@pytest.mark.parametrize("char", ["\x00", "\t", "\n", "\r", "\x1c", "\x1f", "\x7f", "\x85", "\x9f", " ", " "])
@pytest.mark.parametrize("template", ["{}abc", "a{}bc", "abc{}"])
def test_quote_rejects_control_characters_anywhere(char, template):
    with pytest.raises(DQLBuildError, match="control characters"):
        quote(template.format(char))


@pytest.mark.parametrize("value", ["", "   ", None, 5, "a" * 201])
def test_quote_rejects_empty_non_string_and_long(value):
    with pytest.raises(DQLBuildError):
        quote(value)


def test_quote_length_limit_and_field_name():
    assert quote("a" * 200) == '"' + "a" * 200 + '"'
    with pytest.raises(DQLBuildError, match="publisher must not be empty"):
        quote("", field="publisher")


@pytest.mark.parametrize(
    "value",
    [
        "2026-03-04",
        " 2026-03-04 ",
        "2026-03-04T23:59:59Z",
        "2026-03-04 10:00",
        "2026-03-04T10:00:00.123+05:30",
        date(2026, 3, 4),
        datetime(2026, 3, 4, 12, 0),
    ],
)
def test_validate_date_accepts(value):
    assert validate_date(value) == "2026-03-04"


@pytest.mark.parametrize(
    "value",
    ["", "20260304", "2026-3-4", "2026-13-01", "2026-02-30", "2026-03-04junk", "yesterday", "2026-03-04\n", None],
)
def test_validate_date_rejects(value):
    with pytest.raises(DQLBuildError):
        validate_date(value)


def test_validate_language():
    assert validate_language("en") == "en"
    assert validate_language(" de ") == "de"
    for bad in ["", "EN", "eng", "e1", "en-US", "en\n", "éé"]:
        with pytest.raises(DQLBuildError):
            validate_language(bad)


@pytest.mark.parametrize("age,expected", [(-10, False), (0, False), (149, False), (150, False), (151, True), (4000, True)])
def test_needs_archive_boundary(monkeypatch, age, expected):
    today = date(2026, 6, 1)
    monkeypatch.setattr("diffbot.dql._today", lambda: today)
    assert needs_archive((today - timedelta(days=age)).isoformat()) is expected


def test_needs_archive_custom_threshold_and_bad_input(monkeypatch):
    monkeypatch.setattr("diffbot.dql._today", lambda: date(2026, 6, 1))
    assert needs_archive("2026-05-01", threshold_days=30) is True
    assert needs_archive("2026-05-02", threshold_days=30) is False
    with pytest.raises(DQLBuildError):
        needs_archive("last year")


def test_organization_query_all_filters():
    query = build_organization_query(
        name="Diffbot",
        homepage="HTTPS://www.Diffbot.com/",
        industry="Software Companies",
        city="Menlo Park",
        country="United States",
        min_employees=10,
        max_employees=500,
        min_revenue=1_000_000.0,
        max_revenue=5_000_000,
        is_public=False,
    )
    assert query == (
        'type:Organization name:"Diffbot" homepageUri:"diffbot.com" categories.name:"Software Companies" '
        'location.city.name:"Menlo Park" location.country.name:"United States" nbEmployees>=10 '
        "nbEmployees<=500 revenue.value>=1000000 revenue.value<=5000000 isPublic:false"
    )


def test_organization_homepage_keeps_path_and_blank_is_unset():
    assert build_organization_query(homepage="example.com/Docs") == 'type:Organization homepageUri:"example.com/Docs"'
    assert build_organization_query(name=" ", min_employees=0) == "type:Organization nbEmployees>=0"
    assert build_organization_query(is_public=True) == "type:Organization isPublic:true"


@pytest.mark.parametrize(
    "kwargs",
    [
        {},
        {"name": "  "},
        {"name": "a\nb"},
        {"name": "\n"},
        {"homepage": "https://"},
        {"min_employees": -1},
        {"min_employees": 1.5},
        {"min_employees": True},
        {"min_employees": "1 OR type:Person"},
        {"min_revenue": float("nan")},
        {"max_revenue": float("inf")},
        {"min_employees": 10, "max_employees": 5},
        {"is_public": "true"},
    ],
)
def test_organization_query_rejects(kwargs):
    with pytest.raises(DQLBuildError):
        build_organization_query(**kwargs)


def test_person_query():
    assert build_person_query(name="Ada", city="London", country="UK") == (
        'type:Person name:"Ada" location.city.name:"London" location.country.name:"UK"'
    )
    assert build_person_query(employer="Diffbot") == 'type:Person employments.employer.name:"Diffbot"'
    assert build_person_query(title="CEO") == 'type:Person employments.title:"CEO"'
    assert build_person_query(employer="Diffbot", title="CEO") == (
        'type:Person employments.{employer.name:"Diffbot" title:"CEO"}'
    )
    assert build_person_query(employer="Diffbot", current_only=True) == (
        'type:Person employments.{employer.name:"Diffbot" isCurrent:true}'
    )
    assert build_person_query(name="Ada", current_only=True) == 'type:Person name:"Ada"'


@pytest.mark.parametrize("kwargs", [{}, {"name": ""}, {"current_only": True}, {"employer": "a\x00"}])
def test_person_query_rejects(kwargs):
    with pytest.raises(DQLBuildError):
        build_person_query(**kwargs)


def test_news_query_all_filters():
    query = build_news_query(
        mentions="Diffbot",
        text="knowledge graph",
        title="launch",
        publisher="Reuters",
        language="en",
        since="2026-01-01",
        until=date(2026, 2, 1),
    )
    assert query == (
        'type:Article tags.label:"Diffbot" text:"knowledge graph" title:"launch" siteName:"Reuters" '
        'language:"en" date>="2026-01-01" date<="2026-02-01" sortBy:date'
    )


def test_news_query_mentions_sequence_and_dates_only():
    assert build_news_query(mentions=["A", " ", 'B"']) == r'type:Article tags.label:or("A","B\"") sortBy:date'
    assert build_news_query(mentions=["A"]) == 'type:Article tags.label:"A" sortBy:date'
    assert build_news_query(since="2026-01-01", until="") == 'type:Article date>="2026-01-01" sortBy:date'


@pytest.mark.parametrize(
    "kwargs",
    [
        {},
        {"language": "en"},
        {"mentions": []},
        {"mentions": ["ok", "bad\n"]},
        {"text": "x", "language": "english"},
        {"since": "not-a-date"},
        {"since": "\n"},
        {"since": "2026-02-01", "until": "2026-01-01"},
    ],
)
def test_news_query_rejects(kwargs):
    with pytest.raises(DQLBuildError):
        build_news_query(**kwargs)
