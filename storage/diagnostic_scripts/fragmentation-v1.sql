-- Free Database Diagnostic Script
-- Paywall Demo
-- This is a sample read-only SQL Server diagnostic.

SELECT
    name AS TableName,
    object_id AS ObjectID
FROM sys.tables;
