from launch.modules import ChainOfThought, Chat, Documents


def test_chain_of_thought_records_entries_in_order():
    module = ChainOfThought()

    assert module.state["chain_of_thoughts"] == []
    module.add_to_chain_of_thoughts("assumption")
    module.add_to_chain_of_thoughts("verification")

    assert module.state["chain_of_thoughts"] == ["assumption", "verification"]


def test_chain_of_thought_retains_only_the_newest_100_entries():
    module = ChainOfThought()

    for number in range(105):
        module.add_to_chain_of_thoughts(str(number))

    assert len(module.state["chain_of_thoughts"]) == 100
    assert module.state["chain_of_thoughts"] == [str(number) for number in range(5, 105)]


def test_chat_passes_prompt_to_input_and_returns_reply(monkeypatch):
    seen_prompts = []
    monkeypatch.setattr("builtins.input", lambda prompt: seen_prompts.append(prompt) or "yes")

    reply = Chat().chat({"chat": "Continue?"})

    assert seen_prompts == ["Continue?"]
    assert reply == "yes"


def test_documents_create_get_and_edit_first_exact_match():
    module = Documents()
    module.create_document({"title": "notes", "content": "red red blue"})

    result = module.edit_document({"title": "notes", "search": "red", "replace": "green"})

    assert "updated" in result
    assert module.get_document("notes") == "green red blue"
    assert module.state["working_memory"] == [
        {"name": "notes", "contents": "green red blue", "path": None}
    ]


def test_documents_edit_missing_document_does_not_create_it():
    module = Documents()

    result = module.edit_document({"title": "missing", "search": "x", "replace": "y"})

    assert "does not exist" in result
    assert module.state["working_memory"] == []


def test_documents_edit_without_exact_match_leaves_content_unchanged():
    module = Documents()
    module.create_document({"title": "notes", "content": "existing text"})

    result = module.edit_document({"title": "notes", "search": "absent", "replace": "new"})

    assert "no exact match" in result
    assert module.get_document("notes") == "existing text"


def test_documents_create_and_edit_preserve_path_metadata():
    module = Documents()
    module.create_document(
        {"title": "notes", "content": "before", "path": "drafts/notes.md"}
    )

    result = module.edit_document(
        {"title": "notes", "search": "before", "replace": "after"}
    )

    assert "updated" in result
    assert module.state["working_memory"] == [
        {"name": "notes", "contents": "after", "path": "drafts/notes.md"}
    ]
    assert module.get_document("notes") == "after"


def test_documents_without_path_are_valid_and_omitted_path_update_preserves_it():
    module = Documents()
    module.create_document({"title": "notes", "content": "first"})
    assert module.state["working_memory"][0]["path"] is None

    module.create_document(
        {"title": "notes", "content": "second", "path": "notes.txt"}
    )
    module.create_document({"title": "notes", "content": "third"})

    assert module.state["working_memory"] == [
        {"name": "notes", "contents": "third", "path": "notes.txt"}
    ]
