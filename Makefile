COMPOSE = docker compose --env-file local.env
RUN = uv run --frozen python

.PHONY: init workflows up down demo trace queries test test-fast test-stand test-import lint model freeze experiment model-7b freeze-7b experiment-7b report export load

init:            ## пароли стенда в local.env
	@python3 scripts/make_env.py

workflows:       ## собрать workflows/*.json из исходников
	$(RUN) workflows/src/build.py
	$(RUN) -m stand.diagram

model:           ## веса qwen2.5:3b с контекстом 8192 под именем renewal-qwen:3b
	ollama pull qwen2.5:3b
	ollama create renewal-qwen:3b -f model/Modelfile

up: init         ## поднять стенд; режим: MODEL_MODE=stub|local|remote
	@$(COMPOSE) stop n8n 2>/dev/null  # n8n включает вебхуки только при старте, поэтому импорт идёт до него
	$(COMPOSE) up -d --build --wait n8n crm calendar gateway

down:            ## остановить стенд, данные остаются
	$(COMPOSE) down

demo: up
	$(RUN) -m stand.demo

trace:           ## make trace REQ=req-…
	$(RUN) -m stand.trace $(REQ)

test: test-fast test-stand test-import

test-fast:       ## правила, SQL и симуляторы; Docker не нужен
	uv run --frozen pytest -q --ignore=tests/e2e

test-stand: up   ## весь путь через n8n
	uv run --frozen pytest -q -n 6 tests/e2e

test-import: init ## импорт в отдельный чистый n8n
	sh scripts/test_import.sh

lint:
	uv run --frozen ruff check .

queries:         ## где теряется время и почему звали человека
	@for q in slowest_stage slowest_turns why_a_person; do echo "== $$q"; \
	  $(COMPOSE) exec -T postgres psql -U agent -d agent -f /docker-entrypoint-initdb.d/db/queries/$$q.sql; done

freeze:          ## записать docs/frozen.json; после этого стенд не меняем
	$(RUN) -m stand.freeze

experiment:      ## make experiment SPLIT=dev RUNS=1 NAME=dev: оба варианта на одних диалогах
	$(RUN) -m stand.experiment --arm explicit --split $(SPLIT) --runs $(RUNS) --out results/$(NAME)-explicit.jsonl
	$(RUN) -m stand.experiment --arm agent --split $(SPLIT) --runs $(RUNS) --out results/$(NAME)-agent.jsonl

model-7b:        ## веса qwen2.5:7b с тем же контекстом 8192 под именем renewal-qwen:7b
	ollama pull qwen2.5:7b
	ollama create renewal-qwen:7b -f model/Modelfile.7b

freeze-7b:       ## назвать модель побольше до теста; остальное должно совпасть с docs/frozen.json
	$(RUN) -m stand.bigger_model freeze

experiment-7b:   ## make experiment-7b RUNS=3: тот же тест на qwen2.5:7b, сценарии с версии aab1204
	$(RUN) -m stand.bigger_model --arm explicit --split test --runs $(RUNS) --out results/qwen-7b/test-explicit.jsonl
	$(RUN) -m stand.bigger_model --arm agent --split test --runs $(RUNS) --out results/qwen-7b/test-agent.jsonl

report:          ## таблицы отчёта и README из results/*.jsonl
	$(RUN) -m stand.page

export:          ## export/*.v1.jsonl из журнала вызовов модели
	$(RUN) -m stand.export $(wildcard results/export-dev-explicit.calls.jsonl results/test-explicit.calls.jsonl)
	$(RUN) -m stand.export --longest-agent results/test-agent.calls.jsonl

load:            ## make load RATE=0.2: вебхуки по сохранённому расписанию и сверка CRM
	$(RUN) -m stand.load run load/arrivals-$(RATE).json --out results/load-$(or $(MODEL_MODE),stub)-$(RATE).json
