"""Unit tests for installing skills with the scaffold scripts of scaffold-agent-repo-cc and scaffold-agent-repo-codex"""
import json
import shutil

import pytest

from tests.skills.helpers import manifest


def test_installs_skill_without_evals(env):
    _, _, _, skills_dir, run = env

    assert run("--skills", "alpha") == 0
    assert (skills_dir / "alpha/SKILL.md").exists()
    assert (skills_dir / "alpha/references/a.md").exists()
    assert not (skills_dir / "alpha/evals").exists()


def test_repeated_names_install_once(env):
    _, _, _, skills_dir, run = env

    assert run("--skills", "alpha,alpha, alpha") == 0
    assert (skills_dir / "alpha/SKILL.md").exists()
    assert manifest(skills_dir)["skills"] == ["alpha"]


@pytest.mark.parametrize("value", ["", ",", " , ,"])
def test_empty_skill_list_is_an_error(env, capsys, value):
    _, _, dest, _, run = env

    assert run("--skills", value) == 1
    assert "no skill names" in capsys.readouterr().err
    assert list(dest.iterdir()) == []


def test_unknown_skill_lists_available_names(env, capsys):
    *_, run = env

    assert run("--skills", "nope") == 1
    assert "Available: alpha, beta" in capsys.readouterr().err


def test_existing_skill_needs_force(env, capsys):
    _, _, _, skills_dir, run = env
    run("--skills", "alpha")
    (skills_dir / "alpha/mine.txt").write_text("keep\n", encoding="utf-8")

    assert run("--skills", "alpha") == 1
    assert (skills_dir / "alpha/mine.txt").exists()
    assert "--force" in capsys.readouterr().err

    assert run("--skills", "alpha", "--force") == 0
    assert not (skills_dir / "alpha/mine.txt").exists()


def test_dry_run_writes_nothing(env, capsys):
    _, _, dest, _, run = env

    assert run("--skills", "alpha", "--dry-run") == 0
    assert list(dest.iterdir()) == []
    assert "dry run: nothing written" in capsys.readouterr().out


def test_manifest_records_a_revision_per_skill(env, monkeypatch):
    module, _, _, skills_dir, run = env
    run("--skills", "alpha")
    monkeypatch.setattr(module, "hub_revision", lambda _hub: "rev2")
    run("--skills", "beta")

    data = manifest(skills_dir)

    assert data["skills"] == ["alpha", "beta"]
    assert data["revisions"] == {"alpha": "rev1", "beta": "rev2"}
    assert data["hub_revision"] == "rev2"


def test_reinstalling_one_skill_leaves_the_other_revision_alone(env, monkeypatch):
    module, _, _, skills_dir, run = env
    run("--skills", "alpha,beta")
    monkeypatch.setattr(module, "hub_revision", lambda _hub: "rev3")
    run("--skills", "alpha", "--force")

    assert manifest(skills_dir)["revisions"] == {"alpha": "rev3", "beta": "rev1"}


def test_legacy_manifest_entries_keep_the_old_shared_revision(env):
    _, _, _, skills_dir, run = env
    run("--skills", "alpha")
    legacy = {"skills": ["alpha"], "hub_revision": "old-sha"}
    (skills_dir / ".hub-skills.json").write_text(json.dumps(legacy), encoding="utf-8")

    run("--skills", "beta")

    assert manifest(skills_dir)["revisions"] == {"alpha": "old-sha", "beta": "rev1"}


def test_deleted_skill_folder_is_dropped_from_the_manifest(env):
    _, _, _, skills_dir, run = env
    run("--skills", "alpha,beta")
    shutil.rmtree(skills_dir / "alpha")

    run("--skills", "beta", "--force")

    data = manifest(skills_dir)
    assert data["skills"] == ["beta"]
    assert list(data["revisions"]) == ["beta"]


def test_instruction_file_is_written_once_and_never_overwritten(env):
    module, _, dest, _, run = env
    run("--skills", "alpha")
    path = dest / module.INSTRUCTIONS
    assert "`alpha`" in path.read_text(encoding="utf-8")

    path.write_text("mine\n", encoding="utf-8")
    run("--skills", "beta")

    assert path.read_text(encoding="utf-8") == "mine\n"


