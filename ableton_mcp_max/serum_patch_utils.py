"""Pure read/set helpers over a decoded Serum CBOR state tree's instrument
modules (oscillators, filters, envelopes, LFOs, macros) and mod matrix. No IO.
plainParams is sparse (absent key = Serum default); setting a value inserts/updates
a kParam*. FX live in serum_fx_utils. kParamType (oscillator mode) is a STRING; WT
mode is the default = absence of the key."""
from ableton_mcp_max import serum_patch_catalog as pc

_PLAIN_MODULES = ("oscillator", "filter", "envelope", "lfo")


def _node(tree, key, create=False):
    node = tree.get(key) if hasattr(tree, "get") else None
    if node is None:
        if not create:
            return None
        node = {"plainParams": {}}
        tree[key] = node
    if "plainParams" not in node or not isinstance(node["plainParams"], dict):
        node["plainParams"] = {}
    return node


def set_module_params(catalog, tree, module_type, index, params):
    if module_type not in _PLAIN_MODULES:
        raise ValueError("set_module_params: module_type must be one of %s, got %r"
                         % (", ".join(_PLAIN_MODULES), module_type))
    node = _node(tree, pc.node_key(catalog, module_type, index), create=True)
    for name, native in params.items():
        info = pc.param_info(catalog, module_type, name)
        val = float(native)
        if val < info["native_min"] or val > info["native_max"]:
            raise ValueError("%s.%s=%s out of observed range [%s, %s]"
                             % (module_type, name, val, info["native_min"], info["native_max"]))
        node["plainParams"][info["kparam"]] = val


def set_oscillator_mode(catalog, tree, index, mode):
    modes = pc.module_info(catalog, "oscillator").get("modes", {})
    if mode not in modes:
        raise ValueError("unknown oscillator mode %r; valid: %s"
                         % (mode, ", ".join(sorted(modes))))
    node = _node(tree, pc.node_key(catalog, "oscillator", index), create=True)
    value = modes[mode]
    if value is None:               # wavetable = default => remove the key
        node["plainParams"].pop("kParamType", None)
    else:
        node["plainParams"]["kParamType"] = value


def set_macro(catalog, tree, index, value):
    """Macro value, in the ProcessorState tree. The label is not stored here:
    see set_macro_name."""
    key = pc.node_key(catalog, "macro", index)
    val = float(value)
    if val < 0.0 or val > 100.0:
        raise ValueError("macro value %s out of range [0, 100]" % val)
    node = _node(tree, key, create=True)
    node["plainParams"]["kParamValue"] = val


def set_macro_name(catalog, ctrl_tree, index, name):
    """Macro label, in the ControllerState tree (`Macro<n>: {"name": ...}`),
    which is where Serum 2 keeps it in a saved set. A name written to the
    ProcessorState is dropped when Serum loads the set (#72)."""
    key = pc.node_key(catalog, "macro", index)
    if not isinstance(name, str):
        raise ValueError("macro name must be a string")
    node = ctrl_tree.get(key)
    if not isinstance(node, dict):
        node = {}
        _put_sorted(ctrl_tree, key, node)
    node["name"] = name


def macro_is_routed(catalog, tree, index):
    """True if macro `index` (0-based) is a source in any ModSlot. Serum 2
    keeps a macro's name only while the macro is assigned to something; the
    name of an unassigned macro is dropped when the set loads (live-tested on
    2.1.5). Assignments outside the mod matrix are not seen here."""
    pc.node_key(catalog, "macro", index)
    src_id = catalog.get("mod_sources", {}).get("macro%d" % (index + 1))
    if src_id is None:
        return False
    for key, node in tree.items():
        if not (key.startswith("ModSlot") and isinstance(node, dict)):
            continue
        for field in ("source", "auxSource"):
            s = node.get(field)
            if isinstance(s, list) and s and s[0] == src_id:
                return True
    return False


def unrouted_name_warning(index):
    return ("macro %d has no modulation route, and Serum keeps a macro name only "
            "while the macro is assigned to something. Assign it (for example with "
            "add_serum_mod_route) and set the name again." % index)


def _put_sorted(d, key, value):
    """Add a key to a Serum map keeping its keys in sorted order. Serum writes
    its maps sorted, and a Macro<n> entry appended after the other keys is
    ignored when Serum loads the state (live-tested on 2.1.5)."""
    items = list(d.items()) + [(key, value)]
    d.clear()
    d.update(sorted(items, key=lambda kv: kv[0]))


