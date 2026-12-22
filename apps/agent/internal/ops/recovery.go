package ops

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"

	"github.com/euron-sde-team/euron-open-backupvault/apps/agent/internal/db"
	"github.com/euron-sde-team/euron-open-backupvault/apps/agent/internal/dest"
	"github.com/euron-sde-team/euron-open-backupvault/apps/agent/internal/docker"
	"github.com/euron-sde-team/euron-open-backupvault/apps/agent/internal/files"
	"github.com/euron-sde-team/euron-open-backupvault/apps/agent/internal/vault"
)

// ManagedLabel marks every container the agent creates, so nothing else is ever touched.
const ManagedLabel = "backupvault.managed"

type check struct {
	Name   string `json:"name"`
	OK     bool   `json:"ok"`
	Detail string `json:"detail,omitempty"`
}

type customCheck struct {
	Name   string `json:"name"`
	SQL    string `json:"sql"`
	Expect string `json:"expect"`
}

func randHex(n int) string {
	b := make([]byte, n)
	_, _ = rand.Read(b)
	return hex.EncodeToString(b)
}

// throwaway starts a disposable database server of the artifact's engine and returns a
// connection to it. cleanup always removes the container.
func (r *Runner) throwaway(ctx context.Context, engine, image, runID string) (db.Conn, func(), error) {
	noop := func() {}
	if r.Docker == nil {
		return db.Conn{}, noop, errors.New("docker is not available on this server, so a throwaway restore target cannot be started")
	}
	pw := randHex(12)
	name := "bv-rt-" + randHex(4)
	spec := docker.CreateSpec{Image: image, Labels: map[string]string{ManagedLabel: "true", "backupvault.recovery-test": runID},
		HostConfig: docker.HostConfig{NetworkMode: r.RecoveryNetwork, Memory: 1 << 30}}
	var conn db.Conn
	switch engine {
	case "postgresql":
		spec.Env = []string{"POSTGRES_PASSWORD=" + pw, "POSTGRES_USER=bvtest", "POSTGRES_DB=bvtest"}
		conn = db.Conn{Engine: engine, Host: name, Port: 5432, Database: "restore_test", Username: "bvtest", Password: pw}
	case "mysql":
		spec.Env = []string{"MYSQL_ROOT_PASSWORD=" + pw}
		spec.Cmd = []string{"--mysql-native-password=ON", "--authentication-policy=mysql_native_password", "--skip-log-bin", "--performance-schema=OFF"}
		conn = db.Conn{Engine: engine, Host: name, Port: 3306, Database: "restore_test", Username: "root", Password: pw}
	case "mariadb":
		spec.Env = []string{"MARIADB_ROOT_PASSWORD=" + pw, "MYSQL_ROOT_PASSWORD=" + pw}
		conn = db.Conn{Engine: engine, Host: name, Port: 3306, Database: "restore_test", Username: "root", Password: pw}
	default:
		return conn, noop, fmt.Errorf("no throwaway target for engine %q", engine)
	}
	if ok, err := r.Docker.ImageExists(ctx, image); err != nil || !ok {
		if err := r.Docker.Pull(ctx, image, nil, func(string) {}); err != nil {
			return conn, noop, fmt.Errorf("the throwaway image %s is not on this server and could not be pulled: %w", image, err)
		}
	}
	// With no recovery network configured (a stock host install) the database is published
	// on a loopback port the kernel picks; with one (the Compose demo, where the agent is
	// itself a container) it is reached by container name on that network.
	published := r.RecoveryNetwork == ""
	if published {
		publishOnLoopback(&spec, conn.Port)
	}
	id, err := r.Docker.Create(ctx, name, spec)
	if err != nil {
		return conn, noop, err
	}
	cleanup := func() {
		rctx, cancel := context.WithTimeout(context.WithoutCancel(ctx), 30*time.Second)
		defer cancel()
		_ = r.Docker.Remove(rctx, id)
	}
	if err := r.Docker.Start(ctx, id); err != nil {
		cleanup()
		return conn, noop, err
	}
	if published {
		port, err := r.loopbackPort(ctx, id, conn.Port)
		if err != nil {
			cleanup()
			return conn, noop, err
		}
		conn.Host, conn.Port = "127.0.0.1", port
	}
	deadline := time.Now().Add(120 * time.Second)
	for {
		if err := db.Ping(ctx, conn); err == nil {
			time.Sleep(2 * time.Second) // the image's init phase restarts the server once
			if err := db.Ping(ctx, conn); err == nil {
				return conn, cleanup, nil
			}
		}
		if time.Now().After(deadline) || ctx.Err() != nil {
			cleanup()
			return conn, noop, errors.New("the throwaway database did not become ready in time")
		}
		time.Sleep(2 * time.Second)
	}
}

// publishOnLoopback publishes the container port on 127.0.0.1 with a free host port the Docker
// daemon chooses, so nothing outside the machine can reach the throwaway database.
func publishOnLoopback(spec *docker.CreateSpec, port int) {
	key := fmt.Sprintf("%d/tcp", port)
	spec.ExposedPorts = map[string]struct{}{key: {}}
	spec.HostConfig.PortBindings = map[string][]docker.PortBinding{key: {{HostIP: "127.0.0.1", HostPort: ""}}}
}

