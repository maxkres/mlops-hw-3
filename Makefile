CONFIG ?= baseline
CONCURRENCY ?= 4
export CONFIG
DC = docker compose
RUN = $(DC) exec -T agent python
.PHONY: up health seed test eval load switch rollback down clean
up:
	$(DC) build agent
	$(DC) up -d --wait
	$(RUN) rag.py
health:
	$(RUN) client.py health
seed:
	$(RUN) rag.py
test:
	$(RUN) tools/validate_data.py
	$(RUN) -m pytest -q
switch:
	$(DC) up -d --no-deps --wait agent
	$(RUN) client.py health
eval: switch
	$(RUN) experiment.py
	$(RUN) grade.py $(CONFIG)
load: switch
	$(RUN) load.py $(CONCURRENCY)
rollback:
	$(MAKE) switch CONFIG=baseline
down:
	$(DC) down
clean:
	$(DC) down -v
