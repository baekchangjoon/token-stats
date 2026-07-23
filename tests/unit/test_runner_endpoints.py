import json
from tokenstats.runner.endpoints import select_endpoints


def _eps(tmp_path):
    p = tmp_path / "endpoints.json"
    p.write_text(json.dumps({
        "n1": [{"method": "GET", "path": "/a"}],
        "n8": [{"method": "GET", "path": f"/e{i}"} for i in range(8)]}))
    return p


def test_endpoint_slice_default_n8_top3(tmp_path):
    eps = select_endpoints(_eps(tmp_path))
    assert eps == ["GET /e0", "GET /e1", "GET /e2"]


def test_endpoint_slice_n1_fewer_than_3(tmp_path):
    assert select_endpoints(_eps(tmp_path), key="n1") == ["GET /a"]