// loopbackPort reads back the host port Docker assigned to the container's port.
func (r *Runner) loopbackPort(ctx context.Context, id string, port int) (int, error) {
	info, err := r.Docker.Inspect(ctx, id)
	if err != nil {
		return 0, err
	}
	for _, b := range info.NetworkSettings.Ports[fmt.Sprintf("%d/tcp", port)] {
		if n, err := strconv.Atoi(b.HostPort); err == nil && n > 0 {
			return n, nil
		}
	}
	return 0, errors.New("docker did not publish a port for the throwaway database")
}

type expectation struct {
	Tables map[string]int64 `json:"tables"`
	Stable bool             `json:"stable"`
}

func compareTables(got map[string]int64, want expectation) []check {
	var out []check
	if want.Tables == nil {
		return append(out, check{"schema", true, "no fingerprint was recorded for this backup"})
	}
	var missing, extra, differ []string
	for name, n := range want.Tables {
		g, ok := got[name]
		switch {
		case !ok:
			missing = append(missing, name)
		case want.Stable && g != n:
			differ = append(differ, fmt.Sprintf("%s: restored %d, backed up %d", name, g, n))
		}
	}
	for name := range got {
		if _, ok := want.Tables[name]; !ok {
			extra = append(extra, name)
		}
	}
	out = append(out, check{"tables", len(missing) == 0 && len(extra) == 0, fmt.Sprintf("%d of %d tables present", len(want.Tables)-len(missing), len(want.Tables))})
	if want.Stable {
		out = append(out, check{"row counts", len(differ) == 0, strings.Join(differ, "; ")})
	} else {
		out = append(out, check{"row counts", true, "the source changed while it was being dumped, so counts are not compared"})
	}
	return out
}

func (r *Runner) recoveryTest(ctx context.Context, params json.RawMessage) (Result, error) {
	var p struct {
		RunID    string        `json:"run_id"`
		Kind     string        `json:"kind"` // database or files
		Engine   string        `json:"engine"`
		Image    string        `json:"image"`
		Artifact ArtifactRef   `json:"artifact"`
		Expect   expectation   `json:"expect"`
		Custom   []customCheck `json:"custom_checks"`
		Chain    []ChainLink   `json:"chain"`
		Index    *files.Index  `json:"index"`
	}
	if err := decode(params, &p); err != nil {
		return nil, err
	}
	started := time.Now()
	var checks []check
	var err error
	if p.Kind == "files" {
		checks, err = r.testFiles(ctx, p.Chain, p.Index)
	} else {
		checks, err = r.testDatabase(ctx, p.RunID, p.Engine, p.Image, p.Artifact, p.Expect, p.Custom)
	}
	passed := err == nil
	for _, c := range checks {
		passed = passed && c.OK
	}
	res := Result{"passed": passed, "checks": checks, "duration_ms": time.Since(started).Milliseconds()}
	if err != nil {
		res["error"] = err.Error()
		return res, nil
	}
	return res, nil
}

func (r *Runner) testDatabase(ctx context.Context, runID, engine, image string, ref ArtifactRef, want expectation, custom []customCheck) ([]check, error) {
	var conn db.Conn
	var cleanup func()
	var scratch string
	if engine == "sqlite" {
		dir, err := scratchDir("bv-rt-")
		if err != nil {
			return nil, err
		}
		scratch = dir
		defer os.RemoveAll(dir)
		conn = db.Conn{Engine: "sqlite", Path: filepath.Join(dir, "restore.db")}
		cleanup = func() {}
	} else {
		c, clean, err := r.throwaway(ctx, engine, image, runID)
		if err != nil {
			return []check{{"throwaway target", false, err.Error()}}, nil
		}
		conn, cleanup = c, clean
	}
	defer cleanup()
	_ = scratch
	checks := []check{{"throwaway target", true, map[bool]string{true: "a temporary file", false: "a disposable " + engine + " container"}[engine == "sqlite"]}}
	pl, err := openPayload(ctx, ref)
	if err != nil {
		return append(checks, check{"open artifact", false, err.Error()}), nil
	}
	defer pl.Close()
	if err := db.Restore(ctx, conn, pl, db.RestoreOptions{Overwrite: true}); err != nil {
		return append(checks, check{"restore", false, err.Error()}), nil
	}
	if err := pl.finish(); err != nil {
		return append(checks, check{"restore", false, "the artifact failed verification: " + err.Error()}), nil
	}
	checks = append(checks, check{"restore", true, "the dump replayed without errors"})
	if err := db.IntegrityCheck(ctx, conn); err != nil {
		checks = append(checks, check{"integrity", false, err.Error()})
	}
	counts, err := db.Counts(ctx, conn)
	if err != nil {
		return append(checks, check{"read back", false, err.Error()}), nil
	}
	checks = append(checks, compareTables(counts, want)...)
	for _, c := range custom {
		got, err := db.Query(ctx, conn, c.SQL)
		switch {
		case err != nil:
			checks = append(checks, check{c.Name, false, err.Error()})
		case got != c.Expect:
			checks = append(checks, check{c.Name, false, fmt.Sprintf("expected %q, got %q", c.Expect, got)})
		default:
			checks = append(checks, check{c.Name, true, "got " + got})
		}
	}
	return checks, nil
}

