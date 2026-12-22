// Package dest is the storage destinations an agent writes backups to and reads them from:
// a local path, an S3-compatible bucket and an SFTP server. Every Put is atomic: a reader
// never sees a half-written object, so a retried run cannot leave a partial artifact.
package dest

import (
	"context"
	"errors"
	"fmt"
	"io"
	"strings"
)

// ErrNotFound is returned when an object does not exist.
var ErrNotFound = errors.New("object not found")

// Spec describes one destination as the control plane sends it.
type Spec struct {
	ID      string            `json:"id"`
	Kind    string            `json:"kind"` // local, s3, sftp
	Config  map[string]any    `json:"config"`
	Secrets map[string]string `json:"secrets"`
}

// Store is one opened destination.
type Store interface {
	// Put writes r under key and returns the bytes written.
	Put(ctx context.Context, key string, r io.Reader) (int64, error)
	// Get opens key for reading.
	Get(ctx context.Context, key string) (io.ReadCloser, error)
	// Stat returns the size of key.
	Stat(ctx context.Context, key string) (int64, error)
	// Delete removes key; deleting a missing key is not an error.
	Delete(ctx context.Context, key string) error
	// Probe proves the destination works: write, read back and delete a small object.
	Probe(ctx context.Context) (Probe, error)
	Close() error
}

// Probe is what a destination check learns.
type Probe struct {
	LatencyMS  int64  `json:"latency_ms"`
	FreeBytes  int64  `json:"free_bytes"`
	HostKey    string `json:"host_key,omitempty"`
	Detail     string `json:"detail,omitempty"`
	Reachable  bool   `json:"reachable"`
	Writable   bool   `json:"writable"`
	ReadableOK bool   `json:"readable"`
	CreatedBkt bool   `json:"created_bucket,omitempty"`
}

// Open builds the Store for a spec.
func Open(spec Spec) (Store, error) {
	switch spec.Kind {
	case "local":
		return openLocal(spec)
	case "s3":
		return openS3(spec)
	case "sftp":
		return openSFTP(spec)
	}
	return nil, fmt.Errorf("unknown destination kind %q", spec.Kind)
}

func str(m map[string]any, key, def string) string {
	if v, ok := m[key].(string); ok && v != "" {
		return v
	}
	return def
}

func num(m map[string]any, key string, def int) int {
	switch v := m[key].(type) {
	case float64:
		return int(v)
	case int:
		return v
	}
	return def
}

func flag(m map[string]any, key string) bool {
	v, _ := m[key].(bool)
	return v
}

// joinKey applies the destination's prefix and refuses keys that climb out of it.
func joinKey(prefix, key string) (string, error) {
	if key == "" || strings.HasPrefix(key, "/") || strings.Contains(key, "..") || strings.ContainsRune(key, 0) {
		return "", fmt.Errorf("invalid object key %q", key)
	}
	prefix = strings.Trim(prefix, "/")
	if prefix == "" {
		return key, nil
	}
	return prefix + "/" + key, nil
}

const probeBody = "backupvault destination probe"
