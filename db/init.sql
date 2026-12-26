-- Первый запуск PostgreSQL: у каждой системы своя база и своя роль. n8n не видит таблиц CRM и календаря.
\set ON_ERROR_STOP on
\getenv n8n_pass N8N_DB_PASSWORD
\getenv crm_pass CRM_DB_PASSWORD
\getenv calendar_pass CALENDAR_DB_PASSWORD
\getenv agent_pass AGENT_DB_PASSWORD
CREATE ROLE n8n LOGIN PASSWORD :'n8n_pass';
CREATE ROLE crm LOGIN PASSWORD :'crm_pass';
CREATE ROLE calendar LOGIN PASSWORD :'calendar_pass';
CREATE ROLE agent LOGIN PASSWORD :'agent_pass';
CREATE DATABASE n8n OWNER n8n;
CREATE DATABASE crm OWNER crm;
CREATE DATABASE calendar OWNER calendar;
CREATE DATABASE agent OWNER agent;
REVOKE CONNECT ON DATABASE n8n, crm, calendar, agent FROM PUBLIC;

\connect crm crm
\i /docker-entrypoint-initdb.d/db/crm/001_schema.sql
\i /docker-entrypoint-initdb.d/db/crm/seed.sql
\connect calendar calendar
\i /docker-entrypoint-initdb.d/db/calendar/001_schema.sql
\i /docker-entrypoint-initdb.d/db/calendar/seed.sql
\connect agent agent
\i /docker-entrypoint-initdb.d/db/migrations/001_schema.sql
\i /docker-entrypoint-initdb.d/db/migrations/002_functions.sql
\i /docker-entrypoint-initdb.d/db/migrations/003_journal.sql
\i /docker-entrypoint-initdb.d/db/seed.sql
