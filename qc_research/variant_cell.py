"""Notebook cell text for the variant study. Importing this file does not run it.

Paste CELL into one Research cell after the variant modules are in the project.
Leave the flag false. That run uses the invented fixture and does not construct
QuantBook.
"""

CELL = """import qc_variant_entry
qc_variant_entry.AUTHORIZE_DEVELOPMENT = False
qc_variant_entry.main()
"""
