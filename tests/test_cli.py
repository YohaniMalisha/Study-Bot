import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from study_bot import cli
from study_bot.config import Settings
from study_bot.container import Container
from tests.conftest import FakeLLM, StubEmbedder

runner = CliRunner()


@pytest.fixture
def container(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Container:
    c = Container(settings=settings)
    c.embedder = StubEmbedder()  # overrides the cached_property
    c.llm = FakeLLM(["Backpropagation applies the chain rule [1]."])
    monkeypatch.setattr(cli, "Container", lambda: c)
    return c


@pytest.fixture
def raw_pdf(settings: Settings, sample_pdf: Path) -> Path:
    target = settings.raw_dir / "deep-learning" / "week_03" / "lecture.pdf"
    target.parent.mkdir(parents=True)
    shutil.copy(sample_pdf, target)
    return target


def test_ingest_list_ask_usage(container: Container, raw_pdf: Path) -> None:
    result = runner.invoke(cli.app, ["ingest", str(raw_pdf)])
    assert result.exit_code == 0, result.output
    assert "added" in result.output

    again = runner.invoke(cli.app, ["ingest", str(raw_pdf)])
    assert "skipped" in again.output

    listing = runner.invoke(cli.app, ["list"])
    assert "deep-learning" in listing.output and "w03" in listing.output

    answer = runner.invoke(cli.app, ["ask", "backpropagation chain rule layer by layer"])
    assert answer.exit_code == 0, answer.output
    assert (
        "chain rule [1]" in answer.output
        and "*[1] raw/deep-learning/week_03/lecture.pdf, p. 1" in answer.output
    )

    container.registry.log_usage("m", "qa", 10, 5, "ok")
    usage = runner.invoke(cli.app, ["usage", "--today"])
    assert "Today: 1 requests" in usage.output


def test_ingest_failure_exits_nonzero(container: Container, sample_pdf: Path) -> None:
    result = runner.invoke(cli.app, ["ingest", str(sample_pdf)])
    assert result.exit_code == 1 and "Module unknown" in result.output


def test_delete_unknown_doc(container: Container) -> None:
    assert runner.invoke(cli.app, ["delete", "nope"]).exit_code == 1
