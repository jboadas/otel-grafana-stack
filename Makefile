.PHONY: install test test-integration lint fmt up down logs demo

install:
	python -m pip install -e ".[dev]"

test:
	pytest -q -m "not integration"

test-integration:
	pytest -q -m integration -rs

lint:
	ruff check .
	ruff format --check .

fmt:
	ruff format .

up:
	docker compose up -d --build --wait

down:
	docker compose down -v

logs:
	docker compose logs --tail=100 app otel-collector prometheus tempo loki grafana

demo:
	python scripts/demo.py --requests 50
