"""#749: the session index names where 4.x keeps secrets, not the 3.x config/secrets/."""
from h2t_ops.hooks.inject_context import INDEX


def test_index_points_secrets_to_the_4x_place():
    lines = {line.split(":", 1)[0].strip(): line for line in INDEX.splitlines() if ":" in line}
    assert "secrets" not in lines["Config"]
    assert "~/.h2t/secrets/" in lines["Secrets"]
    assert "paths get secret:" in lines["Secrets"]


def test_index_lists_every_connector_family():
    for name in ("Granola", "Dropbox"):
        assert name in lines_of("Connectors")


def lines_of(key: str) -> str:
    return next(line for line in INDEX.splitlines() if line.startswith(key + ":"))
