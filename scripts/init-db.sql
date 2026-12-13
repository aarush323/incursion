\getenv app_password FIELD_DB_PASSWORD
CREATE EXTENSION IF NOT EXISTS vector;
CREATE ROLE fieldapp LOGIN PASSWORD :'app_password';
CREATE SCHEMA fieldmark AUTHORIZATION fieldapp;
ALTER ROLE fieldapp SET search_path = fieldmark, public;
