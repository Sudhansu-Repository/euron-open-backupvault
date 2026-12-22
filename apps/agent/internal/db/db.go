// Package db backs up and restores databases by running the real tools (pg_dump,
// pg_restore, mysqldump, mysql, sqlite3). Passwords travel only in the child's
// environment, never on a command line or in an error message.
package db

import (
	"bufio"
	"bytes"
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"sync"
)

// Conn is one database to protect or restore into.
type Conn struct {
	Engine   string `json:"engine"` // postgresql, mysql, mariadb, sqlite
	Host     string `json:"host"`
	Port     int    `json:"port"`
	Database string `json:"database"`
	Username string `json:"username"`
	Password string `json:"password"`
	Path     string `json:"path"` // sqlite file
	TLS      bool   `json:"tls"`
}

// Fingerprint is what a recovery test compares a restore against.
type Fingerprint struct {
	Version string           `json:"version"`
	Tables  map[string]int64 `json:"tables"`
	// Stable is false when the row counts changed while the dump ran, so a strict
	// comparison would be meaningless.
	Stable bool `json:"stable"`
}

// Kind names the payload format the artifact header records.
func Kind(engine string) string {
	switch engine {
	case "postgresql":
		return "pg_custom"
	case "mysql", "mariadb":
		return "mysql_sql"
	case "sqlite":
		return "sqlite"
	}
	return ""
}

// ErrTargetNotEmpty is returned when a restore would write into a database that already
// holds tables and the caller did not confirm an overwrite.
var ErrTargetNotEmpty = errors.New("the target is not empty and overwrite was not confirmed")

// run executes a tool, returning stdout; stderr (trimmed) becomes the error text.
func run(ctx context.Context, env []string, stdin io.Reader, name string, args ...string) ([]byte, error) {
	cmd := exec.CommandContext(ctx, name, args...) //nolint:gosec // tool names are fixed, arguments are validated
	cmd.Env = append(os.Environ(), env...)
	cmd.Stdin = stdin
	var out, errb bytes.Buffer
	cmd.Stdout, cmd.Stderr = &out, &errb
	if err := cmd.Run(); err != nil {
		return out.Bytes(), toolError(name, err, errb.String())
	}
	return out.Bytes(), nil
}

func toolError(name string, err error, stderr string) error {
	stderr = strings.TrimSpace(stderr)
	if len(stderr) > 1500 {
		stderr = stderr[:1500] + "..."
	}
	if errors.Is(err, exec.ErrNotFound) {
		return fmt.Errorf("%s is not installed on this server: install the %s client tools", name, name)
	}
	if stderr == "" {
		return fmt.Errorf("%s failed: %w", name, err)
	}
	return fmt.Errorf("%s failed: %s", name, stderr)
}

// Tools reports which client tools exist on this host.
func Tools() map[string]bool {
	out := map[string]bool{}
	for _, t := range []string{"pg_dump", "pg_restore", "psql", "mysqldump", "mysql", "sqlite3", "docker"} {
		_, err := exec.LookPath(t)
		out[t] = err == nil
	}
	return out
}

func pgEnv(c Conn) []string {
	return []string{"PGPASSWORD=" + c.Password, "PGCONNECT_TIMEOUT=15", "PGSSLMODE=" + map[bool]string{true: "require", false: "prefer"}[c.TLS]}
}

func pgArgs(c Conn, database string) []string {
	return []string{"-h", c.Host, "-p", strconv.Itoa(c.Port), "-U", c.Username, "-d", database}
}

func myEnv(c Conn) []string { return []string{"MYSQL_PWD=" + c.Password} }

func myArgs(c Conn) []string {
	a := []string{"-h", c.Host, "-P", strconv.Itoa(c.Port), "-u", c.Username, "--protocol=tcp"}
	if !c.TLS {
		a = append(a, noTLSFlag(c.Engine, mariaDBClient()))
	}
	return a
}

