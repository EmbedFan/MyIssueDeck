"""FEAT-0015: the committed example project shows how to define the Test kind."""

from pathlib import Path

from issuedeck.core.config import load_project_config

EXAMPLE = Path(__file__).resolve().parents[4] / "projects" / "example.toml"


def test_the_example_project_defines_the_test_kind_and_its_three_fields():
    project = load_project_config(EXAMPLE)

    assert project.kinds["test"].label == "Test" and project.kinds["test"].prefix == "TEST"
    fields = project.custom_fields
    assert fields["description"].type == "textarea" and fields["description"].kinds == ["test"]
    assert fields["required_behavior"].type == "textarea"
    assert fields["required_behavior"].kinds == ["test"]
    result = fields["result"]
    assert result.options == ["Not tested", "Successful", "Partly successful", "Failed"]
    assert result.default == "Not tested" and result.kinds == ["test"]
    assert result.required is True  # IS-0015: no empty choice, the API refuses an empty Result


def test_the_other_kinds_of_the_example_project_are_unchanged():
    project = load_project_config(EXAMPLE)
    assert {"feature", "bug", "improvement"} <= set(project.kinds)
    assert all(project.custom_fields[key].kinds == [] for key in ("estimated_time", "time_spent"))
