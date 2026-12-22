package dest

import (
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
	"syscall"
	"time"
)

type localStore struct{ root string }

func openLocal(spec Spec) (Store, error) {
	root := str(spec.Config, "path", "")
	if root == "" || !filepath.IsAbs(root) {
		return nil, errors.New("a local destination needs an absolute path")
	}
	return &localStore{root: filepath.Clean(root)}, nil
}

func (l *localStore) path(key string) (string, error) {
	k, err := joinKey("", key)
	if err != nil {
		return "", err
	}
	p := filepath.Join(l.root, filepath.FromSlash(k))
	if !strings.HasPrefix(p, l.root+string(filepath.Separator)) {
		return "", fmt.Errorf("invalid object key %q", key)
	}
	return p, nil
}

func (l *localStore) Put(ctx context.Context, key string, r io.Reader) (int64, error) {
	p, err := l.path(key)
	if err != nil {
		return 0, err
	}
	if err := os.MkdirAll(filepath.Dir(p), 0o750); err != nil {
		return 0, err
	}
	tmp, err := os.CreateTemp(filepath.Dir(p), ".bv-partial-*")
	if err != nil {
		return 0, err
	}
	n, err := io.Copy(tmp, &ctxReader{ctx, r})
	if err == nil {
		err = tmp.Sync()
	}
	if cerr := tmp.Close(); err == nil {
		err = cerr
	}
	if err != nil {
		_ = os.Remove(tmp.Name())
		return 0, err
	}
	if err := os.Chmod(tmp.Name(), 0o640); err != nil { //nolint:gosec // group-readable on purpose: the backup user and the service account share the vault
		_ = os.Remove(tmp.Name())
		return 0, err
	}
	if err := os.Rename(tmp.Name(), p); err != nil {
		_ = os.Remove(tmp.Name())
		return 0, err
	}
	return n, nil
}

func (l *localStore) Get(ctx context.Context, key string) (io.ReadCloser, error) {
	p, err := l.path(key)
	if err != nil {
		return nil, err
	}
	f, err := os.Open(p)
	if errors.Is(err, os.ErrNotExist) {
		return nil, ErrNotFound
	}
	return f, err
}

func (l *localStore) Stat(ctx context.Context, key string) (int64, error) {
	p, err := l.path(key)
	if err != nil {
		return 0, err
	}
	st, err := os.Stat(p)
	if errors.Is(err, os.ErrNotExist) {
		return 0, ErrNotFound
	}
	if err != nil {
		return 0, err
	}
	return st.Size(), nil
}

func (l *localStore) Delete(ctx context.Context, key string) error {
	p, err := l.path(key)
	if err != nil {
		return err
	}
	if err := os.Remove(p); err != nil && !errors.Is(err, os.ErrNotExist) {
		return err
	}
	return nil
}

func (l *localStore) Probe(ctx context.Context) (Probe, error) {
	started := time.Now()
	out := Probe{}
	if err := os.MkdirAll(l.root, 0o750); err != nil {
		return out, err
	}
	out.Reachable = true
	key := fmt.Sprintf(".probe-%d", time.Now().UnixNano())
	if _, err := l.Put(ctx, key, strings.NewReader(probeBody)); err != nil {
		return out, fmt.Errorf("the path is not writable: %w", err)
	}
	out.Writable = true
	rc, err := l.Get(ctx, key)
	if err != nil {
		return out, err
	}
	b, _ := io.ReadAll(rc)
	_ = rc.Close()
	out.ReadableOK = string(b) == probeBody
	_ = l.Delete(ctx, key)
	var st syscall.Statfs_t
	if err := syscall.Statfs(l.root, &st); err == nil {
		out.FreeBytes = int64(st.Bavail) * st.Bsize //nolint:gosec // block counts fit int64
	}
	out.LatencyMS = time.Since(started).Milliseconds()
	return out, nil
}

func (l *localStore) Close() error { return nil }

type ctxReader struct {
	ctx context.Context
	r   io.Reader
}

func (c *ctxReader) Read(p []byte) (int, error) {
	if err := c.ctx.Err(); err != nil {
		return 0, err
	}
	return c.r.Read(p)
}
