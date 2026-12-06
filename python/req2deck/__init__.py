"""req2deck -- requirement to HTML preview to PPTX, from one display list.

Three lines of use:

    from req2deck import plan_from_outline, build
    doc = plan_from_outline(open("outline.md", encoding="utf-8").read())
    build(doc, "out")

Both artefacts come from the same geometry, so the browser preview is the deck
rather than an approximation of it. See README.md for the full surface.
"""

from .build import BuildError, build, compose, load_and_build
from .planner import (PlanError, parse_outline, plan_from_outline, plan_with_llm,
                      plan_with_command, build_prompt)
from .spec import SpecError, dump, load, normalize, validate
from .qa import Report, run as run_qa

__version__ = "1.0.0"

__all__ = [
    "BuildError", "build", "compose", "load_and_build",
    "PlanError", "parse_outline", "plan_from_outline", "plan_with_llm",
    "plan_with_command", "build_prompt",
    "SpecError", "dump", "load", "normalize", "validate",
    "Report", "run_qa",
    "__version__",
]
