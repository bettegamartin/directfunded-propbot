# Readable Research project

Ordinary Python modules for one QuantConnect Research project. Importing them does not construct QuantBook and does not request history. The compact cell is not this project.

Place every `.py` file except `research_cell.py` and `variant_cell.py` in the project root, under the same file name. Paste `research_cell.py`'s `CELL` into one notebook cell for the seven-rule fixture. Paste `variant_cell.py`'s `CELL` into a second cell for the three preregistered variants. Review the source before running. Leave both flags false.

Free-tier project files are 32 KB each, and a project can hold 25 files. Each file below is under 25,000 characters. Research loads a project file with a normal import, as in the documented `from helpers import add` example. After the files change, stop the research node from the Resources tab so the project reloads.

Official notes used for this layout: [Research Engine](https://www.quantconnect.com/docs/v2/research-environment/key-concepts/research-engine) and [Project files](https://www.quantconnect.com/docs/v2/cloud-platform/projects/files).

| File | Characters | Bytes | SHA256 |
| --- | ---: | ---: | --- |
| `qc_clock.py` | 7044 | 7044 | `f12f68935bcbffe8097db0e67938003268837128cda3a377bdf4b05c030a760c` |
| `qc_constants.py` | 2266 | 2266 | `9414ea5dc50bfc7942f3d54ce1f51ed3dcb0e51fb3f8a985bb1e18b7a3e64364` |
| `qc_diagnose.py` | 15424 | 15424 | `a187256f0be1d26db2beae8c6625ba64f77a6e34353bb6218f8669ff0f0a2002` |
| `qc_history.py` | 21146 | 21146 | `2490a3ece0f06069d20ed99b443d6fdc981cd017470dd7059c6077fe5bac8a13` |
| `qc_hypotheses.py` | 7446 | 7446 | `e3431ea195aa8b006b34a0e26e8d087e14ab0923041cc248fa537ae7849b58b5` |
| `qc_report.py` | 18836 | 18836 | `72d70a0fbdf292e0958fbc3d64f2346e64dfb44c03aaf0ae18f608bb917a026e` |
| `qc_session.py` | 22154 | 22154 | `ccded7fc494d033242663d8528f0efeb8bb8fad9e410385ab76d9985815e25da` |
| `qc_variant_entry.py` | 562 | 562 | `20667d3d3eaeefda6c29032b95febfd6ab5e164787dd6efe46271b270dfa8911` |
| `qc_variant_report.py` | 11286 | 11286 | `0fe2e78eb8033c7066eacdbac1999278afb86a76591ef7869d0fc179ba2a73a1` |
| `qc_variant_rules.py` | 7993 | 7993 | `f62114ceb42369cda55ea08488d13e004310961dfe781acc27d06ec3b171a06c` |
| `qc_variant_walk.py` | 11919 | 11919 | `46a188c3f31b8d93671ba69dba09b0155da170f44b2f21fe4b370bfa64015331` |
| `research_cell.py` | 467 | 467 | `ffb0f0e34b5504d386ef0db412af2c868aca21d22d75fa099edeceb0f2b8ec09` |
| `research_entry.py` | 546 | 546 | `58de2e6ed082c43a9349bf262475b4ab68ce9a6e3afe93a7cf73e52232c45a23` |
| `variant_cell.py` | 368 | 368 | `2c77d6f09b14dae729819192366ac4c32f4a857821a10782bf2eb3fa95980253` |

Phase 21 source pin, commit `27196075145fde758e43a78ab1c40449ece7058d`. Phase 22 changes `qc_diagnose.py` and `qc_report.py` only, at commit `310ce139d2107fa4516a13a5f1431e0d3e0b9c09`. The other project files keep the Phase 21 bytes. These addresses are for reading the text. Do not download a file and execute it.

- https://raw.githubusercontent.com/bettegamartin/directfunded-propbot/310ce139d2107fa4516a13a5f1431e0d3e0b9c09/qc_research/qc_diagnose.py
- https://raw.githubusercontent.com/bettegamartin/directfunded-propbot/310ce139d2107fa4516a13a5f1431e0d3e0b9c09/qc_research/qc_report.py

Phase 23 adds the variant modules at commit `39f4bd55e66e8a0ca8e5741d7f532250bb62ec4e`. The eight Phase 22 files are unchanged. These addresses are for reading the text. Do not download a file and execute it.

- https://raw.githubusercontent.com/bettegamartin/directfunded-propbot/39f4bd55e66e8a0ca8e5741d7f532250bb62ec4e/qc_research/qc_variant_rules.py
- https://raw.githubusercontent.com/bettegamartin/directfunded-propbot/39f4bd55e66e8a0ca8e5741d7f532250bb62ec4e/qc_research/qc_variant_walk.py
- https://raw.githubusercontent.com/bettegamartin/directfunded-propbot/39f4bd55e66e8a0ca8e5741d7f532250bb62ec4e/qc_research/qc_variant_report.py
- https://raw.githubusercontent.com/bettegamartin/directfunded-propbot/39f4bd55e66e8a0ca8e5741d7f532250bb62ec4e/qc_research/qc_variant_entry.py
- https://raw.githubusercontent.com/bettegamartin/directfunded-propbot/39f4bd55e66e8a0ca8e5741d7f532250bb62ec4e/qc_research/variant_cell.py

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
