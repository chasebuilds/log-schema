from log_schema.drain import WILD, Drain, mask_token, templates_match, tokenize


def test_masking():
    assert mask_token("123") == WILD
    assert mask_token("12ms") == WILD
    assert mask_token("(192.0.2.1:443)") == f"({WILD})"
    assert mask_token("id=42,") == f"id={WILD},"
    assert mask_token("3f2504e0-4f89-41d3-9a0c-0305e82c3301") == WILD
    assert mask_token("deadbeef01") == WILD
    assert mask_token("hello") == "hello"
    assert tokenize("took 5s on host-a") == ["took", WILD, "on", "host-a"]


def test_clusters_and_generalises():
    d = Drain()
    for name in ("alice", "bob", "carol", "dave"):
        d.add(f"user logged in as {name} from 192.0.2.7")
    d.add("disk full on /var")
    t = d.templates()
    assert len(t) == 2
    assert t[0].template == f"user logged in as {WILD} from {WILD}" and t[0].count == 4
    assert d.match("user logged in as erin from 198.51.100.2") is t[0]
    assert d.match("totally different") is None


def test_known_limit_digitless_variable_in_tree_prefix_splits():
    # Documented Drain limit: a variable without digits in the first depth-2 tokens picks a tree branch.
    d = Drain()
    for name in ("alice", "bob"):
        d.add(f"user {name} logged in")
    assert len(d.clusters) == 2


def test_max_clusters_overflow_is_bounded():
    d = Drain(max_clusters=5)
    for i in range(50):
        d.add(f"token{chr(97 + i % 26)}{chr(97 + i // 26)} unique words here")
    assert len(d.clusters) <= 5 and d.overflow > 0


def test_round_trip():
    d = Drain()
    for i in range(20):
        d.add(f"job {i} finished in {i}ms")
    d2 = Drain.from_dict(d.to_dict())
    assert [c.template for c in d2.templates()] == [c.template for c in d.templates()]
    assert d2.match("job 7 finished in 3ms") is not None


def test_templates_match():
    assert templates_match(["a", WILD, "c"], ["a", "b", WILD])
    assert not templates_match(["a", "b"], ["a", "c"])
    assert not templates_match(["a"], ["a", "b"])
