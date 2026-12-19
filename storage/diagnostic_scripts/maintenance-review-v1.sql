-- Database Maintenance Review v1 | Fictional SQL Server demonstration
-- This returns a fixed example. It does not inspect or change your database.
-- Save the single cell (without its heading) as UTF-8 JSON for the demo.
SELECT N'{"diagnostic_code":"maintenance-review","diagnostic_version":1,"database_name":"CustomerDB","tables":[{"table_name":"Orders","object_id":1001,"fragmentation":80},{"table_name":"Customers","object_id":1002,"fragmentation":45},{"table_name":"Products","object_id":1003,"fragmentation":5}]}' AS diagnostic_json;

