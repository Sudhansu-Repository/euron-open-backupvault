// Package ops is the fixed allowlist of operations an agent will run. Every operation
// arrives in an Ed25519-signed envelope from the control plane; there is no way to ask the
// agent to run a free-form command.
package ops

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"runtime"
	"syscall"

	"github.com/euron-sde-team/euron-open-backupvault/apps/agent/internal/db"
	"github.com/euron-sde-team/euron-open-backupvault/apps/agent/internal/dest"
	"github.com/euron-sde-team/euron-open-backupvault/apps/agent/internal/docker"
)

// Operation names. apps/api/src/backupvault/agents/models.py has the same list and a unit
// test keeps them identical.
const (
	OpAgentInfo       = "agent.info"
	OpDestCheck       = "dest.check"
	OpDBCheck         = "db.check"
	OpBackupDatabase  = "backup.database"
	OpBackupFiles     = "backup.files"
	OpRestoreDatabase = "restore.database"
	OpRestoreFiles    = "restore.files"
	OpRecoveryTest    = "recovery.test"
	OpArtifactVerify  = "artifact.verify"
	OpArtifactCopy    = "artifact.copy"
	OpArtifactDelete  = "artifact.delete"
)

// AllOps is the allowlist, in a stable order.
var AllOps = []string{
	OpAgentInfo, OpDestCheck, OpDBCheck, OpBackupDatabase, OpBackupFiles, OpRestoreDatabase,
	OpRestoreFiles, OpRecoveryTest, OpArtifactVerify, OpArtifactCopy, OpArtifactDelete,
}

// Result is what an operation reports back.
type Result map[string]any

// Failure is an error that also carries a partial result (for example which destinations
// did receive an artifact before the run failed).
type Failure struct {
	Msg    string
	Detail Result
}

func (f *Failure) Error() string { return f.Msg }

// Runner executes operations on this host.
type Runner struct {
	Docker  *docker.Client
	Version string
	DataDir string
	// RecoveryNetwork is the Docker network throwaway recovery-test databases join, so an
	// agent that is itself a container can reach them by name. Empty (the default for a host
	// install) publishes each database on a loopback port instead.
	RecoveryNetwork string
}

// ArtifactRef points at one stored artifact and carries what is needed to open it.
type ArtifactRef struct {
	Dest dest.Spec `json:"dest"`
	Key  string    `json:"key"`
	// DEK is the base64 data key for this artifact (secret, delivered inside the signed job).
	DEK string `json:"dek"`
}

func (a ArtifactRef) dek() ([]byte, error) {
	raw, err := base64.StdEncoding.DecodeString(a.DEK)
	if err != nil || len(raw) != 32 {
		return nil, errors.New("the job carries no valid data key")
	}
	return raw, nil
}

// Run dispatches one operation.
func (r *Runner) Run(ctx context.Context, op string, params json.RawMessage) (Result, error) {
	switch op {
	case OpAgentInfo:
		return r.info(ctx)
	case OpDestCheck:
		return r.destCheck(ctx, params)
	case OpDBCheck:
		return r.dbCheck(ctx, params)
	case OpBackupDatabase:
		return r.backupDatabase(ctx, params)
	case OpBackupFiles:
		return r.backupFiles(ctx, params)
	case OpRestoreDatabase:
		return r.restoreDatabase(ctx, params)
	case OpRestoreFiles:
		return r.restoreFiles(ctx, params)
	case OpRecoveryTest:
		return r.recoveryTest(ctx, params)
	case OpArtifactVerify:
		return r.artifactVerify(ctx, params)
	case OpArtifactCopy:
		return r.artifactCopy(ctx, params)
	case OpArtifactDelete:
		return r.artifactDelete(ctx, params)
	}
	return nil, fmt.Errorf("unknown operation %q", op)
}

func decode(params json.RawMessage, into any) error {
	if err := json.Unmarshal(params, into); err != nil {
		return fmt.Errorf("invalid parameters: %w", err)
	}
	return nil
}

func (r *Runner) info(ctx context.Context) (Result, error) {
	host, _ := os.Hostname()
	out := Result{"version": r.Version, "os": runtime.GOOS, "arch": runtime.GOARCH, "hostname": host, "tools": db.Tools()}
	if r.Docker != nil {
		if info, err := r.Docker.Info(ctx); err == nil {
			out["docker"] = Result{"server_version": info.ServerVersion}
		}
	}
	dir := r.DataDir
	if dir == "" {
		dir = os.TempDir()
	}
	var st syscall.Statfs_t
	if err := syscall.Statfs(dir, &st); err == nil {
		out["scratch_free_bytes"] = int64(st.Bavail) * st.Bsize //nolint:gosec // fits int64
	}
	return out, nil
}

func (r *Runner) destCheck(ctx context.Context, params json.RawMessage) (Result, error) {
	var p struct {
		Dest dest.Spec `json:"dest"`
	}
	if err := decode(params, &p); err != nil {
		return nil, err
	}
	// A first test may learn an SFTP host key that is not pinned yet.
	if p.Dest.Kind == "sftp" {
		if p.Dest.Config == nil {
			p.Dest.Config = map[string]any{}
		}
		if _, pinned := p.Dest.Config["host_key"]; !pinned {
			p.Dest.Config["allow_unpinned"] = true
		}
	}
	store, err := dest.Open(p.Dest)
	if err != nil {
		return nil, err
	}
	defer store.Close()
	probe, err := store.Probe(ctx)
	out := Result{}
	b, _ := json.Marshal(probe)
	_ = json.Unmarshal(b, &out)
	if err != nil {
		return nil, &Failure{Msg: err.Error(), Detail: out}
	}
	return out, nil
}

func (r *Runner) dbCheck(ctx context.Context, params json.RawMessage) (Result, error) {
	var p struct {
		Connection db.Conn `json:"connection"`
	}
	if err := decode(params, &p); err != nil {
		return nil, err
	}
	info, err := db.Check(ctx, p.Connection)
	if err != nil {
		return nil, err
	}
	return Result(info), nil
}

func (r *Runner) artifactDelete(ctx context.Context, params json.RawMessage) (Result, error) {
	var p struct {
		Dest dest.Spec `json:"dest"`
		Key  string    `json:"key"`
	}
	if err := decode(params, &p); err != nil {
		return nil, err
	}
	store, err := dest.Open(p.Dest)
	if err != nil {
		return nil, err
	}
	defer store.Close()
	if err := store.Delete(ctx, p.Key); err != nil {
		return nil, err
	}
	return Result{"deleted": true, "key": p.Key}, nil
}
