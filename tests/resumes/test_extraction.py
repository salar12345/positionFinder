from datetime import date

import pytest

from apps.core.skills import find_skills, normalize_skill_list, normalize_title_list
from apps.resumes.extraction import extract_from_description, normalize_text
from apps.resumes.extraction.experience import find_periods, years_from_periods, years_from_phrases
from apps.resumes.extraction.location import find_location
from apps.resumes.extraction.sections import match_heading, split_sections
from apps.resumes.extraction.seniority import seniority_from_title, seniority_from_years

TODAY = date(2026, 12, 15)


class TestSkills:
    def test_aliases_map_to_canonical_names(self):
        assert find_skills("Postgres, K8s and React.js") == ["postgresql", "kubernetes", "react"]

    def test_symbols_in_names(self):
        skills = find_skills("C++, C#, .NET, Node.js and CI/CD with HTML/CSS")
        assert {"c++", "c#", ".net", "node.js", "ci/cd", "html", "css"} <= set(skills)

    def test_longest_alias_wins(self):
        assert find_skills("Built apps in React Native") == ["react native"]

    def test_ambiguous_words_need_context(self):
        assert find_skills("Let's go to the rest of the meeting") == []
        assert find_skills("I like Swift.") == []  # no other skill on the line
        assert "go" in find_skills("Services in Go and Python")
        assert "go" in find_skills("go, docker", trusted=True)

    def test_ambiguous_followed_by_hyphen_is_ignored(self):
        assert "c" not in find_skills("Presented to C-level, Python", trusted=True)

    def test_ignores_urls_and_emails(self):
        assert find_skills("jane@python.org https://github.com/jane/react") == []

    def test_ordered_by_mentions(self):
        assert find_skills("python django python aws python django")[:2] == ["python", "django"]


class TestNormalizeUserInput:
    def test_skills(self):
        assert normalize_skill_list(["Postgres", "postgresql", " K8S ", "My Tool", ""]) == [
            "postgresql",
            "kubernetes",
            "my tool",
        ]

    def test_titles(self):
        assert normalize_title_list(["Senior Back-end Developer", "Chief Fun Officer"]) == [
            "Backend Engineer",
            "Chief Fun Officer",
        ]


class TestSections:
    @pytest.mark.parametrize(
        "line,section",
        [
            ("EXPERIENCE", "experience"),
            ("Work Experience:", "experience"),
            ("— Technical Skills —", "skills"),
            ("Skills & Tools", "skills"),
            ("Education", "education"),
        ],
    )
    def test_headings(self, line, section):
        assert match_heading(line)[0] == section

    def test_not_a_heading(self):
        assert match_heading("Built skills dashboards for the experience team") is None

    def test_inline_heading_content(self):
        sections = split_sections("Jane\nSkills: Python, Go\nEducation\nBSc")
        assert sections["header"] == "Jane"
        assert sections["skills"] == "Python, Go"
        assert sections["education"] == "BSc"


class TestExperience:
    @pytest.mark.parametrize(
        "text,years",
        [
            ("Jan 2020 - Dec 2020", 1.0),
            ("January 2020 to June 2021", 1.5),
            ("03/2019 - 02/2020", 1.0),
            ("2018 - 2021", 3.0),
            ("2020 - 2020", 1.0),
            ("Jan 2025 - Present", 2.0),
        ],
    )
    def test_formats(self, text, years):
        assert years_from_periods(find_periods(text, TODAY)) == years

    def test_overlapping_jobs_are_not_double_counted(self):
        text = "Jan 2020 - Dec 2021\nJun 2021 - Dec 2022"
        assert years_from_periods(find_periods(text, TODAY)) == 3.0

    def test_future_and_absurd_ranges_ignored(self):
        assert find_periods("2030 - 2032\n1950 - 2020", TODAY) == []

    def test_years_phrase(self):
        assert years_from_phrases("I have 6+ years of professional experience") == 6
        assert years_from_phrases("over 10 years experience in Java") == 10
        assert years_from_phrases("5 years old company") is None


class TestSeniority:
    @pytest.mark.parametrize(
        "title,level",
        [
            ("Senior Backend Engineer", "senior"),
            ("Sr. Developer", "senior"),
            ("Staff Software Engineer", "principal"),
            ("Tech Lead", "lead"),
            ("Junior QA Engineer", "junior"),
            ("Software Engineering Intern", "intern"),
            ("Backend Engineer", None),
        ],
    )
    def test_from_title(self, title, level):
        assert seniority_from_title(title) == level

    @pytest.mark.parametrize(
        "years,level", [(None, "unknown"), (1, "junior"), (3, "mid"), (7, "senior")]
    )
    def test_from_years(self, years, level):
        assert seniority_from_years(years) == level


class TestLocation:
    @pytest.mark.parametrize(
        "header,location",
        [
            ("Jane Doe\nBerlin, Germany | jane@example.com", "Berlin, Germany"),
            ("Jane Doe\nAustin, TX", "Austin, United States"),
            ("Jane Doe\nSpringfield, IL", "Springfield, IL, United States"),
            ("Jane Doe\nLocation: Portugal", "Portugal"),
            ("Jane Doe\nRemote, based in the UK", "United Kingdom"),
        ],
    )
    def test_found(self, header, location):
        assert find_location(header)[0] == location

    def test_first_name_is_not_a_city(self):
        assert find_location("Austin Lee\naustin@example.com") is None


def test_normalize_text():
    raw = "Jane\r\n\r\n\r\n\r\n•  Python\t\tdev – 2020—2021\x00"
    assert normalize_text(raw) == "Jane\n\n- Python dev - 2020-2021"


def test_description_extraction():
    ex = extract_from_description(
        "Backend developer with 7 years of experience in Django and Postgres, "
        "looking for a remote Python Developer role."
    )
    assert {"django", "postgresql"} <= set(ex.skills)
    assert ex.titles == ["Backend Engineer", "Python Developer"]
    assert ex.years_experience == 7
    assert ex.seniority == "senior"
