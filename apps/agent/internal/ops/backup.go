package ops

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"time"

	"github.com/klauspost/compress/zstd"

	"github.com/euron-sde-team/euron-open-backupvault/apps/agent/internal/db"
	"github.com/euron-sde-team/euron-open-backupvault/apps/agent/internal/files"
	"github.com/euron-sde-team/euron-open-backupvault/apps/agent/internal/vault"
)

// Sealing is the key material the control plane hands one backup run.
type Sealing struct {
	KeyID      string `json:"key_id"`
	WrappedDEK string `json:"wrapped_dek"` // base64, stored in the artifact header
	DEK        string `json:"dek"`         // base64, secret
}

type backupCommon struct {
	RunID        string            `json:"run_id"`
	Name         string            `json:"name"`
	Sealing      Sealing           `json:"sealing"`
	Level        int               `json:"compression_level"`
	BandwidthKB  int               `json:"bandwidth_kbps"`
	Destinations []Target          `json:"destinations"`
	Meta         map[string]string `json:"meta"`
}

type countWriter struct {
	w io.Writer
	n int64
}

func (c *countWriter) Write(p []byte) (int, error) {
	n, err := c.w.Write(p)
	c.n += int64(n)
	return n, err
}

func zstdLevel(l int) zstd.EncoderLevel {
	switch {
	case l <= 1:
		return zstd.SpeedFastest
	case l <= 3:
		return zstd.SpeedDefault
	case l <= 9:
		return zstd.SpeedBetterCompression
	}
	return zstd.SpeedBestCompression
}

// pipeline runs produce into zstd, then the vault writer, then every destination.
func pipeline(ctx context.Context, c backupCommon, kind string, produce func(io.Writer) error) (Result, error) {
	if len(c.Destinations) == 0 {
		return nil, errors.New("the job has no destination")
	}
	dek, err := base64.StdEncoding.DecodeString(c.Sealing.DEK)
	if err != nil || len(dek) != vault.KeySize {
		return nil, errors.New("the job carries no valid data key")
	}
	wrapped, err := base64.StdEncoding.DecodeString(c.Sealing.WrappedDEK)
	if err != nil {
		return nil, errors.New("the job carries no valid wrapped key")
	}
	meta := map[string]string{"run_id": c.RunID, "name": c.Name}
	for k, v := range c.Meta {
		meta[k] = v
	}
	h, err := vault.NewHeader(kind, c.Sealing.KeyID, wrapped, meta)
	if err != nil {
		return nil, err
	}
	started := time.Now()
	fan := newFanout(ctx, c.Destinations, c.BandwidthKB)
	vw, err := vault.NewWriter(fan, dek, h)
	if err != nil {
		fan.abort(err)
		return nil, err
	}
	enc, err := zstd.NewWriter(vw, zstd.WithEncoderLevel(zstdLevel(c.Level)), zstd.WithEncoderConcurrency(2))
	if err != nil {
		fan.abort(err)
		return nil, err
	}
	src := &countWriter{w: enc}
	if err := produce(src); err != nil {
		_ = enc.Close()
		fan.abort(err)
		return nil, err
	}
	if err := enc.Close(); err != nil {
		fan.abort(err)
		return nil, err
	}
	trailer, err := vw.Close(src.n)
	if err != nil {
		fan.abort(err)
		return nil, err
	}
	copies, sum, stored := fan.finish()
	okCount := 0
	for _, cp := range copies {
		if cp.OK {
			okCount++
		}
	}
	res := Result{
		"artifacts": copies, "sha256": sum, "stored_bytes": stored, "source_bytes": src.n,
		"payload_bytes": trailer.PayloadBytes, "chunks": trailer.Chunks + 1, "duration_ms": time.Since(started).Milliseconds(),
		"key_id": c.Sealing.KeyID,
	}
	if okCount == 0 {
		return nil, &Failure{Msg: "no destination received the backup: " + firstError(copies), Detail: res}
	}
	return res, nil
}

func firstError(copies []TargetResult) string {
	for _, c := range copies {
		if c.Error != "" {
			return c.Error
		}
	}
	return "unknown error"
}

func (r *Runner) backupDatabase(ctx context.Context, params json.RawMessage) (Result, error) {
	var p struct {
		backupCommon
		Connection db.Conn `json:"connection"`
	}
	if err := decode(params, &p); err != nil {
		return nil, err
	}
	kind := db.Kind(p.Connection.Engine)
	if kind == "" {
		return nil, fmt.Errorf("unsupported engine %q", p.Connection.Engine)
	}
	p.Meta = mergeMeta(p.Meta, map[string]string{"engine": p.Connection.Engine, "database": p.Connection.Database})
	var fp db.Fingerprint
	res, err := pipeline(ctx, p.backupCommon, kind, func(w io.Writer) error {
		var derr error
		fp, derr = db.Dump(ctx, p.Connection, w)
		return derr
	})
	if res != nil {
		res["fingerprint"] = fp
	}
	var f *Failure
	if errors.As(err, &f) && f.Detail != nil {
		f.Detail["fingerprint"] = fp
	}
	return res, err
}

func mergeMeta(a, b map[string]string) map[string]string {
	out := map[string]string{}
	for k, v := range a {
		out[k] = v
	}
	for k, v := range b {
		out[k] = v
	}
	return out
}

func (r *Runner) backupFiles(ctx context.Context, params json.RawMessage) (Result, error) {
	var p struct {
		backupCommon
		Source    files.Source `json:"source"`
		PrevIndex *files.Index `json:"prev_index"`
		BaseID    string       `json:"base_artifact_id"`
	}
	if err := decode(params, &p); err != nil {
		return nil, err
	}
	p.Meta = mergeMeta(p.Meta, map[string]string{"engine": "files", "base_artifact_id": p.BaseID})
	var idx files.Index
	var st files.Stats
	res, err := pipeline(ctx, p.backupCommon, "tar", func(w io.Writer) error {
		var berr error
		idx, st, berr = files.Backup(ctx, p.Source, p.PrevIndex, w)
		return berr
	})
	summary := Result{"files": st.Files, "dirs": st.Dirs, "symlinks": st.Symlinks, "changed": st.Changed, "unchanged": st.Unchanged, "bytes": st.Bytes}
	if res != nil {
		res["index"], res["stats"] = idx, summary
	}
	return res, err
}