func quoteIdent(engine, s string) string {
	if engine == "mysql" || engine == "mariadb" {
		return "`" + strings.ReplaceAll(s, "`", "``") + "`"
	}
	return `"` + strings.ReplaceAll(s, `"`, `""`) + `"`
}

func validate(c Conn) error {
	switch c.Engine {
	case "sqlite":
		if c.Path == "" || !filepath.IsAbs(c.Path) {
			return errors.New("a SQLite connection needs an absolute file path")
		}
	case "postgresql", "mysql", "mariadb":
		if c.Host == "" || c.Port <= 0 || c.Database == "" || c.Username == "" {
			return errors.New("host, port, database and username are required")
		}
		if strings.HasPrefix(c.Database, "-") || strings.HasPrefix(c.Host, "-") || strings.HasPrefix(c.Username, "-") {
			return errors.New("invalid connection settings")
		}
	default:
		return fmt.Errorf("unsupported engine %q", c.Engine)
	}
	return nil
}

// Check connects and reports the server version and the database size.
func Check(ctx context.Context, c Conn) (map[string]any, error) {
	if err := validate(c); err != nil {
		return nil, err
	}
	switch c.Engine {
	case "postgresql":
		out, err := run(ctx, pgEnv(c), nil, "psql", append(pgArgs(c, c.Database), "-X", "-At", "-F", "|", "-c",
			"SELECT current_setting('server_version'), pg_database_size(current_database()), (SELECT count(*) FROM information_schema.tables WHERE table_type='BASE TABLE' AND table_schema NOT IN ('pg_catalog','information_schema'))")...)
		if err != nil {
			return nil, err
		}
		p := strings.Split(strings.TrimSpace(string(out)), "|")
		return map[string]any{"version": p[0], "size_bytes": atoi(p[1]), "tables": atoi(p[2])}, nil
	case "mysql", "mariadb":
		out, err := run(ctx, myEnv(c), nil, "mysql", append(myArgs(c), "-N", "-B", "-e",
			"SELECT VERSION(), COALESCE(SUM(data_length+index_length),0), COUNT(*) FROM information_schema.tables WHERE table_schema="+sqlString(c.Database)+" AND table_type='BASE TABLE'")...)
		if err != nil {
			return nil, err
		}
		p := strings.Split(strings.TrimSpace(string(out)), "\t")
		if len(p) < 3 {
			return nil, errors.New("unexpected answer from the server")
		}
		return map[string]any{"version": p[0], "size_bytes": atoi(p[1]), "tables": atoi(p[2])}, nil
	default:
		st, err := os.Stat(c.Path)
		if err != nil {
			return nil, fmt.Errorf("the SQLite file is not readable: %w", err)
		}
		out, err := run(ctx, nil, nil, "sqlite3", "-batch", "-noheader", c.Path, "select sqlite_version(), (select count(*) from sqlite_master where type='table' and name not like 'sqlite_%')")
		if err != nil {
			return nil, err
		}
		p := strings.Split(strings.TrimSpace(string(out)), "|")
		return map[string]any{"version": p[0], "size_bytes": st.Size(), "tables": atoi(p[1])}, nil
	}
}

func atoi(s string) int64 { n, _ := strconv.ParseInt(strings.TrimSpace(s), 10, 64); return n }

func sqlString(s string) string { return "'" + strings.ReplaceAll(s, "'", "''") + "'" }

