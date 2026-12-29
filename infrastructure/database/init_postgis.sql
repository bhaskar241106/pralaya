-- PRALAYA-X PostgreSQL + PostGIS Initialization Script
-- Run against a PostgreSQL 15+ instance with PostGIS installed.

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- After running `alembic upgrade head`, optional PostGIS geometry columns and spatial indexes
-- can be enabled for spatial queries:
-- ALTER TABLE incidents ADD COLUMN IF NOT EXISTS geom geometry(Point, 4326);
-- UPDATE incidents SET geom = ST_SetSRID(ST_MakePoint(longitude, latitude), 4326) WHERE geom IS NULL;
-- CREATE INDEX IF NOT EXISTS idx_incidents_geom ON incidents USING GIST (geom);
--
-- ALTER TABLE infrastructure_assets ADD COLUMN IF NOT EXISTS geom geometry(Point, 4326);
-- UPDATE infrastructure_assets SET geom = ST_SetSRID(ST_MakePoint(longitude, latitude), 4326) WHERE geom IS NULL;
-- CREATE INDEX IF NOT EXISTS idx_infra_geom ON infrastructure_assets USING GIST (geom);
