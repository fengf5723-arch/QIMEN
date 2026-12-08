"""Innovation-structure profile: formalize a user's fuzzy structural intuition.

This is not a second QIMEN and not a paper-agent rewrite.  The user remains
Chief Modeler.  The profile never substitutes a system idea for RAW_USER_INSIGHT.
"""

from .pipeline import PROFILE_NAME, solve_innovation_structure

__all__ = ["PROFILE_NAME", "solve_innovation_structure"]