def test_instruction_file_is_regenerated_when_an_installed_skill_left_the_hub(env):
    module, hub, dest, _, run = env
    run("--skills", "alpha,beta")
    (dest / module.INSTRUCTIONS).unlink()
    shutil.rmtree(hub / "skills/demo/beta")

    assert run("--skills", "alpha", "--force") == 0
    text = (dest / module.INSTRUCTIONS).read_text(encoding="utf-8")
    assert "`beta`: (not in this hub)" in text and "`alpha`:" in text


def test_old_copies_are_removed_after_a_successful_install(env):
    _, _, _, skills_dir, run = env
    run("--skills", "alpha")
    run("--skills", "alpha", "--force")

    assert sorted(p.name for p in skills_dir.iterdir()) == [".hub-skills.json", "alpha"]


def test_dry_run_lists_the_extra_files_the_claude_layout_changes(env, capsys):
    module, _, dest, _, run = env

    assert run("--skills", "alpha", "--dry-run") == 0
    out = capsys.readouterr().out

    if module.EXTRA_FILES:
        assert f"write {dest / '.claude/settings.example.json'}" in out
        assert f"append .claude/settings.local.json to {dest / '.gitignore'}" in out
    else:
        assert "settings.example.json" not in out and ".gitignore" not in out
    assert not (dest / ".gitignore").exists()  # a dry run still writes nothing


def test_plan_shows_existing_extra_files_as_kept(env, capsys):
    module, _, dest, _, run = env
    if not module.EXTRA_FILES:
        pytest.skip("this layout writes no extra files")
    assert run("--skills", "alpha") == 0
    capsys.readouterr()

    assert run("--skills", "beta", "--dry-run") == 0
    out = capsys.readouterr().out

    assert f"keep existing {dest / '.claude/settings.example.json'}" in out
    assert f"keep existing rule in {dest / '.gitignore'}" in out
    assert "append" not in out


def test_the_plan_matches_what_an_install_then_does(env):
    module, _, dest, _, run = env
    if not module.EXTRA_FILES:
        pytest.skip("this layout writes no extra files")
    (dest / ".gitignore").write_text("build/\n", encoding="utf-8")

    assert run("--skills", "alpha") == 0

    assert (dest / ".gitignore").read_text(encoding="utf-8") == "build/\n.claude/settings.local.json\n"
    assert (dest / ".claude/settings.example.json").is_file()


# Vendored skills: third-party repos under <hub>/vendor/<repo>/skills, in a flat or a grouped layout.


@pytest.fixture(name="vendored")
def vendored_hub(env):
    """The env hub plus vendor/flat/skills/gamma and vendor/grouped/skills/grp/skills/delta"""
    from tests.mocks import make_skill

    hub = env[1]
    make_skill(hub / "vendor/flat/skills", "gamma", evals=None, files={"scripts/run.sh": "echo gamma\n"})
    make_skill(hub / "vendor/grouped/skills/grp/skills", "delta", evals=None, files={"references/d.md": "delta\n"})
    return env


def test_installs_flat_and_grouped_vendored_skills_by_name(vendored):
    _, _, _, skills_dir, run = vendored

    assert run("--skills", "gamma,delta") == 0
    assert (skills_dir / "gamma/scripts/run.sh").exists()
    assert (skills_dir / "delta/references/d.md").exists()
    assert not (skills_dir / "grp").exists()


def test_vendored_and_hub_skills_install_together(vendored):
    _, _, _, skills_dir, run = vendored

    assert run("--skills", "alpha,gamma") == 0
    assert manifest(skills_dir)["skills"] == ["alpha", "gamma"]


def test_unknown_name_lists_vendored_skills_too(vendored, capsys):
    *_, run = vendored

    assert run("--skills", "nope") == 1
    assert "Available: alpha, beta, gamma, delta" in capsys.readouterr().err


def test_dry_run_shows_the_vendor_source(vendored, capsys):
    _, _, dest, _, run = vendored

    assert run("--skills", "gamma", "--dry-run") == 0
    assert "vendor/flat/skills/gamma" in capsys.readouterr().out
    assert list(dest.iterdir()) == []


def test_hub_skill_wins_over_a_vendored_skill_of_the_same_name(vendored):
    from tests.mocks import make_skill

    _, hub, _, skills_dir, run = vendored
    make_skill(hub / "vendor/flat/skills", "alpha", evals=None, files={"from-vendor.txt": "x\n"})

    assert run("--skills", "alpha") == 0
    assert (skills_dir / "alpha/references/a.md").exists()
    assert not (skills_dir / "alpha/from-vendor.txt").exists()


