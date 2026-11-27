include .env
export

.PHONY: up down logs test

up:
	docker compose up -d

down:
	docker compose down

logs:
	docker compose logs -f

test:
	docker compose exec -T db psql -U $(POSTGRES_USER) -d postgres -c "DROP DATABASE IF EXISTS $(POSTGRES_DB)_test;"
	docker compose run --rm --no-deps odoo odoo \
		-c /etc/odoo/odoo.conf \
		-d $(POSTGRES_DB)_test \
		--dbfilter=^$(POSTGRES_DB)_test$$ \
		-i tool_rental \
		--test-enable \
		--test-tags /tool_rental \
		--stop-after-init \
		--without-demo=True; \
	EXIT_CODE=$$?; \
	docker compose exec -T db psql -U $(POSTGRES_USER) -d postgres -c "DROP DATABASE IF EXISTS $(POSTGRES_DB)_test;"; \
	exit $$EXIT_CODE