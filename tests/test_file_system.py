import pytest

from launch.modules import FileSystem


def make_filesystem(root):
    filesystem = FileSystem(root_dir=root)
    filesystem.state = {"working_memory": []}

    def create_document(tool_args):
        documents = filesystem.state["working_memory"]
        existing = next(
            (item for item in documents if item["name"] == tool_args["title"]),
            None,
        )
        if existing is None:
            documents.append(
                {
                    "name": tool_args["title"],
                    "contents": tool_args["content"],
                    "path": tool_args.get("path"),
                }
            )
        else:
            existing.update(
                contents=tool_args["content"],
                path=tool_args.get("path"),
            )

    # FileSystem.read_file normally calls Documents.create_document after the
    # modules are attached to the same Probe. Keep this unit fixture isolated.
    filesystem.create_document = create_document
    return filesystem


def test_read_file_loads_exact_content_and_records_relative_path(tmp_path):
    content = "first line\nsecond line"
    (tmp_path / "notes.txt").write_text(content, encoding="utf-8")
    filesystem = make_filesystem(tmp_path)

    result = filesystem.read_file({"path": "notes.txt"})

    assert "Loaded 'notes.txt'" in result
    assert filesystem.state["working_memory"] == [
        {"name": "notes.txt", "contents": content, "path": "notes.txt"}
    ]


def test_read_file_reports_missing_file_and_directory(tmp_path):
    filesystem = make_filesystem(tmp_path)
    (tmp_path / "folder").mkdir()

    missing = filesystem.read_file({"path": "missing.txt"})
    directory = filesystem.read_file({"path": "folder"})

    assert "does not exist" in missing
    assert "directory, not a file" in directory
    assert filesystem.state["working_memory"] == []


def test_write_file_uses_explicit_path_and_writes_content_without_header(tmp_path):
    filesystem = make_filesystem(tmp_path)
    content = "hello\nworld\n"
    filesystem.state["working_memory"].append(
        {"name": "notes", "contents": content, "path": "nested/notes.txt"}
    )

    result = filesystem.write_file({"path": "nested/notes.txt"})

    assert result == "Wrote workspace file: nested/notes.txt."
    assert (tmp_path / "nested" / "notes.txt").read_text(encoding="utf-8") == content


def test_write_file_preserves_content_that_looks_like_path_header(tmp_path):
    filesystem = make_filesystem(tmp_path)
    content = "notes.txt\ncontent"
    filesystem.state["working_memory"].append(
        {"name": "notes", "contents": content, "path": "notes.txt"}
    )

    filesystem.write_file({"path": "notes.txt"})

    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == content


def test_write_file_accepts_headerless_markdown_content(tmp_path):
    filesystem = make_filesystem(tmp_path)
    content = "# Personal Assistant Operating Manual\n\nDocument body.\n"
    filesystem.state["working_memory"].append(
        {
            "name": "manual",
            "contents": content,
            "path": "personal-assistant/AGENTS.md",
        }
    )

    result = filesystem.write_file({"path": "personal-assistant/AGENTS.md"})

    assert result == "Wrote workspace file: personal-assistant/AGENTS.md."
    assert (
        tmp_path / "personal-assistant" / "AGENTS.md"
    ).read_text(encoding="utf-8") == content


def test_write_file_without_path_metadata_fails_clearly(tmp_path):
    filesystem = make_filesystem(tmp_path)
    filesystem.state["working_memory"].append(
        {"name": "notes", "contents": "text", "path": None}
    )

    with pytest.raises(ValueError, match="No working-memory document has the explicit path"):
        filesystem.write_file({"path": "notes.txt"})


def test_write_file_rejects_ambiguous_path_metadata(tmp_path):
    filesystem = make_filesystem(tmp_path)
    filesystem.state["working_memory"].extend(
        [
            {"name": "first", "contents": "one", "path": "notes.txt"},
            {"name": "second", "contents": "two", "path": "notes.txt"},
        ]
    )

    with pytest.raises(ValueError, match="Multiple working-memory documents"):
        filesystem.write_file({"path": "notes.txt"})


def test_paths_must_stay_inside_workspace(tmp_path):
    filesystem = make_filesystem(tmp_path)
    filesystem.state["working_memory"].append(
        {"name": "outside", "contents": "unsafe", "path": "../outside.txt"}
    )

    with pytest.raises(ValueError, match="escapes the workspace"):
        filesystem._resolve_workspace_path("../outside.txt")
    with pytest.raises(ValueError, match="Absolute paths are not allowed"):
        filesystem._resolve_workspace_path(str(tmp_path / "absolute.txt"))
    with pytest.raises(ValueError, match="escapes the workspace"):
        filesystem.write_file({"path": "../outside.txt"})
    with pytest.raises(ValueError, match="Absolute paths are not allowed"):
        filesystem.write_file({"path": str(tmp_path / "absolute.txt")})


def test_list_files_hides_hidden_entries_and_skips_ignored_directories(tmp_path):
    filesystem = make_filesystem(tmp_path)
    (tmp_path / "visible.txt").write_text("ok", encoding="utf-8")
    (tmp_path / ".secret").write_text("hidden", encoding="utf-8")
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "module.pyc").write_text("ignored", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("pass", encoding="utf-8")

    listing = filesystem.list_files()

    assert "visible.txt" in listing
    assert "src" in listing and "app.py" in listing
    assert "__pycache__" in listing
    assert "module.pyc" not in listing
    assert ".secret" not in listing


def test_list_files_displays_symlinks_without_following_them(tmp_path):
    filesystem = make_filesystem(tmp_path)
    outside = tmp_path.parent / f"{tmp_path.name}-outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret", encoding="utf-8")
    link = tmp_path / "external-link"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation is unavailable on this platform")

    listing = filesystem.list_files()

    assert "external-link" in listing
    assert "secret.txt" not in listing
