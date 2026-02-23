# Licensed under the GPL: https://www.gnu.org/licenses/old-licenses/gpl-2.0.html
# For details: https://github.com/pylint-dev/pylint/blob/main/LICENSE
# Copyright (c) https://github.com/pylint-dev/pylint/blob/main/CONTRIBUTORS.txt

import os
from pathlib import Path
from typing import Any, NoReturn
from unittest import mock
from unittest.mock import patch

from pytest import CaptureFixture

from pylint.lint.pylinter import MANAGER, PyLinter
from pylint.utils import FileState


def raise_exception(*args: Any, **kwargs: Any) -> NoReturn:
    raise ValueError


@patch.object(FileState, "iter_spurious_suppression_messages", raise_exception)
def test_crash_in_file(
    linter: PyLinter, capsys: CaptureFixture[str], tmp_path: Path
) -> None:
    linter.crash_file_path = str(tmp_path / "pylint-crash-%Y")
    linter.check([__file__])
    out, err = capsys.readouterr()
    assert not out
    assert not err
    files = os.listdir(tmp_path)
    assert len(files) == 1
    assert "pylint-crash-20" in str(files[0])
    assert any(m.symbol == "fatal" for m in linter.reporter.messages)


def test_crash_during_linting(
    linter: PyLinter, capsys: CaptureFixture[str], tmp_path: Path
) -> None:
    with mock.patch(
        "pylint.lint.PyLinter.check_astroid_module", side_effect=RuntimeError
    ):
        linter.crash_file_path = str(tmp_path / "pylint-crash-%Y")
        linter.check([__file__])
        out, err = capsys.readouterr()
        assert not out
        assert not err
        files = os.listdir(tmp_path)
        assert len(files) == 1
        assert "pylint-crash-20" in str(files[0])
        assert any(m.symbol == "astroid-error" for m in linter.reporter.messages)


def test_open_pylinter_denied_modules(linter: PyLinter) -> None:
    """Test PyLinter open() adds ignored modules to Astroid manager deny list."""
    MANAGER.module_denylist = {"mod1"}
    try:
        linter.config.ignored_modules = ["mod2", "mod3"]
        linter.open()
        assert MANAGER.module_denylist == {"mod1", "mod2", "mod3"}
    finally:
        MANAGER.module_denylist = set()


def test_open_pylinter_prefer_stubs(linter: PyLinter) -> None:
    try:
        linter.config.prefer_stubs = True
        linter.open()
        assert MANAGER.prefer_stubs
    finally:
        MANAGER.prefer_stubs = False


def test_only_tracked_files_in_git_repo(linter: PyLinter, tmp_path: Path) -> None:
    """Test --only-tracked-files option in a git repository."""
    # Create a temporary git repo with tracked and untracked files
    repo_dir = tmp_path / "test_repo"
    repo_dir.mkdir()

    # Initialize git repo
    import subprocess

    subprocess.run(["git", "init"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test User"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )

    # Create tracked file
    tracked_file = repo_dir / "tracked.py"
    tracked_file.write_text("# Tracked file\n")
    subprocess.run(["git", "add", "tracked.py"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "Add tracked file"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )

    # Create untracked file
    untracked_file = repo_dir / "untracked.py"
    untracked_file.write_text("# Untracked file\n")

    # Save original cwd and change to repo directory
    original_cwd = os.getcwd()
    try:
        os.chdir(repo_dir)

        # Test with only-tracked-files enabled
        linter.config.only_tracked_files = True
        result = linter._expand_files([str(repo_dir)])

        # Tracked file should be included, untracked file should be marked as ignored
        assert str(tracked_file) in result
        assert not result[str(tracked_file)]["isignored"]

        if str(untracked_file) in result:
            assert result[str(untracked_file)]["isignored"]
    finally:
        os.chdir(original_cwd)


def test_only_tracked_files_outside_git_repo(linter: PyLinter, tmp_path: Path) -> None:
    """Test --only-tracked-files option outside a git repository."""
    # Create a temporary directory that's not a git repo
    non_repo_dir = tmp_path / "not_a_repo"
    non_repo_dir.mkdir()

    test_file = non_repo_dir / "test.py"
    test_file.write_text("# Test file\n")

    # Save original cwd and change to non-repo directory
    original_cwd = os.getcwd()
    try:
        os.chdir(non_repo_dir)

        # Test with only-tracked-files enabled
        linter.config.only_tracked_files = True
        result = linter._expand_files([str(test_file)])

        # Should return empty result and add a fatal message
        assert result == {}
        assert any(m.symbol == "fatal" for m in linter.reporter.messages)
        assert any(
            "git repository" in str(m.msg) for m in linter.reporter.messages
        )
    finally:
        os.chdir(original_cwd)


def test_only_tracked_files_without_gitpython(linter: PyLinter, tmp_path: Path) -> None:
    """Test --only-tracked-files option when gitpython is not installed."""
    test_file = tmp_path / "test.py"
    test_file.write_text("# Test file\n")

    # Mock gitpython import to raise ImportError
    import sys

    original_modules = sys.modules.copy()
    try:
        # Remove git module if it's loaded
        if "git" in sys.modules:
            del sys.modules["git"]

        # Mock the import to raise ImportError
        with mock.patch.dict("sys.modules", {"git": None}):
            linter.config.only_tracked_files = True
            result = linter._expand_files([str(test_file)])

            # Should return empty result and add a fatal message
            assert result == {}
            assert any(m.symbol == "fatal" for m in linter.reporter.messages)
            assert any(
                "gitpython" in str(m.msg).lower() for m in linter.reporter.messages
            )
    finally:
        # Restore original modules
        sys.modules.clear()
        sys.modules.update(original_modules)
