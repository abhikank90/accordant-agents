# accordant-agents

**Deterministic multi-agent coordination for Python.**

`accordant-agents` is a small Python library for coordinating multiple agents
in a way that is repeatable: the same inputs and the same recorded decisions
produce the same run, so coordination behaviour can be inspected, replayed,
and compared.

> **Status: pre-alpha (0.1.0 scaffold).** The package currently provides the
> project skeleton and the `accordant` command only. The coordination layer is
> not implemented yet.

## Origin

This library is generalized from the coordination layer of **Voyager-TPF**,
which introduced typed conflict detection, targeted peer feedback, and
reproducible replay for multi-agent LLM systems.

- Voyager-TPF archive: <https://doi.org/10.5281/zenodo.24767090>
- Voyager-TPF source: <https://github.com/abhikank90/voyager-tpf>

## Installation

The package is not yet published to PyPI. Install from a source checkout:

```bash
git clone https://github.com/abhikank90/accordant-agents.git
cd accordant-agents
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
```

Requires Python 3.10 or newer. The core dependency set is the standard library
plus `pydantic`. Optional integrations are available as extras:

| Extra        | Purpose                          |
| ------------ | -------------------------------- |
| `anthropic`  | Anthropic API adapter            |
| `openai`     | OpenAI API adapter               |
| `langchain`  | LangChain core integration       |
| `otel`       | OpenTelemetry tracing hooks      |
| `dev`        | pytest, ruff, and mypy           |

## Usage

```bash
accordant --version
```

## Development

```bash
ruff check .
ruff format --check .
mypy --strict src
pytest --cov
```

All four must pass before a change is merged. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Citing

If you use this software, please cite the Voyager-TPF archive it derives from
and this repository. Machine-readable metadata is in
[CITATION.cff](CITATION.cff) and [codemeta.json](codemeta.json).

```bibtex
@software{kankanala_voyager_tpf,
  author  = {Kankanala, Abhishek Reddy},
  title   = {Voyager-TPF: Typed conflict detection, targeted peer feedback, and reproducible replay for multi-agent LLM systems},
  year    = {2026},
  doi     = {10.5281/zenodo.24767090},
  url     = {https://doi.org/10.5281/zenodo.24767090}
}
```

## License

MIT. See [LICENSE.txt](LICENSE.txt).