def test_a_skill_file_nested_inside_a_vendored_skill_is_not_a_skill(vendored, capsys):
    from tests.mocks import make_skill

    _, hub, _, _, run = vendored
    make_skill(hub / "vendor/flat/skills/gamma/references", "fixture", evals=None)

    assert run("--skills", "fixture") == 1
    assert "`fixture` not found" in capsys.readouterr().err


def test_vendored_skill_outside_a_vendor_skills_folder_is_not_found(vendored, capsys):
    from tests.mocks import make_skill

    _, hub, _, _, run = vendored
    make_skill(hub / "vendor/flat/experimental", "exp", evals=None)

    assert run("--skills", "exp") == 1
    assert "`exp` not found" in capsys.readouterr().err


def test_vendored_skill_reached_through_a_symlink_is_not_found(vendored, tmp_path, capsys):
    from tests.mocks import make_skill, symlink_or_skip

    _, hub, _, _, run = vendored
    outside = make_skill(tmp_path / "elsewhere", "leak", evals=None)
    symlink_or_skip(str(outside), hub / "vendor/flat/skills/leak")

    assert run("--skills", "leak") == 1
    assert "`leak` not found" in capsys.readouterr().err


def test_vendored_skill_records_the_vendor_repo_revision(vendored, monkeypatch):
    module, hub, _, skills_dir, run = vendored
    monkeypatch.setattr(module, "git_revision", lambda path: "vendor-rev" if "vendor" in path.parts else "hub-rev")

    assert run("--skills", "alpha,gamma") == 0

    data = manifest(skills_dir)
    assert data["revisions"]["gamma"] == "vendor-rev"
    assert data["revisions"]["alpha"] == "rev1"  # hub skills still use hub_revision
    assert data["hub_revision"] == "rev1"


def test_instruction_file_describes_a_vendored_skill(vendored):
    _, _, dest, _, run = vendored

    assert run("--skills", "gamma") == 0
    text = next(p for p in (dest / "CLAUDE.md", dest / "AGENTS.md") if p.exists()).read_text(encoding="utf-8")
    assert "`gamma`: Does a thing." in text


# --list: shows every installable skill with its origin, and needs neither --dest nor --skills.


def _rows(capsys):
    """Parsed `name, origin, description` rows from the output of --list"""
    return [line.split("\t") for line in capsys.readouterr().out.splitlines()]


def test_list_shows_hub_and_vendored_skills_with_their_origin(vendored, capsys):
    module, hub, *_ = vendored

    assert module.main(["--hub", str(hub), "--list"]) == 0

    assert {(n, o) for n, o, _ in _rows(capsys)} == {
        ("alpha", "hub/demo"), ("beta", "hub/demo"), ("gamma", "vendor/flat"), ("delta", "vendor/grouped"),
    }


def test_list_rows_carry_the_description(vendored, capsys):
    module, hub, *_ = vendored
    module.main(["--hub", str(hub), "--list"])

    assert all(desc == "Does a thing. Use when testing." for _, _, desc in _rows(capsys))


@pytest.mark.parametrize(("which", "expected"), [("hub", {"alpha", "beta"}), ("vendor", {"gamma", "delta"}), ("all", {"alpha", "beta", "gamma", "delta"})])
def test_list_can_be_limited_to_hub_or_vendor(vendored, capsys, which, expected):
    module, hub, *_ = vendored

    assert module.main(["--hub", str(hub), "--list", which]) == 0
    assert {n for n, _, _ in _rows(capsys)} == expected


def test_list_writes_nothing_and_needs_no_destination(vendored, capsys):
    module, hub, dest, *_ = vendored

    assert module.main(["--hub", str(hub), "--list"]) == 0
    assert list(dest.iterdir()) == []


def test_list_of_a_hub_without_skills_is_an_error(env, tmp_path, capsys):
    module, *_ = env

    assert module.main(["--hub", str(tmp_path / "nowhere"), "--list"]) == 1
    assert "no skills/ directory" in capsys.readouterr().err


def test_install_without_dest_or_skills_is_a_usage_error(env, capsys):
    module, hub, *_ = env

    with pytest.raises(SystemExit) as exit_info:
        module.main(["--hub", str(hub)])

    assert exit_info.value.code == 2
    assert "--dest and --skills are required" in capsys.readouterr().err
