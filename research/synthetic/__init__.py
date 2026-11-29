"""Offline synthetic research prototype.

The package invents prices and walks toy strategies through an invented
account profile. It does not connect to a broker or place orders.
"""

from research.synthetic.experiment import run_experiment
from research.synthetic.report import build_outputs

__all__ = ["build_outputs", "run_experiment"]
