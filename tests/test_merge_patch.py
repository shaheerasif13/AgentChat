from app.llm.merge_patch import merge_patch


def test_add_or_replace_scalar():
    assert merge_patch({"a": 1}, {"min_revenue": 5}) == {"a": 1, "min_revenue": 5}
    assert merge_patch({"min_revenue": 1}, {"min_revenue": 5}) == {"min_revenue": 5}


def test_null_deletes_field():
    assert merge_patch({"industry": "tech", "x": 1}, {"industry": None}) == {"x": 1}


def test_array_replaced_wholesale():
    out = merge_patch({"countries": ["US", "DE"]}, {"countries": ["UK", "FR"]})
    assert out == {"countries": ["UK", "FR"]}


def test_nested_object_merges():
    out = merge_patch({"range": {"min": 1, "max": 9}}, {"range": {"max": 10}})
    assert out == {"range": {"min": 1, "max": 10}}


def test_non_object_patch_replaces_everything():
    assert merge_patch({"a": 1}, [1, 2, 3]) == [1, 2, 3]
