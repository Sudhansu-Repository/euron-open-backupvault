package ops

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"time"

	"github.com/euron-sde-team/euron-open-backupvault/apps/agent/internal/db"
	"github.com/euron-sde-team/euron-open-backupvault/apps/agent/internal/files"
)

func notEmpty(what string) error {
	return &Failure{Msg: what + " is not empty. Restoring would overwrite existing data; confirm the overwrite to continue", Detail: Result{"code": "target_not_empty"}}
}

func (r *Runner) restoreDatabase(ctx context.Context, params json.RawMessage) (Result, error) {
	var p struct {
		Artifact  ArtifactRef `json:"artifact"`
		Target    db.Conn     `json:"target"`
		Overwrite bool        `json:"overwrite"`
		Tables    []string    `json:"tables"`
		Preview   bool        `json:"preview"`
	}
	if err := decode(params, &p); err != nil {
		return nil, err
	}
	started := time.Now()
	empty, err := db.IsEmpty(ctx, p.Target)
	if err != nil {
		return nil, fmt.Errorf("cannot inspect the restore target: %w", err)
	}
	if p.Preview {
		counts := map[string]int64{}
		if !empty {
			counts, _ = db.Counts(ctx, p.Target)
		}
		return Result{"target_empty": empty, "target_tables": counts}, nil
	}
	if !empty && !p.Overwrite {
		return nil, notEmpty("The restore target")
	}
	pl, err := openPayload(ctx, p.Artifact)
	if err != nil {
		return nil, err
	}
	defer pl.Close()
	if err := db.Restore(ctx, p.Target, pl, db.RestoreOptions{Overwrite: p.Overwrite, Tables: p.Tables}); err != nil {
		if errors.Is(err, db.ErrTargetNotEmpty) {
			return nil, notEmpty("The restore target")
		}
		return nil, err
	}
	if err := pl.finish(); err != nil {
		return nil, fmt.Errorf("the artifact failed verification during the restore: %w", err)
	}
	counts, _ := db.Counts(ctx, p.Target)
	return Result{"restored": true, "tables": counts, "duration_ms": time.Since(started).Milliseconds()}, nil
}

// ChainLink is one artifact in an incremental chain.
type ChainLink struct {
	Artifact ArtifactRef `json:"artifact"`
	Deleted  []string    `json:"deleted"`
}

func extractChain(ctx context.Context, chain []ChainLink, opts files.RestoreOptions) (files.Extracted, error) {
	var total files.Extracted
	for i, link := range chain {
		pl, err := openPayload(ctx, link.Artifact)
		if err != nil {
			return total, fmt.Errorf("artifact %d of %d: %w", i+1, len(chain), err)
		}
		err = files.Extract(ctx, pl, opts, &total)
		if err == nil {
			err = pl.finish()
		}
		pl.Close()
		if err != nil {
			return total, fmt.Errorf("artifact %d of %d: %w", i+1, len(chain), err)
		}
		files.RemoveDeleted(opts, link.Deleted)
		// Later artifacts replace what earlier ones wrote.
		opts.Overwrite = true
	}
	return total, nil
}

func (r *Runner) restoreFiles(ctx context.Context, params json.RawMessage) (Result, error) {
	var p struct {
		Chain     []ChainLink `json:"chain"`
		Target    string      `json:"target"`
		Paths     []string    `json:"paths"`
		Overwrite bool        `json:"overwrite"`
		Preview   bool        `json:"preview"`
	}
	if err := decode(params, &p); err != nil {
		return nil, err
	}
	if p.Target == "" || !filepath.IsAbs(p.Target) {
		return nil, errors.New("the restore target must be an absolute directory")
	}
	empty, err := files.TargetIsEmpty(p.Target)
	if err != nil {
		return nil, err
	}
	if p.Preview {
		return Result{"target_empty": empty}, nil
	}
	if len(p.Chain) == 0 {
		return nil, errors.New("nothing to restore")
	}
	if !empty && !p.Overwrite {
		return nil, notEmpty("The target directory")
	}
	started := time.Now()
	total, err := extractChain(ctx, p.Chain, files.RestoreOptions{Target: p.Target, Paths: p.Paths, Overwrite: p.Overwrite})
	if err != nil {
		return nil, err
	}
	return Result{"restored": true, "files": total.Files, "dirs": total.Dirs, "symlinks": total.Symlinks, "duration_ms": time.Since(started).Milliseconds()}, nil
}

func scratchDir(prefix string) (string, error) { return os.MkdirTemp("", prefix) }
