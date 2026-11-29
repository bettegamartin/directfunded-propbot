# Readable Research project

Ordinary Python modules for one QuantConnect Research project. Importing them does not construct QuantBook and does not request history. The compact cell is not this project.

Place every `.py` file except `research_cell.py` in the project root, under the same file name. Paste `research_cell.py`'s `CELL` into one notebook cell. Review the source before running. Leave both flags false.

Free-tier project files are 32 KB each, and a project can hold 25 files. Each file below is under 25,000 characters. Research loads a project file with a normal import, as in the documented `from helpers import add` example. After the files change, stop the research node from the Resources tab so the project reloads.

Official notes used for this layout: [Research Engine](https://www.quantconnect.com/docs/v2/research-environment/key-concepts/research-engine) and [Project files](https://www.quantconnect.com/docs/v2/cloud-platform/projects/files).

| File | Characters | Bytes | SHA256 |
| --- | ---: | ---: | --- |
| `qc_clock.py` | 7044 | 7044 | `f12f68935bcbffe8097db0e67938003268837128cda3a377bdf4b05c030a760c` |
| `qc_constants.py` | 2266 | 2266 | `9414ea5dc50bfc7942f3d54ce1f51ed3dcb0e51fb3f8a985bb1e18b7a3e64364` |
| `qc_diagnose.py` | 14613 | 14613 | `29379a7fe149c4a50be8e58a223c8e579deb5de8b71c3a8e1131d63a4593cd1a` |
| `qc_history.py` | 21146 | 21146 | `2490a3ece0f06069d20ed99b443d6fdc981cd017470dd7059c6077fe5bac8a13` |
| `qc_hypotheses.py` | 7446 | 7446 | `e3431ea195aa8b006b34a0e26e8d087e14ab0923041cc248fa537ae7849b58b5` |
| `qc_report.py` | 18527 | 18527 | `2eb07eae230c015ca23be918bafdbd5844c0139c047b073638f90305cc31adf2` |
| `qc_session.py` | 22154 | 22154 | `ccded7fc494d033242663d8528f0efeb8bb8fad9e410385ab76d9985815e25da` |
| `research_cell.py` | 467 | 467 | `ffb0f0e34b5504d386ef0db412af2c868aca21d22d75fa099edeceb0f2b8ec09` |
| `research_entry.py` | 546 | 546 | `58de2e6ed082c43a9349bf262475b4ab68ce9a6e3afe93a7cf73e52232c45a23` |

Pinned source, commit `27196075145fde758e43a78ab1c40449ece7058d`. These addresses are for reading the text. Do not download a file and execute it.

- https://raw.githubusercontent.com/bettegamartin/directfunded-propbot/27196075145fde758e43a78ab1c40449ece7058d/qc_research/qc_constants.py
- https://raw.githubusercontent.com/bettegamartin/directfunded-propbot/27196075145fde758e43a78ab1c40449ece7058d/qc_research/qc_clock.py
- https://raw.githubusercontent.com/bettegamartin/directfunded-propbot/27196075145fde758e43a78ab1c40449ece7058d/qc_research/qc_history.py
- https://raw.githubusercontent.com/bettegamartin/directfunded-propbot/27196075145fde758e43a78ab1c40449ece7058d/qc_research/qc_session.py
- https://raw.githubusercontent.com/bettegamartin/directfunded-propbot/27196075145fde758e43a78ab1c40449ece7058d/qc_research/qc_hypotheses.py
- https://raw.githubusercontent.com/bettegamartin/directfunded-propbot/27196075145fde758e43a78ab1c40449ece7058d/qc_research/qc_diagnose.py
- https://raw.githubusercontent.com/bettegamartin/directfunded-propbot/27196075145fde758e43a78ab1c40449ece7058d/qc_research/qc_report.py
- https://raw.githubusercontent.com/bettegamartin/directfunded-propbot/27196075145fde758e43a78ab1c40449ece7058d/qc_research/research_entry.py
- https://raw.githubusercontent.com/bettegamartin/directfunded-propbot/27196075145fde758e43a78ab1c40449ece7058d/qc_research/research_cell.py

The notebook cell is the `CELL` text in `research_cell.py`. Do not add that file to the project. Transport is the source text itself, reviewed before it runs. Do not download and execute a string.

Leave `AUTHORIZE_DEVELOPMENT` false. That run prints the invented fixture and does not construct QuantBook. Set it true only for December 1, 2025 through May 31, 2026. The exclusive end is June 1, 2026 00:00 America/New_York. June through November are not requested. Leave `COMPARE_MNQ` false until the MES coverage line says `status=complete`.