func (r *Runner) testFiles(ctx context.Context, chain []ChainLink, idx *files.Index) ([]check, error) {
	if len(chain) == 0 || idx == nil {
		return []check{{"restore", false, "no artifacts to restore"}}, nil
	}
	dir, err := scratchDir("bv-rt-files-")
	if err != nil {
		return nil, err
	}
	defer os.RemoveAll(dir)
	total, err := extractChain(ctx, chain, files.RestoreOptions{Target: dir, Overwrite: true})
	if err != nil {
		return []check{{"restore", false, err.Error()}}, nil
	}
	checks := []check{{"restore", true, fmt.Sprintf("%d files, %d directories, %d symlinks", total.Files, total.Dirs, total.Symlinks)}}
	var bad []string
	nFiles := 0
	for _, e := range idx.Entries {
		p := filepath.Join(dir, filepath.FromSlash(e.Path))
		switch e.Type {
		case "file":
			nFiles++
			sum, err := hashFile(p)
			if err != nil {
				bad = append(bad, e.Path+": missing")
			} else if sum != e.SHA256 {
				bad = append(bad, e.Path+": content differs")
			}
		case "symlink":
			if l, err := os.Readlink(p); err != nil || l != e.Link {
				bad = append(bad, e.Path+": symlink differs")
			}
		case "dir":
			if st, err := os.Stat(p); err != nil || !st.IsDir() {
				bad = append(bad, e.Path+": directory missing")
			}
		}
		if len(bad) >= 10 {
			break
		}
	}
	detail := fmt.Sprintf("%d files compared by SHA-256", nFiles)
	if len(bad) > 0 {
		detail = strings.Join(bad, "; ")
	}
	return append(checks, check{"file hashes", len(bad) == 0, detail}), nil
}

func hashFile(p string) (string, error) {
	f, err := os.Open(p)
	if err != nil {
		return "", err
	}
	defer f.Close()
	h := sha256.New()
	if _, err := io.Copy(h, f); err != nil {
		return "", err
	}
	return hex.EncodeToString(h.Sum(nil)), nil
}

func (r *Runner) artifactVerify(ctx context.Context, params json.RawMessage) (Result, error) {
	var p struct {
		Artifact       ArtifactRef `json:"artifact"`
		ExpectedSHA256 string      `json:"expected_sha256"`
	}
	if err := decode(params, &p); err != nil {
		return nil, err
	}
	dek, err := p.Artifact.dek()
	if err != nil {
		return nil, err
	}
	store, err := dest.Open(p.Artifact.Dest)
	if err != nil {
		return nil, err
	}
	defer store.Close()
	rc, err := store.Get(ctx, p.Artifact.Key)
	if errors.Is(err, dest.ErrNotFound) {
		return Result{"intact": false, "missing": true, "reason": "the artifact is not at the destination"}, nil
	}
	if err != nil {
		return nil, err
	}
	defer rc.Close()
	h := sha256.New()
	tee := io.TeeReader(rc, h)
	_, trailer, verr := vault.Verify(tee, vault.FixedDEK(dek))
	_, _ = io.Copy(io.Discard, tee)
	sum := hex.EncodeToString(h.Sum(nil))
	res := Result{"sha256": sum, "intact": true}
	switch {
	case verr != nil:
		res["intact"], res["reason"] = false, verr.Error()
	case p.ExpectedSHA256 != "" && sum != p.ExpectedSHA256:
		res["intact"], res["reason"] = false, "the stored bytes do not match the checksum recorded at backup time"
	default:
		res["chunks"], res["payload_bytes"], res["source_bytes"] = trailer.Chunks, trailer.PayloadBytes, trailer.SourceBytes
	}
	return res, nil
}

func (r *Runner) artifactCopy(ctx context.Context, params json.RawMessage) (Result, error) {
	var p struct {
		Source ArtifactRef `json:"source"`
		Target Target      `json:"target"`
	}
	if err := decode(params, &p); err != nil {
		return nil, err
	}
	src, err := dest.Open(p.Source.Dest)
	if err != nil {
		return nil, err
	}
	defer src.Close()
	dst, err := dest.Open(p.Target.Dest)
	if err != nil {
		return nil, err
	}
	defer dst.Close()
	rc, err := src.Get(ctx, p.Source.Key)
	if err != nil {
		return nil, fmt.Errorf("reading the source copy: %w", err)
	}
	defer rc.Close()
	h := sha256.New()
	n, err := dst.Put(ctx, p.Target.Key, io.TeeReader(rc, h))
	if err != nil {
		return nil, fmt.Errorf("writing the new copy: %w", err)
	}
	return Result{"copied": true, "size": n, "sha256": hex.EncodeToString(h.Sum(nil)), "key": p.Target.Key}, nil
}
