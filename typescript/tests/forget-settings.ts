/**
 * Loaded before each test file: no `DUCKDB_VECTORS_*` variable of the shell or of
 * `make` leaks into a test, where it would outrank the manifest that the test writes.
 */
for (const name of Object.keys(process.env)) {
  if (name.startsWith("DUCKDB_VECTORS_")) delete process.env[name];
}
