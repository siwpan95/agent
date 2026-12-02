from __future__ import annotations

import pytest

from agent import cdp


def test_loopback_guard():
    assert cdp.is_loopback("127.0.0.1") is True
    assert cdp.is_loopback("localhost") is True
    assert cdp.is_loopback("0.0.0.0") is False
    assert cdp.is_loopback("192.168.1.2") is False
    with pytest.raises(cdp.CdpError):
        cdp._validate_endpoint("0.0.0.0", 9222)


def test_console_target_filter():
    good = {
        "id": "T1", "type": "page", "title": "allin-console",
        "url": "file:///D:/projects/repos/allin/console/apps/ui/index.html",
        "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/page/T1",
    }
    bad_browser = {**good, "id": "B1", "type": "browser"}
    bad_page = {**good, "id": "P2", "url": "https://example.com/apps/ui/index.html"}

    cordis = {
        **good, "id": "C1", "title": "cordis-browser",
        "url": "file:///D:/projects/repos/cordis-browser/apps/ui/index.html",
        "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/page/C1",
    }

    assert cdp.is_console_target(good) is True
    assert cdp.is_console_target(cordis) is True
    assert cdp.is_console_target(bad_browser) is False
    assert cdp.is_console_target(bad_page) is False


def test_read_method_requires_no_write_authorization():
    args = cdp.build_eval_expression("logs", ["allin", 60])
    assert "window.allin" in args
    assert '"logs"' in args
    assert "60" in args

    assert cdp.validate_call("logs", ["allin", 60], write=False, reason="", effect="", target_id="") == "read"
    with pytest.raises(cdp.CdpError):
        cdp.validate_call("logs", [], write=False, reason="", effect="", target_id="")
    with pytest.raises(cdp.CdpError):
        cdp.validate_call("Runtime.evaluate", ["alert(1)"], write=False,
                          reason="", effect="", target_id="")


def test_write_gate_requires_four_parts():
    ok = dict(write=True, reason="release smoke 需要启停", effect="project.start", target_id="T1")
    assert cdp.validate_call("start", ["allin"], **ok) == "project.start"

    with pytest.raises(cdp.CdpError):
        cdp.validate_call("start", ["allin"], write=False, reason="", effect="", target_id="T1")
    with pytest.raises(cdp.CdpError):
        cdp.validate_call("start", ["allin"], write=True, reason="short",
                          effect="project.start", target_id="T1")
    with pytest.raises(cdp.CdpError):
        cdp.validate_call("start", ["allin"], write=True, reason="reason long enough",
                          effect="project.stop", target_id="T1")
    with pytest.raises(cdp.CdpError):
        cdp.validate_call("start", ["allin"], write=True, reason="reason long enough",
                          effect="project.start", target_id="")


def test_write_gate_rejects_implicit_plugin_effects():
    with pytest.raises(cdp.CdpError):
        cdp.validate_call("runPluginCommand", ["gate.reds"], write=True,
                          reason="run plugin command", effect="", target_id="T1")
    with pytest.raises(cdp.CdpError):
        cdp.validate_call("runCli", ["allin", "launch"], write=True,
                          reason="launch from cdpl", effect="cli.run", target_id="T1")
    assert cdp.validate_call("runCli", ["allin", "selfcheck"], write=True,
                             reason="check console cli", effect="cli.run", target_id="T1") == "cli.run"


def test_find_target_requires_explicit_id_when_ambiguous():
    targets = [{
        "id": "T1", "type": "page", "title": "allin-console",
        "url": "file:///D:/x/allin/console/apps/ui/index.html",
    }, {
        "id": "T2", "type": "page", "title": "allin-console",
        "url": "file:///D:/y/allin/console/apps/ui/index.html",
    }]
    assert cdp.find_target(targets, "T2")["id"] == "T2"
    with pytest.raises(cdp.CdpError):
        cdp.find_target(targets)
