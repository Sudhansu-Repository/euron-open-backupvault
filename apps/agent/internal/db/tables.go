package db

import (
	"context"
	"fmt"
	"os"
	"regexp"
	"strings"
)

// pg_restore -t restores only a table's definition and rows (no indexes, constraints,
// sequences or defaults) and cannot take a schema qualified name. Selected-table restores
// therefore build a pg_restore list file (-L) from the dump's own table of contents so that
// each chosen schema.table comes back with its rows, defaults, sequences, primary key,
// unique and check constraints and indexes. Foreign keys are left out on purpose: they
// point at tables that were not selected, and a missing target would fail the whole restore.

var (
	tocLine        = regexp.MustCompile(`^(\d+); \d+ \d+ (.+)$`)
	tocTypes       = []string{"TABLE DATA", "SEQUENCE OWNED BY", "SEQUENCE SET", "FK CONSTRAINT", "CONSTRAINT", "SEQUENCE", "TABLE", "DEFAULT", "INDEX"}
	createIndexSQL = regexp.MustCompile(`(?m)^CREATE (?:UNIQUE )?INDEX (\S+) ON (\S+?)(?: USING| \()`)
	ownedBySQL     = regexp.MustCompile(`(?m)^ALTER SEQUENCE (\S+) OWNED BY (\S+)\.\S+;`)
	tableName      = regexp.MustCompile(`^[A-Za-z_][A-Za-z0-9_$]*\.[A-Za-z_][A-Za-z0-9_$]*$`)
)

// ValidateTables checks that every name is schema.table with plain identifiers.
func ValidateTables(tables []string) error {
	for _, t := range tables {
		if !tableName.MatchString(t) {
			return fmt.Errorf("table %q must be written schema.table, for example public.customers", t)
		}
	}
	return nil
}

// selectTOC returns the list file lines to restore for tables (schema.table names), given the
// output of `pg_restore -l` and the schema-only SQL of the same dump (which says which table
// an index belongs to and which table owns a sequence).
func selectTOC(toc, schemaSQL string, tables []string) (string, int) {
	want := map[string]bool{}
	for _, t := range tables {
		want[t] = true
	}
	indexTable := map[string]string{}
	for _, m := range createIndexSQL.FindAllStringSubmatch(schemaSQL, -1) {
		table := strings.ReplaceAll(m[2], `"`, "")
		schema, _, _ := strings.Cut(table, ".")
		indexTable[schema+"."+strings.ReplaceAll(m[1], `"`, "")] = table // an index lives in its table's schema
	}
	seqTable := map[string]string{}
	for _, m := range ownedBySQL.FindAllStringSubmatch(schemaSQL, -1) {
		seqTable[strings.ReplaceAll(m[1], `"`, "")] = strings.ReplaceAll(m[2], `"`, "")
	}
	var out []string
	for _, line := range strings.Split(toc, "\n") {
		m := tocLine.FindStringSubmatch(line)
		if m == nil {
			continue
		}
		kind, rest := splitType(m[2])
		fields := strings.Fields(rest) // schema, name, [more], owner
		if len(fields) < 3 {
			continue
		}
		schema, name := fields[0], fields[1]
		keep := false
		switch kind {
		case "TABLE", "TABLE DATA", "DEFAULT", "CONSTRAINT":
			keep = want[schema+"."+name]
		case "INDEX":
			keep = want[indexTable[schema+"."+name]]
		case "SEQUENCE", "SEQUENCE OWNED BY", "SEQUENCE SET":
			keep = want[seqTable[schema+"."+name]]
		}
		if keep {
			out = append(out, line)
		}
	}
	return strings.Join(out, "\n") + "\n", len(out)
}

func splitType(s string) (string, string) {
	for _, t := range tocTypes {
		if strings.HasPrefix(s, t+" ") {
			return t, strings.TrimPrefix(s, t+" ")
		}
	}
	return "", s
}

// tableListFile writes the pg_restore -L file for tables and returns its path.
func tableListFile(ctx context.Context, dumpPath string, tables []string) (string, error) {
	if err := ValidateTables(tables); err != nil {
		return "", err
	}
	toc, err := run(ctx, nil, nil, "pg_restore", "-l", dumpPath)
	if err != nil {
		return "", err
	}
	schemaSQL, err := run(ctx, nil, nil, "pg_restore", "--schema-only", "--no-owner", "--no-privileges", "-f", "-", dumpPath)
	if err != nil {
		return "", err
	}
	list, n := selectTOC(string(toc), string(schemaSQL), tables)
	for _, t := range tables {
		if !strings.Contains(list, " TABLE "+strings.Replace(t, ".", " ", 1)+" ") {
			return "", fmt.Errorf("table %s is not in this backup", t)
		}
	}
	if n == 0 {
		return "", fmt.Errorf("none of the selected tables is in this backup")
	}
	f, err := os.CreateTemp("", "bv-restore-*.list")
	if err != nil {
		return "", err
	}
	defer f.Close()
	if _, err := f.WriteString(list); err != nil {
		return "", err
	}
	return f.Name(), nil
}

// ensureSchemas creates the schemas of the selected tables when the target lacks them. The
// list file leaves SCHEMA entries out because a --clean restore would otherwise drop and
// recreate a schema that holds other tables.
func ensureSchemas(ctx context.Context, c Conn, tables []string) error {
	seen := map[string]bool{}
	for _, t := range tables {
		schema, _, _ := strings.Cut(t, ".")
		if schema == "public" || seen[schema] {
			continue
		}
		seen[schema] = true
		if _, err := run(ctx, pgEnv(c), nil, "psql", append(pgArgs(c, c.Database), "-X", "-q", "-c",
			"CREATE SCHEMA IF NOT EXISTS "+quoteIdent("postgresql", schema))...); err != nil {
			return err
		}
	}
	return nil
}
