"""Names in the package's ``__init__`` must not be taken over by its own modules.

Importing a submodule sets an attribute of the same name on the package, which is ``__init__``'s namespace. An
``import time`` there became ``custom_components.polestar.time`` once the time platform had loaded, so the next
reload failed with "module has no attribute 'time'".
"""

from __future__ import annotations

import ast
from pathlib import Path

COMPONENT = Path(__file__).parents[1] / "custom_components" / "polestar"


def test_init_imports_do_not_share_a_name_with_a_module():
    modules = {p.stem for p in COMPONENT.glob("*.py")} - {"__init__"}
    bound = set()
    for node in ast.walk(ast.parse((COMPONENT / "__init__.py").read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            bound |= {a.asname or a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and not node.level:
            bound |= {a.asname or a.name for a in node.names}
    assert bound & modules == set()