// Counts returns the row count of every user table.
func Counts(ctx context.Context, c Conn) (map[string]int64, error) {
	if err := validate(c); err != nil {
		return nil, err
	}
	var names []string
	var list []byte
	var err error
	switch c.Engine {
	case "postgresql":
		list, err = run(ctx, pgEnv(c), nil, "psql", append(pgArgs(c, c.Database), "-X", "-At", "-c",
			"SELECT table_schema||'.'||table_name FROM information_schema.tables WHERE table_type='BASE TABLE' AND table_schema NOT IN ('pg_catalog','information_schema') ORDER BY 1")...)
	case "mysql", "mariadb":
		list, err = run(ctx, myEnv(c), nil, "mysql", append(myArgs(c), "-N", "-B", "-e",
			"SELECT table_name FROM information_schema.tables WHERE table_schema="+sqlString(c.Database)+" AND table_type='BASE TABLE' ORDER BY 1")...)
	default:
		list, err = run(ctx, nil, nil, "sqlite3", "-batch", "-noheader", c.Path, "select name from sqlite_master where type='table' and name not like 'sqlite_%' order by 1")
	}
	if err != nil {
		return nil, err
	}
	for _, l := range strings.Split(strings.TrimSpace(string(list)), "\n") {
		if l = strings.TrimSpace(l); l != "" {
			names = append(names, l)
		}
	}
	counts := map[string]int64{}
	if len(names) == 0 {
		return counts, nil
	}
	sort.Strings(names)
	var parts []string
	for _, n := range names {
		var ref string
		switch c.Engine {
		case "postgresql":
			schema, table, _ := strings.Cut(n, ".")
			ref = quoteIdent("postgresql", schema) + "." + quoteIdent("postgresql", table)
		default:
			ref = quoteIdent(c.Engine, n)
		}
		parts = append(parts, fmt.Sprintf("SELECT %s, COUNT(*) FROM %s", sqlString(n), ref))
	}
	query := strings.Join(parts, " UNION ALL ")
	var out []byte
	switch c.Engine {
	case "postgresql":
		out, err = run(ctx, pgEnv(c), nil, "psql", append(pgArgs(c, c.Database), "-X", "-At", "-F", "|", "-c", query)...)
	case "mysql", "mariadb":
		out, err = run(ctx, myEnv(c), nil, "mysql", append(myArgs(c), "-D", c.Database, "-N", "-B", "-e", query)...)
	default:
		out, err = run(ctx, nil, nil, "sqlite3", "-batch", "-noheader", "-separator", "|", c.Path, query)
	}
	if err != nil {
		return nil, err
	}
	sep := "|"
	if c.Engine == "mysql" || c.Engine == "mariadb" {
		sep = "\t"
	}
	for _, l := range strings.Split(strings.TrimSpace(string(out)), "\n") {
		if name, n, ok := strings.Cut(strings.TrimSpace(l), sep); ok {
			counts[name] = atoi(n)
		}
	}
	return counts, nil
}

func equalCounts(a, b map[string]int64) bool {
	if len(a) != len(b) {
		return false
	}
	for k, v := range a {
		if w, ok := b[k]; !ok || w != v {
			return false
		}
	}
	return true
}

// Dump streams a consistent dump of c into w and returns the fingerprint taken around it.
func Dump(ctx context.Context, c Conn, w io.Writer) (Fingerprint, error) {
	if err := validate(c); err != nil {
		return Fingerprint{}, err
	}
	info, err := Check(ctx, c)
	if err != nil {
		return Fingerprint{}, err
	}
	fp := Fingerprint{Version: fmt.Sprint(info["version"])}
	before, err := Counts(ctx, c)
	if err != nil {
		return fp, err
	}
	switch c.Engine {
	case "postgresql":
		err = stream(ctx, pgEnv(c), w, "pg_dump", append(pgArgs(c, c.Database), "-Fc", "--no-password", "-Z", "0")...)
	case "mysql", "mariadb":
		args := append(myArgs(c), "--single-transaction", "--quick", "--routines", "--triggers", "--events", "--hex-blob", "--skip-lock-tables")
		if c.Engine == "mysql" && !mariaDBClient() {
			args = append(args, "--set-gtid-purged=OFF", "--column-statistics=0")
		}
		err = stream(ctx, myEnv(c), w, "mysqldump", append(args, c.Database)...)
	default:
		err = dumpSQLite(ctx, c, w)
	}
	if err != nil {
		return fp, err
	}
	after, err := Counts(ctx, c)
	if err != nil {
		return fp, err
	}
	fp.Tables, fp.Stable = before, equalCounts(before, after)
	return fp, nil
}

