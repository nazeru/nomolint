.PHONY: test experiments up observe

test:
	uv run pytest -q

experiments:
	uv run pytest tests/integration -q

up:
	docker compose up --build

observe:
	uv run python -m observer
