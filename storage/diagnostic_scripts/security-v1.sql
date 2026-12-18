-- Database Security Assessment v1 | Fictional SQL Server demonstration
-- This returns a fixed example. It does not inspect or change your database.
-- Save the single cell (without its heading) as UTF-8 JSON for the demo.
SELECT N'{"diagnostic_code":"security","diagnostic_version":1,"database_name":"DemoDB","checks":{"public_write_access":true,"excessive_owners":true,"trustworthy_enabled":true,"guest_access":false}}' AS diagnostic_json;
