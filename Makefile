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
	docker compose exec -T db psql -U $(POSTGRES_USER) -d postgres -c "DROP DATABASE IF EXISTS odoo_tool_rental_test;"
	docker compose run --rm --no-deps odoo bash -c ' \
		python3 -c "import os; open(\"/tmp/odoo.conf\", \"w\").write(os.path.expandvars(open(\"/etc/odoo/odoo.conf.template\").read()))" && \
		exec odoo \
			-c /tmp/odoo.conf \
			-d odoo_tool_rental_test \
			--db-filter=^odoo_tool_rental_test$$ \
			--workers=0 \
			-i tool_rental \
			--test-enable \
			--test-tags /tool_rental \
			--stop-after-init \
			--without-demo=True \
	'; \
	EXIT_CODE=$$?; \
	docker compose exec -T db psql -U $(POSTGRES_USER) -d postgres -c "DROP DATABASE IF EXISTS odoo_tool_rental_test;"; \
	exit $$EXIT_CODE