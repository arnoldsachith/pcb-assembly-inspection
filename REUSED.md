# Reused components and tools

| Component | Use | Licence |
|---|---|---|
| Python 3.10+ | language | PSF |
| Pillow | drawing and image I/O | MIT-CMU (HPND) |
| NumPy | pixel checks, hashing | BSD-3 |
| Requests | Gemini and OpenRouter API calls | Apache-2.0 |
| pytest | tests | MIT |
| DejaVu fonts (bundled in assets/fonts) | silkscreen and markings | Bitstream Vera / DejaVu licence (see assets/fonts) |
| Google Gemini API (batch mode) | practice AI (stations 5-6) and the evaluated models (station 8) | service |
| OpenRouter | optional gateway for evaluating other models (`vtf eval`) | service |

AI assistance: the pipeline code was written with Claude (Anthropic) as a coding assistant and reviewed and run by
the team. No AI model draws images, writes questions or sets answers; all of these come from the code in this
repository.

Package dimensions follow public standard footprints (0402, 0603, 0805, SOD-123, SOT-23, SOIC-8, QFP-48).
EIA-96 resistor marking codes follow the public EIA-96 table.
