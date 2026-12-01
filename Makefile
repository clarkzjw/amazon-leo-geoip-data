FIGURES_DIR ?= figures

.PHONY: figures lint clean

# CI runs this target too (.github/workflows/plot.yaml); --frozen fails if uv.lock is stale.
figures:
	uv run --frozen python plot/plot.py $(FIGURES_DIR)

lint:
	uvx ruff check plot/
	uvx ruff format --check plot/

clean:
	rm -rf $(FIGURES_DIR)