def summarize(catalog, tree, ctrl_tree=None):
    """Per-module view of a ProcessorState tree. Macro names come from the
    ControllerState tree when given (where a saved set keeps them), else from
    the macro node itself (where a .SerumPreset keeps them)."""
    ctrl_tree = ctrl_tree if isinstance(ctrl_tree, dict) else {}
    out = {"oscillators": [], "filters": [], "envelopes": [], "lfos": [], "macros": []}
    plural = {"oscillator": "oscillators", "filter": "filters",
              "envelope": "envelopes", "lfo": "lfos"}
    for mtype, bucket in plural.items():
        info = pc.module_info(catalog, mtype)
        for n in range(info["count"]):
            node = tree.get(info["node"].replace("{n}", str(n)))
            if not isinstance(node, dict):
                continue
            pp = node.get("plainParams", {})
            pp = pp if isinstance(pp, dict) else {}
            entry = {"index": n, "params": dict(pp)}
            if mtype == "oscillator":
                entry["mode"] = pp.get("kParamType")
            out[bucket].append(entry)
    minfo = pc.module_info(catalog, "macro")
    for n in range(minfo["count"]):
        node = tree.get("Macro%d" % n)
        if not isinstance(node, dict):
            continue
        pp = node.get("plainParams", {})
        pp = pp if isinstance(pp, dict) else {}
        cnode = ctrl_tree.get("Macro%d" % n)
        name = cnode.get("name") if isinstance(cnode, dict) else None
        out["macros"].append({"index": n, "name": name or node.get("name", ""),
                              "value": pp.get("kParamValue")})
    return out


_MOD_SLOTS = 64


def _is_free_slot(node):
    if not isinstance(node, dict):
        return True
    return "source" not in node and "destModuleTypeString" not in node


def resolve_source(catalog, source):
    if isinstance(source, bool):
        raise ValueError("mod source must be an int id or a name, not a bool")
    if isinstance(source, int):
        return [int(source), 0]
    if isinstance(source, str) and source.lstrip("-").isdigit():
        return [int(source), 0]
    srcs = catalog.get("mod_sources", {})
    if source not in srcs:
        raise ValueError("unknown mod source %r; pass a raw int id, or one of: %s"
                         % (source, ", ".join(sorted(srcs)) or "(none configured yet)"))
    return [int(srcs[source]), 0]


def _dest_fields(catalog, dest_module, dest_index, dest_param):
    ts = pc.dest_type_string(catalog, dest_module)
    has_params = dest_module in catalog["modules"] and "params" in catalog["modules"][dest_module]
    info = pc.param_info(catalog, dest_module, dest_param) if has_params else None
    kparam = info["kparam"] if info else (dest_param if dest_param.startswith("kParam") else "kParam" + dest_param)
    pid = pc.dest_param_id(catalog, ts, kparam)
    return ts, int(dest_index), kparam, pid


def add_mod_route(catalog, tree, source, dest_module, dest_index, dest_param, amount):
    src = resolve_source(catalog, source)
    ts, did, kparam, pid = _dest_fields(catalog, dest_module, dest_index, dest_param)
    for n in range(_MOD_SLOTS):
        key = "ModSlot%d" % n
        node = tree.get(key)
        if node is None or _is_free_slot(node):
            tree[key] = {"source": src, "destModuleID": did, "destModuleParamID": pid,
                         "destModuleParamName": kparam, "destModuleTypeString": ts,
                         "plainParams": {"kParamAmount": float(amount)}}
            return n
    raise ValueError("no free ModSlot (all %d used)" % _MOD_SLOTS)


def clear_mod_route(catalog, tree, dest_module, dest_index, dest_param):
    ts, did, kparam, pid = _dest_fields(catalog, dest_module, dest_index, dest_param)
    for n in range(_MOD_SLOTS):
        node = tree.get("ModSlot%d" % n)
        if (isinstance(node, dict) and node.get("destModuleTypeString") == ts
                and node.get("destModuleID") == did
                and node.get("destModuleParamID") == pid):
            tree["ModSlot%d" % n] = {"plainParams": {}}
            return n
    raise ValueError("no mod route to %s[%d].%s found" % (dest_module, dest_index, dest_param))


def set_wavetable(catalog, tree, osc, table):
    node = _node(tree, pc.node_key(catalog, "oscillator", osc), create=True)
    node["plainParams"].pop("kParamType", None)   # WT is the default mode
    wtkey = "WTOsc%d" % osc
    wt = node.get(wtkey)
    if not isinstance(wt, dict):
        wt = {"plainParams": "default"}
        node[wtkey] = wt
    wt["relativePathToWT"] = table
