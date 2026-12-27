\getenv app_password FIELD_DB_PASSWORD
CREATE EXTENSION IF NOT EXISTS vector;
CREATE ROLE fieldapp LOGIN PASSWORD :'app_password';
CREATE SCHEMA fieldmark AUTHORIZATION fieldapp;
ALTER ROLE fieldapp SET search_path = fieldmark, public;
CREATE DATABASE fieldmark_live OWNER fieldapp;
\connect fieldmark_live
CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA fieldmark AUTHORIZATION fieldapp;
ALTER ROLE fieldapp IN DATABASE fieldmark_live SET search_path = fieldmark, public;
\connect fieldmark
ALTER ROLE fieldapp IN DATABASE fieldmark SET search_path = fieldmark, public;
