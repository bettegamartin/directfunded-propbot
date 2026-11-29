"""Readable entry for the three development variants.

Importing this module does not construct QuantBook and does not request history.
Leave AUTHORIZE_DEVELOPMENT false for the invented fixture. Set it true only
in your own Research session, and only for December 1, 2025 through May 31,
2026. MNQ is not requested by this entry.
"""

from qc_variant_report import main as _report_main

AUTHORIZE_DEVELOPMENT = False


def main():
    """Print aggregate diagnostics. The default flag does not request history."""

    return _report_main(AUTHORIZE_DEVELOPMENT)