func stream(ctx context.Context, env []string, w io.Writer, name string, args ...string) error {
	cmd := exec.CommandContext(ctx, name, args...) //nolint:gosec // fixed tool, validated arguments
	cmd.Env = append(os.Environ(), env...)
	cmd.Stdout = w
	var errb bytes.Buffer
	cmd.Stderr = &errb
	if err := cmd.Run(); err != nil {
		return toolError(name, err, errb.String())
	}
	return nil
}

func dumpSQLite(ctx context.Context, c Conn, w io.Writer) error {
	dir, err := os.MkdirTemp("", "bv-sqlite-")
	if err != nil {
		return err
	}
	defer os.RemoveAll(dir)
	tmp := filepath.Join(dir, "snapshot.db")
	if _, err := run(ctx, nil, nil, "sqlite3", c.Path, ".backup '"+strings.ReplaceAll(tmp, "'", "''")+"'"); err != nil {
		return err
	}
	f, err := os.Open(tmp)
	if err != nil {
		return err
	}
	defer f.Close()
	_, err = io.Copy(w, f)
	return err
}

// IsEmpty reports whether the target database holds no user tables (a missing database is empty).
func IsEmpty(ctx context.Context, c Conn) (bool, error) {
	switch c.Engine {
	case "sqlite":
		st, err := os.Stat(c.Path)
		if errors.Is(err, os.ErrNotExist) {
			return true, nil
		}
		return err == nil && st.Size() == 0, err
	case "postgresql":
		out, err := run(ctx, pgEnv(c), nil, "psql", append(pgArgs(c, "postgres"), "-X", "-At", "-c",
			"SELECT 1 FROM pg_database WHERE datname="+sqlString(c.Database))...)
		if err != nil {
			return false, err
		}
		if strings.TrimSpace(string(out)) == "" {
			return true, nil
		}
	default:
		out, err := run(ctx, myEnv(c), nil, "mysql", append(myArgs(c), "-N", "-B", "-e",
			"SELECT 1 FROM information_schema.schemata WHERE schema_name="+sqlString(c.Database))...)
		if err != nil {
			return false, err
		}
		if strings.TrimSpace(string(out)) == "" {
			return true, nil
		}
	}
	counts, err := Counts(ctx, c)
	return len(counts) == 0, err
}

// RestoreOptions tune a restore.
type RestoreOptions struct {
	Overwrite bool     // the operator confirmed replacing existing data
	Tables    []string // PostgreSQL only: restore just these schema.table names
}

func ensureDatabase(ctx context.Context, c Conn) error {
	switch c.Engine {
	case "postgresql":
		out, err := run(ctx, pgEnv(c), nil, "psql", append(pgArgs(c, "postgres"), "-X", "-At", "-c",
			"SELECT 1 FROM pg_database WHERE datname="+sqlString(c.Database))...)
		if err != nil {
			return err
		}
		if strings.TrimSpace(string(out)) == "" {
			_, err = run(ctx, pgEnv(c), nil, "psql", append(pgArgs(c, "postgres"), "-X", "-c", "CREATE DATABASE "+quoteIdent("postgresql", c.Database))...)
		}
		return err
	default:
		_, err := run(ctx, myEnv(c), nil, "mysql", append(myArgs(c), "-e", "CREATE DATABASE IF NOT EXISTS "+quoteIdent(c.Engine, c.Database))...)
		return err
	}
}

