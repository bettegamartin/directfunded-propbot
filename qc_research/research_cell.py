"""Notebook cell text. Pasting CELL into Research runs it. Importing this file does not.

The cell leaves both flags false, so the invented fixture runs and QuantBook is
not constructed. Set AUTHORIZE_DEVELOPMENT true only for December 1, 2025
through May 31, 2026. Leave COMPARE_MNQ false until that MES pass has finished.
"""

CELL = """import research_entry
research_entry.AUTHORIZE_DEVELOPMENT = False
research_entry.COMPARE_MNQ = False
research_entry.main()
"""
