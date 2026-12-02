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

    assert cdp.is_console_target(good) is True
    assert cdp.is_console_target(bad_browser) is False
    assert cdp.is_console_target(bad_page) is False


def test_read_only_method_whitelist():
    args = cdp.build_eval_expression("logs", ["allin", 60])
    assert "window.allin" in args
    assert '"logs"' in args
    assert "60" in args

    with pytest.raises(cdp.CdpError):
        cdp.build_eval_expression("start", ["allin"])
    with pytest.raises(cdp.CdpError):
        cdp.build_eval_expression("logs", [])
    with pytest.raises(cdp.CdpError):
        cdp.build_eval_expression("Runtime.evaluate", ["alert(1)"])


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