// Restore replays a dump read from r into the target c. A non-empty target is refused
// unless opts.Overwrite is set.
func Restore(ctx context.Context, c Conn, r io.Reader, opts RestoreOptions) error {
	if err := validate(c); err != nil {
		return err
	}
	empty, err := IsEmpty(ctx, c)
	if err != nil {
		return err
	}
	if !empty && !opts.Overwrite {
		return ErrTargetNotEmpty
	}
	if c.Engine == "sqlite" {
		return restoreSQLite(ctx, c, r, opts)
	}
	if err := ensureDatabase(ctx, c); err != nil {
		return err
	}
	if c.Engine == "postgresql" {
		// pg_restore reads a seekable file, so the dump is spooled to disk first.
		tmp, err := os.CreateTemp("", "bv-restore-*.dump")
		if err != nil {
			return err
		}
		defer os.Remove(tmp.Name())
		if _, err := io.Copy(tmp, r); err != nil {
			_ = tmp.Close()
			return err
		}
		if err := tmp.Close(); err != nil {
			return err
		}
		args := append(pgArgs(c, c.Database), "--no-owner", "--no-privileges", "--exit-on-error", "--single-transaction")
		if opts.Overwrite {
			args = append(args, "--clean", "--if-exists")
		}
		if len(opts.Tables) > 0 {
			list, err := tableListFile(ctx, tmp.Name(), opts.Tables)
			if err != nil {
				return err
			}
			defer os.Remove(list)
			args = append(args, "-L", list)
			if err := ensureSchemas(ctx, c, opts.Tables); err != nil {
				return err
			}
		}
		if older, verr := targetOlderThan17(ctx, c); verr == nil && older {
			return restoreViaScript(ctx, c, opts, tmp.Name())
		}
		_, err = run(ctx, pgEnv(c), nil, "pg_restore", append(args, tmp.Name())...)
		return err
	}
	_, err = run(ctx, myEnv(c), r, "mysql", append(myArgs(c), "-D", c.Database)...)
	return err
}

func restoreSQLite(ctx context.Context, c Conn, r io.Reader, opts RestoreOptions) error {
	dir := filepath.Dir(c.Path)
	if err := os.MkdirAll(dir, 0o750); err != nil {
		return err
	}
	tmp, err := os.CreateTemp(dir, ".bv-restore-*")
	if err != nil {
		return err
	}
	defer os.Remove(tmp.Name())
	if _, err := io.Copy(tmp, r); err != nil {
		_ = tmp.Close()
		return err
	}
	if err := tmp.Close(); err != nil {
		return err
	}
	out, err := run(ctx, nil, nil, "sqlite3", "-batch", "-noheader", tmp.Name(), "PRAGMA integrity_check")
	if err != nil || strings.TrimSpace(string(out)) != "ok" {
		return fmt.Errorf("the restored SQLite file failed its integrity check: %s", strings.TrimSpace(string(out)))
	}
	return os.Rename(tmp.Name(), c.Path)
}

// IntegrityCheck runs the engine's own sanity check on a restored database.
func IntegrityCheck(ctx context.Context, c Conn) error {
	if c.Engine != "sqlite" {
		return nil
	}
	out, err := run(ctx, nil, nil, "sqlite3", "-batch", "-noheader", c.Path, "PRAGMA integrity_check")
	if err != nil || strings.TrimSpace(string(out)) != "ok" {
		return fmt.Errorf("integrity_check: %s", strings.TrimSpace(string(out)))
	}
	return nil
}

// Ping proves the server accepts connections (no database needed), for readiness waits.
func Ping(ctx context.Context, c Conn) error {
	switch c.Engine {
	case "postgresql":
		_, err := run(ctx, pgEnv(c), nil, "psql", append(pgArgs(c, "postgres"), "-X", "-At", "-c", "SELECT 1")...)
		return err
	case "mysql", "mariadb":
		_, err := run(ctx, myEnv(c), nil, "mysql", append(myArgs(c), "-N", "-B", "-e", "SELECT 1")...)
		return err
	}
	return nil
}

// Query runs one read-only statement and returns its first value, for custom recovery checks.
func Query(ctx context.Context, c Conn, sql string) (string, error) {
	var out []byte
	var err error
	switch c.Engine {
	case "postgresql":
		out, err = run(ctx, pgEnv(c), nil, "psql", append(pgArgs(c, c.Database), "-X", "-At", "-c", sql)...)
	case "mysql", "mariadb":
		out, err = run(ctx, myEnv(c), nil, "mysql", append(myArgs(c), "-D", c.Database, "-N", "-B", "-e", sql)...)
	default:
		out, err = run(ctx, nil, nil, "sqlite3", "-batch", "-noheader", c.Path, sql)
	}
	if err != nil {
		return "", err
	}
	first, _, _ := strings.Cut(strings.TrimSpace(string(out)), "\n")
	return strings.TrimSpace(first), nil
}

