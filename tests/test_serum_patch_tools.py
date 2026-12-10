import json
from ableton_mcp_max import server

def test_set_serum_oscillator_writes_param(monkeypatch):
    captured = {}
    def fake_mutate(track_index, device_index, mutate_fn, **kw):
        cat = kw["catalog_loader"]()
        tree = {"Oscillator0": {"plainParams": {}}}
        mutate_fn(cat, tree)
        captured["tree"] = tree
        return {"ok": True, "reloaded": False, "set_path": "/x.als"}
    monkeypatch.setattr(server, "_serum_fx_mutate_impl", fake_mutate)
    monkeypatch.setattr(server, "get_ableton_connection", lambda: object())
    out = json.loads(server.set_serum_oscillator(None, 1, 0, {"Volume": 0.8}))
    assert out["ok"] is True
    assert captured["tree"]["Oscillator0"]["plainParams"].get("kParamVolume") == 0.8

def test_set_serum_macro_writes_value_and_name(monkeypatch):
    captured = {}
    def fake_mutate(track_index, device_index, mutate_fn, **kw):
        cat = kw["catalog_loader"]()
        tree = {"Macro0": {"plainParams": {}}}
        mutate_fn(cat, tree)
        captured["tree"] = tree
        captured["has_ctrl"] = kw.get("controller_fn") is not None
        if kw.get("controller_fn"):
            ctrl = {}
            kw["controller_fn"](cat, ctrl)
            captured["ctrl"] = ctrl
        return {"ok": True, "reloaded": True, "set_path": "/x.als"}
    monkeypatch.setattr(server, "_serum_fx_mutate_impl", fake_mutate)
    monkeypatch.setattr(server, "get_ableton_connection", lambda: object())
    out = json.loads(server.set_serum_macro(None, 1, 0, 30.0, name="CUTOFF"))
    assert out["ok"] is True
    assert captured["ctrl"] == {"Macro0": {"name": "CUTOFF"}}
    assert "name" not in captured["tree"]["Macro0"]
    assert captured["tree"]["Macro0"]["plainParams"]["kParamValue"] == 30.0
    # without a name the ControllerState is not touched at all
    json.loads(server.set_serum_macro(None, 1, 0, 40.0))
    assert captured["has_ctrl"] is False

def test_add_serum_mod_route(monkeypatch):
    captured = {}
    def fake_mutate(track_index, device_index, mutate_fn, **kw):
        cat = kw["catalog_loader"]()
        tree = {"ModSlot%d" % n: {"plainParams": {}} for n in range(64)}
        mutate_fn(cat, tree)
        captured["tree"] = tree
        return {"ok": True, "reloaded": True, "set_path": "/x.als"}
    monkeypatch.setattr(server, "_serum_fx_mutate_impl", fake_mutate)
    monkeypatch.setattr(server, "get_ableton_connection", lambda: object())
    out = json.loads(server.add_serum_mod_route(None, 1, 26, "filter", 0, "Freq", 40.0))
    assert out["ok"] is True
    assert captured["tree"]["ModSlot0"]["destModuleTypeString"] == "VoiceFilter"
    assert captured["tree"]["ModSlot0"]["source"] == [26, 0]

def test_get_serum_patch_projects_summary(monkeypatch):
    def fake_read(track_index, device_index, **kw):
        tree = {"Oscillator0": {"plainParams": {"kParamVolume": 0.5}},
                "Macro0": {"plainParams": {"kParamValue": 10.0}}}
        assert kw["with_controller"] is True
        payload = {"ok": True, "set_path": "/x.als"}
        payload.update(kw["project_fn"](tree, {"Macro0": {"name": "TONE"}}))
        return payload
    monkeypatch.setattr(server, "_serum_fx_read_impl", fake_read)
    monkeypatch.setattr(server, "get_ableton_connection", lambda: object())
    out = json.loads(server.get_serum_patch(None, 1))
    assert out["ok"] is True
    assert any(o["index"] == 0 for o in out["data"]["oscillators"])
    assert out["data"]["macros"][0] == {"index": 0, "name": "TONE", "value": 10.0}

def test_create_serum_patch_applies_sections(monkeypatch):
    captured = {}
    def fake_mutate(track_index, device_index, mutate_fn, **kw):
        cat = kw["catalog_loader"]()
        tree = {"Oscillator0": {"plainParams": {}}, "Macro0": {"plainParams": {}}}
        for n in range(64):
            tree["ModSlot%d" % n] = {"plainParams": {}}
        mutate_fn(cat, tree)
        captured["tree"] = tree
        ctrl = {}
        kw["controller_fn"](cat, ctrl)
        captured["ctrl"] = ctrl
        return {"ok": True, "reloaded": True, "set_path": "/x.als"}
    monkeypatch.setattr(server, "_serum_fx_mutate_impl", fake_mutate)
    monkeypatch.setattr(server, "get_ableton_connection", lambda: object())
    spec = {"oscillators": [{"index": 0, "params": {"Volume": 0.7}}],
            "macros": [{"index": 0, "value": 30.0, "name": "X"}],
            "mod_routes": [{"source": 26, "dest_module": "filter", "dest_index": 0,
                            "dest_param": "Freq", "amount": 40.0}]}
    out = json.loads(server.create_serum_patch(None, 1, spec))
    assert out["ok"] is True
    assert captured["ctrl"] == {"Macro0": {"name": "X"}}
    assert "name" not in captured["tree"]["Macro0"]
    assert captured["tree"]["ModSlot0"]["destModuleTypeString"] == "VoiceFilter"
    assert out["data"]["applied"]["mod_routes"] == 1


def _fake_mutate_with_tree(captured, tree):
    def fake_mutate(track_index, device_index, mutate_fn, **kw):
        cat = kw["catalog_loader"]()
        mutate_fn(cat, tree)
        if kw.get("controller_fn"):
            kw["controller_fn"](cat, {})
        return {"ok": True, "reloaded": True, "set_path": "/x.als"}
    return fake_mutate


def test_naming_an_unassigned_macro_warns(monkeypatch):
    tree = {"Macro2": {"plainParams": {}}}
    monkeypatch.setattr(server, "_serum_fx_mutate_impl", _fake_mutate_with_tree({}, tree))
    monkeypatch.setattr(server, "get_ableton_connection", lambda: object())
    out = json.loads(server.set_serum_macro(None, 1, 2, 30.0, name="CUTOFF"))
    assert out["ok"] is True and "macro 2 has no modulation route" in out["data"]["warnings"][0]
    out = json.loads(server.set_serum_macro(None, 1, 2, 30.0))
    assert "warnings" not in out["data"]


def test_create_serum_patch_route_in_same_spec_counts_as_assigned(monkeypatch):
    tree = {"Macro0": {"plainParams": {}}, "Macro1": {"plainParams": {}}}
    for n in range(64):
        tree["ModSlot%d" % n] = {"plainParams": {}}
    monkeypatch.setattr(server, "_serum_fx_mutate_impl", _fake_mutate_with_tree({}, tree))
    monkeypatch.setattr(server, "get_ableton_connection", lambda: object())
    spec = {"macros": [{"index": 0, "value": 10.0, "name": "ROUTED"},
                       {"index": 1, "value": 10.0, "name": "LOOSE"}],
            "mod_routes": [{"source": "macro1", "dest_module": "filter", "dest_index": 0,
                            "dest_param": "Freq", "amount": 40.0}]}
    out = json.loads(server.create_serum_patch(None, 1, spec))
    assert out["ok"] is True
    assert [w[:7] for w in out["data"]["warnings"]] == ["macro 1"]
