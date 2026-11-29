"""Readable Research entry point.

Importing this module does not construct QuantBook and does not request history.
Set AUTHORIZE_DEVELOPMENT true only in your own Research session, and only for
December 1, 2025 through May 31, 2026. Leave COMPARE_MNQ false until the MES
pass has finished.
"""

from qc_report import main as _report_main

AUTHORIZE_DEVELOPMENT = False
COMPARE_MNQ = False


def main():
    """Print aggregate diagnostics. The default flags do not request history."""

    return _report_main(AUTHORIZE_DEVELOPMENT, COMPARE_MNQ)