// targetOlderThan17 reports whether the target server predates PostgreSQL 17.
// A newer pg_restore sends settings (transaction_timeout) such a server rejects.
func targetOlderThan17(ctx context.Context, c Conn) (bool, error) {
	out, err := run(ctx, pgEnv(c), nil, "psql", append(pgArgs(c, "postgres"), "-X", "-At", "-c", "SHOW server_version_num")...)
	if err != nil {
		return false, err
	}
	return atoi(string(out)) < 170000, nil
}

// restoreViaScript turns the dump into SQL, drops settings an older server does not
// know, and replays it in one transaction.
func restoreViaScript(ctx context.Context, c Conn, opts RestoreOptions, dumpPath string) error {
	script, err := os.CreateTemp("", "bv-restore-*.sql")
	if err != nil {
		return err
	}
	defer os.Remove(script.Name())
	_ = script.Close()
	args := []string{"--no-owner", "--no-privileges", "-f", script.Name()}
	if opts.Overwrite {
		args = append(args, "--clean", "--if-exists")
	}
	if len(opts.Tables) > 0 {
		list, err := tableListFile(ctx, dumpPath, opts.Tables)
		if err != nil {
			return err
		}
		defer os.Remove(list)
		args = append(args, "-L", list)
	}
	if _, err := run(ctx, nil, nil, "pg_restore", append(args, dumpPath)...); err != nil {
		return err
	}
	f, err := os.Open(script.Name())
	if err != nil {
		return err
	}
	defer f.Close()
	psql := append(pgArgs(c, c.Database), "-X", "-q", "-v", "ON_ERROR_STOP=1", "--single-transaction")
	_, err = run(ctx, pgEnv(c), StripNewerSettings(f), "psql", psql...)
	return err
}

// newerSettings are SET lines a newer pg_restore writes that older servers reject.
var newerSettings = []string{"SET transaction_timeout = "}

// StripNewerSettings removes the settings above from a SQL script as it streams.
func StripNewerSettings(r io.Reader) io.Reader {
	pr, pw := io.Pipe()
	go func() {
		br := bufio.NewReaderSize(r, 1<<20)
		for {
			line, err := br.ReadBytes('\n')
			if len(line) > 0 && !dropLine(line) {
				if _, werr := pw.Write(line); werr != nil {
					return
				}
			}
			if err != nil {
				_ = pw.CloseWithError(nilIfEOF(err))
				return
			}
		}
	}()
	return pr
}

func dropLine(line []byte) bool {
	for _, p := range newerSettings {
		if bytes.HasPrefix(line, []byte(p)) {
			return true
		}
	}
	return false
}

func nilIfEOF(err error) error {
	if errors.Is(err, io.EOF) {
		return nil
	}
	return err
}

var (
	clientOnce    sync.Once
	clientIsMaria bool
)

// mariaDBClient reports whether the installed mysql client is MariaDB's, which spells
// "no TLS" --skip-ssl and rejects MySQL's --ssl-mode, whatever server it talks to.
func mariaDBClient() bool {
	clientOnce.Do(func() {
		out, err := exec.Command("mysql", "--version").Output() //nolint:gosec // fixed tool
		clientIsMaria = err == nil && strings.Contains(strings.ToLower(string(out)), "mariadb")
	})
	return clientIsMaria
}

// noTLSFlag picks the spelling of "no TLS" the installed client understands.
func noTLSFlag(engine string, mariaClient bool) string {
	if engine == "mariadb" || mariaClient {
		return "--skip-ssl"
	}
	return "--ssl-mode=DISABLED"
}
