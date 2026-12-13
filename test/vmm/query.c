// Verify the freshly built library can index and retrieve the edited file.
#include <sqlite3.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int main(void) {
  sqlite3 *db;
  sqlite3_stmt *insert, *query;
  if (sqlite3_open(":memory:", &db) ||
      sqlite3_exec(db, "CREATE VIRTUAL TABLE src USING fts5(line)", NULL, NULL, NULL) ||
      sqlite3_prepare_v2(db, "INSERT INTO src VALUES(?)", -1, &insert, NULL))
    return 1;
  char *line = NULL;
  size_t size = 0;
  while (getline(&line, &size, stdin) > 0) {
    if (sqlite3_bind_text(insert, 1, line, -1, SQLITE_TRANSIENT) ||
        sqlite3_step(insert) != SQLITE_DONE || sqlite3_reset(insert))
      return 1;
  }
  if (sqlite3_prepare_v2(db, "SELECT line FROM src WHERE src MATCH 'review AND complete'", -1, &query, NULL))
    return 1;
  while (sqlite3_step(query) == SQLITE_ROW)
    if (!strcmp((const char *) sqlite3_column_text(query, 0), "# review complete\n"))
      return 0;
  return 1;
}
