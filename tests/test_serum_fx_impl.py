import gzip, os, re
import pytest
from ableton_mcp_max import server
from ableton_mcp_max import serum_state_codec as ssc
from ableton_mcp_max import serum_fx_utils as fxu
from ableton_mcp_max import als_automation_utils as als

TEST_ALS = "/Users/ryanrobson/Desktop/serum2_test Project/serum2_idtest.als"


def _state_hex(xml, tag, track_index=0, device_index=0):
    """Re-extract the inner hex of the device_index-th <tag> within the
    track_index-th track span (scoped so it cannot match a sibling track)."""
    ts, te = als.find_track_span(xml, track_index)
    span = xml[ts:te]
    opens = list(re.finditer(r"<%s[^>]*>" % tag, span))
    o = opens[device_index]
    close = span.index("</%s>" % tag, o.end())
    return span[o.end():close]


@pytest.mark.skipif(not os.path.exists(TEST_ALS), reason="live test set absent")
def test_read_impl_lists_fx(tmp_path):
    xml = gzip.open(TEST_ALS, "rb").read().decode("utf-8", "replace")
    res = server._serum_fx_read_impl(
        0, 0,
        save_impl=lambda: {"saved": True},
        read_als=lambda p: xml,
        find_track_span=__import__("ableton_mcp_max.als_automation_utils", fromlist=["x"]).find_track_span,
        resolve_path=lambda: str(TEST_ALS),
        title_fn=lambda: "serum2_idtest")
    assert res["ok"] is True
    assert isinstance(res["fx"], list)
    assert len(res["fx"]) > 0  # the live set has FX; empty = silent decode failure


@pytest.mark.skipif(not os.path.exists(TEST_ALS), reason="live test set absent")
def test_mutate_impl_roundtrips_and_writes(tmp_path):
    xml = gzip.open(TEST_ALS, "rb").read().decode("utf-8", "replace")
    written = {}

    def mutate(catalog, tree):
        # Disable the first FX in rack 0 (writes kParamEnable=0.0 on it).
        fxu.set_fx_enabled(tree, 0, 0, False)

    res = server._serum_fx_mutate_impl(
        0, 0, mutate, reload=False,
        save_impl=lambda: {"saved": True},
        reload_impl=lambda p, n: True,
        read_als=lambda p: xml,
        write_als=lambda p, x: written.update(xml=x),
        find_track_span=__import__("ableton_mcp_max.als_automation_utils", fromlist=["x"]).find_track_span,
        resolve_path=lambda: str(TEST_ALS),
        title_fn=lambda: "serum2_idtest")
    assert res["ok"] is True
    out_xml = written.get("xml")
    assert out_xml and len(out_xml) > 0

    # The mutation must round-trip through the written ProcessorState blob:
    # rack 0 slot 0 now carries kParamEnable == 0.0.
    proc_tree = ssc.decode(ssc.from_hex(_state_hex(out_xml, "ProcessorState"))).tree
    pp = fxu.get_fx_params(proc_tree, 0, 0)
    assert pp.get("kParamEnable") == 0.0

    # Processor-only patch: the ControllerState bytes must be identical to source.
    assert _state_hex(out_xml, "ControllerState") == _state_hex(xml, "ControllerState")


def _synthetic_set():
    from tests.test_serum_state_codec import _blob
    proc = _blob({"component": "processor", "product": "Serum2"},
                 {"Macro0": {"plainParams": {"kParamValue": 1.0}}, "Osc0": {"x": 0.25}})
    ctrl = _blob({"component": "controller", "product": "Serum2"},
                 {"SerumGUI": {"scale": 1.0}, "Macro1": {"name": "KEEP"}})
    return ("<Ableton><Tracks><MidiTrack Id=\"0\"><PluginDevice>"
            "<ProcessorState>%s</ProcessorState>"
            "<ControllerState>%s</ControllerState>"
            "</PluginDevice></MidiTrack></Tracks></Ableton>"
            % (ssc.to_hex(proc), ssc.to_hex(ctrl)))


def _run_mutate(xml, mutate, controller_fn=None):
    written = {}
    res = server._serum_fx_mutate_impl(
        0, 0, mutate, reload=False, controller_fn=controller_fn,
        save_impl=lambda: {"saved": True}, reload_impl=lambda p, n: True,
        read_als=lambda p: xml, write_als=lambda p, x: written.update(xml=x),
        find_track_span=lambda x, i: (0, len(x)),
        resolve_path=lambda: "/s.als", title_fn=lambda: "s",
        catalog_loader=lambda: None)
    return res, written.get("xml")


def _states(xml):
    spans = __import__("ableton_mcp_max.plugin_config_utils",
                       fromlist=["x"]).locate_plugin_state(xml, 0, len(xml), 0)
    return [ssc.decode(ssc.from_hex(xml[s:e])) for s, e in (spans["processor"], spans["controller"])]


def test_mutate_impl_writes_macro_name_into_controller_state():
    xml = _synthetic_set()

    def mutate(cat, tree):
        tree["Macro0"]["plainParams"]["kParamValue"] = 42.0

    def ctrl_fn(cat, ctrl):
        ctrl["Macro2"] = {"name": "CUTOFF"}

    res, out = _run_mutate(xml, mutate, ctrl_fn)
    assert res["ok"] is True
    proc, ctrl = _states(out)
    assert proc.tree["Macro0"]["plainParams"]["kParamValue"] == 42.0
    assert ctrl.tree == {"SerumGUI": {"scale": 1.0}, "Macro1": {"name": "KEEP"},
                         "Macro2": {"name": "CUTOFF"}}
    # the controller's own hash is updated to match its new payload
    cblob = ssc.from_hex(_state_hex_any(out, "ControllerState"))
    z = cblob.find(b"\x28\xb5\x2f\xfd")
    assert ctrl.meta["hash"] == ssc.hashlib.md5(cblob[z:]).hexdigest()


def test_mutate_impl_leaves_controller_bytes_alone_without_controller_fn():
    xml = _synthetic_set()
    res, out = _run_mutate(xml, lambda cat, tree: None)
    assert res["ok"] is True
    assert _state_hex_any(out, "ControllerState") == _state_hex_any(xml, "ControllerState")


def test_mutate_impl_refuses_a_controller_state_it_cannot_read():
    xml = _synthetic_set()
    s = xml.index("<ControllerState>") + len("<ControllerState>")
    e = xml.index("</ControllerState>")
    bad = xml[:s] + "00112233" + xml[e:]
    res, out = _run_mutate(bad, lambda cat, tree: None, lambda cat, ctrl: None)
    assert res["ok"] is False and out is None


def test_read_impl_hands_names_from_the_controller_to_the_summary():
    xml = _synthetic_set()
    res = server._serum_fx_read_impl(
        0, 0, save_impl=lambda: {"saved": True}, read_als=lambda p: xml,
        find_track_span=lambda x, i: (0, len(x)),
        resolve_path=lambda: "/s.als", title_fn=lambda: "s",
        project_fn=lambda tree, ctrl: {"names": {k: v.get("name") for k, v in ctrl.items()
                                                 if k.startswith("Macro")}},
        with_controller=True)
    assert res["names"] == {"Macro1": "KEEP"}


def _state_hex_any(xml, tag):
    s = xml.index("<%s>" % tag) + len(tag) + 2
    return xml[s:xml.index("</%s>" % tag)]
